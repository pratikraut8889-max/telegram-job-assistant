from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db import repository as repository_module
from app.db.models import Base, Job, JobStatus
from app.db.repository import JobRepository


class NoopCsvStore:
    def upsert(self, job):
        return None


def test_archive_hides_job_without_deleting_its_database_record(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(repository_module, "get_session", session_factory)

    repository = JobRepository()
    repository.csv_store = NoopCsvStore()
    created = repository.create(
        Job(
            job_id="archive-test-id",
            company_name="Example Co",
            role="Junior Python Developer",
            status=JobStatus.PENDING,
        )
    )

    archived = repository.archive(created.id)
    persisted = repository.get_by_id(created.id)

    assert archived is not None
    assert archived.status == JobStatus.ARCHIVED
    assert persisted is not None
    assert persisted.status == JobStatus.ARCHIVED

    restored = repository.restore(created.id)
    assert restored is not None
    assert restored.status == JobStatus.PENDING
