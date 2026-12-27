from __future__ import annotations

import logging

from app.nlp.providers.groq_client import groq_client_pool

logger = logging.getLogger(__name__)

EMAIL_SYSTEM_PROMPT = """
You are an experienced professional career communications writer.

Write a polished job-application email using only the verified facts supplied.
Required structure:
1. Use the verified recruiter name only when one has been confirmed; otherwise
   write "Dear Hiring Team,".
2. State the exact role and verified company. If the company is unknown, refer to
   "the [role] opportunity" without guessing an employer.
3. Connect the candidate to the opportunity using only approved applicant facts.
4. Ask the recipient to consider the application.
5. Mention the attached resume naturally.
6. Close with "Kind regards," and the verified applicant name or "[Your Name]".

Use 3–5 short paragraphs with blank lines. Be concise, warm, confident and natural.
Do not use a dense paragraph, bullets, emojis, clichés, fake enthusiasm, or filler.
Never claim the applicant has any skill, qualification, degree, experience, project,
or achievement unless explicitly provided in approved applicant facts. Job-post
requirements are not evidence of applicant skills. Never invent any names.
Return only the email body, no subject line or commentary.
"""


class EmailComposer:
    """Generate a polished email; use a deterministic safe template without profile facts."""

    @staticmethod
    def _safe_template(
        company_name: str | None,
        role: str,
        recruiter_name: str | None,
        applicant_name: str | None,
    ) -> str:
        greeting = f"Dear {recruiter_name.strip()}," if recruiter_name else "Dear Hiring Team,"
        if company_name:
            opening = f"I am applying for the {role} position at {company_name}."
        else:
            opening = f"I am applying for the {role} opportunity."

        return (
            f"{greeting}\n\n"
            f"{opening}\n\n"
            "I am interested in this opportunity and would appreciate your consideration. "
            "Please find my resume attached for your review.\n\n"
            "I would be glad to provide any further information needed or discuss my application.\n\n"
            "Kind regards,\n"
            f"{applicant_name.strip() if applicant_name else '[Your Name]'}"
        )

    def compose(
        self,
        company_name: str | None,
        role: str,
        skills: str | None = None,
        applicant_summary: str | None = None,
        recruiter_name: str | None = None,
        applicant_name: str | None = None,
    ) -> str:
        # Without a reviewed candidate profile, do not ask an LLM to infer
        # applicant experience from job requirements or make up a "strong foundation".
        if not applicant_summary or not applicant_summary.strip():
            return self._safe_template(
                company_name=company_name,
                role=role,
                recruiter_name=recruiter_name,
                applicant_name=applicant_name,
            )

        prompt = f"""
Verified company name: {company_name or "Unknown — do not guess"}
Verified recruiter name: {recruiter_name or "Unknown — use Dear Hiring Team"}
Job title: {role}
Job requirements (not applicant qualifications): {skills or "Not specified"}
Approved applicant facts (the only facts you may claim): {applicant_summary}
Verified applicant name: {applicant_name or "Not provided — sign as [Your Name]"}

Use the approved applicant facts to write a concise, specific email. Do not infer
qualifications from the job requirements. Return only the email body.
"""
        logger.info("Generating application email draft with approved profile facts: company=%s role=%s", company_name, role)
        response = groq_client_pool.create_chat_completion(
            messages=[
                {"role": "system", "content": EMAIL_SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
            reasoning_effort="low",
            max_completion_tokens=1200,
            temperature=0.2,
        )
        content = (response.choices[0].message.content or "").strip()
        if not content:
            raise ValueError("Groq returned an empty email body. Please retry.")
        return content
