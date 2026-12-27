from __future__ import annotations

import logging
from urllib.parse import urlparse

from app.db.models import JobStatus
from app.enrichment.contact_finder import choose_best_email, extract_emails
from app.enrichment.scraper import WebScraper

logger = logging.getLogger(__name__)

NON_COMPANY_HOSTS = {
    "linkedin.com", "indeed.com", "naukri.com", "foundit.in",
    "glassdoor.com", "wellfound.com", "monster.com", "instahyre.com",
    "cutshort.io", "hirist.com", "workday.com", "greenhouse.io",
    "lever.co", "smartrecruiters.com",
}


class JobEnrichmentService:
    """Try to enrich one selected job using its official URL/domain only."""

    def __init__(self, job_repository) -> None:
        self.job_repository = job_repository
        self.scraper = WebScraper()

    @staticmethod
    def _domain_from_email(email: str | None) -> str | None:
        if not email or "@" not in email:
            return None
        return email.split("@", 1)[1].lower().strip()

    @staticmethod
    def _is_generic_domain(domain: str | None) -> bool:
        return not domain or domain.lower() in {
            "gmail.com", "googlemail.com", "outlook.com", "hotmail.com",
            "yahoo.com", "yahoo.co.in", "rediffmail.com", "protonmail.com",
        }

    @staticmethod
    def _domain_from_url(url: str | None) -> str | None:
        if not url:
            return None
        try:
            hostname = (urlparse(url).hostname or "").lower().removeprefix("www.")
        except ValueError:
            return None
        if not hostname or any(
            hostname == host or hostname.endswith("." + host)
            for host in NON_COMPANY_HOSTS
        ):
            return None
        return hostname

    def enrich(self, job) -> bool:
        discovered_email = job.application_email
        discovered_domain = job.company_domain
        discovered_url = job.application_url

        logger.info(
            "Starting selected-job enrichment: id=%s role=%s company=%s",
            job.id, job.role, job.company_name,
        )

        try:
            if not discovered_domain and discovered_email:
                email_domain = self._domain_from_email(discovered_email)
                if not self._is_generic_domain(email_domain):
                    discovered_domain = email_domain

            if not discovered_domain and discovered_url:
                discovered_domain = self._domain_from_url(discovered_url)

            # Only scrape a URL provided in the posting and its known
            # company domain; no search-engine guessing or bot bypass.
            pages = []
            if discovered_url:
                pages.append(discovered_url)
            if discovered_domain:
                pages.append(f"https://{discovered_domain}")

            for url in dict.fromkeys(pages):
                page = self.scraper.fetch(url)
                if not page:
                    continue

                candidate = choose_best_email(extract_emails(page.text))
                if candidate and not discovered_email:
                    discovered_email = candidate

                if not discovered_domain:
                    discovered_domain = self._domain_from_url(page.url)

            updated = self.job_repository.update(
                job.id,
                application_email=discovered_email,
                company_domain=discovered_domain,
                application_url=discovered_url,
                status=JobStatus.ENRICHED,
                failure_reason=None,
            )

            logger.info(
                "Selected job enrichment complete: id=%s email_found=%s domain=%s",
                job.id, bool(discovered_email), discovered_domain,
            )
            return updated is not None

        except Exception as exc:
            logger.exception("Selected job enrichment failed: job_id=%s", job.job_id)
            self.job_repository.mark_failed(job.id, str(exc))
            return False
