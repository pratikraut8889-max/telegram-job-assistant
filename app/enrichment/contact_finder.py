from __future__ import annotations

import re

EMAIL_RE = re.compile(
    r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b",
    re.IGNORECASE,
)

# Only address formats that clearly indicate a recruiting/careers inbox.
# Generic sales, support, info, or arbitrary personal emails are not used
# as automatic application recipients.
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
    """Extract unique email addresses from visible page text."""
    return sorted({email.lower() for email in EMAIL_RE.findall(text or "")})


def choose_best_email(emails: list[str]) -> str | None:
    """Return a clearly recruiting-related address; never guess a generic contact."""
    normalized = sorted({email.lower().strip() for email in emails if email.strip()})
    for prefix in PREFERRED_PREFIXES:
        for email in normalized:
            if email.startswith(prefix):
                return email
    return None
