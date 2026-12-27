from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from telethon import TelegramClient, events
from telethon.errors import FloodWaitError

from app.config import settings
from app.db.models import Job, generate_job_id
from app.nlp.parser import JobParser

logger = logging.getLogger(__name__)


class TelegramJobListener:
    """Listen to configured Telegram channels for job postings."""

    def __init__(
        self,
        client: TelegramClient,
        job_repository,
    ) -> None:
        self.client = client
        self.job_repository = job_repository
        self.parser = JobParser()

    async def process_message(
        self,
        message,
        channel: str,
    ) -> None:
        """
        Process one Telegram message through the normal job pipeline.

        Used by both historical backfill and live Telegram events.
        """

        text = message.message or ""

        if not text.strip():
            return

        logger.info(
            "Processing Telegram message: channel=%s message_id=%s",
            channel,
            message.id,
        )

        try:
            # Groq/parser is synchronous, so run it outside the event loop.
            job = await asyncio.to_thread(
                self.parser.parse,
                text,
            )

            if job is None:
                logger.info(
                    "Message %s ignored: not a job posting",
                    message.id,
                )
                return

            job_id = generate_job_id(
                company_name=job.company_name,
                role=job.job_title or "Unknown",
                application_url=job.application_url,
            )

            # Prevent duplicate jobs from being stored.
            existing = self.job_repository.get_by_job_id(job_id)

            if existing:
                logger.info(
                    "Duplicate job ignored: %s | channel=%s message_id=%s",
                    job_id,
                    channel,
                    message.id,
                )
                return

            db_job = Job(
                job_id=job_id,
                company_name=job.company_name,
                role=job.job_title or "Unknown",
                required_skills=", ".join(job.required_skills),
                experience_level=job.experience_level,
                application_url=job.application_url,
                application_email=job.application_email,
                company_domain=job.company_domain,
                source_channel=channel,
                source_message_id=str(message.id),
                source_text=text,
            )

            self.job_repository.create(db_job)

            logger.info(
                "NEW JOB STORED: %s @ %s | channel=%s | message_id=%s",
                db_job.role,
                db_job.company_name,
                channel,
                message.id,
            )

        except FloodWaitError as exc:
            logger.warning(
                "Telegram FloodWait while processing message %s: "
                "sleeping %s seconds",
                message.id,
                exc.seconds,
            )
            await asyncio.sleep(exc.seconds)

        except Exception:
            logger.exception(
                "Failed to process Telegram message %s from %s",
                message.id,
                channel,
            )

    async def backfill_last_two_days(self) -> None:
        """
        Process messages posted during the previous 48 hours
        from every configured Telegram channel.
        """

        since = datetime.now(timezone.utc) - timedelta(days=2)

        channels = settings.telegram_channel_list

        logger.info(
            "==============================================="
        )
        logger.info(
            "STARTING 48-HOUR TELEGRAM BACKFILL"
        )
        logger.info(
            "Looking for messages since: %s",
            since.isoformat(),
        )
        logger.info(
            "Channels: %s",
            ", ".join(channels),
        )
        logger.info(
            "==============================================="
        )

        total_scanned = 0

        for channel in channels:
            channel_scanned = 0

            logger.info(
                "Backfilling channel: %s",
                channel,
            )

            try:
                async for message in self.client.iter_messages(
                    channel,
                    limit=None,
                ):
                    if not message.date:
                        continue

                    message_date = message.date

                    if message_date.tzinfo is None:
                        message_date = message_date.replace(
                            tzinfo=timezone.utc
                        )

                    # iter_messages returns newest -> oldest.
                    # Once we are older than 48 hours we can stop.
                    if message_date < since:
                        break

                    channel_scanned += 1
                    total_scanned += 1

                    if not message.text:
                        continue

                    await self.process_message(
                        message=message,
                        channel=channel,
                    )
                    await asyncio.sleep(settings.backfill_delay_seconds)
                logger.info(
                    "Finished %s: scanned %s messages",
                    channel,
                    channel_scanned,
                )

            except FloodWaitError as exc:
                logger.warning(
                    "Telegram FloodWait during backfill of %s: "
                    "sleeping %s seconds",
                    channel,
                    exc.seconds,
                )
                await asyncio.sleep(exc.seconds)

            except Exception:
                logger.exception(
                    "Failed to backfill channel: %s",
                    channel,
                )

        logger.info(
            "==============================================="
        )
        logger.info(
            "48-HOUR TELEGRAM BACKFILL COMPLETED"
        )
        logger.info(
            "Total messages scanned: %s",
            total_scanned,
        )
        logger.info(
            "==============================================="
        )

    async def handle_message(
        self,
        event: events.NewMessage.Event,
    ) -> None:
        """Process a new live Telegram message."""

        message = event.message

        channel = getattr(
            event.chat,
            "username",
            None,
        )

        if not channel:
            channel = "unknown"

        logger.info(
            "NEW TELEGRAM MESSAGE: channel=%s message_id=%s",
            channel,
            message.id,
        )

        await self.process_message(
            message=message,
            channel=channel,
        )

    def register(self) -> None:
        """Register Telethon event handlers."""

        channels = settings.telegram_channel_list

        if not channels:
            raise RuntimeError(
                "No Telegram channels configured. "
                "Set TELEGRAM_CHANNELS in .env"
            )

        logger.info(
            "Monitoring Telegram channels: %s",
            ", ".join(channels),
        )

        self.client.add_event_handler(
            self.handle_message,
            events.NewMessage(chats=channels),
        )

    async def run(self) -> None:
        """Backfill previous 48 hours and then monitor new messages."""

        if not settings.telegram_channel_list:
            raise RuntimeError(
                "No Telegram channels configured. "
                "Set TELEGRAM_CHANNELS in .env"
            )

        # Register live listener first so we don't create a gap
        # while the historical backfill is running.
        self.register()

        logger.info("Telegram job listener started")

        # Process the previous 48 hours.
        await self.backfill_last_two_days()

        logger.info(
            "Historical backfill finished."
        )
        logger.info(
            "Now waiting for new Telegram job messages..."
        )

        await self.client.run_until_disconnected()