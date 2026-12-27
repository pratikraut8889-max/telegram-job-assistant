from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from urllib.parse import urlparse

from app.db.models import JobStatus
from app.enrichment.company_links import OfficialCompanyLinkFinder
from app.enrichment.contact_finder import choose_best_email, extract_emails
from app.enrichment.recruiter_lookup import RecruiterLookup
from app.enrichment.scraper import WebScraper
from app.enrichment.verification import JobWebVerifier, serialize_evidence

logger = logging.getLogger(__name__)

NON_COMPANY_HOSTS = {
    "linkedin.com", "indeed.com", "naukri.com", "foundit.in",
    "glassdoor.com", "wellfound.com", "monster.com", "instahyre.com",
    "cutshort.io", "hirist.com", "workday.com", "greenhouse.io",
    "lever.co", "smartrecruiters.com",
}


def _company_candidate_from_homepage(title: str | None, domain: str | None) -> str | None:
    """Extract a reviewable company-name candidate from an official-domain page title."""
    if not title or not domain:
        return None
    root_label = domain.lower().removeprefix("www.").split(".", 1)[0]
    generic = {"home", "homepage", "official website", "welcome", "index"}
    parts = [
        part.strip(" -|–—")
        for part in re.split(r"\s*[|–—-]\s*", title)
        if part.strip()
    ]
    for part in parts:
        normalized = re.sub(r"[^a-z0-9]+", "", part.lower())
        if root_label and root_label in normalized and part.lower() not in generic:
            return part[:255]
    normalized_title = re.sub(r"[^a-z0-9]+", "", title.lower())
    if root_label and root_label in normalized_title and len(title.strip()) <= 100:
        candidate = re.sub(
            r"\s+(?:official\s+)?(?:website|home(?:page)?)\s*$",
            "",
            title,
            flags=re.I,
        ).strip(" -|")
        if candidate and candidate.lower() not in generic:
            return candidate[:255]
    return None


