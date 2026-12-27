from __future__ import annotations

import enum
import hashlib
from datetime import datetime, timezone

from sqlalchemy import DateTime, Enum, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class JobStatus(str, enum.Enum):
    PENDING = "pending"
    ENRICHED = "enriched"
    QUEUED = "queued"
    APPLIED = "applied"
    FAILED = "failed"
    ARCHIVED = "archived"


class ApplicationStatus(str, enum.Enum):
    QUEUED = "queued"
    SENDING = "sending"
    SENT = "sent"
    DRY_RUN = "dry_run"
    FAILED = "failed"
    CANCELLED = "cancelled"


class TelegramMessageStatus(str, enum.Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    RETRY = "retry"
    PROCESSED = "processed"
    IGNORED = "ignored"
    DEAD_LETTER = "dead_letter"


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    company_name: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    role: Mapped[str] = mapped_column(String(500), nullable=False, index=True)
    required_skills: Mapped[str | None] = mapped_column(Text, nullable=True)
    experience_level: Mapped[str | None] = mapped_column(String(100), nullable=True)
    application_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    application_email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    company_domain: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    company_website_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    company_name_candidate: Mapped[str | None] = mapped_column(String(255), nullable=True)
    company_candidate_source: Mapped[str | None] = mapped_column(String(100), nullable=True)
    company_candidate_source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    recruiter_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    recruiter_linkedin_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    recruiter_company_candidate: Mapped[str | None] = mapped_column(String(255), nullable=True)
    recruiter_profile_source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    careers_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    employer_verification_status: Mapped[str] = mapped_column(String(30), default="unverified", nullable=False)
    employer_evidence_reviewed: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    employer_verification_evidence: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    employer_verification_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    employer_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    vacancy_verification_status: Mapped[str] = mapped_column(String(30), default="unverified", nullable=False)
    vacancy_verified_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    vacancy_verification_evidence: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    vacancy_verification_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    vacancy_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    source_channel: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    source_message_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[JobStatus] = mapped_column(
        Enum(JobStatus, native_enum=False),
        default=JobStatus.PENDING,
        nullable=False,
        index=True,
    )
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    applications: Mapped[list["ApplicationAttempt"]] = relationship(
        "ApplicationAttempt",
        back_populates="job",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index("ix_jobs_company_role", "company_name", "role"),
        Index("ix_jobs_status_created", "status", "created_at"),
    )


class ApplicationAttempt(Base):
    __tablename__ = "application_attempts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id"), nullable=False, index=True)
    company_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(500), nullable=False)
    recipient_email: Mapped[str] = mapped_column(String(320), nullable=False)
    status: Mapped[ApplicationStatus] = mapped_column(
        Enum(ApplicationStatus, native_enum=False),
        default=ApplicationStatus.QUEUED,
        nullable=False,
        index=True,
    )
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    job: Mapped["Job"] = relationship("Job", back_populates="applications")

    __table_args__ = (
        Index("ix_application_company_role_created", "company_name", "role", "created_at"),
        Index("ix_application_status_scheduled", "status", "scheduled_at"),
    )


class TelegramMessage(Base):
    """Durable source post and extraction work item."""

    __tablename__ = "telegram_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_channel: Mapped[str] = mapped_column(String(255), nullable=False)
    source_message_id: Mapped[int] = mapped_column(Integer, nullable=False)
    source_message_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    source_text: Mapped[str] = mapped_column(Text, nullable=False)
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[TelegramMessageStatus] = mapped_column(
        Enum(TelegramMessageStatus, native_enum=False),
        default=TelegramMessageStatus.PENDING,
        nullable=False,
        index=True,
    )
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    job_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    __table_args__ = (
        UniqueConstraint("source_channel", "source_message_id", name="uq_telegram_channel_message"),
        Index("ix_telegram_queue_due", "status", "next_retry_at", "captured_at"),
    )


class TelegramChannelCheckpoint(Base):
    """Last fully scanned message ID for a configured Telegram channel."""

    __tablename__ = "telegram_channel_checkpoints"

    source_channel: Mapped[str] = mapped_column(String(255), primary_key=True)
    last_message_id: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_completed_scan_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)


def generate_job_id(
    company_name: str | None,
    role: str,
    application_url: str | None = None,
) -> str:
    def normalize(value: str | None) -> str:
        return " ".join((value or "").lower().split())

    identity = "|".join(
        [normalize(company_name), normalize(role), normalize(application_url)]
    )
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()
