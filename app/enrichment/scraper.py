from __future__ import annotations

import logging
from dataclasses import dataclass, field
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup
from tenacity import retry, stop_after_attempt, wait_exponential

from app.enrichment.url_safety import UnsafeURL, validate_public_http_url

logger = logging.getLogger(__name__)

REDIRECT_STATUSES = {301, 302, 303, 307, 308}


@dataclass
class PageData:
    url: str
    title: str
    text: str
    links: list[str]
    link_texts: list[tuple[str, str]] = field(default_factory=list)


class WebScraper:
    """Fetch public HTML pages with URL and redirect destination checks."""

    def __init__(self) -> None:
        self.client = httpx.Client(
            timeout=20,
            follow_redirects=False,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/131.0.0.0 Safari/537.36"
                ),
                "Accept": (
                    "text/html,application/xhtml+xml,"
                    "application/xml;q=0.9,*/*;q=0.8"
                ),
                "Accept-Language": "en-US,en;q=0.9",
            },
        )

    def _get_checked_response(self, url: str) -> httpx.Response | None:
        current_url = url
        for redirect_number in range(6):
            validate_public_http_url(current_url)
            response = self.client.get(current_url)

            if response.status_code not in REDIRECT_STATUSES:
                return response

            location = response.headers.get("location")
            response.close()
            if not location:
                return None
            if redirect_number == 5:
                logger.warning("Redirect limit exceeded while fetching %s", url)
                return None

            # Validate the next destination before making the next request.
            current_url = urljoin(current_url, location)

        return None

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=8),
        reraise=True,
    )
    def fetch(self, url: str) -> PageData | None:
        logger.info("Fetching page: %s", url)
        try:
            response = self._get_checked_response(url)
            if response is None:
                return None

            if response.status_code in {401, 403, 406, 429}:
                logger.warning(
                    "Website blocked request: status=%s url=%s",
                    response.status_code,
                    url,
                )
                return None

            response.raise_for_status()
            content_type = response.headers.get("content-type", "").lower()
            if content_type and "html" not in content_type:
                logger.info("Not an HTML page; skipping extraction: %s", url)
                return None

            soup = BeautifulSoup(response.text, "lxml")
            title = (
                soup.title.get_text(" ", strip=True)
                if soup.title
                else ""
            )
            for tag in soup(["script", "style", "noscript"]):
                tag.decompose()

            text = soup.get_text(" ", strip=True)
            links: list[str] = []
            link_texts: list[tuple[str, str]] = []
            for anchor in soup.find_all("a", href=True):
                href = str(anchor.get("href") or "").strip()
                if href:
                    links.append(href)
                    link_texts.append((anchor.get_text(" ", strip=True), href))

            return PageData(
                url=str(response.url),
                title=title,
                text=text,
                links=links,
                link_texts=link_texts,
            )
        except UnsafeURL as exc:
            logger.warning("Blocked unsafe enrichment URL: url=%s reason=%s", url, exc)
            return None
        except httpx.HTTPStatusError as exc:
            logger.warning("HTTP error while fetching %s: %s", url, exc)
            return None
        except httpx.RequestError as exc:
            logger.warning("Request error while fetching %s: %s", url, exc)
            return None
