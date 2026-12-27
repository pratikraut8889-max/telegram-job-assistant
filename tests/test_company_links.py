from __future__ import annotations

from types import SimpleNamespace

from app.enrichment.company_links import OfficialCompanyLinkFinder
from app.enrichment.search import SearchResult


class FakeScraper:
    def __init__(self, page=None):
        self.page = page
        self.requested = []

    def fetch(self, url):
        self.requested.append(url)
        return self.page


def test_finds_company_careers_link_on_company_domain():
    page = SimpleNamespace(
        url="https://examplecorp.com/",
        link_texts=[
            ("About us", "/about"),
            ("Careers", "/careers"),
        ],
    )
    scraper = FakeScraper(page)
    searches = []

    def searcher(query, limit=10):
        searches.append(query)
        return [
            SearchResult(
                title="ExampleCorp Official Careers",
                url="https://examplecorp.com/careers",
                snippet="Explore jobs at ExampleCorp",
            )
        ]

    result = OfficialCompanyLinkFinder(scraper=scraper, searcher=searcher).find(
        "ExampleCorp"
    )

    assert result.company_website_url == "https://examplecorp.com/"
    assert result.careers_url == "https://examplecorp.com/careers"
    assert result.company_domain == "examplecorp.com"
    assert len(searches) == 1


def test_ignores_job_board_as_official_company_site():
    scraper = FakeScraper(None)

    def searcher(query, limit=10):
        return [
            SearchResult(
                title="ExampleCorp jobs on LinkedIn",
                url="https://www.linkedin.com/jobs/examplecorp",
                snippet="ExampleCorp hiring",
            )
        ]

    result = OfficialCompanyLinkFinder(scraper=scraper, searcher=searcher).find(
        "ExampleCorp"
    )

    assert result.company_website_url is None
    assert result.careers_url is None


def test_known_company_domain_does_not_accept_external_ats_link():
    page = SimpleNamespace(url="https://examplecorp.com/", link_texts=[
        ("Careers", "https://jobs.other-host.com/examplecorp")
    ])
    scraper = FakeScraper(page)

    def searcher(query, limit=10):
        raise AssertionError("Known domain does not require a search request")

    result = OfficialCompanyLinkFinder(scraper=scraper, searcher=searcher).find(
        "ExampleCorp",
        known_domain="examplecorp.com",
    )

    assert result.company_website_url == "https://examplecorp.com/"
    assert result.careers_url is None


def test_existing_company_website_supplies_domain_when_domain_field_is_empty():
    page = SimpleNamespace(url="https://examplecorp.com/", link_texts=[
        ("Careers", "/careers"),
    ])
    scraper = FakeScraper(page)

    def searcher(query, limit=10):
        raise AssertionError("An existing company URL should avoid broad search")

    result = OfficialCompanyLinkFinder(scraper=scraper, searcher=searcher).find(
        "ExampleCorp",
        existing_website_url="https://examplecorp.com/",
    )

    assert result.company_domain == "examplecorp.com"
    assert result.careers_url == "https://examplecorp.com/careers"


def test_homepage_with_careers_in_title_is_not_mislabelled_as_careers_portal():
    page = SimpleNamespace(url="https://examplecorp.com/", link_texts=[])
    scraper = FakeScraper(page)

    def searcher(query, limit=10):
        return [
            SearchResult(
                title="ExampleCorp Careers and Jobs",
                url="https://examplecorp.com/",
                snippet="Join ExampleCorp",
            )
        ]

    result = OfficialCompanyLinkFinder(scraper=scraper, searcher=searcher).find(
        "ExampleCorp"
    )

    assert result.company_website_url == "https://examplecorp.com/"
    assert result.careers_url is None
