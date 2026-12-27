from __future__ import annotations

import csv
import logging
import os
import tempfile
from pathlib import Path
from threading import RLock
from typing import Iterable

from app.config import PROJECT_ROOT, settings

logger = logging.getLogger(__name__)

CSV_COLUMNS = [
    "id",
    "job_id",
    "company_name",
    "role",
    "required_skills",
    "experience_level",
    "application_email",
    "application_url",
    "company_domain",
    "company_website_url",
    "careers_url",
    "company_name_candidate",
    "company_candidate_source",
    "company_candidate_source_url",
    "recruiter_name",
    "recruiter_linkedin_url",
    "recruiter_company_candidate",
    "recruiter_profile_source_url",
    "employer_verification_status",
    "employer_evidence_reviewed",
    "employer_verification_evidence",
    "employer_verification_summary",
    "employer_verified_at",
    "vacancy_verification_status",
    "vacancy_verified_url",
    "vacancy_verification_evidence",
    "vacancy_verification_summary",
    "vacancy_verified_at",
    "source_channel",
    "source_message_id",
    "source_text",
    "status",
    "created_at",
    "updated_at",
]


class JobCsvStore:
    """Maintain a local, Excel-friendly CSV mirror of jobs in SQLite."""

    _lock = RLock()

    def __init__(self, path: Path | None = None) -> None:
        configured_path = Path(path or settings.jobs_csv_path)
        self.path = configured_path if configured_path.is_absolute() else PROJECT_ROOT / configured_path
        self.path.parent.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _to_row(job) -> dict[str, str]:
        status = getattr(job.status, "value", job.status)
        created_at = getattr(job, "created_at", None)
        updated_at = getattr(job, "updated_at", None)
        return {
            "id": str(job.id or ""),
            "job_id": str(job.job_id or ""),
            "company_name": job.company_name or "",
            "role": job.role or "",
            "required_skills": job.required_skills or "",
            "experience_level": job.experience_level or "",
            "application_email": job.application_email or "",
            "application_url": job.application_url or "",
            "company_domain": job.company_domain or "",
            "company_website_url": getattr(job, "company_website_url", None) or "",
            "careers_url": getattr(job, "careers_url", None) or "",
            "company_name_candidate": getattr(job, "company_name_candidate", None) or "",
            "company_candidate_source": getattr(job, "company_candidate_source", None) or "",
            "company_candidate_source_url": getattr(job, "company_candidate_source_url", None) or "",
            "recruiter_name": getattr(job, "recruiter_name", None) or "",
            "recruiter_linkedin_url": getattr(job, "recruiter_linkedin_url", None) or "",
            "recruiter_company_candidate": getattr(job, "recruiter_company_candidate", None) or "",
            "recruiter_profile_source_url": getattr(job, "recruiter_profile_source_url", None) or "",
            "employer_verification_status": getattr(job, "employer_verification_status", "unverified") or "unverified",
            "employer_evidence_reviewed": getattr(job, "employer_evidence_reviewed", "[]") or "[]",
            "employer_verification_evidence": getattr(job, "employer_verification_evidence", "[]") or "[]",
            "employer_verification_summary": getattr(job, "employer_verification_summary", None) or "",
            "employer_verified_at": getattr(job, "employer_verified_at", None).isoformat() if getattr(job, "employer_verified_at", None) else "",
            "vacancy_verification_status": getattr(job, "vacancy_verification_status", "unverified") or "unverified",
            "vacancy_verified_url": getattr(job, "vacancy_verified_url", None) or "",
            "vacancy_verification_evidence": getattr(job, "vacancy_verification_evidence", "[]") or "[]",
            "vacancy_verification_summary": getattr(job, "vacancy_verification_summary", None) or "",
            "vacancy_verified_at": getattr(job, "vacancy_verified_at", None).isoformat() if getattr(job, "vacancy_verified_at", None) else "",
            "source_channel": job.source_channel or "",
            "source_message_id": job.source_message_id or "",
            "source_text": job.source_text or "",
            "status": str(status or ""),
            "created_at": created_at.isoformat() if created_at else "",
            "updated_at": updated_at.isoformat() if updated_at else "",
        }

    def _read_rows(self) -> dict[str, dict[str, str]]:
        if not self.path.exists():
            return {}
        rows: dict[str, dict[str, str]] = {}
        with self.path.open("r", newline="", encoding="utf-8-sig") as handle:
            for row in csv.DictReader(handle):
                key = (row.get("job_id") or "").strip()
                if key:
                    rows[key] = {
                        column: row.get(column, "") or ""
                        for column in CSV_COLUMNS
                    }
        return rows

    def _write_rows(self, rows: Iterable[dict[str, str]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                newline="",
                encoding="utf-8-sig",
                dir=self.path.parent,
                prefix=f".{self.path.name}.",
                suffix=".tmp",
                delete=False,
            ) as handle:
                temporary_path = handle.name
                writer = csv.DictWriter(handle, fieldnames=CSV_COLUMNS, extrasaction="ignore")
                writer.writeheader()
                writer.writerows(rows)
            os.replace(temporary_path, self.path)
        finally:
            if temporary_path and os.path.exists(temporary_path):
                os.unlink(temporary_path)

    def upsert(self, job) -> None:
        row = self._to_row(job)
        if not row["job_id"]:
            raise ValueError("Cannot export a job without job_id")
        with self._lock:
            rows = self._read_rows()
            rows[row["job_id"]] = row
            ordered = sorted(
                rows.values(),
                key=lambda item: (item.get("created_at", ""), item.get("id", "")),
                reverse=True,
            )
            self._write_rows(ordered)

    def rebuild(self, jobs: Iterable) -> Path:
        rows = {
            row["job_id"]: row
            for row in (self._to_row(job) for job in jobs)
            if row["job_id"]
        }
        with self._lock:
            ordered = sorted(
                rows.values(),
                key=lambda item: (item.get("created_at", ""), item.get("id", "")),
                reverse=True,
            )
            self._write_rows(ordered)
        logger.info("Rebuilt jobs CSV: path=%s rows=%s", self.path, len(ordered))
        return self.path
