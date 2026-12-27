# app/enrichment/search.py

from __future__ import annotations

import logging
from urllib.parse import urlparse

import httpx
from tenacity import retry, stop_after_attempt, wait_exponential

from app.config import settings

logger = logging.getLogger(__name__)


class SearchResult:
    def __init__(
        self,
        title: str,
        url: str,
        snippet: str = "",
    ) -> None:
        self.title = title
        self.url = url
        self.snippet = snippet


class SerpApiSearch:
    """Search provider using SerpAPI."""

    ENDPOINT = "https://serpapi.com/search.json"

    def __init__(self) -> None:

        if not settings.serpapi_api_key:
            raise RuntimeError(
                "SERPAPI_API_KEY is not configured"
            )

        self.api_key = settings.serpapi_api_key

    @retry(
        stop=stop_after_attempt(
            settings.max_retry_attempts
        ),
        wait=wait_exponential(
            multiplier=1,
            min=settings.retry_min_seconds,
            max=settings.retry_max_seconds,
        ),
        reraise=True,
    )
    def search(
        self,
        query: str,
        limit: int = 10,
    ) -> list[SearchResult]:

        params = {
            "engine": "google",
            "q": query,
            "api_key": self.api_key,
            "num": limit,
        }

        with httpx.Client(
            timeout=settings.request_timeout_seconds
        ) as client:

            response = client.get(
                self.ENDPOINT,
                params=params,
            )

            response.raise_for_status()

            payload = response.json()

        results: list[SearchResult] = []

        for item in payload.get(
            "organic_results",
            [],
        ):

            url = item.get("link")

            if not url:
                continue

            results.append(
                SearchResult(
                    title=item.get("title", ""),
                    url=url,
                    snippet=item.get(
                        "snippet",
                        "",
                    ),
                )
            )

        return results


def get_domain(url: str) -> str | None:
    """Extract hostname from a URL."""

    try:
        hostname = urlparse(url).hostname

        if not hostname:
            return None

        return hostname.lower().removeprefix("www.")

    except Exception:
        return None