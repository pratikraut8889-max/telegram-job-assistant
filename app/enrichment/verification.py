from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse

from app.enrichment.scraper import WebScraper
from app.enrichment.search import SearchResult, search_web

logger = logging.getLogger(__name__)

GENERIC_EMAIL_DOMAINS = {
    "gmail.com", "googlemail.com", "outlook.com", "hotmail.com",
    "yahoo.com", "yahoo.co.in", "rediffmail.com", "protonmail.com",
}
BLOCKED_RESULT_HOSTS = {
    "linkedin.com", "indeed.com", "naukri.com", "foundit.in", "glassdoor.com",
    "wellfound.com", "monster.com", "instahyre.com", "cutshort.io", "hirist.com",
    "facebook.com", "instagram.com", "x.com", "twitter.com", "youtube.com",
    "wikipedia.org", "crunchbase.com", "zoominfo.com", "dover.com",
    "myworkdayjobs.com", "icims.com", "ashbyhq.com", "bamboohr.com",
    "jobvite.com", "greenhouse.io", "lever.co", "smartrecruiters.com",
}
COMPANY_SUFFIXES = {
    "private", "pvt", "limited", "ltd", "inc", "incorporated", "llc", "llp",
    "plc", "company", "co", "corporation", "corp",
}
ROLE_STOP_WORDS = {
    "engineer", "developer", "developers", "job", "jobs", "opening", "openings",
    "hiring", "position", "role", "the", "for", "and", "with", "at", "of",
}
COMPANY_PAGE_PATHS = {
    "", "/", "/home", "/about", "/about-us", "/company", "/contact", "/contact-us",
}


@dataclass(frozen=True)
class WebVerificationResult:
    company_name: str | None
    employer_status: str
    employer_summary: str
    employer_evidence: list[dict]
    vacancy_status: str
    vacancy_url: str | None
    vacancy_summary: str
    vacancy_evidence: list[dict]


def serialize_evidence(items: list[dict]) -> str:
    return json.dumps(items, ensure_ascii=False)


def parse_evidence_json(value: object) -> list[dict]:
    """Decode persisted evidence safely for dashboard rendering."""
    if isinstance(value, list):
        payload = value
    elif isinstance(value, str):
        try:
            payload = json.loads(value)
        except (TypeError, ValueError):
            return []
    else:
        return []
    if not isinstance(payload, list):
        return []
    return [item for item in payload if isinstance(item, dict)]


def _host(url: str | None) -> str | None:
    try:
        parsed = urlparse((url or "").strip())
        if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
            return None
        if parsed.username or parsed.password:
            return None
        return parsed.hostname.lower().removeprefix("www.")
    except ValueError:
        return None


def _same_domain(host: str | None, domain: str | None) -> bool:
    return bool(host and domain and (host == domain or host.endswith("." + domain)))


def _blocked_host(host: str | None) -> bool:
    if not host:
        return True
    return any(host == blocked or host.endswith("." + blocked) for blocked in BLOCKED_RESULT_HOSTS)


def _tokens(value: str, *, company: bool = False) -> set[str]:
    values = set(re.findall(r"[a-z0-9]+", (value or "").lower()))
    if company:
        return values - COMPANY_SUFFIXES
    return values - ROLE_STOP_WORDS


def _company_matches(company_name: str, content: str) -> bool:
    expected = _tokens(company_name, company=True)
    actual = _tokens(content, company=True)
    if not expected:
        return False
    overlap = expected & actual
    if len(expected) == 1:
        return bool(overlap)
    return len(overlap) / len(expected) >= 0.75


def _role_matches(role: str, content: str) -> bool:
    expected = _tokens(role)
    actual = _tokens(content)
    if not expected:
        return False
    overlap = expected & actual
    if len(expected) == 1:
        return bool(overlap)
    return len(overlap) >= 2 and len(overlap) / len(expected) >= 0.6


def _role_page_is_specific(role: str, url: str, title: str) -> bool:
    """Do not promote a general careers index to an exact vacancy listing."""
    if _role_matches(role, title):
        return True
    try:
        path = urlparse(url).path.replace("-", " ").replace("_", " ")
    except ValueError:
        return False
    return _role_matches(role, path)


def _is_company_homepage_url(url: str) -> bool:
    """Avoid treating a search result for a job/ATS page as the company homepage."""
    try:
        parsed = urlparse(url)
        path = (parsed.path or "/").rstrip("/").lower()
    except ValueError:
        return False
    if path in COMPANY_PAGE_PATHS:
        return True
    parts = [part for part in path.split("/") if part]
    blocked_parts = {"job", "jobs", "career", "careers", "apply", "vacancy", "vacancies", "opening", "openings", "position"}
    if any(part in blocked_parts for part in parts):
        return False
    return bool(parts and parts[0] in {"about", "about-us", "contact", "contact-us", "company"})


