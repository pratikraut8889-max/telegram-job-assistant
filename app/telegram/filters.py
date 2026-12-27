# app/telegram/filters.py

from __future__ import annotations

import re


JOB_KEYWORDS = {
    "hiring",
    "job",
    "vacancy",
    "opening",
    "position",
    "role",
    "recruiting",
    "recruitment",
    "developer",
    "engineer",
    "intern",
    "internship",
    "software",
    "python",
    "java",
    "javascript",
    "react",
    "backend",
    "frontend",
    "full stack",
    "fullstack",
    "devops",
    "data scientist",
    "data analyst",
    "machine learning",
    "ai engineer",
    "qa",
    "tester",
    "designer",
    "product manager",
}


SPAM_KEYWORDS = {
    "casino",
    "betting",
    "bitcoin giveaway",
    "crypto giveaway",
    "airdrop",
    "adult content",
    "xxx",
    "loan approved",
    "earn money fast",
    "double your money",
    "investment opportunity",
    "guaranteed profit",
}


def normalize_text(text: str) -> str:
    """Normalize whitespace and casing for classification."""

    return re.sub(r"\s+", " ", text or "").strip().lower()


def is_spam(text: str) -> bool:
    """Basic deterministic spam detection."""

    normalized = normalize_text(text)

    return any(
        keyword in normalized
        for keyword in SPAM_KEYWORDS
    )


def is_job_related(text: str) -> bool:
    """
    Determine whether a Telegram message looks like a job posting.

    This is intentionally permissive. The NLP module performs the
    authoritative extraction later.
    """

    normalized = normalize_text(text)

    matches = sum(
        1
        for keyword in JOB_KEYWORDS
        if keyword in normalized
    )

    return matches >= 1


def should_process_message(text: str) -> bool:
    """Final Telegram message filter."""

    if not text or not text.strip():
        return False

    if is_spam(text):
        return False

    return is_job_related(text)