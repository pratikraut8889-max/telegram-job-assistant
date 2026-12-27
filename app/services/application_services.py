# app/services/application_service.py

from __future__ import annotations

import logging

from app.db.models import (
    ApplicationAttempt,
    ApplicationStatus,
    Job,
)
from app.db.repository import ApplicationRepository

logger = logging.getLogger(__name__)


class ApplicationService:
    """Business logic for creating application attempts."""

    def __init__(
        self,
        repository: ApplicationRepository,
    ) -> None:

        self.repository = repository

    def queue_application(
        self,
        job: Job,
        recipient_email: str,
    ) -> ApplicationAttempt | None:

        company = (
            job.company_name or ""
        ).strip()

        role = job.role.strip()

        if not company:
            logger.warning(
                "Cannot queue application: "
                "company is missing"
            )
            return None

        if not recipient_email:
            logger.warning(
                "Cannot queue application: "
                "recipient email is missing"
            )
            return None

        # 30-day duplicate protection.
        if self.repository.has_recent_application(
            company_name=company,
            role=role,
        ):
            logger.info(
                "Application suppressed by duplicate "
                "window: %s / %s",
                company,
                role,
            )
            return None

        application = ApplicationAttempt(
            job_id=job.id,
            company_name=company,
            role=role,
            recipient_email=recipient_email,
            status=ApplicationStatus.QUEUED,
        )

        return self.repository.create(
            application
        )