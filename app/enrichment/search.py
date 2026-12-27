# app/enrichment/search.py

from __future__ import annotations

import logging
from urllib.parse import parse_qs, urlparse

import httpx
from bs4 import BeautifulSoup
from tenacity import retry, stop_after_attempt, wait_exponential

from app.config import settings

logger = logging.getLogger(__name__)


class SearchResult:
    def __init__(self, title: str, url: str, snippet: str = "") -> None:
        self.title = title
        self.url = url
        self.snippet = snippet


class SerpApiSearch:
    """Google results through SerpAPI when the user configured an API key."""

    ENDPOINT = "https://serpapi.com/search.json"

    def __init__(self) -> None:
        if not settings.serpapi_api_key:
            raise RuntimeError("SERPAPI_API_KEY is not configured")
        self.api_key = settings.serpapi_api_key

    @retry(
        stop=stop_after_attempt(settings.max_retry_attempts),
        wait=wait_exponential(
            multiplier=1,
            min=settings.retry_min_seconds,
            max=settings.retry_max_seconds,
        ),
        reraise=True,
    )
    def search(self, query: str, limit: int = 10) -> list[SearchResult]:
        params = {
            "engine": "google",
            "q": query,
            "api_key": self.api_key,
            "num": limit,
        }
        with httpx.Client(timeout=settings.request_timeout_seconds) as client:
            response = client.get(self.ENDPOINT, params=params)
            response.raise_for_status()
            payload = response.json()

        results: list[SearchResult] = []
        for item in payload.get("organic_results", []):
            url = item.get("link")
            if url:
                results.append(
                    SearchResult(
                        title=item.get("title", ""),
                        url=url,
                        snippet=item.get("snippet", ""),
                    )
                )
        return results


class DuckDuckGoSearch:
    """No-key fallback search. This is best-effort and may be rate-limited."""

    ENDPOINT = "https://html.duckduckgo.com/html/"

    def search(self, query: str, limit: int = 10) -> list[SearchResult]:
        with httpx.Client(
            timeout=settings.request_timeout_seconds,
            follow_redirects=True,
            headers={
                "User-Agent": "Mozilla/5.0 (compatible; TelegramJobAssistant/1.0)",
                "Accept-Language": "en-US,en;q=0.9",
            },
        ) as client:
            response = client.get(self.ENDPOINT, params={"q": query})
            response.raise_for_status()

        soup = BeautifulSoup(response.text, "lxml")
        results: list[SearchResult] = []
        for item in soup.select(".result"):
            anchor = item.select_one("a.result__a")
            if anchor is None:
                continue
            url = (anchor.get("href") or "").strip()
            if not url:
                continue
            parsed = urlparse(url)
            if parsed.netloc.endswith("duckduckgo.com"):
                redirected = parse_qs(parsed.query).get("uddg", [])
                if redirected:
                    url = redirected[0]
            snippet_tag = item.select_one(".result__snippet")
            results.append(
                SearchResult(
                    title=anchor.get_text(" ", strip=True),
                    url=url,
                    snippet=snippet_tag.get_text(" ", strip=True) if snippet_tag else "",
                )
            )
            if len(results) >= limit:
                break
        return results


def search_web(query: str, limit: int = 10) -> list[SearchResult]:
    """Use the configured Google provider, otherwise a no-key DDG fallback."""
    provider = SerpApiSearch() if settings.serpapi_api_key else DuckDuckGoSearch()
    return provider.search(query=query, limit=limit)


def get_domain(url: str) -> str | None:
    """Extract hostname from a URL."""
    try:
        hostname = urlparse(url).hostname
        if not hostname:
            return None
        return hostname.lower().removeprefix("www.")
    except Exception:
        return None
