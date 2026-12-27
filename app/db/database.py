from __future__ import annotations

import logging
from pathlib import Path

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.db.models import Base

logger = logging.getLogger(__name__)

connect_args = {}
if settings.database_url.startswith("sqlite"):
    connect_args["check_same_thread"] = False

engine = create_engine(
    settings.database_url,
    connect_args=connect_args,
    pool_pre_ping=True,
)

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
    expire_on_commit=False,
)


def _migrate_job_company_links() -> None:
    """Add company link columns to databases created by earlier app versions."""
    inspector = inspect(engine)
    if "jobs" not in inspector.get_table_names():
        return
    existing = {column["name"] for column in inspector.get_columns("jobs")}
    required_columns = {
        "company_website_url": "TEXT",
        "careers_url": "TEXT",
        "company_name_candidate": "VARCHAR(255)",
        "company_candidate_source": "VARCHAR(100)",
        "company_candidate_source_url": "TEXT",
        "recruiter_name": "VARCHAR(255)",
        "recruiter_linkedin_url": "TEXT",
        "recruiter_company_candidate": "VARCHAR(255)",
        "recruiter_profile_source_url": "TEXT",
        "employer_verification_status": "VARCHAR(30) NOT NULL DEFAULT 'unverified'",
        "employer_evidence_reviewed": "TEXT NOT NULL DEFAULT '[]'",
        "employer_verification_evidence": "TEXT NOT NULL DEFAULT '[]'",
        "employer_verification_summary": "TEXT",
        "employer_verified_at": "DATETIME",
        "vacancy_verification_status": "VARCHAR(30) NOT NULL DEFAULT 'unverified'",
        "vacancy_verified_url": "TEXT",
        "vacancy_verification_evidence": "TEXT NOT NULL DEFAULT '[]'",
        "vacancy_verification_summary": "TEXT",
        "vacancy_verified_at": "DATETIME",
    }
    with engine.begin() as connection:
        for column_name, column_type in required_columns.items():
            if column_name not in existing:
                connection.execute(
                    text(f"ALTER TABLE jobs ADD COLUMN {column_name} {column_type}")
                )
                logger.info("Database migration added jobs.%s", column_name)


def initialize_database() -> None:
    """Create tables and apply small additive migrations."""
    Path("data").mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(bind=engine)
    _migrate_job_company_links()
    logger.info("Database initialized")


def get_session():
    return SessionLocal()
