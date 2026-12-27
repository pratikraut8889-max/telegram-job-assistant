# app/db/repository.py

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app.config import settings
from app.db.database import get_session
from app.db.models import (
    ApplicationAttempt,
    ApplicationStatus,
    Job,
    JobStatus,
)
from sqlalchemy import select

from app.db.database import SessionLocal

logger = logging.getLogger(__name__)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class JobRepository:
    """Persistence operations for discovered jobs."""

    def create(self, job: Job) -> Job:
        with get_session() as session:
            session.add(job)
            session.commit()
            session.refresh(job)

            logger.info(
                "Created job id=%s job_id=%s",
                job.id,
                job.job_id,
            )

            return job

    def get_by_job_id(
        self,
        job_id: str,
    ) -> Job | None:

        with get_session() as session:
            return session.scalar(
                select(Job).where(
                    Job.job_id == job_id
                )
            )

    # def get_pending_jobs(
    #     self,
    #     limit: int = 100,
    # ) -> list[Job]:

    #     with get_session() as session:
    #         return list(
    #             session.scalars(
    #                 select(Job)
    #                 .where(
    #                     Job.status.in_(
    #                         [
    #                             JobStatus.PENDING,
    #                             JobStatus.ENRICHED,
    #                         ]
    #                     )
    #                 )
    #                 .order_by(Job.created_at.asc())
    #                 .limit(limit)
    #             )
    #         )

    def get_by_id(self, job_id: int) -> Job | None:
        with SessionLocal() as session:
            return session.get(Job, job_id)

    def get_pending_jobs(self, limit: int = 10) -> list[Job]:
        with SessionLocal() as session:
            return list(
                session.scalars(
                    select(Job)
                    .where(Job.status == JobStatus.PENDING)
                    .order_by(Job.created_at.asc())
                    .limit(limit)
                )
            )

    def update(
        self,
        job_id: int,
        **fields,
    ) -> Job | None:

        with get_session() as session:
            job = session.get(Job, job_id)

            if not job:
                return None

            for field, value in fields.items():
                setattr(job, field, value)

            job.updated_at = utc_now()

            session.commit()
            session.refresh(job)

            return job

    def mark_enriched(
        self,
        job_id: int,
    ) -> Job | None:

        return self.update(
            job_id,
            status=JobStatus.ENRICHED,
        )

    def mark_failed(
        self,
        job_id: int,
        reason: str,
    ) -> Job | None:

        return self.update(
            job_id,
            status=JobStatus.FAILED,
            failure_reason=reason,
        )


class ApplicationRepository:
    """Persistence operations for application attempts."""

    def has_recent_application(
        self,
        company_name: str,
        role: str,
    ) -> bool:
        """
        Check whether this company/role has already had an
        application attempt within the configured duplicate window.
        """

        cutoff = (
            utc_now()
            - timedelta(
                days=settings.duplicate_window_days
            )
        )

        with get_session() as session:

            statement = (
                select(ApplicationAttempt.id)
                .where(
                    ApplicationAttempt.company_name == company_name,
                    ApplicationAttempt.role == role,
                    ApplicationAttempt.created_at >= cutoff,
                    ApplicationAttempt.status != ApplicationStatus.CANCELLED,
                )
                .limit(1)
            )

            return session.scalar(statement) is not None

    def create(
        self,
        application: ApplicationAttempt,
    ) -> ApplicationAttempt:

        with get_session() as session:
            session.add(application)
            session.commit()
            session.refresh(application)

            logger.info(
                "Application queued: id=%s company=%s role=%s",
                application.id,
                application.company_name,
                application.role,
            )

            return application

    def get_dispatchable(
        self,
        limit: int = 20,
    ) -> list[ApplicationAttempt]:

        """
        Return queued applications ready for dispatch.

        The scheduler itself only calls this during the permitted
        dispatch window.
        """

        with get_session() as session:

            statement = (
                select(ApplicationAttempt)
                .options(
                    joinedload(
                        ApplicationAttempt.job
                    )
                )
                .where(
                    ApplicationAttempt.status
                    == ApplicationStatus.QUEUED
                )
                .order_by(
                    ApplicationAttempt.created_at.asc()
                )
                .limit(limit)
            )

            return list(
                session.scalars(statement)
            )

    def mark_sent(
        self,
        application_id: int,
    ) -> None:

        with get_session() as session:

            application = session.get(
                ApplicationAttempt,
                application_id,
            )

            if not application:
                return

            application.status = (
                ApplicationStatus.SENT
            )

            application.sent_at = utc_now()

            session.commit()

    def mark_failed(
        self,
        application_id: int,
        error_message: str,
    ) -> None:

        with get_session() as session:

            application = session.get(
                ApplicationAttempt,
                application_id,
            )

            if not application:
                return

            application.status = (
                ApplicationStatus.FAILED
            )

            application.error_message = (
                error_message[:4000]
            )

            session.commit()