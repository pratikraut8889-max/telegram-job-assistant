# app/main.py

from __future__ import annotations

import asyncio
import logging
import threading
from app.logging_config import setup_logging

from app.telegram.client import (
    connect_telegram,
    create_telegram_client,
)
from app.telegram.listener import TelegramJobListener

logger = logging.getLogger(__name__)


async def run_telegram_listener(
    repository,
) -> None:
    client = create_telegram_client()

    await connect_telegram(client)

    listener = TelegramJobListener(
        client=client,
        job_repository=repository,
    )

    await listener.run()


def run_email_scheduler(
    application_repository,
) -> None:
    from app.email.scheduler import EmailScheduler

    scheduler = EmailScheduler(
        application_repository=application_repository,
    )

    scheduler.start()


def main() -> None:
    """
    Start the autonomous job application daemon.

    Telegram runs asynchronously while APScheduler runs in its
    own thread.
    """

    setup_logging()

    logger.info("Starting autonomous job application system")

    from app.db.database import initialize_database
    from app.db.repository import (
        ApplicationRepository,
        JobRepository,
    )

    initialize_database()
    logger.info("Database initialized")

    job_repository = JobRepository()
    application_repository = ApplicationRepository()

    scheduler_thread = threading.Thread(
        target=run_email_scheduler,
        args=(application_repository,),
        daemon=True,
        name="email-scheduler",
    )

    scheduler_thread.start()
    logger.info("Email scheduler thread started")

    logger.info("Starting Telegram listener")

    asyncio.run(
        run_telegram_listener(
            repository=job_repository,
        )
    )
if __name__ == "__main__":
    main()