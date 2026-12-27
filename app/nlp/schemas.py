# app/nlp/schemas.py

from __future__ import annotations

from pydantic import BaseModel, Field


class ExtractedJob(BaseModel):
    """Normalized representation of a Telegram job posting."""

    job_title: str | None = Field(default=None)

    company_name: str | None = Field(default=None)

    required_skills: list[str] = Field(
        default_factory=list,
    )

    experience_level: str | None = Field(default=None)

    application_url: str | None = Field(default=None)

    application_email: str | None = Field(default=None)

    company_domain: str | None = Field(default=None)

    is_job: bool = False

    confidence: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
    )