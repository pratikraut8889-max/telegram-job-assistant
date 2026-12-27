# Telegram Job Assistant — Production Readiness Plan

**Purpose:** Turn the current Telegram job-posting parser into a dependable personal job-discovery and application assistant. The product should reduce missed opportunities, prioritize jobs that match the candidate, find trustworthy application destinations, and keep every application under the user's control.

**Approach:** Improve the existing Python + Telethon + Groq + Pydantic + SQLAlchemy + SQLite + Streamlit stack. Do not introduce distributed infrastructure until real load or multi-user requirements justify it.

## Product outcomes

1. Capture every available post from configured Telegram channels and recover after downtime without silently losing work.
2. Extract accurate, validated job details and distinguish repeated advertisements from genuinely different vacancies.
3. Prioritize opportunities using a reviewed candidate profile and explainable match scores.
4. Find the company's official website, careers page, and exact vacancy/ATS destination when the post lacks application details.
5. Help prepare applications while requiring explicit user review and approval for every email or external submission.
6. Operate safely with backups, monitoring, recoverable failures, reproducible dependencies, and security controls.

## Current baseline

The repository already has Telegram ingestion, 48-hour backfill, Groq extraction with multiple-key/model fallback, SQLite persistence, CSV mirroring, Streamlit review, selected-job enrichment, official company/careers link discovery, archive/restore, and manually approved email sending. Email dry-run remains enabled by default.

The current CI runs Python compilation and pytest. At the time this plan was added, the latest successful run reported 18 passing tests. This is a useful baseline, not a production-readiness claim.

## Priority roadmap

### Stage 0 — Repository and credential security

- [ ] Make the repository private until historical data exposure is resolved.
- [ ] Remove resume PDFs and database backups from all Git history, not merely from the latest branch tree; use a coordinated history rewrite and force-push.
- [ ] Rotate any credentials that may ever have been committed.
- [ ] Verify .env, Telegram session files, database files, CSV exports, resumes, and logs are excluded from Git.
- [ ] Add a secret-scanning check to CI and document safe local backups.

**Release gate:** No private resume, database backup, Telegram session, or credential is reachable in repository history or public artifacts.

### Stage 1 — Durable Telegram collection and recovery

**Implementation status:** Initial durable collector and retry queue are implemented. Release gates below remain open until the integration/failure scenarios have been run against Telegram and Groq.

- [x] Persist each original Telegram message to SQLite before calling Groq.
- [x] Enforce message-level idempotency using normalized channel identity + Telegram message ID.
- [x] Add a durable processing queue with pending, processing, retry, processed, ignored, and dead-letter states.
- [x] Track attempts, next retry time, last error, and processed time.
- [x] Recover in-flight work after a process crash by making interrupted processing records retryable.
- [x] Maintain a per-channel last-completed-scan message ID. Commit the checkpoint only after the entire channel scan completes successfully.
- [x] On later runs, resume with Telethon history reads newer than the checkpoint; retain a configurable initial backfill window (48 hours by default).
- [x] Retry a channel scan after Telegram FloodWait, without advancing the checkpoint on an interrupted scan.
- [x] Register event handlers before calling Telethon catch-up so missed updates can be captured.
- [x] Add a bounded queue worker, retry backoff, flood-wait handling, and operational logs.
- [x] Expose queue counts, dead-letter details, and a manual retry control in the dashboard.
- [x] Keep the original text, channel, message ID, message timestamp, and a Telegram source link for public channels.

**Release gates:**
- Stop the app during backfill, restart it, and confirm the scan resumes without missing captured messages.
- Simulate Groq 429/network failure; confirm the original message remains stored and is retried.
- Replay the same channel/message update several times; confirm only one source record exists.
- Simulate a crash while a message is processing; confirm it becomes eligible for retry.
- Confirm checkpoint is not advanced after a partial/failed scan.

### Stage 2 — Extraction quality and vacancy identity

