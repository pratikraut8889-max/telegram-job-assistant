from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app.config import settings
from app.db.csv_store import JobCsvStore
from app.db.database import get_session
from app.db.models import ApplicationAttempt, ApplicationStatus, Job, JobStatus

logger = logging.getLogger(__name__)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class JobRepository:
    """SQLite persistence with a best-effort local CSV mirror."""

    def __init__(self) -> None:
        self.csv_store = JobCsvStore()

    def _sync_csv(self, job: Job) -> None:
        try:
            self.csv_store.upsert(job)
        except Exception:
            logger.exception("Could not sync job %s to CSV; SQLite remains authoritative", job.job_id)

    def create(self, job: Job) -> Job:
        with get_session() as session:
            session.add(job)
            session.commit()
            session.refresh(job)
            self._sync_csv(job)
            logger.info("Created job id=%s job_id=%s", job.id, job.job_id)
            return job

    def get_by_job_id(self, job_id: str) -> Job | None:
        with get_session() as session:
            return session.scalar(select(Job).where(Job.job_id == job_id))

    def get_by_id(self, job_id: int) -> Job | None:
        with get_session() as session:
            return session.get(Job, job_id)

    def get_recent_jobs(self, limit: int | None = None) -> list[Job]:
        statement = select(Job).order_by(Job.created_at.desc())
        if limit is not None:
            statement = statement.limit(limit)
        with get_session() as session:
            return list(session.scalars(statement))

    def get_pending_jobs(self, limit: int = 10) -> list[Job]:
        with get_session() as session:
            return list(
                session.scalars(
                    select(Job)
                    .where(Job.status == JobStatus.PENDING)
                    .order_by(Job.created_at.asc())
                    .limit(limit)
                )
            )

    def update(self, job_id: int, **fields) -> Job | None:
        with get_session() as session:
            job = session.get(Job, job_id)
            if job is None:
                return None
            for field, value in fields.items():
                if not hasattr(job, field):
                    raise ValueError(f"Unknown Job field: {field}")
                setattr(job, field, value)
            job.updated_at = utc_now()
            session.commit()
            session.refresh(job)
            self._sync_csv(job)
            return job

    def archive(self, job_id: int) -> Job | None:
        """Hide an unused job from the active inbox without deleting its history."""
        job = self.get_by_id(job_id)
        if job is None:
            return None
        if job.status == JobStatus.APPLIED:
            raise ValueError("Applied jobs cannot be archived; keep their application history visible.")
        if job.status == JobStatus.ARCHIVED:
            return job
        return self.update(job_id, status=JobStatus.ARCHIVED)

    def restore(self, job_id: int) -> Job | None:
        """Restore an archived job to the review queue."""
        job = self.get_by_id(job_id)
        if job is None:
            return None
        if job.status != JobStatus.ARCHIVED:
            return job
        return self.update(job_id, status=JobStatus.PENDING)

    def mark_enriched(self, job_id: int) -> Job | None:
        return self.update(job_id, status=JobStatus.ENRICHED, failure_reason=None)

    def mark_failed(self, job_id: int, reason: str) -> Job | None:
        return self.update(job_id, status=JobStatus.FAILED, failure_reason=reason)

    def export_all_to_csv(self):
        return self.csv_store.rebuild(self.get_recent_jobs())


class ApplicationRepository:
    """Persistence operations for direct manual application attempts."""

    def has_recent_application(self, company_name: str, role: str) -> bool:
        cutoff = utc_now() - timedelta(days=settings.duplicate_window_days)
        with get_session() as session:
            statement = (
                select(ApplicationAttempt.id)
                .where(
                    ApplicationAttempt.company_name == company_name,
                    ApplicationAttempt.role == role,
                    ApplicationAttempt.created_at >= cutoff,
                    ApplicationAttempt.status.in_(
                        [ApplicationStatus.QUEUED, ApplicationStatus.SENDING, ApplicationStatus.SENT]
                    ),
                )
                .limit(1)
            )
            return session.scalar(statement) is not None

    def create(self, application: ApplicationAttempt) -> ApplicationAttempt:
        with get_session() as session:
            session.add(application)
            session.commit()
            session.refresh(application)
            logger.info(
                "Application attempt created: id=%s company=%s role=%s status=%s",
                application.id, application.company_name, application.role, application.status.value,
            )
            return application

    def get_dispatchable(self, limit: int = 20) -> list[ApplicationAttempt]:
        with get_session() as session:
            statement = (
                select(ApplicationAttempt)
                .options(joinedload(ApplicationAttempt.job))
                .where(ApplicationAttempt.status == ApplicationStatus.QUEUED)
                .order_by(ApplicationAttempt.created_at.asc())
                .limit(limit)
            )
            return list(session.scalars(statement))

    def mark_sent(self, application_id: int) -> None:
        with get_session() as session:
            application = session.get(ApplicationAttempt, application_id)
            if application is None:
                return
            application.status = ApplicationStatus.SENT
            application.sent_at = utc_now()
            session.commit()

    def mark_dry_run(self, application_id: int, message: str) -> None:
        with get_session() as session:
            application = session.get(ApplicationAttempt, application_id)
            if application is None:
                return
            application.status = ApplicationStatus.DRY_RUN
            application.error_message = message[:4000]
            session.commit()

    def mark_failed(self, application_id: int, error_message: str) -> None:
        with get_session() as session:
            application = session.get(ApplicationAttempt, application_id)
            if application is None:
                return
            application.status = ApplicationStatus.FAILED
            application.error_message = error_message[:4000]
            session.commit()

    def mark_cancelled(self, application_id: int, reason: str) -> None:
        with get_session() as session:
            application = session.get(ApplicationAttempt, application_id)
            if application is None:
                return
            application.status = ApplicationStatus.CANCELLED
            application.error_message = reason[:4000]
            session.commit()
