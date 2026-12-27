from __future__ import annotations

import logging
from urllib.parse import urlparse

from app.db.models import JobStatus
from app.enrichment.contact_finder import (
    choose_best_email,
    extract_emails,
)
from app.enrichment.scraper import WebScraper

logger = logging.getLogger(__name__)


class JobEnrichmentService:
    """
    Enrich jobs using information already present in the job posting.

    Search APIs can be added later; this first layer avoids unnecessary
    external requests and tries the official/application URL first.
    """

    def __init__(
        self,
        job_repository,
    ) -> None:
        self.job_repository = job_repository
        self.scraper = WebScraper()

    @staticmethod
    def _domain_from_email(email: str | None) -> str | None:
        if not email or "@" not in email:
            return None

        return email.split("@", 1)[1].lower().strip()

    @staticmethod
    def _is_generic_domain(domain: str | None) -> bool:
        if not domain:
            return True

        generic = {
            "gmail.com",
            "googlemail.com",
            "outlook.com",
            "hotmail.com",
            "yahoo.com",
            "yahoo.co.in",
            "rediffmail.com",
            "protonmail.com",
        }

        return domain.lower() in generic

    @staticmethod
    def _domain_from_url(url: str | None) -> str | None:
        if not url:
            return None

        try:
            hostname = urlparse(url).hostname

            if not hostname:
                return None

            return hostname.lower().removeprefix("www.")
        except Exception:
            return None

    def enrich(self, job) -> bool:
        """
        Enrich one database Job.

        Returns True when enrichment completed without a fatal error.
        """

        logger.info(
            "Starting enrichment: job_id=%s role=%s company=%s",
            job.job_id,
            job.role,
            job.company_name,
        )

        try:
            discovered_email = job.application_email
            discovered_domain = job.company_domain
            discovered_url = job.application_url

            # ---------------------------------------------------------
            # 1. Derive company domain from existing application email.
            # ---------------------------------------------------------

            if not discovered_domain and discovered_email:
                domain = self._domain_from_email(discovered_email)

                if not self._is_generic_domain(domain):
                    discovered_domain = domain

                    logger.info(
                        "Derived company domain from email: job_id=%s domain=%s",
                        job.job_id,
                        discovered_domain,
                    )

            # ---------------------------------------------------------
            # 2. Derive domain from an existing application URL.
            # ---------------------------------------------------------

            if not discovered_domain and discovered_url:
                domain = self._domain_from_url(discovered_url)

                if domain:
                    discovered_domain = domain

                    logger.info(
                        "Derived domain from URL: job_id=%s domain=%s",
                        job.job_id,
                        discovered_domain,
                    )

            # ---------------------------------------------------------
            # 3. Scrape application URL when available.
            # ---------------------------------------------------------

            if discovered_url:
                page = self.scraper.fetch(discovered_url)

                if page:
                    emails = extract_emails(page.text)

                    if not discovered_email:
                        discovered_email = choose_best_email(emails)

                    if emails:
                        logger.info(
                            "Emails discovered: job_id=%s count=%s",
                            job.job_id,
                            len(emails),
                        )

                    if not discovered_domain:
                        discovered_domain = (
                            self._domain_from_url(page.url)
                        )

            # ---------------------------------------------------------
            # 4. If we have a company domain, inspect homepage.
            # ---------------------------------------------------------

            if discovered_domain:
                homepage = f"https://{discovered_domain}"

                page = self.scraper.fetch(homepage)

                if page:
                    emails = extract_emails(page.text)

                    if not discovered_email:
                        discovered_email = choose_best_email(emails)

                    if emails:
                        logger.info(
                            "Homepage emails discovered: "
                            "job_id=%s count=%s",
                            job.job_id,
                            len(emails),
                        )

            # ---------------------------------------------------------
            # 5. Persist whatever reliable information we found.
            # ---------------------------------------------------------

            job.application_email = discovered_email
            job.company_domain = discovered_domain

            if discovered_url:
                job.application_url = discovered_url

            job.status = JobStatus.ENRICHED

            self.job_repository.update(
                job.id,
                application_email=discovered_email,
                company_domain=discovered_domain,
                application_url=discovered_url,
                status=JobStatus.ENRICHED,
                failure_reason=None,
            )

            logger.info(
                "JOB ENRICHED: %s @ %s | email=%s | domain=%s | url=%s",
                job.role,
                job.company_name,
                job.application_email,
                job.company_domain,
                job.application_url,
            )

            return True

        except Exception:
            logger.exception(
                "Enrichment failed: job_id=%s",
                job.job_id,
            )

            try:
                job.status = JobStatus.FAILED
                job.failure_reason = "Enrichment failed"
                self.job_repository.update(
                    job.id,
                    application_email=discovered_email,
                    company_domain=discovered_domain,
                    application_url=discovered_url,
                    status=JobStatus.ENRICHED,
                    failure_reason=None,
                )
            except Exception:
                logger.exception(
                    "Could not mark job as failed: job_id=%s",
                    job.job_id,
                )

            return False