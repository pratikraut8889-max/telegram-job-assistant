# app/db/database.py

from __future__ import annotations

import logging
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.db.models import Base

logger = logging.getLogger(__name__)


# SQLite needs this when the same database is accessed from
# different threads, which is relevant because our Telegram
# listener and scheduler run separately.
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


def initialize_database() -> None:
    """Create all database tables if they don't exist."""

    Path("data").mkdir(
        parents=True,
        exist_ok=True,
    )

    Base.metadata.create_all(bind=engine)

    logger.info("Database initialized")


def get_session():
    """
    Return a database session.

    Usage:

        with get_session() as session:
            ...
    """

    return SessionLocal()