from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from urllib.parse import urlparse

from app.enrichment.search import SearchResult, search_web

logger = logging.getLogger(__name__)
EMAIL_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I)
PROFILE_RE = re.compile(r"^https?://(?:[a-z]{2,3}\.)?linkedin\.com/in/[^/?#]+", re.I)


@dataclass(frozen=True)
class RecruiterProfileCandidate:
    recruiter_name: str | None = None
    linkedin_url: str | None = None
    company_candidate: str | None = None
    source_url: str | None = None


def _linkedin_profile(url: str) -> str | None:
    try:
        parsed = urlparse(url)
    except ValueError:
        return None
    if parsed.scheme not in {"http", "https"} or not PROFILE_RE.match(url):
        return None
    return f"https://www.linkedin.com{parsed.path.rstrip('/')}"


def _name_from_title(title: str) -> str | None:
    value = re.split(r"\s*[|–-]\s*", title or "", maxsplit=1)[0].strip()
    if len(value.split()) < 2 or len(value) > 90 or "@" in value:
        return None
    return value


def _company_from_result(result: SearchResult) -> str | None:
    text = f"{result.title or ''} {result.snippet or ''}"
    patterns = [
        r"(?:at|@)\s+([A-Z][A-Za-z0-9&.,' -]{1,60}?)(?:\s*[|,.;]|$)",
        r"(?:company|employer)\s*:\s*([A-Z][A-Za-z0-9&.,' -]{1,60}?)(?:\s*[|,.;]|$)",
    ]
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            candidate = match.group(1).strip(" -,.")
            if candidate.lower() not in {"linkedin", "linkedin corporation"}:
                return candidate
    return None


class RecruiterLookup:
    """Find public professional profile candidates; results are not identity proof."""

    def __init__(self, searcher=None) -> None:
        self.searcher = searcher or search_web

    def find(self, email: str) -> RecruiterProfileCandidate:
        normalized = (email or "").strip().lower()
        if not EMAIL_RE.fullmatch(normalized):
            return RecruiterProfileCandidate()
        try:
            results = self.searcher(f'"{normalized}" LinkedIn recruiter company', limit=10)
        except TypeError:
            results = self.searcher(f'"{normalized}" LinkedIn recruiter company')
        except Exception:
            logger.exception("Recruiter email reverse lookup failed")
            return RecruiterProfileCandidate()
        for result in results or []:
            profile_url = _linkedin_profile(result.url or "")
            if not profile_url:
                continue
            return RecruiterProfileCandidate(
                recruiter_name=_name_from_title(result.title or ""),
                linkedin_url=profile_url,
                company_candidate=_company_from_result(result),
                source_url=result.url,
            )
        return RecruiterProfileCandidate()
