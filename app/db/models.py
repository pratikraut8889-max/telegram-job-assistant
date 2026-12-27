# app/db/models.py

from __future__ import annotations

import enum
import hashlib
from sqlalchemy import ForeignKey
from datetime import datetime, timezone

from sqlalchemy import (
    DateTime,
    Enum,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utc_now() -> datetime:
    """Return a timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy models."""

    pass


class JobStatus(str, enum.Enum):
    PENDING = "pending"
    ENRICHED = "enriched"
    QUEUED = "queued"
    APPLIED = "applied"
    FAILED = "failed"


class ApplicationStatus(str, enum.Enum):
    QUEUED = "queued"
    SENT = "sent"
    FAILED = "failed"
    CANCELLED = "cancelled"


class Job(Base):
    """
    Represents a unique job discovered from Telegram or another source.

    A job is identified primarily by:
        company + role + normalized application target

    The application_attempt table separately tracks actual outreach.
    """

    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        autoincrement=True,
    )

    # Stable application-level identifier.
    job_id: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        unique=True,
        index=True,
    )

    company_name: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        index=True,
    )

    role: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
        index=True,
    )

    required_skills: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    experience_level: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    application_url: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    application_email: Mapped[str | None] = mapped_column(
        String(320),
        nullable=True,
    )

    company_domain: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        index=True,
    )

    source_channel: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        index=True,
    )

    source_message_id: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    source_text: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    status: Mapped[JobStatus] = mapped_column(
        Enum(JobStatus, native_enum=False),
        default=JobStatus.PENDING,
        nullable=False,
        index=True,
    )

    failure_reason: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        onupdate=utc_now,
        nullable=False,
    )

    applications: Mapped[list["ApplicationAttempt"]] = relationship(
        "ApplicationAttempt",
        back_populates="job",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index(
            "ix_jobs_company_role",
            "company_name",
            "role",
        ),
        Index(
            "ix_jobs_status_created",
            "status",
            "created_at",
        ),
    )


class ApplicationAttempt(Base):
    """
    Records an actual or scheduled application/outreach attempt.

    This table is what allows the service layer to enforce:

        Do not apply to the same company for the same role
        more than once within a 30-day period.
    """

    __tablename__ = "application_attempts"

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        autoincrement=True,
    )

    job_id: Mapped[int] = mapped_column(
        ForeignKey("jobs.id"),
        nullable=False,
        index=True,
    )
    company_name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        index=True,
    )

    role: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
        index=True,
    )

    recipient_email: Mapped[str] = mapped_column(
        String(320),
        nullable=False,
    )

    status: Mapped[ApplicationStatus] = mapped_column(
        Enum(ApplicationStatus, native_enum=False),
        default=ApplicationStatus.QUEUED,
        nullable=False,
        index=True,
    )

    scheduled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )

    error_message: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    job: Mapped["Job"] = relationship(
         "Job",
        back_populates="applications",
    )

    __table_args__ = (
        Index(
            "ix_application_company_role_created",
            "company_name",
            "role",
            "created_at",
        ),
        Index(
            "ix_application_status_scheduled",
            "status",
            "scheduled_at",
        ),
    )


def generate_job_id(
    company_name: str | None,
    role: str,
    application_url: str | None = None,
) -> str:
    """
    Generate a deterministic identifier for a discovered job.

    This helps identify the same job when it appears in multiple
    Telegram channels or is reposted.
    """

    def normalize(value: str | None) -> str:
        return " ".join((value or "").lower().split())

    identity = "|".join(
        [
            normalize(company_name),
            normalize(role),
            normalize(application_url),
        ]
    )

    return hashlib.sha256(
        identity.encode("utf-8")
    ).hexdigest()
