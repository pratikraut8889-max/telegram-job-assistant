from __future__ import annotations

import logging

from telethon import TelegramClient

from app.config import settings

logger = logging.getLogger(__name__)


def create_telegram_client() -> TelegramClient:
    if settings.telegram_api_id <= 0 or not settings.telegram_api_hash:
        raise RuntimeError("Configure TELEGRAM_API_ID and TELEGRAM_API_HASH in your local .env file.")

    return TelegramClient(
        settings.telegram_session_name,
        settings.telegram_api_id,
        settings.telegram_api_hash,
    )


async def connect_telegram(client: TelegramClient) -> None:
    logger.info("Connecting to Telegram...")
    await client.start()

    if not await client.is_user_authorized():
        raise RuntimeError(
            "Telegram authentication failed. Run the app interactively once to create the local session."
        )

    me = await client.get_me()
    logger.info(
        "Telegram connected as %s",
        getattr(me, "username", None) or getattr(me, "first_name", "user"),
    )
