# Telegram Job Assistant

A local-first job inbox that reads job posts from configured Telegram channels, extracts details with Groq, stores them in SQLite, and mirrors the jobs to a CSV file for review.

## Workflow

1. The Telegram listener backfills the previous 48 hours, then watches configured channels for new posts.
2. Groq parses likely job postings. Duplicates are ignored using a deterministic job identifier.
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

Edit \`.env\` with Telegram API credentials, your Telegram account phone number, Groq API key, SMTP credentials, and channel names. Keep credentials out of source files and Git.

Telegram settings:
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
