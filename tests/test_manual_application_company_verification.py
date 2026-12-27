from pathlib import Path
from types import SimpleNamespace

from app.services.manual_application_service import ManualApplicationService


class FakeJobs:
    def get_by_id(self, job_id):
        return SimpleNamespace(
            id=job_id,
            company_name=None,
            recruiter_company_candidate="Delphic Global",
            role="AI/ML + Python Engineer",
        )


def test_send_requires_user_confirmed_company_name():
    service = ManualApplicationService()
    service.job_repository = FakeJobs()

    result = service.send_now(
        job_id=24,
        recipient_email="sarthak.solanki@delphic.in",
        subject="Application for AI/ML + Python Engineer",
        body="Dear Hiring Team,",
        resume_path=Path("resume.pdf"),
    )

    assert result.status == "rejected"
    assert "Confirm the employer name" in result.message
