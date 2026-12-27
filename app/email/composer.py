from __future__ import annotations

import logging

from app.nlp.providers.groq_client import groq_client_pool

logger = logging.getLogger(__name__)

EMAIL_SYSTEM_PROMPT = """
You are an experienced professional career communications writer. Write a polished,
specific, natural job-application email that a real candidate can send to a recruiter.

Required structure:
1. Professional greeting: use the supplied verified recruiter name; otherwise use
   "Dear Hiring Team,". Never invent a person's name.
2. State the exact role and company in the opening. If company is unknown, refer to
   "the [role] opportunity" without guessing a company.
3. Explain interest and, only when supplied, one or two qualifications backed by
   explicit applicant facts.
4. Include a clear call to action asking the recipient to consider the application.
5. Mention the attached resume naturally.
6. Close with "Kind regards," and a verified applicant name or "[Your Name]".

Style: 90–150 words, 3–5 short paragraphs separated by blank lines. Confident,
warm, respectful, direct, and human. Avoid stiff generic filler, a single dense
paragraph, bullets, emojis, clichés, exaggerated claims, or repeated thanks.
Never claim a skill, degree, experience, project, achievement, or qualification
unless explicitly present in applicant facts. Job requirements are not proof the
applicant has those skills. Never invent applicant name, recruiter name, company,
experience, or contact details. Return only the email body, no subject or commentary.
"""

class EmailComposer:
    """Generate a polished, editable application email draft using the shared Groq pool."""

    def compose(self, company_name: str | None, role: str, skills: str | None = None,
                applicant_summary: str | None = None, recruiter_name: str | None = None,
                applicant_name: str | None = None) -> str:
        prompt = f"""
Verified company name: {company_name or "Unknown — do not guess"}
Verified recruiter name: {recruiter_name or "Unknown — use Dear Hiring Team"}
Job title: {role}
Job requirements (not applicant qualifications): {skills or "Not specified"}
Approved applicant facts: {applicant_summary or "None provided"}
Verified applicant name: {applicant_name or "Not provided — sign as [Your Name]"}

Write the email using the required structure. If applicant facts are absent, express
interest without pretending to know the candidate's background and refer to the
attached resume. Return only the email body.
"""
        logger.info("Generating application email draft: company=%s role=%s", company_name, role)
        response = groq_client_pool.create_chat_completion(
            messages=[{"role":"system","content":EMAIL_SYSTEM_PROMPT},{"role":"user","content":prompt}],
            reasoning_effort="low", max_completion_tokens=1200, temperature=0.3,
        )
        content=(response.choices[0].message.content or "").strip()
        if not content:
            raise ValueError("Groq returned an empty email body. Please retry.")
        return content
