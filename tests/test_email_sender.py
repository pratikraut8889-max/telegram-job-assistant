from __future__ import annotations

from app.email import sender as sender_module
from app.email.sender import EmailSender


def test_dry_run_validates_attachment_and_does_not_send(tmp_path, monkeypatch):
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-1.4\n")
    monkeypatch.setattr(sender_module.settings, "email_dry_run", True)

    sent = EmailSender().send(
        recipient="recruiting@example.com",
        subject="Application",
        body="Please find my resume attached.",
        attachment=resume,
    )

    assert sent is False


def test_sender_rejects_missing_resume(tmp_path, monkeypatch):
    monkeypatch.setattr(sender_module.settings, "email_dry_run", True)
    missing = tmp_path / "missing.pdf"

    try:
        EmailSender().send(
            recipient="recruiting@example.com",
            subject="Application",
            body="Hello",
            attachment=missing,
        )
    except FileNotFoundError:
        pass
    else:
        raise AssertionError("Expected FileNotFoundError for missing resume")
