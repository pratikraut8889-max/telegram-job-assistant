# app/telegram/client.py

from __future__ import annotations

import logging

from telethon import TelegramClient

from app.config import settings

logger = logging.getLogger(__name__)


def create_telegram_client() -> TelegramClient:
    """
    Create a Telethon client using a persistent local session.

    The session file contains Telegram authentication state, so it must
    never be committed to Git or uploaded publicly.
    """

    client = TelegramClient(
        settings.telegram_session_name,
        settings.telegram_api_id,
        settings.telegram_api_hash,
    )

    return client


async def connect_telegram(client: TelegramClient) -> None:
    """Connect and authenticate the Telegram client."""

    logger.info("Connecting to Telegram...")

    await client.start()

    if not await client.is_user_authorized():
        raise RuntimeError(
            "Telegram authentication failed. "
            "Run the application interactively once to create the session."
        )

    me = await client.get_me()

    logger.info(
        "Telegram connected as %s",
        getattr(me, "username", None) or getattr(me, "first_name", "user"),
    )