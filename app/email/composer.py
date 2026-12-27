from __future__ import annotations

import logging

from groq import Groq

from app.config import settings

logger = logging.getLogger(__name__)


EMAIL_SYSTEM_PROMPT = """
You write concise professional job application emails.

The applicant is applying directly for the supplied role.

Requirements:

- Be polite and professional.
- Mention the exact job title.
- Mention the company.
- Mention 1-3 relevant skills from the job posting.
- Say that the resume is attached.
- Do not invent experience, qualifications, employers,
  projects, or achievements.
- Do not claim that the applicant saw the job on a particular
  website unless that information is supplied.
- Keep the email below 180 words.
- Return only the final email body.
- Do not return analysis or reasoning.
"""


class EmailComposer:
    """Generate targeted application email bodies using Groq."""

    def __init__(self) -> None:
        self.client = Groq(
            api_key=settings.groq_api_key,
        )

    def compose(
        self,
        company_name: str,
        role: str,
        skills: str | None,
    ) -> str:

        prompt = f"""
Company: {company_name}
Role: {role}
Relevant skills from job posting: {skills or "Not specified"}

Write the final application email now.

Return ONLY the email body.
"""

        logger.info(
            "Generating email: company=%s role=%s",
            company_name,
            role,
        )

        response = self.client.chat.completions.create(
            model=settings.groq_model,
            messages=[
                {
                    "role": "system",
                    "content": EMAIL_SYSTEM_PROMPT,
                },
                {
                    "role": "user",
                    "content": prompt,
                },
            ],
            reasoning_effort="low",
            max_completion_tokens=1200,
            temperature=0.3,
        )

        message = response.choices[0].message
        content = (message.content or "").strip()

        if not content:
            logger.warning(
                "Groq returned empty email content. "
                "Trying fallback generation."
            )

            fallback_response = (
                self.client.chat.completions.create(
                    model=settings.groq_model,
                    messages=[
                        {
                            "role": "system",
                            "content": EMAIL_SYSTEM_PROMPT,
                        },
                        {
                            "role": "user",
                            "content": (
                                f"Write ONLY a final job application "
                                f"email for {role} at {company_name}. "
                                f"Relevant skills: "
                                f"{skills or 'not specified'}."
                            ),
                        },
                    ],
                    reasoning_effort="low",
                    max_completion_tokens=1200,
                    temperature=0.2,
                )
            )

            content = (
                fallback_response.choices[0]
                .message.content
                or ""
            ).strip()

        if not content:
            raise ValueError(
                "Groq returned an empty email body after retry"
            )

        logger.info(
            "Email generated successfully: company=%s role=%s",
            company_name,
            role,
        )

        return content