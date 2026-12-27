from __future__ import annotations

from app.enrichment import scraper as scraper_module
from app.enrichment.scraper import WebScraper
from app.enrichment.url_safety import UnsafeURL


class FakeRedirectResponse:
    status_code = 302
    headers = {"location": "http://127.0.0.1/internal"}

    def close(self):
        return None


class FakeHTTPClient:
    def __init__(self):
        self.requested = []

    def get(self, url):
        self.requested.append(url)
        return FakeRedirectResponse()


def test_scraper_validates_redirect_before_following_it(monkeypatch):
    checked = []

    def validate(url):
        checked.append(url)
        if "127.0.0.1" in url:
            raise UnsafeURL("private destination")

    monkeypatch.setattr(scraper_module, "validate_public_http_url", validate)

    scraper = WebScraper()
    fake_client = FakeHTTPClient()
    scraper.client = fake_client

    assert scraper.fetch("https://example.com/") is None
    assert fake_client.requested == ["https://example.com/"]
    assert checked == ["https://example.com/", "http://127.0.0.1/internal"]
