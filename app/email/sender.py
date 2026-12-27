from __future__ import annotations

import logging
import mimetypes
import smtplib
from email.message import EmailMessage
from pathlib import Path

from app.config import settings

logger = logging.getLogger(__name__)


class EmailSender:
    """SMTP delivery with an explicit, non-delivery dry-run result."""

    def send(
        self,
        recipient: str,
        subject: str,
        body: str,
        attachment: Path,
    ) -> bool:
        """Send an email and return True only after SMTP accepts it.

        In dry-run mode, the attachment is still validated but no
        network request is made and False is returned.
        """
        attachment = Path(attachment)

        if not attachment.exists():
            raise FileNotFoundError(f"Resume not found: {attachment}")
        if not attachment.is_file():
            raise ValueError(f"Resume path is not a file: {attachment}")
        if attachment.suffix.lower() != ".pdf":
            raise ValueError(f"Resume must be a PDF: {attachment}")

        if settings.email_dry_run:
            logger.warning(
                "[DRY RUN] Email NOT sent | recipient=%s | subject=%s | resume=%s",
                recipient,
                subject,
                attachment.name,
            )
            return False

        if not settings.smtp_username or not settings.smtp_password:
            raise RuntimeError("SMTP credentials are missing; configure SMTP_USERNAME and SMTP_PASSWORD.")
        if not settings.sender_email:
            raise RuntimeError("SENDER_EMAIL is missing.")

        message = EmailMessage()
        message["From"] = f"{settings.sender_name} <{settings.sender_email}>"
        message["To"] = recipient
        message["Subject"] = subject
        message.set_content(body)

        mime_type, _ = mimetypes.guess_type(attachment.name)
        maintype, subtype = (mime_type.split("/", 1) if mime_type else ("application", "pdf"))

        with attachment.open("rb") as file:
            message.add_attachment(
                file.read(),
                maintype=maintype,
                subtype=subtype,
                filename=attachment.name,
            )

        logger.info("Sending application email to %s", recipient)
        with smtplib.SMTP(
            settings.smtp_host,
            settings.smtp_port,
            timeout=int(settings.request_timeout_seconds),
        ) as smtp:
            if settings.smtp_use_tls:
                smtp.starttls()
            smtp.login(settings.smtp_username, settings.smtp_password)
            smtp.send_message(message)

        logger.info("Application email accepted by SMTP for %s", recipient)
        return True
