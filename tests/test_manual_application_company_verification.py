from pathlib import Path
from types import SimpleNamespace

from app.services.manual_application_service import ManualApplicationService


class FakeJobs:
    def __init__(self, company_name, verification_status):
        self.company_name = company_name
        self.verification_status = verification_status

    def get_by_id(self, job_id):
        return SimpleNamespace(
            id=job_id,
            company_name=self.company_name,
            employer_verification_status=self.verification_status,
            recruiter_company_candidate="Delphic Global",
            role="AI/ML + Python Engineer",
        )


def make_service(company, status):
    service = ManualApplicationService()
    service.job_repository = FakeJobs(company, status)
    return service


def send(service, resume):
    return service.send_now(
        job_id=24,
        recipient_email="sarthak.solanki@delphic.in",
        subject="Application for AI/ML + Python Engineer",
        body="Dear Hiring Team,",
        resume_path=resume,
    )


def test_candidate_company_is_not_enough_to_send():
    result = send(make_service("Delphic Global", "candidate_found"), Path("resume.pdf"))
    assert result.status == "rejected"
    assert "not verified automatically" in result.message.lower()


def test_needs_review_company_is_not_enough_to_send():
    result = send(make_service("Delphic Global", "needs_review"), Path("resume.pdf"))
    assert result.status == "rejected"
    assert "web evidence" in result.message.lower()


def test_automatically_verified_employer_passes_identity_gate():
    result = send(make_service("Delphic Global", "verified"), Path("missing-resume.pdf"))
    assert result.status == "rejected"
    assert "Resume not found" in result.message


def test_legacy_user_confirmed_records_remain_compatible():
    result = send(make_service("Delphic Global", "user_confirmed"), Path("missing-resume.pdf"))
    assert result.status == "rejected"
    assert "Resume not found" in result.message
