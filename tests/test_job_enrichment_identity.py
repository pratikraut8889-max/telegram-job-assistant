from __future__ import annotations

from types import SimpleNamespace

from app.enrichment.service import JobEnrichmentService


class FakeRepository:
    def __init__(self):
        self.updated = None
        self.failed = None

    def update(self, job_id, **fields):
        self.updated = (job_id, fields)
        return True

    def mark_failed(self, job_id, reason):
        self.failed = (job_id, reason)


class FakeScraper:
    def fetch(self, url):
        assert url == "https://delphic.in"
        return SimpleNamespace(
            url="https://www.delphic.in/",
            title="Delphic Global | IT Development and Outsourcing",
            text="",
            link_texts=[("Careers", "/careers")],
        )


class FakeRecruiterLookup:
    def __init__(self):
        self.requested_email = None

    def find(self, email):
        self.requested_email = email
        return SimpleNamespace(
            recruiter_name="Sarthak Solanki",
            linkedin_url="https://www.linkedin.com/in/sarthak-solanki-38ba97171",
            company_candidate="Delphic Global",
            source_url="https://in.linkedin.com/in/sarthak-solanki-38ba97171",
        )


class FakeCompanyLinkFinder:
    def __init__(self):
        self.call = None

    def find(self, **kwargs):
        self.call = kwargs
        return SimpleNamespace(
            company_website_url=kwargs.get("existing_website_url"),
            careers_url="https://www.delphic.in/careers",
            company_domain="delphic.in",
        )


class FakeWebVerifier:
    def verify(self, **kwargs):
        return SimpleNamespace(
            company_name="Delphic Global",
            employer_status="verified",
            employer_summary="Official company site matched the recruiter email domain.",
            employer_evidence=[{"label": "Company website", "url": "https://www.delphic.in/"}],
            vacancy_status="not_found",
            vacancy_url=None,
            vacancy_summary="No exact vacancy listing was found.",
            vacancy_evidence=[],
        )


def test_email_domain_and_recruiter_profile_resolve_company_candidate():
    repository = FakeRepository()
    service = JobEnrichmentService(repository)
    service.scraper = FakeScraper()
    service.recruiter_lookup = FakeRecruiterLookup()
    service.company_link_finder = FakeCompanyLinkFinder()
    service.verifier = FakeWebVerifier()

    job = SimpleNamespace(
        id=24,
        job_id="job-24",
        company_name=None,
        role="AI/ML + Python Engineer",
        application_email="sarthak.solanki@delphic.in",
        company_domain="delphic.in",
        application_url=None,
        company_website_url=None,
        careers_url=None,
        recruiter_name=None,
        recruiter_linkedin_url=None,
        recruiter_company_candidate=None,
        recruiter_profile_source_url=None,
        company_name_candidate=None,
        company_candidate_source=None,
        company_candidate_source_url=None,
    )

    assert service.enrich(job)
    assert service.recruiter_lookup.requested_email == "sarthak.solanki@delphic.in"

    fields = repository.updated[1]
    assert fields["company_name_candidate"] == "Delphic Global"
    assert fields["company_candidate_source"] == "company_domain_homepage"
    assert fields["recruiter_name"] == "Sarthak Solanki"
    assert fields["recruiter_linkedin_url"].endswith("sarthak-solanki-38ba97171")
    assert fields["company_website_url"] == "https://www.delphic.in/"
    assert fields["careers_url"] == "https://www.delphic.in/careers"
    assert fields["company_name"] == "Delphic Global"
    assert fields["employer_verification_status"] == "verified"
    assert "Official company site" in fields["employer_verification_summary"]
    assert fields["vacancy_verification_status"] == "not_found"
