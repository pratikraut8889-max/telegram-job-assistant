from types import SimpleNamespace

from app.enrichment.search import SearchResult
from app.enrichment.verification import JobWebVerifier, parse_evidence_json


class FakeScraper:
    def __init__(self, pages):
        self.pages = pages
        self.requested = []

    def fetch(self, url):
        self.requested.append(url)
        return self.pages.get(url)


def page(url, title, text, links=None):
    return SimpleNamespace(url=url, title=title, text=text, link_texts=links or [])


def test_corporate_email_domain_and_fetched_company_site_verify_employer():
    scraper = FakeScraper({
        "https://delphic.in/": page(
            "https://www.delphic.in/",
            "Delphic Global | Software Development",
            "Delphic Global provides software development services.",
        ),
        "https://www.delphic.in/careers": page(
            "https://www.delphic.in/careers",
            "Careers at Delphic Global",
            "Join Delphic Global. Current openings.",
            [("Python AI/ML Engineer", "/careers/python-ai-ml-engineer")],
        ),
        "https://www.delphic.in/careers/python-ai-ml-engineer": page(
            "https://www.delphic.in/careers/python-ai-ml-engineer",
            "Python AI/ML Engineer",
            "Delphic Global is hiring a Python AI/ML Engineer.",
        ),
    })
    verifier = JobWebVerifier(scraper=scraper, searcher=lambda query, limit=8: [])
    result = verifier.verify(
        company_name="Delphic Global",
        role="AI/ML + Python Engineer",
        application_email="sarthak.solanki@delphic.in",
        company_domain="delphic.in",
        company_website_url="https://delphic.in/",
        careers_url="https://www.delphic.in/careers",
        application_url="https://www.delphic.in/careers/python-ai-ml-engineer",
    )
    assert result.employer_status == "verified"
    assert result.vacancy_status == "verified"
    assert result.vacancy_url.endswith("/python-ai-ml-engineer")
    assert any(item["verified"] for item in result.employer_evidence)
    assert any(item["verified"] for item in result.vacancy_evidence)


def test_search_snippet_without_fetchable_company_page_does_not_verify():
    scraper = FakeScraper({})
    verifier = JobWebVerifier(
        scraper=scraper,
        searcher=lambda query, limit=8: [
            SearchResult("Delphic Global official website", "https://delphic.example/", "Delphic Global official site")
        ],
    )
    result = verifier.verify(
        company_name="Delphic Global",
        role="AI/ML + Python Engineer",
    )
    assert result.employer_status == "needs_review"
    assert not any(item["verified"] for item in result.employer_evidence)
    assert result.vacancy_status == "not_found"


def test_matching_job_on_unconnected_ats_is_only_a_candidate():
    scraper = FakeScraper({
        "https://delphic.in/": page(
            "https://delphic.in/",
            "Delphic Global",
            "Delphic Global software services.",
        ),
        "https://jobs.example/apply/123": page(
            "https://jobs.example/apply/123",
            "Python AI/ML Engineer",
            "Delphic Global is hiring a Python AI/ML Engineer.",
        ),
    })
    verifier = JobWebVerifier(
        scraper=scraper,
        searcher=lambda query, limit=8: [
            SearchResult("Python AI/ML Engineer - Delphic Global", "https://jobs.example/apply/123", "Apply now")
        ],
    )
    result = verifier.verify(
        company_name="Delphic Global",
        role="AI/ML + Python Engineer",
        application_email="hr@delphic.in",
        company_domain="delphic.in",
        company_website_url="https://delphic.in/",
    )
    assert result.employer_status == "verified"
    assert result.vacancy_status == "candidate_found"
    assert result.vacancy_url == "https://jobs.example/apply/123"


def test_parse_evidence_json_is_defensive():
    assert parse_evidence_json('[{"url":"https://example.com"}]') == [{"url":"https://example.com"}]
    assert parse_evidence_json("not-json") == []
    assert parse_evidence_json('{"url":"https://example.com"}') == []
