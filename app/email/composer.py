from __future__ import annotations

import logging

from groq import Groq

from app.config import settings

logger = logging.getLogger(__name__)

EMAIL_SYSTEM_PROMPT = """
You write concise, honest, professional job application emails.

Rules:
- Address the company and role using the supplied facts.
- Be polite, direct, and natural.
- Mention the resume attachment.
- Use job skills only to explain why the role is relevant; do not claim
  the applicant possesses a skill, qualification, degree, experience,
  project, or achievement unless that applicant detail was supplied.
- Never invent the applicant's name, background, experience, or contact details.
- Do not say that the applicant has a particular number of years of experience.
- Keep the body under 160 words.
- Return only the email body, with no subject line or commentary.
"""


class EmailComposer:
    """Generate an editable application email draft using Groq."""

    def __init__(self) -> None:
        if not settings.groq_api_key:
            raise RuntimeError("GROQ_API_KEY is not configured.")
        self.client = Groq(api_key=settings.groq_api_key)

    def compose(
        self,
        company_name: str,
        role: str,
        skills: str | None = None,
        applicant_summary: str | None = None,
    ) -> str:
        prompt = f"""
Company: {company_name}
Role: {role}
Skills/requirements mentioned in the posting: {skills or "Not specified"}
Applicant facts explicitly provided: {applicant_summary or "None provided"}

Write an application email that does not claim any unprovided applicant fact.
If no applicant facts are provided, express interest in the position and refer
to the attached resume for review rather than claiming particular skills.
Return only the email body.
"""
        logger.info("Generating application email draft: company=%s role=%s", company_name, role)

        response = self.client.chat.completions.create(
            model=settings.groq_model,
            messages=[
                {"role": "system", "content": EMAIL_SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
            reasoning_effort="low",
            max_completion_tokens=1200,
            temperature=0.3,
        )

        content = (response.choices[0].message.content or "").strip()
        if not content:
            raise ValueError("Groq returned an empty email body. Please retry.")
        return content
