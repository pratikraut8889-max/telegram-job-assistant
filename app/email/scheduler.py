# app/email/scheduler.py

from __future__ import annotations

import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from app.config import settings
from app.email.composer import EmailComposer
from app.email.sender import EmailSender

logger = logging.getLogger(__name__)


class EmailScheduler:
    """
    Controls application email dispatch.

    Emails can only be dispatched:

        Monday-Friday
        08:30-10:30
        configured local timezone
    """

    def __init__(
        self,
        application_repository,
    ) -> None:
        self.application_repository = (
            application_repository
        )

        self.composer = EmailComposer()
        self.sender = EmailSender()

        self.scheduler = BlockingScheduler(
            timezone=ZoneInfo(settings.timezone)
        )


    def process_queue(self) -> None:
        """Send a limited number of queued applications."""

        logger.info("Checking application queue")

        applications = (
            self.application_repository.get_dispatchable(
                limit=settings.max_applications_per_day,
            )
        )

        if not applications:
            logger.info("No applications waiting for dispatch")
            return

        logger.info(
            "Found %d applications to dispatch",
            len(applications),
        )

        for application in applications:

            try:
                job = application.job

                body = self.composer.compose(
                    company_name=job.company_name or "the company",
                    role=job.role,
                    skills=job.required_skills,
                )

                subject = (
                    f"Application for {job.role}"
                )

                self.sender.send(
                    recipient=application.recipient_email,
                    subject=subject,
                    body=body,
                    attachment=settings.resume_path,
                )

                self.application_repository.mark_sent(
                    application.id
                )

            except Exception as exc:
                logger.exception(
                    "Failed to send application %s",
                    application.id,
                )

                self.application_repository.mark_failed(
                    application.id,
                    str(exc),
                )

    def run_enrichment(self) -> None:
        from app.services.enrichment_service import EnrichmentWorker

        worker = EnrichmentWorker()

        asyncio.run(
            worker.run_once(limit=10)
        )
    def start(self) -> None:
        """
        Start APScheduler.

        Three cron triggers are used because a single CronTrigger
        would otherwise make it easy to accidentally include times
        outside the 08:30-10:30 window.
        """

        timezone = ZoneInfo(settings.timezone)

        # 08:30 - 08:55
        self.scheduler.add_job(
            self.process_queue,
            trigger=CronTrigger(
                day_of_week="mon-fri",
                hour=8,
                minute="30-55/5",
                timezone=timezone,
            ),
            id="email_dispatch_0830",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )

        # 09:00 - 09:55
        self.scheduler.add_job(
            self.process_queue,
            trigger=CronTrigger(
                day_of_week="mon-fri",
                hour=9,
                minute="0-55/5",
                timezone=timezone,
            ),
            id="email_dispatch_0900",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )

        # 10:00 - 10:30
        self.scheduler.add_job(
            self.process_queue,
            trigger=CronTrigger(
                day_of_week="mon-fri",
                hour=10,
                minute="0-30/5",
                timezone=timezone,
            ),
            id="email_dispatch_1000",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        self.scheduler.add_job(
            self.run_enrichment,
            trigger="interval",
            minutes=10,
            id="job-enrichment",
            max_instances=1,
            coalesce=True,
        )

        logger.info(
            "Email scheduler started: Mon-Fri 08:30-10:30 %s",
            settings.timezone,
        )

        self.scheduler.start()