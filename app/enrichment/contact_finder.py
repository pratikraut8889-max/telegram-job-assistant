from __future__ import annotations

import re

EMAIL_RE = re.compile(
    r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b",
    re.IGNORECASE,
)

PREFERRED_PREFIXES = (
    "careers@",
    "career@",
    "recruiting@",
    "recruitment@",
    "jobs@",
    "hr@",
    "talent@",
)


def extract_emails(text: str) -> list[str]:
    """Extract unique email addresses from text."""

    emails = {
        email.lower()
        for email in EMAIL_RE.findall(text or "")
    }

    return sorted(emails)


def choose_best_email(emails: list[str]) -> str | None:
    """Choose the most application-relevant email."""

    if not emails:
        return None

    normalized = [email.lower().strip() for email in emails]

    for prefix in PREFERRED_PREFIXES:
        for email in normalized:
            if email.startswith(prefix):
                return email

    return normalized[0]