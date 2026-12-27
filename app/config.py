from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = PROJECT_ROOT / ".env"


def _split_csv_values(*values: str | None) -> list[str]:
    """Split comma/newline/semicolon-separated settings and remove duplicates."""
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        if not value:
            continue
        normalized = value.replace("\r", "\n").replace(";", ",")
        for item in normalized.replace("\n", ",").split(","):
            candidate = item.strip().strip('"').strip("'")
            if candidate and candidate not in seen:
                result.append(candidate)
                seen.add(candidate)
    return result


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "telegram-job-assistant"
    environment: str = "development"
    timezone: str = "Asia/Kolkata"
    database_url: str = "sqlite:///./data/app.db"

    # Telegram user-account login. API ID/hash identify the Telegram app;
    # TELEGRAM_PHONE identifies the account used for first-time sign-in.
    telegram_api_id: int = 0
    telegram_api_hash: str = ""
    telegram_phone: str = ""
    telegram_session_name: str = "data/telegram_session"
    telegram_channels: str = ""
    backfill_delay_seconds: float = Field(default=3.0, ge=0)

    # Groq. GROQ_API_KEY accepts one key or a comma-separated key list.
    # GROQ_API_KEYS is also accepted as an optional alias for a key list.
    groq_api_key: str = ""
    groq_api_keys: str = ""
    groq_model: str = "openai/gpt-oss-20b"
    groq_models: str = ""
    groq_fallback_models: str = "openai/gpt-oss-120b"
    groq_rate_limit_cooldown_seconds: int = Field(default=60, ge=1)

    # Email
    email_dry_run: bool = True
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_use_tls: bool = True
    sender_name: str = "Job Applicant"
    sender_email: str = ""

    # Optional search provider
    serpapi_api_key: str | None = None

    # Local private files. These paths are ignored by Git.
    resume_path: Path = PROJECT_ROOT / "data" / "resume.pdf"
    jobs_csv_path: Path = PROJECT_ROOT / "data" / "jobs.csv"

    # Scheduled dispatch window. Manual sends from the UI are immediate.
    dispatch_start_hour: int = Field(default=8, ge=0, le=23)
    dispatch_start_minute: int = Field(default=30, ge=0, le=59)
    dispatch_end_hour: int = Field(default=10, ge=0, le=23)
    dispatch_end_minute: int = Field(default=30, ge=0, le=59)

    duplicate_window_days: int = Field(default=30, ge=1)
    max_applications_per_day: int = Field(default=20, ge=1)

    request_timeout_seconds: float = Field(default=20.0, gt=0)
    max_retry_attempts: int = Field(default=5, ge=1)
    retry_min_seconds: float = Field(default=1.0, gt=0)
    retry_max_seconds: float = Field(default=60.0, gt=0)

    log_level: str = "INFO"
    log_file: Path = PROJECT_ROOT / "logs" / "application.log"
    log_max_bytes: int = Field(default=10 * 1024 * 1024, gt=0)
    log_backup_count: int = Field(default=5, ge=1)

    @property
    def groq_api_key_list(self) -> list[str]:
        return _split_csv_values(self.groq_api_keys, self.groq_api_key)

    @property
    def groq_model_list(self) -> list[str]:
        configured_models = (
            self.groq_models
            if self.groq_models.strip()
            else self.groq_model
        )
        return _split_csv_values(configured_models, self.groq_fallback_models)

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
