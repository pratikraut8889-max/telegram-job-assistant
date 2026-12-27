# app/nlp/parser.py

from __future__ import annotations

import logging

from app.nlp.providers.groq_provider import GroqJobExtractor
from app.nlp.schemas import ExtractedJob
from app.telegram.filters import should_process_message

logger = logging.getLogger(__name__)


class JobParser:
    """Convert raw Telegram messages into structured jobs."""

    def __init__(self) -> None:
        self.extractor = GroqJobExtractor()

    def parse(self, text: str) -> ExtractedJob | None:
        if not should_process_message(text):
            logger.info("Message rejected by Telegram relevance filter")
            return None

        job = self.extractor.extract(text)

        if not job.is_job:
            logger.info("Groq classified message as non-job")
            return None

        if job.confidence < 0.50:
            logger.info(
                "Job rejected due to low confidence: %.2f",
                job.confidence,
            )
            return None

        return job