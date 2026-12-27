from pathlib import Path

from app.telegram import client as telegram_client


def test_relative_session_path_is_resolved_from_project_root(monkeypatch, tmp_path):
    monkeypatch.setattr(telegram_client, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(
        telegram_client.settings,
        "telegram_session_name",
        "data/telegram_session",
    )

    resolved = telegram_client.resolve_session_path()

    assert resolved == tmp_path / "data" / "telegram_session"
    assert resolved.parent.exists()


def test_absolute_session_path_is_preserved(monkeypatch, tmp_path):
    expected = tmp_path / "secure" / "telegram_session"
    monkeypatch.setattr(
        telegram_client.settings,
        "telegram_session_name",
        str(expected),
    )

    assert telegram_client.resolve_session_path() == expected
