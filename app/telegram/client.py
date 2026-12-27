from __future__ import annotations

import logging
from pathlib import Path

from telethon import TelegramClient

from app.config import PROJECT_ROOT, settings

logger = logging.getLogger(__name__)


def resolve_session_path() -> Path:
    """Resolve the Telethon session relative to this project, not the shell CWD."""
    configured = Path(settings.telegram_session_name).expanduser()
    session_path = configured if configured.is_absolute() else PROJECT_ROOT / configured
    session_path.parent.mkdir(parents=True, exist_ok=True)
    return session_path


def create_telegram_client() -> TelegramClient:
    if settings.telegram_api_id <= 0 or not settings.telegram_api_hash:
        raise RuntimeError(
            "Configure TELEGRAM_API_ID and TELEGRAM_API_HASH in your local .env file."
        )

    session_path = resolve_session_path()
    logger.info("Using Telegram session file: %s.session", session_path)

    return TelegramClient(
        str(session_path),
        settings.telegram_api_id,
        settings.telegram_api_hash,
    )


async def connect_telegram(client: TelegramClient) -> None:
    logger.info("Connecting to Telegram...")

    # The phone is used only when a new session must be authorized.
    # Telethon reuses an existing authorized .session file on later runs.
    phone = settings.telegram_phone.strip() or None
    await client.start(phone=phone)

    if not await client.is_user_authorized():
        raise RuntimeError(
            "Telegram authentication failed. Check TELEGRAM_PHONE and complete "
            "the one-time verification flow."
        )

    me = await client.get_me()
    logger.info(
        "Telegram connected as %s",
        getattr(me, "username", None) or getattr(me, "first_name", "user"),
    )
