from app.services.job_verification import (
    distinct_reviewed_families,
    evidence_key,
    is_http_url,
    parse_reviewed_evidence,
)


def test_evidence_key_is_stable_and_scoped_to_family():
    assert evidence_key("domain", "https://example.com") == evidence_key("domain", "https://example.com")
    assert evidence_key("domain", "https://example.com") != evidence_key("recruiter", "https://example.com")


def test_reviewed_evidence_parser_is_defensive():
    assert parse_reviewed_evidence('["a", "b"]') == {"a", "b"}
    assert parse_reviewed_evidence("not-json") == set()
    assert parse_reviewed_evidence('{"a": 1}') == set()


def test_two_pages_from_one_domain_are_not_independent_sources():
    items = [
        {"key": "home", "family": "company_domain"},
        {"key": "careers", "family": "company_domain"},
        {"key": "person", "family": "recruiter_profile"},
    ]
    assert distinct_reviewed_families(items, {"home", "careers", "person"}) == {
        "company_domain", "recruiter_profile",
    }


def test_url_validation_accepts_only_absolute_http_urls():
    assert is_http_url("https://example.com/jobs/1")
    assert is_http_url("http://example.com")
    assert not is_http_url("javascript:alert(1)")
    assert not is_http_url("/jobs/1")
    assert not is_http_url("https://")