class JobEnrichmentService:
    """Enrich one selected job, including recruiter and employer identity leads."""

    def __init__(self, job_repository) -> None:
        self.job_repository = job_repository
        self.scraper = WebScraper()
        self.company_link_finder = OfficialCompanyLinkFinder(scraper=self.scraper)
        self.recruiter_lookup = RecruiterLookup()
        self.verifier = JobWebVerifier(scraper=self.scraper)

    @staticmethod
    def _domain_from_email(email: str | None) -> str | None:
        if not email or "@" not in email:
            return None
        return email.rsplit("@", 1)[1].lower().strip()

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
        discovered_website = getattr(job, "company_website_url", None)
        discovered_careers = getattr(job, "careers_url", None)
        recruiter_name = getattr(job, "recruiter_name", None)
        recruiter_linkedin_url = getattr(job, "recruiter_linkedin_url", None)
        recruiter_company_candidate = getattr(job, "recruiter_company_candidate", None)
        recruiter_profile_source_url = getattr(job, "recruiter_profile_source_url", None)
        company_name_candidate = getattr(job, "company_name_candidate", None)
        company_candidate_source = getattr(job, "company_candidate_source", None)
        company_candidate_source_url = getattr(job, "company_candidate_source_url", None)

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

            pages = []
            if discovered_url:
                pages.append(discovered_url)
            if discovered_website:
                pages.append(discovered_website)
            elif discovered_domain:
                pages.append(f"https://{discovered_domain}")

            for url in dict.fromkeys(pages):
                page = self.scraper.fetch(url)
                if not page:
                    continue

                candidate_email = choose_best_email(extract_emails(page.text))
                if candidate_email and not discovered_email:
                    discovered_email = candidate_email

                page_domain = self._domain_from_url(page.url)
                if not discovered_domain:
                    discovered_domain = page_domain

                if page_domain and not discovered_website and discovered_domain == page_domain:
                    discovered_website = page.url

                if not job.company_name and not company_name_candidate:
                    domain_candidate = _company_candidate_from_homepage(
                        getattr(page, "title", None),
                        discovered_domain or page_domain,
                    )
                    if domain_candidate:
                        company_name_candidate = domain_candidate
                        company_candidate_source = "company_domain_homepage"
                        company_candidate_source_url = page.url

            # Search the exact recruiter email whenever company identity is
            # incomplete or no recruiter profile has been found.
            if discovered_email and not job.company_name and (
                not recruiter_linkedin_url or not company_name_candidate
            ):
                profile = self.recruiter_lookup.find(discovered_email)
                recruiter_name = recruiter_name or profile.recruiter_name
                recruiter_linkedin_url = recruiter_linkedin_url or profile.linkedin_url
                recruiter_company_candidate = recruiter_company_candidate or profile.company_candidate
                recruiter_profile_source_url = recruiter_profile_source_url or profile.source_url

                if profile.company_candidate and not company_name_candidate:
                    company_name_candidate = profile.company_candidate
                    company_candidate_source = "recruiter_email_linkedin_result"
                    company_candidate_source_url = profile.source_url

            if not company_name_candidate:
                company_name_candidate = recruiter_company_candidate

            # A corporate domain remains useful even when the original post
            # already contains a recruiter email: inspect its careers page.
            if discovered_domain and not discovered_website:
                discovered_website = f"https://{discovered_domain}/"

            if not discovered_url and (company_name_candidate or job.company_name):
                official_links = self.company_link_finder.find(
                    company_name=job.company_name or company_name_candidate,
                    known_domain=discovered_domain,
                    existing_website_url=discovered_website,
                )
                discovered_website = discovered_website or official_links.company_website_url
                discovered_careers = discovered_careers or official_links.careers_url
                discovered_domain = discovered_domain or official_links.company_domain

            verification_name = (
                company_name_candidate
                or recruiter_company_candidate
                or job.company_name
            )
            # The verifier uses the same checked scraper as enrichment. Search
            # results discover candidate URLs; only fetched page content can verify.
            self.verifier.scraper = self.scraper
            verification = self.verifier.verify(
                company_name=verification_name,
                role=job.role,
                application_email=discovered_email,
                company_domain=discovered_domain,
                company_website_url=discovered_website,
                careers_url=discovered_careers,
                application_url=discovered_url,
            )

            prior_employer_status = getattr(job, "employer_verification_status", "unverified") or "unverified"
            employer_status = verification.employer_status
            if prior_employer_status == "user_confirmed" and employer_status != "verified":
                employer_status = "user_confirmed"

            prior_vacancy_status = getattr(job, "vacancy_verification_status", "unverified") or "unverified"
            vacancy_status = verification.vacancy_status
            if prior_vacancy_status == "user_confirmed" and vacancy_status != "verified":
                vacancy_status = "user_confirmed"
            vacancy_verified_url = verification.vacancy_url
            if prior_vacancy_status == "user_confirmed" and not vacancy_verified_url:
                vacancy_verified_url = getattr(job, "vacancy_verified_url", None)

            verified_company_name = (
                verification.company_name
                if verification.employer_status == "verified"
                else job.company_name
            )
            employer_verified_at = (
                datetime.now(timezone.utc)
                if verification.employer_status == "verified"
                else getattr(job, "employer_verified_at", None)
            )
            vacancy_verified_at = (
                datetime.now(timezone.utc)
                if verification.vacancy_status == "verified"
                else getattr(job, "vacancy_verified_at", None)
            )

            updated = self.job_repository.update(
                job.id,
                application_email=discovered_email,
                company_domain=discovered_domain,
                application_url=discovered_url,
                company_website_url=discovered_website,
                careers_url=discovered_careers,
                recruiter_name=recruiter_name,
                recruiter_linkedin_url=recruiter_linkedin_url,
                recruiter_company_candidate=recruiter_company_candidate,
                recruiter_profile_source_url=recruiter_profile_source_url,
                company_name_candidate=company_name_candidate,
                company_candidate_source=company_candidate_source,
                company_candidate_source_url=company_candidate_source_url,
                company_name=verified_company_name,
                employer_verification_status=employer_status,
                employer_verification_evidence=serialize_evidence(verification.employer_evidence),
                employer_verification_summary=verification.employer_summary,
                employer_verified_at=employer_verified_at,
                vacancy_verification_status=vacancy_status,
                vacancy_verified_url=vacancy_verified_url,
                vacancy_verification_evidence=serialize_evidence(verification.vacancy_evidence),
                vacancy_verification_summary=verification.vacancy_summary,
                vacancy_verified_at=vacancy_verified_at,
                status=JobStatus.ENRICHED,
                failure_reason=None,
            )

            logger.info(
                "Selected job enrichment complete: id=%s recruiter_found=%s employer_status=%s vacancy_status=%s",
                job.id, bool(recruiter_linkedin_url), employer_status, vacancy_status,
            )
            return updated is not None

        except Exception as exc:
            logger.exception("Selected job enrichment failed: job_id=%s", job.job_id)
            self.job_repository.mark_failed(job.id, str(exc))
            return False
