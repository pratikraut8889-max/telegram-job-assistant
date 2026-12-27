from __future__ import annotations

import csv
from datetime import datetime, timezone
from types import SimpleNamespace

from app.db.csv_store import JobCsvStore


def make_job(**overrides):
    values = {
        "id": 1,
        "job_id": "stable-job-hash",
        "company_name": "Example Ltd",
        "role": "Python Developer",
        "required_skills": "Python, SQL",
        "experience_level": "Junior",
        "application_email": None,
        "application_url": "https://example.com/careers",
        "company_domain": "example.com",
        "source_channel": "test_channel",
        "source_message_id": "123",
        "source_text": "Hiring Python Developer",
        "status": "pending",
        "created_at": datetime.now(timezone.utc),
        "updated_at": datetime.now(timezone.utc),
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_upsert_creates_and_updates_single_job_row(tmp_path):
    path = tmp_path / "jobs.csv"
    store = JobCsvStore(path)

    store.upsert(make_job())
    store.upsert(make_job(application_email="careers@example.com", status="enriched"))

    with path.open("r", newline="", encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle))

    assert len(rows) == 1
    assert rows[0]["job_id"] == "stable-job-hash"
    assert rows[0]["application_email"] == "careers@example.com"
    assert rows[0]["status"] == "enriched"


def test_rebuild_replaces_stale_csv_contents(tmp_path):
    path = tmp_path / "jobs.csv"
    store = JobCsvStore(path)
    store.upsert(make_job(job_id="stale"))
    store.rebuild([make_job(job_id="current")])

    with path.open("r", newline="", encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle))

    assert [row["job_id"] for row in rows] == ["current"]
