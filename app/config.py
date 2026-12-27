from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


# Project root:
# autonomous-job-application/
PROJECT_ROOT = Path(__file__).resolve().parent.parent

ENV_FILE = PROJECT_ROOT / ".env"


class Settings(BaseSettings):

    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "autonomous-job-application"

    environment: str = Field(
        default="development",
    )

    timezone: str = Field(
        default="Asia/Kolkata",
    )

    database_url: str = Field(
        default="sqlite:///./data/app.db",
    )

    # Telegram
    telegram_api_id: int
    telegram_api_hash: str
    backfill_delay_seconds: float = 3.0


    telegram_session_name: str = Field(
        default="data/telegram_session",
    )

    telegram_channels: str = Field(
        default="",
    )

    # Groq
    groq_api_key: str

    groq_model: str = Field(
        default="openai/gpt-oss-20b",
    )

    # Email
    email_dry_run: bool = Field(
        default=True,
    )

    smtp_host: str = Field(
        default="smtp.gmail.com",
    )

    smtp_port: int = Field(
        default=587,
    )

    smtp_username: str

    smtp_password: str

    smtp_use_tls: bool = Field(
        default=True,
    )

    sender_name: str = Field(
        default="Job Applicant",
    )

    sender_email: str

    # Search
    serpapi_api_key: str | None = None

    # Resume
    resume_path: Path = Field(
        default=PROJECT_ROOT / "data" / "resume.pdf",
    )

    # Scheduling
    dispatch_start_hour: int = Field(
        default=8,
        ge=0,
        le=23,
    )

    dispatch_start_minute: int = Field(
        default=30,
        ge=0,
        le=59,
    )

    dispatch_end_hour: int = Field(
        default=10,
        ge=0,
        le=23,
    )

    dispatch_end_minute: int = Field(
        default=30,
        ge=0,
        le=59,
    )

    # Application protection
    duplicate_window_days: int = Field(
        default=30,
        ge=1,
    )

    max_applications_per_day: int = Field(
        default=20,
        ge=1,
    )

    # Networking
    request_timeout_seconds: float = Field(
        default=20.0,
        gt=0,
    )

    max_retry_attempts: int = Field(
        default=5,
        ge=1,
    )

    retry_min_seconds: float = Field(
        default=1.0,
        gt=0,
    )

    retry_max_seconds: float = Field(
        default=60.0,
        gt=0,
    )

    # Logging
    log_level: str = Field(
        default="INFO",
    )

    log_file: Path = Field(
        default=PROJECT_ROOT / "logs" / "application.log",
    )

    log_max_bytes: int = Field(
        default=10 * 1024 * 1024,
        gt=0,
    )

    log_backup_count: int = Field(
        default=5,
        ge=1,
    )

    @property
    def telegram_channel_list(self) -> list[str]:
        return [
            channel.strip()
            for channel in self.telegram_channels.split(",")
            if channel.strip()
        ]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


settings = get_settings()