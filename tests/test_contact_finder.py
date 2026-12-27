from app.enrichment.contact_finder import choose_best_email


def test_only_recruiting_addresses_are_selected():
    emails = [
        "info@example.com",
        "support@example.com",
        "talent@example.com",
        "person@example.com",
    ]
    assert choose_best_email(emails) == "talent@example.com"


def test_generic_contact_does_not_become_recruiter():
    assert choose_best_email(["info@example.com", "support@example.com"]) is None
