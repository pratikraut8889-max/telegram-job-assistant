from app.email.composer import EMAIL_SYSTEM_PROMPT, EmailComposer


class FakeResponse:
    class choices:
        class message:
            content = "Dear Hiring Team,\n\nI am interested in the Python Developer opportunity.\n\nPlease find my resume attached.\n\nKind regards,\n[Your Name]"


class FakePool:
    def __init__(self):
        self.messages = None

    def create_chat_completion(self, **kwargs):
        self.messages = kwargs["messages"]
        return FakeResponse()


def test_email_prompt_has_professional_structure_and_never_invents_facts(monkeypatch):
    import app.email.composer as module
    pool = FakePool()
    monkeypatch.setattr(module, "groq_client_pool", pool)
    draft = EmailComposer().compose(None, "Python Developer")
    assert "Dear Hiring Team" in EMAIL_SYSTEM_PROMPT
    assert "Kind regards" in EMAIL_SYSTEM_PROMPT
    assert "Never invent" in EMAIL_SYSTEM_PROMPT
    assert "Unknown — do not guess" in pool.messages[1]["content"]
    assert "[Your Name]" in pool.messages[1]["content"]
    assert "\n\n" in draft
