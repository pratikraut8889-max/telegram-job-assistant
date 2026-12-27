from app.enrichment.recruiter_lookup import RecruiterLookup
from app.enrichment.search import SearchResult
from app.enrichment.service import _company_candidate_from_homepage


def test_recruiter_lookup_parses_company_from_linkedin_title():
    def searcher(query, limit=10):
        assert '"sarthak.solanki@delphic.in"' in query
        return [
            SearchResult(
                title="Sarthak Solanki - Delphic Global | LinkedIn",
                url="https://in.linkedin.com/in/sarthak-solanki-38ba97171",
                snippet="Sarthak Solanki · Delphic Global · Ahmedabad",
            )
        ]

    result = RecruiterLookup(searcher=searcher).find("sarthak.solanki@delphic.in")

    assert result.recruiter_name == "Sarthak Solanki"
    assert result.company_candidate == "Delphic Global"
    assert result.linkedin_url == "https://www.linkedin.com/in/sarthak-solanki-38ba97171"


def test_homepage_title_provides_company_candidate_from_corporate_domain():
    assert _company_candidate_from_homepage(
        "Delphic Global | IT Development and Outsourcing",
        "delphic.in",
    ) == "Delphic Global"


def test_homepage_title_without_domain_brand_does_not_guess_company():
    assert _company_candidate_from_homepage(
        "Welcome | Careers",
        "delphic.in",
    ) is None
