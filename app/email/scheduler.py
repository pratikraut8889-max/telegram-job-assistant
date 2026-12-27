"""Legacy scheduler intentionally disabled for the manual-only job inbox."""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


class EmailScheduler:
    def __init__(self, application_repository) -> None:
        self.application_repository = application_repository

    def start(self) -> None:
        logger.warning("EmailScheduler.start() is disabled; use the explicit dashboard send action.")
        raise RuntimeError(
            "Automatic email scheduling is disabled. Use the manual per-job application workflow."
        )
