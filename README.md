# Telegram Job Assistant

A local-first job inbox that reads job posts from configured Telegram channels, extracts details with Groq, stores them in SQLite, and mirrors the jobs to a CSV file for review.

## Workflow

1. The Telegram listener durably captures source posts in SQLite, runs an initial backfill (48 hours by default; configurable with TELEGRAM_INITIAL_BACKFILL_DAYS), then resumes from per-channel message checkpoints and watches for new posts. Groq extraction runs from a retryable queue.
2. Groq parses likely job postings using strict JSON Schema output on supported GPT-OSS models, followed by Pydantic validation. Duplicates are ignored using a deterministic job identifier.
3. Every saved job is written to SQLite and upserted into \`data/jobs.csv\`. SQLite is the source of truth; CSV is a local export.
4. The Streamlit dashboard shows the complete job inbox and the original Telegram post.
5. The user selects one job, optionally runs enrichment for that job only, uploads/checks a PDF resume, and generates an editable email preview.
6. The email is sent only after the user presses the explicit send button. No all-jobs email generation or scheduled email dispatch is started by \`app.main\`.

## Setup (Windows PowerShell)

\`\`\`powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
\`\`\`

Edit \`.env\` with Telegram API credentials, your Telegram account phone number, Groq API key(s), SMTP credentials, and channel names. Keep credentials out of source files and Git.

### Multiple Groq keys and models

The app accepts multiple keys in one comma-separated setting:

\`\`\`env
GROQ_API_KEY=your_key_1,your_key_2,your_key_3
GROQ_MODEL=openai/gpt-oss-20b
GROQ_FALLBACK_MODELS=openai/gpt-oss-120b
\`\`\`

You can alternatively use \`GROQ_API_KEYS\` for another comma-separated list, or use \`GROQ_MODELS\` to provide the complete ordered model list. The same shared key/model manager is used for job extraction and email drafting.

Groq does not expose a reliable per-key quota balance that can be checked without making a request. After a real inference request, the manager reads the rate-limit headers (remaining requests/tokens and reset times), prefers combinations with observed headroom on later calls, and fails over when a key/model returns a rate limit or availability error. It does not send extra probe requests just to discover quota. The latest limits for the selected project and model are available in the Groq Console.

Job extraction uses strict structured output, with all schema fields required and unavailable text fields represented as null. The parser still validates the decoded response with Pydantic, including the confidence range. Strict JSON Schema is supported by the configured GPT-OSS 20B and 120B models; verify support before selecting other models. See the Groq structured-output documentation.

Important: Groq documents rate limits at the organization/project level, not per API key. Multiple keys in the same project do not multiply that project's free quota. Add keys from genuinely separate projects/accounts only where permitted by Groq's terms; this fallback is for resilience and quota-aware selection, not to bypass provider limits. Verify current model IDs and free-tier limits in the Groq Console before changing model settings.

### Telegram settings

- \`TELEGRAM_API_ID\` and \`TELEGRAM_API_HASH\` identify your Telegram API application.
- \`TELEGRAM_PHONE\` supplies your account number for the first login, in international format (for example, \`+91...\`).
- \`TELEGRAM_SESSION_NAME\` defaults to \`data/telegram_session\`. The client resolves relative session paths from the project root so the same session is reused even when launched from a different working directory.

On the first login of a new session, Telegram still sends a one-time verification code. Enter that code in the terminal; it should not be put in \`.env\`. If you use Telegram two-step verification, Telethon may also ask for that password. Once authorized, the local \`data/telegram_session.session\` file is reused and phone/code prompts should stop.

If you moved or cloned the project into a new folder and already authorized it elsewhere, either copy your old \`telegram_session.session\` file into the new project's \`data/\` directory (while the app is stopped), or authorize once in the new location. Never commit or share this session file; it grants access to your Telegram account.

## Run

Terminal 1 — Telegram ingestion:

\`\`\`powershell
python -m app.main
\`\`\`

Terminal 2 — dashboard:

\`\`\`powershell
streamlit run .\app\dashboard.py
\`\`\`

Open the local URL printed by Streamlit (normally \`http://localhost:8501\`).

## Telegram collection recovery

The collector stores a source message (channel, Telegram message ID, text, timestamp, and source link) before extraction. A per-channel checkpoint advances only after a complete history scan. Later starts read messages newer than that checkpoint. Queue entries use bounded exponential retry and a dead-letter state after the configured attempt limit. Interrupted `processing` entries are made retryable at startup. Configure `TELEGRAM_QUEUE_POLL_SECONDS`, `TELEGRAM_QUEUE_BATCH_SIZE`, and `TELEGRAM_MESSAGE_MAX_ATTEMPTS` in `.env` when you need to tune local throughput.

The initial backfill window defaults to 48 hours and can be changed with TELEGRAM_INITIAL_BACKFILL_DAYS (1–60 days). Once a channel has a completed checkpoint, subsequent scans resume by Telegram message ID so an outage longer than 48 hours can still be recovered from the last checkpoint (subject to Telegram history still being available to the account).

## Inbox cleanup

Use **Archive this job** in the selected-job panel to remove an irrelevant or expired post from the active inbox. Applied and archived jobs are hidden from the dashboard table and job selector by default. Turn on **Show applied and archived jobs** when you need to inspect or restore one. Archiving is reversible, keeps the row in SQLite and the CSV history, and keeps the deterministic duplicate record so Telegram backfills do not add the same post again.

The app cannot generally delete posts published by other Telegram channels. Telegram deletion is controlled by the channel's ownership/admin permissions; being a subscriber is not enough. The archive action only changes your local job inbox and does not alter the original Telegram post.

## Enrichment URL safety

Enrichment accepts only HTTP(S) URLs on standard web ports, rejects literal or DNS-resolved non-public destinations, and validates each redirect destination before following it. This is a defense-in-depth pre-check, not complete protection against DNS rebinding: before allowing untrusted users to trigger server-side URL fetching, add connection-time IP pinning or equivalent outbound network controls. Never use this scraper against arbitrary URLs in a publicly exposed service without that additional control.

## Missing HR email or application link

When both the HR/recruiting email and application URL are missing, use **Enrich selected job**. The app searches the company name for an official website/careers page. It uses SerpAPI when \`SERPAPI_API_KEY\` is configured; otherwise it tries DuckDuckGo HTML search without an API key (which may be rate-limited or blocked).

The result is stored separately as \`company_website_url\` and \`careers_url\`, shown in the job table, and offered as a link in the selected-job details. It is not incorrectly presented as a role-specific application URL or email address. Confirm the company and vacancy on the destination before applying. The app does not invent HR addresses.

## Email safety

\`EMAIL_DRY_RUN=true\` is the default. In dry-run mode the app validates the resume and prepares the message but does not call SMTP. The attempt is recorded as \`DRY_RUN\`, never as \`SENT\`.

After you have verified the recipient, email body, and attached PDF, change \`EMAIL_DRY_RUN=false\` in your local \`.env\` to enable sending. This project does not send emails automatically from the Telegram listener.

The dashboard displays the extracted application email and permits editing it before sending. Use only an official application/recruiting address that you have verified. If the job post has only an application URL, open that URL and apply there instead of guessing a recipient.

## Local files and privacy

The following are local-only and ignored by Git: \`.env\`, Telegram session files, \`data/app.db\`, \`data/jobs.csv\`, resumes in \`data/\`, and logs. Upload your own resume through the dashboard or place a PDF at \`RESUME_PATH\`.

The repository previously contained a resume PDF and a database backup. The feature branch removes those paths from the current tracked tree and ignores future runtime data. This does not erase earlier Git commits; rotate any credentials that may ever have been committed and consider rewriting repository history separately if you need historical copies purged.

## Tests

\`\`\`powershell
pytest -q
ruff check app tests
\`\`\`
