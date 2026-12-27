from __future__ import annotations

import logging
from dataclasses import dataclass

import httpx
from bs4 import BeautifulSoup
from tenacity import retry, stop_after_attempt, wait_exponential

logger = logging.getLogger(__name__)


@dataclass
class PageData:
    url: str
    title: str
    text: str
    links: list[str]


class WebScraper:
    """Fetch and extract useful information from web pages."""

    def __init__(self) -> None:
        self.client = httpx.Client(
            timeout=20,
            follow_redirects=True,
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

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(
            multiplier=1,
            min=1,
            max=8,
        ),
        reraise=True,
    )
    def fetch(
        self,
        url: str,
    ) -> PageData | None:
        logger.info(
            "Fetching page: %s",
            url,
        )

        try:
            response = self.client.get(url)

            # ---------------------------------------------
            # Website explicitly blocks automated request.
            # ---------------------------------------------

            if response.status_code in {
                401,
                403,
                406,
                429,
            }:
                logger.warning(
                    "Website blocked request: status=%s url=%s",
                    response.status_code,
                    url,
                )
                return None

            response.raise_for_status()

            soup = BeautifulSoup(
                response.text,
                "lxml",
            )

            title = (
                soup.title.get_text(
                    " ",
                    strip=True,
                )
                if soup.title
                else ""
            )

            for tag in soup(
                [
                    "script",
                    "style",
                    "noscript",
                ]
            ):
                tag.decompose()

            text = soup.get_text(
                " ",
                strip=True,
            )

            links = []

            for anchor in soup.find_all(
                "a",
                href=True,
            ):
                href = anchor.get("href")

                if href:
                    links.append(href)

            return PageData(
                url=str(response.url),
                title=title,
                text=text,
                links=links,
            )

        except httpx.HTTPStatusError as exc:
            logger.warning(
                "HTTP error while fetching %s: %s",
                url,
                exc,
            )
            return None

        except httpx.RequestError as exc:
            logger.warning(
                "Request error while fetching %s: %s",
                url,
                exc,
            )
            return None