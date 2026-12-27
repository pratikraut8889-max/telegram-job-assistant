from __future__ import annotations

import asyncio
import logging

from app.logging_config import setup_logging
from app.telegram.client import connect_telegram, create_telegram_client
from app.telegram.listener import TelegramJobListener

logger = logging.getLogger(__name__)


async def run_telegram_listener(repository) -> None:
    client = create_telegram_client()
    await connect_telegram(client)
    listener = TelegramJobListener(client=client, job_repository=repository)
    await listener.run()


def main() -> None:
    """Run Telegram ingestion only; application emails are manual-only."""
    setup_logging()
    logger.info("Starting Telegram job inbox")

    from app.db.database import initialize_database
    from app.db.repository import JobRepository

    initialize_database()
    logger.info("Database initialized")

    logger.info(
        "Automatic email dispatch is disabled. Review a job in Streamlit "
        "and use the explicit Send Email action for one selected job."
    )
    asyncio.run(run_telegram_listener(repository=JobRepository()))


if __name__ == "__main__":
    main()
