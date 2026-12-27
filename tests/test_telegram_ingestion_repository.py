from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.db import telegram_repository as telegram_repository_module
from app.db.models import (
    Base,
    TelegramChannelCheckpoint,
    TelegramMessage,
    TelegramMessageStatus,
)
from app.db.telegram_repository import TelegramIngestionRepository


def make_repository(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(telegram_repository_module, "get_session", factory)
    return TelegramIngestionRepository(), factory


def test_capture_is_idempotent_by_channel_and_message_id(monkeypatch):
    repository, factory = make_repository(monkeypatch)
    now = datetime.now(timezone.utc)

    assert repository.capture_message("channel", 123, "Hiring Python developer", now)
    assert not repository.capture_message("channel", 123, "Same post again", now)
    assert repository.capture_message("other-channel", 123, "Different channel", now)

    with factory() as session:
        rows = list(session.scalars(select(TelegramMessage)))
    assert len(rows) == 2


def test_failed_message_remains_retryable_then_moves_to_dead_letter(monkeypatch):
    repository, factory = make_repository(monkeypatch)
    clock = [datetime(2026, 1, 1, tzinfo=timezone.utc)]
    monkeypatch.setattr(telegram_repository_module, "utc_now", lambda: clock[0])
    repository.capture_message(
        "channel",
        42,
        "Hiring developer",
        datetime.now(timezone.utc),
    )

    record_id = repository.get_due_messages()[0].id
    assert repository.mark_processing(record_id)
    assert repository.mark_retry(record_id, "Groq temporarily unavailable", max_attempts=2) == TelegramMessageStatus.RETRY

    # Backoff is applied instead of hot-looping a rate-limited provider.
    assert repository.get_due_messages() == []
    clock[0] += __import__("datetime").timedelta(seconds=16)
    assert repository.mark_processing(record_id)
    assert repository.mark_retry(record_id, "Groq still unavailable", max_attempts=2) == TelegramMessageStatus.DEAD_LETTER

    with factory() as session:
        persisted = session.get(TelegramMessage, record_id)
    assert persisted is not None
    assert persisted.status == TelegramMessageStatus.DEAD_LETTER
    assert persisted.attempt_count == 2


def test_interrupted_processing_is_recovered(monkeypatch):
    repository, factory = make_repository(monkeypatch)
    repository.capture_message(
        "channel",
        77,
        "Hiring backend developer",
        datetime.now(timezone.utc),
    )
    record_id = repository.get_due_messages()[0].id
    assert repository.mark_processing(record_id)

    assert repository.recover_interrupted_messages() == 1
    recovered = repository.get_due_messages()

    assert len(recovered) == 1
    assert recovered[0].id == record_id
    assert recovered[0].status == TelegramMessageStatus.RETRY


def test_checkpoint_only_moves_forward(monkeypatch):
    repository, factory = make_repository(monkeypatch)
    repository.advance_checkpoint("channel", 120)
    repository.advance_checkpoint("channel", 95)

    with factory() as session:
        checkpoint = session.get(TelegramChannelCheckpoint, "channel")

    assert checkpoint is not None
    assert checkpoint.last_message_id == 120


def test_queue_counts_report_durable_states(monkeypatch):
    repository, _ = make_repository(monkeypatch)
    repository.capture_message(
        "channel",
        1,
        "Job post",
        datetime.now(timezone.utc),
    )
    assert repository.get_queue_counts() == {TelegramMessageStatus.PENDING.value: 1}


def test_source_channel_identity_is_normalized_consistently():
    from app.telegram.listener import normalize_channel_key

    assert normalize_channel_key("@ThinkCareers") == "thinkcareers"
    assert normalize_channel_key("https://t.me/thinkcareers") == "thinkcareers"
    assert normalize_channel_key("thinkcareers") == "thinkcareers"


def test_dead_letter_can_be_manually_requeued(monkeypatch):
    repository, factory = make_repository(monkeypatch)
    repository.capture_message(
        "channel",
        99,
        "Hiring frontend developer",
        datetime.now(timezone.utc),
    )
    record_id = repository.get_due_messages()[0].id
    assert repository.mark_processing(record_id)
    assert repository.mark_retry(record_id, "Too many failures", max_attempts=1) == TelegramMessageStatus.DEAD_LETTER

    assert repository.retry_dead_letter(record_id)
    with factory() as session:
        record = session.get(TelegramMessage, record_id)

    assert record is not None
    assert record.status == TelegramMessageStatus.PENDING
    assert record.attempt_count == 0
    assert record.last_error is None
