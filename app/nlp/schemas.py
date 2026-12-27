# app/nlp/schemas.py

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ExtractedJob(BaseModel):
    """Normalized representation of a Telegram job posting."""

    job_title: str | None = Field(default=None)
    company_name: str | None = Field(default=None)
    required_skills: list[str] = Field(default_factory=list)
    experience_level: str | None = Field(default=None)
    application_url: str | None = Field(default=None)
    application_email: str | None = Field(default=None)
    company_domain: str | None = Field(default=None)
    is_job: bool = False
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)


def groq_extracted_job_json_schema() -> dict[str, Any]:
    """Strict Groq JSON Schema: every field is required; unavailable text is null."""
    properties: dict[str, Any] = {
        "job_title": {"anyOf": [{"type": "string"}, {"type": "null"}]},
        "company_name": {"anyOf": [{"type": "string"}, {"type": "null"}]},
        "required_skills": {"type": "array", "items": {"type": "string"}},
        "experience_level": {"anyOf": [{"type": "string"}, {"type": "null"}]},
        "application_url": {"anyOf": [{"type": "string"}, {"type": "null"}]},
        "application_email": {"anyOf": [{"type": "string"}, {"type": "null"}]},
        "company_domain": {"anyOf": [{"type": "string"}, {"type": "null"}]},
        "is_job": {"type": "boolean"},
        "confidence": {"type": "number"},
    }
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }
