# Project structure

- app/main.py — starts the Telegram ingestion listener only.
- app/config.py — reads local configuration from .env.
- app/telegram/ — Telethon client, 48-hour backfill, live channel listener.
- app/nlp/ — Groq parsing and job-post schema.
- app/db/ — SQLAlchemy models/repositories and the SQLite-to-CSV mirror.
- app/enrichment/ — on-demand enrichment of a selected job's official pages.
- app/email/ — Groq draft generation and SMTP sender; scheduler is disabled.
- app/services/manual_application_service.py — explicit per-job email action.
- app/dashboard.py — Streamlit job inbox, source-post preview, resume upload,
  editable email preview, manual send, CSV export, history, and logs.
- data/ — local-only database, jobs.csv, Telegram session, and PDF resume.
- logs/ — local-only application logs.
- tests/ — automated tests.

SQLite is the source of truth. jobs.csv is a local mirror and export.
