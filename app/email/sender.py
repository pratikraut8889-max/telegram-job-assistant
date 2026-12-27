from __future__ import annotations

import logging
import mimetypes
import smtplib
from email.message import EmailMessage
from pathlib import Path

from app.config import settings

logger = logging.getLogger(__name__)


class EmailSender:
    """SMTP email delivery service."""

    def __init__(self) -> None:
        self.host = settings.smtp_host
        self.port = settings.smtp_port
        self.username = settings.smtp_username
        self.password = settings.smtp_password

    def send(
        self,
        recipient: str,
        subject: str,
        body: str,
        attachment: Path,
    ) -> None:
        # Validate attachment BEFORE dry-run mode.
        if not attachment.exists():
            raise FileNotFoundError(
                f"Resume not found: {attachment}"
            )

        if not attachment.is_file():
            raise ValueError(
                f"Resume path is not a file: {attachment}"
            )

        if attachment.suffix.lower() != ".pdf":
            raise ValueError(
                f"Resume must be a PDF: {attachment}"
            )

        if settings.email_dry_run:
            logger.warning(
                "[DRY RUN] Email NOT sent | "
                "recipient=%s | subject=%s | attachment=%s",
                recipient,
                subject,
                attachment,
            )
            return

        message = EmailMessage()

        message["From"] = (
            f"{settings.sender_name} "
            f"<{settings.sender_email}>"
        )

        message["To"] = recipient
        message["Subject"] = subject
        message.set_content(body)

        mime_type, _ = mimetypes.guess_type(
            attachment.name
        )

        if mime_type:
            maintype, subtype = mime_type.split(
                "/",
                1,
            )
        else:
            maintype = "application"
            subtype = "pdf"

        with attachment.open("rb") as file:
            message.add_attachment(
                file.read(),
                maintype=maintype,
                subtype=subtype,
                filename=attachment.name,
            )

        logger.info(
            "Sending application email to %s",
            recipient,
        )

        with smtplib.SMTP(
            self.host,
            self.port,
            timeout=int(settings.request_timeout_seconds),
        ) as smtp:

            if settings.smtp_use_tls:
                smtp.starttls()

            smtp.login(
                self.username,
                self.password,
            )

            smtp.send_message(message)

        logger.info(
            "Application email successfully sent to %s",
            recipient,
        )