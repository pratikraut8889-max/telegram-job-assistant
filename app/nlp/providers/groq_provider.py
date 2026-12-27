# app/nlp/providers/groq_provider.py

from __future__ import annotations

import json
import logging

from groq import Groq

from app.config import settings
from app.nlp.schemas import ExtractedJob

logger = logging.getLogger(__name__)


SYSTEM_PROMPT = """
You are a job-posting extraction engine.

Analyze the supplied Telegram message.

Determine whether it represents a legitimate employment opportunity.

Extract:

- job_title
- company_name
- required_skills
- experience_level
- application_url
- application_email
- company_domain
- is_job
- confidence

Rules:

1. Never invent information.
2. Use null for unavailable string fields.
3. Use [] for unavailable skills.
4. is_job must be false for advertisements, promotions,
   courses, unrelated content, or obvious spam.
5. confidence must be between 0 and 1.
6. Return ONLY valid JSON.
"""


class GroqJobExtractor:
    """Groq-backed job information extractor."""

    def __init__(self) -> None:
        self.client = Groq(
            api_key=settings.groq_api_key,
        )

    def extract(self, text: str) -> ExtractedJob:
        logger.debug("Sending job post to Groq")

        response = self.client.chat.completions.create(
            model=settings.groq_model,
            temperature=0,
            max_tokens=1000,
            response_format={
                "type": "json_object",
            },
            messages=[
                {
                    "role": "system",
                    "content": SYSTEM_PROMPT,
                },
                {
                    "role": "user",
                    "content": text,
                },
            ],
        )

        content = response.choices[0].message.content

        if not content:
            raise ValueError("Groq returned an empty response")

        try:
            payload = json.loads(content)
        except json.JSONDecodeError as exc:
            logger.error("Invalid JSON returned by Groq: %s", exc)
            raise ValueError("Groq returned invalid JSON") from exc

        return ExtractedJob.model_validate(payload)