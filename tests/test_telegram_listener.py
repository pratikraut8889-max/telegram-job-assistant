from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.telegram import listener as listener_module
from app.telegram.listener import TelegramJobListener


class FakeIngestionRepository:
    def __init__(self, checkpoint=0):
        self.checkpoint = checkpoint
        self.captured = []
        self.advanced = []

    def get_checkpoint(self, channel):
        return self.checkpoint

    def capture_message(self, *args, **kwargs):
        self.captured.append((args, kwargs))
        return True

    def advance_checkpoint(self, channel, message_id):
        self.advanced.append((channel, message_id))


class FakeClient:
    def __init__(self, generator_factory):
        self.generator_factory = generator_factory
        self.calls = []

    def iter_messages(self, channel, **kwargs):
        self.calls.append((channel, kwargs))
        return self.generator_factory()


class UnusedParser:
    def parse(self, text):
        raise AssertionError("Backfill only captures; queue worker performs parsing")


def make_message(message_id, date=None, text="Hiring Python developer"):
    return SimpleNamespace(
        id=message_id,
        date=date or datetime.now(timezone.utc),
        message=text,
    )


@pytest.mark.asyncio
async def test_backfill_resumes_from_saved_message_id(monkeypatch):
    monkeypatch.setattr(listener_module.settings, "telegram_channels", "@thinkcareers")
    monkeypatch.setattr(listener_module.settings, "backfill_delay_seconds", 0)
    now = datetime.now(timezone.utc)

    async def messages():
        yield make_message(51, now)
        yield make_message(52, now)

    client = FakeClient(messages)
    repository = FakeIngestionRepository(checkpoint=50)
    listener = TelegramJobListener(
        client=client,
        job_repository=None,
        ingestion_repository=repository,
        parser=UnusedParser(),
    )

    await listener.backfill_last_two_days()

    assert client.calls == [
        ("@thinkcareers", {"limit": None, "min_id": 50, "reverse": True})
    ]
    assert [call[0][1] for call in repository.captured] == [51, 52]
    assert repository.advanced == [("thinkcareers", 52)]


@pytest.mark.asyncio
async def test_interrupted_backfill_does_not_advance_checkpoint(monkeypatch):
    monkeypatch.setattr(listener_module.settings, "telegram_channels", "@thinkcareers")
    monkeypatch.setattr(listener_module.settings, "backfill_delay_seconds", 0)

    async def interrupted_messages():
        yield make_message(101)
        raise RuntimeError("simulated Telegram history interruption")

    client = FakeClient(interrupted_messages)
    repository = FakeIngestionRepository(checkpoint=100)
    listener = TelegramJobListener(
        client=client,
        job_repository=None,
        ingestion_repository=repository,
        parser=UnusedParser(),
    )

    await listener.backfill_last_two_days()

    assert len(repository.captured) == 1
    assert repository.advanced == []


@pytest.mark.asyncio
async def test_initial_backfill_uses_configured_day_window(monkeypatch):
    monkeypatch.setattr(listener_module.settings, "telegram_channels", "@thinkcareers")
    monkeypatch.setattr(listener_module.settings, "backfill_delay_seconds", 0)
    monkeypatch.setattr(listener_module.settings, "telegram_initial_backfill_days", 5)
    now = datetime.now(timezone.utc)

    async def messages():
        yield make_message(202, now)
        yield make_message(201, now - timedelta(days=4))
        yield make_message(200, now - timedelta(days=6))

    client = FakeClient(messages)
    repository = FakeIngestionRepository(checkpoint=0)
    listener = TelegramJobListener(
        client=client,
        job_repository=None,
        ingestion_repository=repository,
        parser=UnusedParser(),
    )

    await listener.backfill_last_two_days()

    assert [call[0][1] for call in repository.captured] == [202, 201]
    assert repository.advanced == [("thinkcareers", 202)]
