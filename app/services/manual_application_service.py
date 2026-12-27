from __future__ import annotations

import logging
from pathlib import Path

from app.config import settings
from app.db.models import ApplicationStatus
from app.db.repository import (
    ApplicationRepository,
    JobRepository,
)
from app.email.composer import EmailComposer
from app.email.sender import EmailSender

logger = logging.getLogger(__name__)


class ManualApplicationService:
    """
    Handle a manual 'Send Email Now' action from the dashboard.
    """

    def __init__(self) -> None:
        self.job_repository = JobRepository()
        self.application_repository = ApplicationRepository()
        self.composer = EmailComposer()
        self.sender = EmailSender()

    def send_now(
        self,
        job_id: int,
        resume_path: Path,
    ) -> tuple[bool, str]:
        job = self.job_repository.get_by_id(job_id)

        if job is None:
            return False, "Job not found."

        if not job.company_name:
            return False, "Company name is missing."

        if not job.application_email:
            return False, (
                "No application email is available for this job."
            )

        if not resume_path.exists():
            return False, (
                f"Resume not found: {resume_path}"
            )

        # Prevent duplicate application within configured window.
        if self.application_repository.has_recent_application(
            company_name=job.company_name,
            role=job.role,
        ):
            return False, (
                "A recent application already exists for "
                f"{job.company_name} / {job.role}."
            )

        subject = f"Application for {job.role}"

        try:
            logger.info(
                "Generating email for job id=%s company=%s role=%s",
                job.id,
                job.company_name,
                job.role,
            )

            body = self.composer.compose(
                company_name=job.company_name,
                role=job.role,
                skills=job.required_skills,
            )

            # Record the attempt before sending so failures are visible.
            attempt = self.application_repository.create(
                job_id=job.id,
                company_name=job.company_name,
                role=job.role,
                recipient_email=job.application_email,
                status=ApplicationStatus.QUEUED,
            )

            try:
                self.sender.send(
                    recipient=job.application_email,
                    subject=subject,
                    body=body,
                    attachment=resume_path,
                )

                self.application_repository.mark_sent(
                    attempt.id
                )

                self.job_repository.update(
                    job.id,
                    status=JobStatus.APPLIED,
                    failure_reason=None,
                )
                logger.info(
                    "Manual application completed: job_id=%s "
                    "recipient=%s",
                    job.id,
                    job.application_email,
                )

                return True, body

            except Exception as exc:
                self.application_repository.mark_failed(
                    attempt.id,
                    str(exc),
                )

                logger.exception(
                    "Manual application failed: job_id=%s",
                    job.id,
                )

                return False, str(exc)

        except Exception as exc:
            logger.exception(
                "Could not prepare manual application: job_id=%s",
                job.id,
            )

            return False, str(exc)