from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse, urlunparse

from app.enrichment.scraper import WebScraper
from app.enrichment.search import SearchResult, search_web

logger = logging.getLogger(__name__)

NON_COMPANY_HOSTS = {
    "linkedin.com",
    "indeed.com",
    "naukri.com",
    "foundit.in",
    "glassdoor.com",
    "wellfound.com",
    "monster.com",
    "instahyre.com",
    "cutshort.io",
    "hirist.com",
    "workday.com",
    "greenhouse.io",
    "lever.co",
    "smartrecruiters.com",
    "facebook.com",
    "instagram.com",
    "x.com",
    "twitter.com",
    "youtube.com",
    "wikipedia.org",
    "crunchbase.com",
    "zoominfo.com",
}

CAREER_TERMS = (
    "career",
    "careers",
    "job",
    "jobs",
    "join-us",
    "join our team",
    "work-with-us",
    "work with us",
    "openings",
    "vacancies",
    "talent",
)

COMPANY_SUFFIXES = {
    "private", "pvt", "limited", "ltd", "inc", "incorporated",
    "llc", "llp", "plc", "company", "co", "corporation", "corp",
    "technologies", "technology", "solutions", "services", "group",
    "india", "international",
}


@dataclass(frozen=True)
class OfficialCompanyLinks:
    company_website_url: str | None = None
    careers_url: str | None = None
    company_domain: str | None = None


def _host(url: str | None) -> str | None:
    if not url:
        return None
    try:
        return (urlparse(url).hostname or "").lower().removeprefix("www.") or None
    except ValueError:
        return None


def _is_blocked_host(host: str | None) -> bool:
    if not host:
        return True
    return any(host == domain or host.endswith("." + domain) for domain in NON_COMPANY_HOSTS)


def _normalized_tokens(value: str) -> set[str]:
    tokens = set(re.findall(r"[a-z0-9]+", (value or "").lower()))
    return {token for token in tokens if len(token) > 1 and token not in COMPANY_SUFFIXES}


def _company_matches(company_name: str, result: SearchResult, host: str) -> bool:
    expected = _normalized_tokens(company_name)
    if not expected:
        return False
    haystack = " ".join([result.title or "", result.snippet or "", host]).lower()
    actual = _normalized_tokens(haystack)
    overlap = expected.intersection(actual)
    if len(expected) == 1:
        return bool(overlap)
    return len(overlap) >= max(1, (len(expected) + 1) // 2)


def _same_host_or_subdomain(host: str | None, domain: str | None) -> bool:
    return bool(host and domain and (host == domain or host.endswith("." + domain)))


def _canonical_website(url: str) -> str | None:
    try:
        parsed = urlparse(url)
    except ValueError:
        return None
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return None
    if parsed.username or parsed.password:
        return None
    return urlunparse((parsed.scheme, parsed.netloc, "/", "", "", ""))


def _looks_like_careers_link(url: str, anchor_text: str = "") -> bool:
    value = f"{url} {anchor_text}".lower().replace("_", "-")
    return any(term in value for term in CAREER_TERMS)


def _url_has_career_path(url: str) -> bool:
    """A title saying 'careers' is not enough; the URL itself must be a portal path."""
    try:
        path = urlparse(url).path.lower().replace("_", "-")
    except ValueError:
        return False
    return any(term.replace(" ", "-") in path for term in CAREER_TERMS)


class OfficialCompanyLinkFinder:
    """Find a likely official company website and careers page.

    Search results are candidates, not guarantees. Company-name matching and
    same-domain checks reduce false positives; the dashboard still asks the
    user to verify the destination before applying.
    """

    def __init__(self, scraper: WebScraper | None = None, searcher=None) -> None:
        self.scraper = scraper or WebScraper()
        self.searcher = searcher or search_web

    def find(
        self,
        company_name: str,
        known_domain: str | None = None,
        existing_website_url: str | None = None,
    ) -> OfficialCompanyLinks:
        company_name = (company_name or "").strip()
        if not company_name:
            return OfficialCompanyLinks()

        known_host = known_domain.lower().strip().removeprefix("www.") if known_domain else None
        if not known_host and existing_website_url:
            known_host = _host(existing_website_url)
        website_url = existing_website_url or (
            f"https://{known_host}/" if known_host and not _is_blocked_host(known_host) else None
        )
        career_url: str | None = None
        candidate_results: list[tuple[int, SearchResult, str]] = []

        queries = [
            f'"{company_name}" official careers jobs',
            f'"{company_name}" official company website',
        ]
        if website_url is None:
            for query in queries:
                try:
                    results = self.searcher(query, limit=10)
                except TypeError:
                    results = self.searcher(query)
                except Exception:
                    logger.exception("Company/careers search failed for company=%s", company_name)
                    results = []

                for result in results:
                    host = _host(result.url)
                    if not host or _is_blocked_host(host):
                        continue
                    if known_host and not _same_host_or_subdomain(host, known_host):
                        continue
                    if not known_host and not _company_matches(company_name, result, host):
                        continue

                    career_hint = _looks_like_careers_link(
                        result.url,
                        f"{result.title} {result.snippet}",
                    )
                    score = 100 if career_hint else 10
                    score += len(_normalized_tokens(company_name).intersection(
                        _normalized_tokens(f"{result.title} {host}")
                    ))
                    candidate_results.append((score, result, host))
                if candidate_results:
                    break

            if candidate_results:
                candidate_results.sort(key=lambda item: item[0], reverse=True)
                _, best_result, best_host = candidate_results[0]
                website_url = _canonical_website(best_result.url)
                if _url_has_career_path(best_result.url):
                    career_url = best_result.url
                known_host = best_host

        if not website_url:
            return OfficialCompanyLinks()

        # Discover career pages only on the company website's own domain.
        page = self.scraper.fetch(website_url)
        if page:
            page_host = _host(page.url)
            if page_host and _same_host_or_subdomain(page_host, known_host):
                for anchor_text, href in page.link_texts:
                    candidate_url = urljoin(page.url, href)
                    candidate_host = _host(candidate_url)
                    if not _same_host_or_subdomain(candidate_host, known_host):
                        continue
                    if urlparse(candidate_url).scheme not in {"http", "https"}:
                        continue
                    if _looks_like_careers_link(candidate_url, anchor_text):
                        career_url = candidate_url
                        break

        return OfficialCompanyLinks(
            company_website_url=website_url,
            careers_url=career_url,
            company_domain=known_host,
        )
