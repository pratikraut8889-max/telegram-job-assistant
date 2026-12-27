from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from pathlib import Path

from app.config import settings
from app.db.models import ApplicationAttempt, ApplicationStatus, JobStatus
from app.db.repository import ApplicationRepository, JobRepository
from app.email.composer import EmailComposer
from app.email.sender import EmailSender

logger = logging.getLogger(__name__)
EMAIL_RE = re.compile(
    r"^[A-Z0-9.!#$%&'*+/=?^_\x60{|}~-]+@[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?(?:\.[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?)+$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ManualApplicationResult:
    status: str
    message: str
    body: str = ""
    application_id: int | None = None


class ManualApplicationService:
    """Preview and send an email only for the job explicitly selected by the user."""

    def __init__(self) -> None:
        self.job_repository = JobRepository()
        self.application_repository = ApplicationRepository()
        self.sender = EmailSender()

    def generate_preview(self, job_id: int) -> str:
        job = self.job_repository.get_by_id(job_id)
        if job is None:
            raise LookupError("Job not found.")
        composer = EmailComposer()
        employer_is_verified = (
            getattr(job, "employer_verification_status", "unverified")
            in {"verified", "user_confirmed"}
        )
        return composer.compose(
            company_name=job.company_name if employer_is_verified else None,
            role=job.role,
            skills=job.required_skills,
            recruiter_name=None,
        )

    def send_now(
        self,
        job_id: int,
        recipient_email: str,
        subject: str,
        body: str,
        resume_path: Path,
    ) -> ManualApplicationResult:
        job = self.job_repository.get_by_id(job_id)
        if job is None:
            return ManualApplicationResult("rejected", "Job not found.")
        recipient = (recipient_email or "").strip()
        if not EMAIL_RE.fullmatch(recipient):
            return ManualApplicationResult("rejected", "Enter a valid recruiter/application email address.")
        if (
            not job.company_name
            or getattr(job, "employer_verification_status", "unverified")
            not in {"verified", "user_confirmed"}
        ):
            summary = getattr(job, "employer_verification_summary", None)
            reason = summary or "The automatic web checks did not establish a reliable company identity."
            return ManualApplicationResult(
                "rejected",
                f"Employer not verified automatically. {reason} Sending remains blocked until trustworthy web evidence is available.",
            )
        if not body or not body.strip():
            return ManualApplicationResult("rejected", "Generate and review an email before sending.")

        resume_path = Path(resume_path)
        if not resume_path.exists() or not resume_path.is_file():
            return ManualApplicationResult("rejected", f"Resume not found: {resume_path}")
        if resume_path.suffix.lower() != ".pdf":
            return ManualApplicationResult("rejected", "Resume must be a PDF.")

        if self.application_repository.has_recent_application(job.company_name, job.role):
            return ManualApplicationResult(
                "duplicate",
                f"A queued, sending, or sent application already exists for {job.company_name} / {job.role} in the last {settings.duplicate_window_days} days.",
            )

        # This is a direct manual send. It is never put into the
        # QUEUED state that a background worker could dispatch later.
        attempt = self.application_repository.create(
            ApplicationAttempt(
                job_id=job.id,
                company_name=job.company_name,
                role=job.role,
                recipient_email=recipient,
                status=ApplicationStatus.SENDING,
            )
        )

        try:
            actually_sent = self.sender.send(
                recipient=recipient,
                subject=(subject or f"Application for {job.role}").strip(),
                body=body.strip(),
                attachment=resume_path,
            )
            if not actually_sent:
                self.application_repository.mark_dry_run(
                    attempt.id,
                    "EMAIL_DRY_RUN=true; SMTP was not called and no email was sent.",
                )
                logger.info("Manual email dry-run recorded: application_id=%s job_id=%s", attempt.id, job.id)
                return ManualApplicationResult(
                    "dry_run",
                    "Dry run complete. No email was sent. Set EMAIL_DRY_RUN=false only after reviewing the recipient, email, and resume.",
                    body,
                    attempt.id,
                )

            self.application_repository.mark_sent(attempt.id)
            self.job_repository.update(job.id, status=JobStatus.APPLIED, failure_reason=None)
            logger.info(
                "Manual application sent: job_id=%s application_id=%s recipient=%s",
                job.id, attempt.id, recipient,
            )
            return ManualApplicationResult(
                "sent",
                "Email was accepted by the configured SMTP server.",
                body,
                attempt.id,
            )
        except Exception as exc:
            self.application_repository.mark_failed(attempt.id, str(exc))
            logger.exception("Manual application failed: job_id=%s application_id=%s", job.id, attempt.id)
            return ManualApplicationResult("failed", str(exc), body, attempt.id)
