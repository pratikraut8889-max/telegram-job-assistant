# Security notes

- Keep Telegram API values, Groq keys, SMTP credentials, and all other secrets in a local \`.env\` file.
- Never commit Telegram \`*.session\` files, database backups, CSV exports, resumes, logs, or Streamlit secrets.
- Email sending defaults to dry-run mode. The dry-run status is recorded distinctly and is not counted as a sent application.
- Only send to an application/recruiting email address that has been checked by the user.
- Scraping may be blocked by site owners. The enrichment feature does not attempt to bypass access controls.
- Removing a file in a new commit does not erase it from older Git history. If private artifacts were committed, purge history separately and rotate credentials if necessary.
