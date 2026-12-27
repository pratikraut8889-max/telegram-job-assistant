from __future__ import annotations

import asyncio
import logging

from app.db.repository import JobRepository
from app.enrichment.service import JobEnrichmentService

logger = logging.getLogger(__name__)


class EnrichmentWorker:
    """Process pending jobs through the enrichment service."""

    def __init__(self) -> None:
        self.job_repository = JobRepository()
        self.enrichment = JobEnrichmentService(
            job_repository=self.job_repository,
        )

    async def run_once(self, limit: int = 10) -> int:
        jobs = self.job_repository.get_pending_jobs(limit=limit)

        if not jobs:
            logger.info("Enrichment queue is empty")
            return 0

        logger.info(
            "Starting enrichment batch: %s jobs",
            len(jobs),
        )

        processed = 0

        for job in jobs:
            success = await asyncio.to_thread(
                self.enrichment.enrich,
                job,
            )

            if success:
                processed += 1

            # Avoid hammering external services.
            await asyncio.sleep(1)

        logger.info(
            "Enrichment completed: %s/%s jobs",
            processed,
            len(jobs),
        )

        return processed