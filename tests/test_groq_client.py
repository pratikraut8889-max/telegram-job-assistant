from __future__ import annotations

from types import SimpleNamespace

from app.config import Settings
from app.nlp.providers.groq_client import GroqClientPool


class FakeRawResponse:
    def __init__(self, payload=None, headers=None):
        self.headers = headers or {}
        self._payload = payload or SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="ok"))]
        )

    def parse(self):
        return self._payload


class FakeApiError(Exception):
    def __init__(self, status_code: int, headers=None, message: str = "request failed"):
        super().__init__(message)
        self.status_code = status_code
        self.response = SimpleNamespace(headers=headers or {})


class FakeCompletions:
    def __init__(self, key: str, outcomes: dict, calls: list):
        self.api_key = key
        self.outcomes = outcomes
        self.calls = calls
        self.with_raw_response = self

    def create(self, **kwargs):
        model = kwargs["model"]
        self.calls.append((self.api_key, model))
        outcome = self.outcomes[(self.api_key, model)].pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class FakeGroqClient:
    def __init__(self, api_key: str, outcomes: dict, calls: list, **kwargs):
        self.chat = SimpleNamespace(
            completions=FakeCompletions(api_key, outcomes, calls)
        )


def test_settings_accept_comma_separated_groq_keys_and_models():
    configured = Settings(
        _env_file=None,
        groq_api_key="key-one, key-two",
        groq_api_keys="key-three",
        groq_model="model-one",
        groq_fallback_models="model-two, model-three",
    )

    assert configured.groq_api_key_list == ["key-three", "key-one", "key-two"]
    assert configured.groq_model_list == ["model-one", "model-two", "model-three"]


def test_rate_limited_key_fails_over_to_next_key_and_reads_quota_headers():
    calls = []
    outcomes = {
        ("key-one", "model-one"): [
            FakeApiError(
                429,
                {"retry-after": "1", "x-ratelimit-remaining-requests": "0"},
                "rate limit",
            )
        ],
        ("key-two", "model-one"): [
            FakeRawResponse(
                headers={
                    "x-ratelimit-limit-requests": "100",
                    "x-ratelimit-remaining-requests": "80",
                    "x-ratelimit-limit-tokens": "10000",
                    "x-ratelimit-remaining-tokens": "9000",
                    "x-ratelimit-reset-requests": "1m",
                }
            )
        ],
    }

    def factory(api_key, **kwargs):
        return FakeGroqClient(api_key, outcomes, calls, **kwargs)

    pool = GroqClientPool(
        api_keys=["key-one", "key-two"],
        models=["model-one"],
        client_factory=factory,
    )

    result = pool.create_chat_completion(messages=[])

    assert result.choices[0].message.content == "ok"
    assert calls == [("key-one", "model-one"), ("key-two", "model-one")]
    snapshot = pool._quota[("key-two", "model-one")]
    assert snapshot.remaining_requests == 80
    assert snapshot.remaining_tokens == 9000


def test_unavailable_model_falls_back_to_next_model():
    calls = []
    outcomes = {
        ("key-one", "model-one"): [FakeApiError(404, message="model not found")],
        ("key-one", "model-two"): [FakeRawResponse()],
    }

    def factory(api_key, **kwargs):
        return FakeGroqClient(api_key, outcomes, calls, **kwargs)

    pool = GroqClientPool(
        api_keys=["key-one"],
        models=["model-one", "model-two"],
        client_factory=factory,
    )

    result = pool.create_chat_completion(messages=[])

    assert result.choices[0].message.content == "ok"
    assert calls == [("key-one", "model-one"), ("key-one", "model-two")]


def test_unavailable_model_is_skipped_for_remaining_keys():
    calls = []
    outcomes = {
        ("key-one", "model-one"): [FakeApiError(404, message="model not found")],
        ("key-two", "model-one"): [FakeRawResponse()],
        ("key-one", "model-two"): [FakeRawResponse()],
    }

    def factory(api_key, **kwargs):
        return FakeGroqClient(api_key, outcomes, calls, **kwargs)

    pool = GroqClientPool(
        api_keys=["key-one", "key-two"],
        models=["model-one", "model-two"],
        client_factory=factory,
    )

    result = pool.create_chat_completion(messages=[])

    assert result.choices[0].message.content == "ok"
    assert calls == [("key-one", "model-one"), ("key-one", "model-two")]


def test_groq_extraction_schema_requires_all_fields_and_rejects_extras():
    from app.nlp.schemas import groq_extracted_job_json_schema

    schema = groq_extracted_job_json_schema()
    properties = schema["properties"]

    assert schema["type"] == "object"
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == set(properties)
    assert properties["job_title"]["anyOf"] == [
        {"type": "string"},
        {"type": "null"},
    ]
    assert properties["required_skills"] == {
        "type": "array",
        "items": {"type": "string"},
    }


def test_extracted_job_still_validates_confidence_after_structured_output():
    import pytest
    from pydantic import ValidationError

    from app.nlp.schemas import ExtractedJob

    valid = ExtractedJob.model_validate({
        "job_title": "Python Developer",
        "company_name": "Example Ltd",
        "required_skills": ["Python"],
        "experience_level": None,
        "application_url": None,
        "application_email": None,
        "company_domain": None,
        "is_job": True,
        "confidence": 0.9,
    })
    assert valid.job_title == "Python Developer"

    with pytest.raises(ValidationError):
        ExtractedJob.model_validate({
            "job_title": None,
            "company_name": None,
            "required_skills": [],
            "experience_level": None,
            "application_url": None,
            "application_email": None,
            "company_domain": None,
            "is_job": False,
            "confidence": 1.5,
        })
