from app.email.composer import EMAIL_SYSTEM_PROMPT, EmailComposer


def test_email_without_candidate_profile_uses_safe_professional_template(monkeypatch):
    import app.email.composer as module

    def fail_if_called(**kwargs):
        raise AssertionError("LLM must not invent candidate facts when no profile was supplied")

    monkeypatch.setattr(module, "groq_client_pool", type("Pool", (), {"create_chat_completion": fail_if_called})())
    draft = EmailComposer().compose(None, "AI/ML + Python Engineer")

    assert draft.startswith("Dear Hiring Team,\n\n")
    assert "AI/ML + Python Engineer" in draft
    assert "attached for your review" in draft
    assert "Kind regards,\n[Your Name]" in draft
    assert "strong programming foundation" not in draft.lower()
    assert "\n\n" in draft


def test_email_template_uses_confirmed_company_and_never_invents_applicant_facts():
    draft = EmailComposer().compose("Delphic Global", "AI/ML + Python Engineer")
    assert "at Delphic Global" in draft
    assert "Dear Hiring Team," in draft
    assert "[Your Name]" in draft
    assert "Python" not in draft.split("\n\n")[2]


def test_llm_prompt_blocks_unverified_candidate_claims():
    assert "Never claim" in EMAIL_SYSTEM_PROMPT
    assert "Job-post requirements are not evidence" in EMAIL_SYSTEM_PROMPT