- [ ] Expand the job schema: location, work mode, employment type, experience range, salary, deadline, posting date, requisition ID, full description, and field-level evidence/confidence.
- [x] Use strict Groq JSON Schema structured output for the configured GPT-OSS models and retain Pydantic validation after decoding.
- [ ] Add a compatible best-effort/JSON-object fallback for unsupported models.
- [ ] Store model ID, prompt version, and schema version with extraction results.
- [x] Treat Telegram content as untrusted input; it must not override extraction instructions.
- [ ] Separate source-message identity from vacancy identity.
- [ ] Link multiple Telegram source messages to one vacancy where appropriate.
- [ ] Improve vacancy deduplication with company, requisition ID, role, location, and destination URL; do not merge merely because company and role match.
- [ ] Build a labelled sample set of legitimate jobs, irrelevant posts, promotions, and spam; measure precision and recall before changing filters.

**Release gates:** Different locations/requisition IDs remain distinct; repeated advertisements link to an existing vacancy; malformed or unsupported model output cannot bypass validation.

### Stage 3 — Candidate profile and explainable matching

- [ ] Add a Candidate Profile page for target titles, skills, experience, cities, remote preference, employment type, salary floor, and exclusions.
- [ ] Optionally extract profile facts from the resume, but require user review before saving them.
- [ ] Implement a configurable deterministic score for skills, role relevance, experience, location, employment type, and salary.
- [ ] Show score breakdown and reasons; distinguish missing information from a genuine mismatch.
- [ ] Add feedback actions such as Relevant, Not relevant, Wrong experience, and Already seen.
- [ ] Use feedback to tune matching rules; do not silently train on unreviewed assumptions.

**Release gates:** Every recommendation shows why it matched; hard exclusions are honored; missing salary/location does not become a fabricated match.

### Stage 4 — Official company and application discovery

- [ ] Search for official company websites when source posts lack an email or application URL.
- [ ] Inspect official company careers pages and follow external ATS links only when linked by a verified company-owned page.
- [ ] Recognize common ATS providers without treating their domains alone as proof of company affiliation.
- [ ] Match the exact vacancy using role, location, requisition ID, and job details.
- [ ] Record source URL, discovery time, verification state, and evidence.
- [x] When recruiter email exists but company is missing, search public professional results for a matching LinkedIn profile and employer clue; store candidates and evidence separately as unverified.
- [x] Use a non-generic recruiter email domain to inspect the official homepage and extract a reviewable company-name candidate.
- [x] Parse LinkedIn result titles such as "Person - Company | LinkedIn" to recover employer clues.
- [x] Automatically search for employer and exact-vacancy pages using the configured web-search provider (SerpAPI when configured, DuckDuckGo fallback otherwise).
- [x] Fetch discovered pages and verify employer identity against visible page content and the recruiter email/company domain; search snippets alone never count as proof.
- [x] Follow external ATS links only when linked from the company's own fetched careers page; distinguish verified exact vacancy URLs from unconnected job-board candidates.
- [x] Show verification status, rationale, checked source URLs, and fetched evidence in the dashboard without requiring a manual employer-confirmation checkbox.
- [x] Require automatic employer verification before email sending; keep manual review of recipient, message, and resume.
- [ ] Parse visible text and mailto links, but only select explicitly recruiting-related email addresses.
- [ ] Distinguish exact vacancy application links, company careers pages, and general company website candidates.
- [ ] Add SSRF protections for user-supplied and search-discovered URLs: permit HTTP(S) only, reject loopback/private/link-local/reserved destinations, validate every redirect, and enforce connection-time destination checks to resist DNS rebinding.
- [ ] Respect site access restrictions, robots policies, provider terms, and rate limits. Do not bypass access controls.

**Release gates:** External ATS destinations are accepted only with trustworthy company-site evidence; unsafe destinations and redirect chains are blocked; the application never labels a homepage as a confirmed vacancy link.

### Stage 5 — Application lifecycle and manual assistance

