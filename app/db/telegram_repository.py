from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError

from app.db.database import get_session
from app.db.models import (
    TelegramChannelCheckpoint,
    TelegramMessage,
    TelegramMessageStatus,
)

logger = logging.getLogger(__name__)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class TelegramIngestionRepository:
    """Persist Telegram source posts and durable extraction-queue state."""

    def capture_message(
        self,
        source_channel: str,
        source_message_id: int,
        source_text: str,
        source_message_date: datetime | None,
        source_url: str | None = None,
    ) -> bool:
        """Store a source post once. Returns False when it already exists."""
        if not source_text or not source_text.strip():
            return False

        message_date = source_message_date
        if message_date and message_date.tzinfo is None:
            message_date = message_date.replace(tzinfo=timezone.utc)

        with get_session() as session:
            record = TelegramMessage(
                source_channel=source_channel,
                source_message_id=int(source_message_id),
                source_message_date=message_date,
                source_text=source_text,
                source_url=source_url,
                status=TelegramMessageStatus.PENDING,
            )
            session.add(record)
            try:
                session.commit()
                logger.debug(
                    "Telegram message captured: channel=%s message_id=%s",
                    source_channel,
                    source_message_id,
                )
                return True
            except IntegrityError:
                session.rollback()
                logger.debug(
                    "Telegram message already captured: channel=%s message_id=%s",
                    source_channel,
                    source_message_id,
                )
                return False

    def get_due_messages(self, limit: int = 10) -> list[TelegramMessage]:
        now = utc_now()
        due = or_(
            TelegramMessage.status == TelegramMessageStatus.PENDING,
            and_(
                TelegramMessage.status == TelegramMessageStatus.RETRY,
                or_(
                    TelegramMessage.next_retry_at.is_(None),
                    TelegramMessage.next_retry_at <= now,
                ),
            ),
        )
        with get_session() as session:
            statement = (
                select(TelegramMessage)
                .where(due)
                .order_by(
                    TelegramMessage.source_message_date.asc(),
                    TelegramMessage.id.asc(),
                )
                .limit(limit)
            )
            return list(session.scalars(statement))

    def get_message(self, record_id: int) -> TelegramMessage | None:
        with get_session() as session:
            return session.get(TelegramMessage, record_id)

    def mark_processing(self, record_id: int) -> bool:
        with get_session() as session:
            record = session.get(TelegramMessage, record_id)
            if record is None or record.status not in {
                TelegramMessageStatus.PENDING,
                TelegramMessageStatus.RETRY,
            }:
                return False
            record.status = TelegramMessageStatus.PROCESSING
            record.attempt_count += 1
            record.last_error = None
            record.next_retry_at = None
            record.updated_at = utc_now()
            session.commit()
            return True

    def mark_processed(self, record_id: int, job_id: str | None = None) -> None:
        self._mark_terminal(record_id, TelegramMessageStatus.PROCESSED, job_id=job_id)

    def mark_ignored(self, record_id: int) -> None:
        self._mark_terminal(record_id, TelegramMessageStatus.IGNORED)

    def _mark_terminal(
        self,
        record_id: int,
        status: TelegramMessageStatus,
        job_id: str | None = None,
    ) -> None:
        with get_session() as session:
            record = session.get(TelegramMessage, record_id)
            if record is None:
                return
            record.status = status
            record.job_id = job_id
            record.processed_at = utc_now()
            record.updated_at = utc_now()
            record.last_error = None
            record.next_retry_at = None
            session.commit()

    def mark_retry(
        self,
        record_id: int,
        error: str,
        max_attempts: int = 8,
    ) -> TelegramMessageStatus | None:
        with get_session() as session:
            record = session.get(TelegramMessage, record_id)
            if record is None:
                return None
            record.last_error = (error or "Unknown processing error")[:4000]
            record.updated_at = utc_now()
            if record.attempt_count >= max_attempts:
                record.status = TelegramMessageStatus.DEAD_LETTER
                record.next_retry_at = None
                logger.error(
                    "Telegram message moved to dead-letter state: channel=%s message_id=%s attempts=%s",
                    record.source_channel,
                    record.source_message_id,
                    record.attempt_count,
                )
            else:
                delay_seconds = min(15 * (2 ** max(record.attempt_count - 1, 0)), 3600)
                record.status = TelegramMessageStatus.RETRY
                record.next_retry_at = utc_now() + timedelta(seconds=delay_seconds)
                logger.warning(
                    "Telegram message scheduled for retry: channel=%s message_id=%s attempt=%s retry_in=%ss",
                    record.source_channel,
                    record.source_message_id,
                    record.attempt_count,
                    delay_seconds,
                )
            session.commit()
            return record.status

    def recover_interrupted_messages(self) -> int:
        """Make messages left in PROCESSING by a crashed process retryable."""
        now = utc_now()
        with get_session() as session:
            records = list(
                session.scalars(
                    select(TelegramMessage).where(
                        TelegramMessage.status == TelegramMessageStatus.PROCESSING
                    )
                )
            )
            for record in records:
                record.status = TelegramMessageStatus.RETRY
                record.next_retry_at = now
                record.last_error = "Recovered after an interrupted processing attempt."
                record.updated_at = now
            session.commit()
            if records:
                logger.warning("Recovered %s interrupted Telegram queue item(s)", len(records))
            return len(records)

    def get_checkpoint(self, source_channel: str) -> int:
        with get_session() as session:
            checkpoint = session.get(TelegramChannelCheckpoint, source_channel)
            return checkpoint.last_message_id if checkpoint else 0

    def advance_checkpoint(self, source_channel: str, last_message_id: int) -> None:
        """Advance only after a complete history scan; never move backwards."""
        with get_session() as session:
            checkpoint = session.get(TelegramChannelCheckpoint, source_channel)
            if checkpoint is None:
                checkpoint = TelegramChannelCheckpoint(
                    source_channel=source_channel,
                    last_message_id=max(0, int(last_message_id)),
                    last_completed_scan_at=utc_now(),
                )
                session.add(checkpoint)
            else:
                checkpoint.last_message_id = max(
                    checkpoint.last_message_id,
                    int(last_message_id),
                )
                checkpoint.last_completed_scan_at = utc_now()
                checkpoint.updated_at = utc_now()
            session.commit()

    def get_queue_counts(self) -> dict[str, int]:
        from sqlalchemy import func

        with get_session() as session:
            rows = session.execute(
                select(TelegramMessage.status, func.count(TelegramMessage.id))
                .group_by(TelegramMessage.status)
            )
            return {
                getattr(status, "value", str(status)): count
                for status, count in rows
            }


    def retry_dead_letter(self, record_id: int) -> bool:
        """Manually return a dead-letter item to the pending queue."""
        with get_session() as session:
            record = session.get(TelegramMessage, record_id)
            if record is None or record.status != TelegramMessageStatus.DEAD_LETTER:
                return False
            record.status = TelegramMessageStatus.PENDING
            record.attempt_count = 0
            record.next_retry_at = None
            record.last_error = None
            record.processed_at = None
            record.updated_at = utc_now()
            session.commit()
            logger.info(
                "Dead-letter Telegram message manually re-queued: channel=%s message_id=%s",
                record.source_channel,
                record.source_message_id,
            )
            return True