def _email_domain(email: str | None) -> str | None:
    if not email or "@" not in email:
        return None
    domain = email.rsplit("@", 1)[1].strip().lower().removeprefix("www.")
    return domain if domain and domain not in GENERIC_EMAIL_DOMAINS else None


class JobWebVerifier:
    """
    Verify employer and vacancy identity using fetched web pages.

    Search results are discovery leads only. A source is counted as evidence
    only after the page is fetched and its visible content is checked.
    """

    def __init__(self, scraper: WebScraper | None = None, searcher=None) -> None:
        self.scraper = scraper or WebScraper()
        self.searcher = searcher or search_web

    def _search(self, query: str, limit: int = 8) -> list[SearchResult]:
        try:
            return self.searcher(query, limit=limit) or []
        except TypeError:
            try:
                return self.searcher(query) or []
            except Exception:
                logger.exception("Web search failed for query=%s", query)
                return []
        except Exception:
            logger.exception("Web search failed for query=%s", query)
            return []

    def verify(
        self,
        *,
        company_name: str | None,
        role: str,
        application_email: str | None = None,
        company_domain: str | None = None,
        company_website_url: str | None = None,
        careers_url: str | None = None,
        application_url: str | None = None,
    ) -> WebVerificationResult:
        candidate = (company_name or "").strip() or None
        if not candidate:
            return WebVerificationResult(
                None, "unverified", "No employer name was available to verify.",
                [], "not_found", None, "No company name was available for an exact vacancy search.", [],
            )

        email_domain = _email_domain(application_email)
        known_domain = (company_domain or email_domain or "").strip().lower().removeprefix("www.") or None
        homepage_url = (company_website_url or "").strip() or None
        search_evidence: list[dict] = []

        if not homepage_url and known_domain and not _blocked_host(known_domain):
            homepage_url = f"https://{known_domain}/"

        if not homepage_url:
            for result in self._search(f'"{candidate}" official company website', limit=8):
                result_host = _host(result.url)
                if not result_host or _blocked_host(result_host):
                    continue
                search_evidence.append({
                    "label": result.title or "Company website search result",
                    "url": result.url,
                    "source_type": "search_result",
                    "fetched": False,
                    "verified": False,
                    "detail": "Search result used only to discover a page. Its snippet is not accepted as verification.",
                })
                if (
                    _company_matches(candidate, f"{result.title} {result.snippet} {result_host}")
                    and _is_company_homepage_url(result.url)
                ):
                    homepage_url = result.url
                    break

        employer_evidence: list[dict] = search_evidence[:3]
        official_host: str | None = None
        official_link_urls: set[str] = set()
        homepage_match = False
        email_domain_matches = False
        official_page = self.scraper.fetch(homepage_url) if homepage_url else None

        if official_page:
            official_host = _host(official_page.url)
            page_content = f"{official_page.title} {official_page.text}"
            homepage_match = _company_matches(candidate, page_content)
            email_domain_matches = bool(email_domain and _same_domain(official_host, email_domain))
            company_domain_matches = bool(known_domain and _same_domain(official_host, known_domain))
            evidence_verified = homepage_match and (email_domain_matches or company_domain_matches)
            employer_evidence.append({
                "label": "Fetched company website",
                "url": official_page.url,
                "source_type": "official_website",
                "fetched": True,
                "verified": evidence_verified,
                "detail": (
                    f"The fetched page identifies {candidate}; its host matches the recruiter email/company domain."
                    if evidence_verified
                    else (
                        f"The fetched page content matches {candidate}, but the website could not be tied to the recruiter email/company domain."
                        if homepage_match
                        else "The fetched page did not clearly identify the expected employer name."
                    )
                ),
            })
            for anchor_text, href in getattr(official_page, "link_texts", []):
                target = urljoin(official_page.url, href)
                target_host = _host(target)
                if not target_host or _blocked_host(target_host):
                    continue
                official_link_urls.add(target)
                if not careers_url and any(
                    term in f"{anchor_text} {target}".lower()
                    for term in ("career", "job", "opening", "vacanc")
                ):
                    careers_url = target

        career_page = None
        if careers_url and official_host and _same_domain(_host(careers_url), official_host):
            career_page = self.scraper.fetch(careers_url)
            if career_page:
                career_matches = _company_matches(candidate, f"{career_page.title} {career_page.text}")
                employer_evidence.append({
                    "label": "Company careers page",
                    "url": career_page.url,
                    "source_type": "official_careers",
                    "fetched": True,
                    "verified": career_matches,
                    "detail": (
                        "The page is on the company website and its visible content identifies the employer."
                        if career_matches else
                        "The page is on the company domain, but the visible content did not confirm the employer name."
                    ),
                })
                for anchor_text, href in getattr(career_page, "link_texts", []):
                    target = urljoin(career_page.url, href)
                    if _host(target) and not _blocked_host(_host(target)):
                        official_link_urls.add(target)

        vacancy_evidence: list[dict] = []
        vacancy_candidates: list[tuple[str, str]] = []
        if application_url:
            vacancy_candidates.append((application_url, "Application URL from job post"))

        for result in self._search(f'"{role}" "{candidate}" job vacancy careers', limit=10):
            if _host(result.url) and not _blocked_host(_host(result.url)):
                vacancy_candidates.append((result.url, result.title or "Web search result"))

        verified_vacancy_url: str | None = None
        candidate_vacancy_url: str | None = None
        seen_vacancy_urls: set[str] = set()
        for url, label in vacancy_candidates[:12]:
            clean_url = (url or "").strip()
            host = _host(clean_url)
            if not host or _blocked_host(host) or clean_url in seen_vacancy_urls:
                continue
            seen_vacancy_urls.add(clean_url)
            page = self.scraper.fetch(clean_url)
            if not page:
                continue

            content = f"{page.title} {page.text}"
            company_hit = _company_matches(candidate, content)
            role_hit = _role_matches(role, content)
            page_url = page.url or clean_url
            page_host = _host(page_url)
            same_company_domain = _same_domain(page_host, official_host)
            directly_linked = page_url in official_link_urls or clean_url in official_link_urls
            first_party_connection = same_company_domain or directly_linked
            specific_role_page = _role_page_is_specific(role, page_url, page.title or "")

            if company_hit or role_hit:
                vacancy_evidence.append({
                    "label": label or "Fetched job listing",
                    "url": page_url,
                    "source_type": "job_listing",
                    "fetched": True,
                    "verified": bool(company_hit and role_hit and specific_role_page and first_party_connection),
                    "detail": (
                        "Fetched role-specific page contains the employer and job title, and is hosted by or linked from the company website."
                        if company_hit and role_hit and specific_role_page and first_party_connection
                        else (
                            "Fetched page contains the employer and role, but it is not clearly a role-specific page or its connection to the official company website is not established."
                            if company_hit and role_hit
                            else "Fetched page did not contain both the employer name and role."
                        )
                    ),
                })

            if company_hit and role_hit and specific_role_page:
                if first_party_connection and not verified_vacancy_url:
                    verified_vacancy_url = page_url
                elif not candidate_vacancy_url:
                    candidate_vacancy_url = page_url

        employer_verified = homepage_match and (
            email_domain_matches or verified_vacancy_url is not None
        )
        if employer_verified:
            employer_status = "verified"
            employer_summary = (
                f"Verified automatically: the fetched company website identifies {candidate} "
                f"and matches the recruiter email domain ({email_domain or official_host})."
                if email_domain_matches else
                f"Verified automatically: the company website and its connected role-specific vacancy page both identify {candidate}."
            )
        elif homepage_match:
            employer_status = "candidate_found"
            employer_summary = (
                "The fetched website resembles this employer, but the app could not establish a reliable link "
                "between that site and the recruiter email or exact vacancy."
            )
        else:
            employer_status = "needs_review"
            employer_summary = (
                "The app could not verify the employer from fetched company pages. Search results alone are not enough."
            )

        if verified_vacancy_url:
            vacancy_status = "verified"
            vacancy_url = verified_vacancy_url
            vacancy_summary = "Verified automatically: the fetched role-specific listing matches the employer and role and is on, or directly linked from, the company website."
        elif candidate_vacancy_url:
            vacancy_status = "candidate_found"
            vacancy_url = candidate_vacancy_url
            vacancy_summary = "A role-specific page appears to match the employer and role, but it is not connected to the official company website. It remains an unverified candidate."
        else:
            vacancy_status = "not_found"
            vacancy_url = None
            vacancy_summary = "No accessible role-specific page could be verified. Company homepages and general careers pages do not count as exact vacancies."

        return WebVerificationResult(
            company_name=candidate,
            employer_status=employer_status,
            employer_summary=employer_summary,
            employer_evidence=employer_evidence,
            vacancy_status=vacancy_status,
            vacancy_url=vacancy_url,
            vacancy_summary=vacancy_summary,
            vacancy_evidence=vacancy_evidence,
        )