- [ ] Expand application states: discovered, matched, interested, draft-ready, awaiting-review, sending, SMTP-accepted, externally-applied, rejected, interview, closed.
- [ ] Keep every email behind explicit per-job user approval; no batch sending or automatic send scheduler.
- [x] Improve email-writing instructions with a professional greeting, role-specific opening, evidence-based fit, call to action, resume mention, closing/signature, and readable paragraph formatting.
- [x] Allow a draft without a company name; use a neutral role-based opening rather than inventing an employer.
- [ ] Generate drafts only from verified job facts and user-approved candidate facts.
- [x] Require an automatically verified employer identity before a manual application can be sent.
- [ ] Keep recipient, subject, body, and PDF attachment editable and visible before sending.
- [ ] Add safe send-attempt locking and timeout/ambiguous-result recovery to prevent accidental duplicate emails.
- [ ] Distinguish SMTP acceptance from confirmed delivery.
- [ ] Support manual external-portal application tracking without pretending the portal submission was automated.
- [ ] Add notes, follow-up dates, interview stages, and outcome tracking.

**Release gates:** A crash or timeout cannot silently trigger an automatic resend; a message is not marked sent before SMTP accepts it; dry-run is not counted as sent.

### Stage 6 — Data, deployment, observability, and operations

- [ ] Adopt Alembic for reviewed, versioned database migrations.
- [ ] Keep SQLite for the single-user local release; enable tested backup/restore and sensible WAL/busy-timeout settings.
- [ ] Move to PostgreSQL only when multi-user or concurrent-worker needs justify it.
- [ ] Keep SQLite as source of truth and rebuild CSV exports from database records.
- [ ] Add service health indicators: Telegram connected, last update, queue depth, oldest pending message, Groq errors/rate limits, enrichment failures, and email outcomes.
- [ ] Add structured logs with correlation IDs for channel/message/job/application.
- [ ] Add retention controls and protect original post contents and resume files.
- [ ] Add Ruff, type checking, migration tests, integration tests, AppTest dashboard tests, dependency scanning, and secret scanning to CI.
- [ ] Lock tested dependency versions and document reproducible installation.
- [ ] If exposed outside localhost, add authentication and secure deployment configuration.

**Release gates:** Database backup is restored in a test; every queue item can be traced; CI passes all checks; no secrets are printed or exposed; the service can recover after restart.

## Suggested architecture

\`\`\`text
Telegram channels
      |
      v
Telethon collector -----> per-channel checkpoints
      |
      v
Raw Telegram message store (SQLite)
      |
      v
Durable processing queue
      |
      v
Deterministic filters + Groq structured extraction
      |
      v
Vacancy normalization and deduplication
      |
      v
Candidate profile matching
      |
      +----> official company/careers/ATS discovery
      |                |
      +----------------+
      |
      v
SQLite source of truth + rebuildable CSV export
      |
      v
Streamlit review inbox
      |
      v
Draft -> user review -> explicit approval
      |
      v
Manual email or external application
      |
      v
Application tracker
\`\`\`

## Technology decisions

**Keep:** Python 3.12, Telethon, Groq, Pydantic, SQLAlchemy, SQLite, Streamlit, and CSV export.

**Add as needed:** Alembic, DNS/IP-aware URL validation, stronger tests, secrets scanning, dependency locking, and health indicators.

**Avoid for now:** Kubernetes, Redis, Celery, microservices, automatic bulk email, and a full dashboard rewrite. They add complexity before the single-user workflow needs it.

## Definition of production-ready

- [ ] No source post is silently lost during restart, network failure, or model outage.
- [ ] Ingestion is idempotent and recovery is tested.
- [ ] Vacancy identity keeps genuinely different roles/locations separate.
- [ ] Extraction and matching quality are measured on a labelled dataset.
- [ ] Every recommended job has explainable relevance.
- [ ] Application destinations are evidence-backed and unsafe URL fetches are blocked.
- [ ] Every email requires explicit approval and ambiguous sends are handled safely.
- [ ] Database backup and restore have been tested.
- [ ] CI includes lint, types, tests, migrations, security, and dependency checks.
- [ ] The service health and processing backlog are visible to the user.

## Delivery policy

Work in small commits on the feature branch. Each stage must include tests and an updated release checklist. Do not mark a checkbox complete until its acceptance criteria have been verified. Keep main unchanged until the branch has passed review and all security issues have been resolved.
