from app.enrichment.recruiter_lookup import RecruiterLookup
from app.enrichment.search import SearchResult


def test_recruiter_lookup_finds_public_profile_and_employer_candidate():
    def searcher(query, limit=10):
        assert '"hr@examplecorp.com"' in query
        return [SearchResult(
            "Asha Sharma - Talent Acquisition at ExampleCorp | LinkedIn",
            "https://www.linkedin.com/in/asha-sharma-123/",
            "Recruiter at ExampleCorp. hr@examplecorp.com",
        )]
    result = RecruiterLookup(searcher=searcher).find("hr@examplecorp.com")
    assert result.linkedin_url == "https://www.linkedin.com/in/asha-sharma-123"
    assert result.recruiter_name == "Asha Sharma"
    assert result.company_candidate == "ExampleCorp"
    assert result.source_url.startswith("https://")


def test_recruiter_lookup_rejects_company_pages_and_invalid_email():
    def searcher(query, limit=10):
        return [SearchResult("ExampleCorp | LinkedIn", "https://www.linkedin.com/company/examplecorp/")]
    lookup = RecruiterLookup(searcher=searcher)
    assert lookup.find("not-an-email").linkedin_url is None
    assert lookup.find("hr@example.com").linkedin_url is None
