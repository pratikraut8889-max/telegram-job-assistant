from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from telethon import TelegramClient, events
from telethon.errors import FloodWaitError

from app.config import settings
from app.db.models import Job, generate_job_id
from app.db.telegram_repository import TelegramIngestionRepository
from app.nlp.parser import JobParser

logger = logging.getLogger(__name__)


def normalize_channel_key(channel: str) -> str:
    """Normalize @channel, t.me/channel and event username to one stable key."""
    value = (channel or "").strip()
    if "t.me/" in value.lower():
        parsed = urlparse(value if "://" in value else f"https://{value}")
        value = parsed.path.strip("/").split("/", 1)[0]
    return value.lstrip("@").strip().lower() or "unknown"


class TelegramJobListener:
    """Capture Telegram messages durably, then process them from SQLite."""

    def __init__(
        self,
        client: TelegramClient,
        job_repository,
        ingestion_repository: TelegramIngestionRepository | None = None,
        parser: JobParser | None = None,
    ) -> None:
        self.client = client
        self.job_repository = job_repository
        self.ingestion_repository = ingestion_repository or TelegramIngestionRepository()
        self.parser = parser or JobParser()

    def _source_url(self, channel: str, message_id: int) -> str | None:
        channel_key = normalize_channel_key(channel)
        if channel_key == "unknown" or channel_key.isdigit():
            return None
        return f"https://t.me/{channel_key}/{message_id}"

    def capture_message(self, message, channel: str) -> bool:
        """Persist original post before any external AI request is made."""
        source_text = message.message or ""
        if not source_text.strip():
            return False

        channel_key = normalize_channel_key(channel)
        created = self.ingestion_repository.capture_message(
            source_channel=channel_key,
            source_message_id=int(message.id),
            source_text=source_text,
            source_message_date=getattr(message, "date", None),
            source_url=self._source_url(channel_key, int(message.id)),
        )
        if created:
            logger.info(
                "Telegram source saved to queue: channel=%s message_id=%s",
                channel_key,
                message.id,
            )
        return created

    def _process_queue_item(self, record_id: int) -> None:
        """Synchronous unit of work executed outside the asyncio event loop."""
        if not self.ingestion_repository.mark_processing(record_id):
            return

        record = self.ingestion_repository.get_message(record_id)
        if record is None:
            return

        try:
            job = self.parser.parse(record.source_text)
            if job is None:
                self.ingestion_repository.mark_ignored(record_id)
                logger.info(
                    "Telegram message ignored by job classifier: channel=%s message_id=%s",
                    record.source_channel,
                    record.source_message_id,
                )
                return

            job_id = generate_job_id(
                company_name=job.company_name,
                role=job.job_title or "Unknown",
                application_url=job.application_url,
            )
            existing = self.job_repository.get_by_job_id(job_id)

            if existing is None:
                db_job = Job(
                    job_id=job_id,
                    company_name=job.company_name,
                    role=job.job_title or "Unknown",
                    required_skills=", ".join(job.required_skills),
                    experience_level=job.experience_level,
                    application_url=job.application_url,
                    application_email=job.application_email,
                    company_domain=job.company_domain,
                    source_channel=record.source_channel,
                    source_message_id=str(record.source_message_id),
                    source_text=record.source_text,
                )
                self.job_repository.create(db_job)
                logger.info(
                    "NEW JOB STORED: %s @ %s | channel=%s | message_id=%s",
                    db_job.role,
                    db_job.company_name,
                    record.source_channel,
                    record.source_message_id,
                )
            else:
                logger.info(
                    "Duplicate vacancy linked to existing job: job_id=%s channel=%s message_id=%s",
                    job_id,
                    record.source_channel,
                    record.source_message_id,
                )

            self.ingestion_repository.mark_processed(record_id, job_id=job_id)

        except Exception as exc:
            status = self.ingestion_repository.mark_retry(
                record_id,
                error=str(exc),
                max_attempts=settings.telegram_message_max_attempts,
            )
            logger.exception(
                "Telegram message processing failed: channel=%s message_id=%s queue_status=%s",
                record.source_channel,
                record.source_message_id,
                getattr(status, "value", status),
            )

    async def drain_queue(self, limit: int | None = None) -> int:
        batch_size = limit or settings.telegram_queue_batch_size
        records = await asyncio.to_thread(
            self.ingestion_repository.get_due_messages,
            batch_size,
        )
        processed = 0
        for record in records:
            await asyncio.to_thread(self._process_queue_item, record.id)
            processed += 1
        return processed

    async def queue_worker(self) -> None:
        logger.info("Durable Telegram processing worker started")
        while True:
            try:
                processed = await self.drain_queue()
                if processed == 0:
                    await asyncio.sleep(settings.telegram_queue_poll_seconds)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Telegram processing worker failed; it will retry")
                await asyncio.sleep(settings.telegram_queue_poll_seconds)

    async def backfill_last_two_days(self) -> None:
        """Initial 48-hour backfill, then resume from the last completed channel scan."""
        now = datetime.now(timezone.utc)
        since = now - timedelta(days=settings.telegram_initial_backfill_days)
        channels = settings.telegram_channel_list

        logger.info(
            "Starting Telegram backfill/resume for %s channel(s); initial_window_days=%s",
            len(channels),
            settings.telegram_initial_backfill_days,
        )

        for channel in channels:
            channel_key = normalize_channel_key(channel)
            checkpoint = await asyncio.to_thread(
                self.ingestion_repository.get_checkpoint,
                channel_key,
            )
            max_scanned_id = checkpoint
            scanned = 0
            completed = False

            logger.info(
                "Scanning Telegram channel=%s checkpoint=%s",
                channel_key,
                checkpoint,
            )

            # A FloodWait can interrupt a paged history read. Retry the same
            # checkpoint after Telegram's requested wait; captured messages
            # are idempotent, and the checkpoint is still not advanced early.
            for scan_attempt in range(1, 4):
                max_scanned_id = checkpoint
                scanned = 0
                try:
                    if checkpoint > 0:
                        iterator = self.client.iter_messages(
                            channel,
                            limit=None,
                            min_id=checkpoint,
                            reverse=True,
                        )
                    else:
                        iterator = self.client.iter_messages(
                            channel,
                            limit=None,
                        )

                    async for message in iterator:
                        if not message.date:
                            continue

                        message_date = message.date
                        if message_date.tzinfo is None:
                            message_date = message_date.replace(tzinfo=timezone.utc)

                        # First run uses the configured initial window.
                        # Later runs use the saved message ID, not a rolling time window.
                        if checkpoint == 0 and message_date < since:
                            break

                        scanned += 1
                        max_scanned_id = max(max_scanned_id, int(message.id))

                        if message.message and message.message.strip():
                            await asyncio.to_thread(
                                self.ingestion_repository.capture_message,
                                channel_key,
                                int(message.id),
                                message.message,
                                message.date,
                                self._source_url(channel_key, int(message.id)),
                            )

                        if settings.backfill_delay_seconds:
                            await asyncio.sleep(settings.backfill_delay_seconds)

                    completed = True
                    break

                except FloodWaitError as exc:
                    logger.warning(
                        "Telegram FloodWait during scan of %s (attempt %s/3): %s seconds. "
                        "Checkpoint will not advance.",
                        channel_key,
                        scan_attempt,
                        exc.seconds,
                    )
                    if scan_attempt < 3:
                        await asyncio.sleep(exc.seconds)
                except Exception:
                    logger.exception(
                        "Telegram channel scan failed: channel=%s. "
                        "Checkpoint will not advance.",
                        channel_key,
                    )
                    break

            if completed and max_scanned_id > 0:
                await asyncio.to_thread(
                    self.ingestion_repository.advance_checkpoint,
                    channel_key,
                    max_scanned_id,
                )
                logger.info(
                    "Channel scan completed: channel=%s messages_scanned=%s checkpoint=%s",
                    channel_key,
                    scanned,
                    max_scanned_id,
                )
            elif completed:
                logger.info("No new Telegram messages found for %s", channel_key)

    async def handle_message(self, event: events.NewMessage.Event) -> None:
        message = event.message
        chat = event.chat
        channel = (
            getattr(chat, "username", None)
            or getattr(chat, "id", None)
            or "unknown"
        )
        self.capture_message(message, str(channel))

    def register(self) -> None:
        channels = settings.telegram_channel_list
        if not channels:
            raise RuntimeError(
                "No Telegram channels configured. Set TELEGRAM_CHANNELS in .env"
            )

        logger.info("Monitoring Telegram channels: %s", ", ".join(channels))
        self.client.add_event_handler(
            self.handle_message,
            events.NewMessage(chats=channels),
        )

    async def run(self) -> None:
        if not settings.telegram_channel_list:
            raise RuntimeError(
                "No Telegram channels configured. Set TELEGRAM_CHANNELS in .env"
            )

        self.register()

        # Missed updates are routed to the registered handlers, where they are
        # persisted before extraction. History scanning provides a second,
        # idempotent recovery path for channel messages.
        catch_up = getattr(self.client, "catch_up", None)
        if callable(catch_up):
            await catch_up()

        recovered = await asyncio.to_thread(
            self.ingestion_repository.recover_interrupted_messages
        )
        logger.info("Recovered %s interrupted queue item(s)", recovered)

        await self.backfill_last_two_days()
        await self.drain_queue()

        worker = asyncio.create_task(self.queue_worker(), name="telegram-queue-worker")
        logger.info("Telegram listener is live; new posts are persisted to the queue")

        try:
            await self.client.run_until_disconnected()
        finally:
            worker.cancel()
            try:
                await worker
            except asyncio.CancelledError:
                pass
