from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import pandas as pd
import streamlit as st
from sqlalchemy import create_engine, text

from app.config import settings
from app.db.database import initialize_database
from app.db.models import JobStatus
from app.db.repository import JobRepository
from app.db.telegram_repository import TelegramIngestionRepository
from app.enrichment.service import JobEnrichmentService
from app.services.job_verification import (
    distinct_reviewed_families,
    evidence_key,
    is_http_url,
    parse_reviewed_evidence,
)
from app.services.manual_application_service import ManualApplicationService

st.set_page_config(page_title="Telegram Job Assistant", page_icon="💼", layout="wide")
st.markdown(
    """
    <style>
      .block-container {max-width: 1480px; padding-top: 1.6rem; padding-bottom: 3rem;}
      div[data-testid="stMetric"] {
        background: var(--secondary-background-color);
        border: 1px solid var(--border-color);
        padding: 0.85rem 1rem;
        border-radius: 0.8rem;
      }
      .stTabs [data-baseweb="tab-list"] {gap: 0.45rem;}
      .stTabs [data-baseweb="tab"] {padding: 0.55rem 0.9rem; border-radius: 0.55rem;}
      div[data-testid="stDataFrame"] {border-radius: 0.7rem; overflow: hidden;}
    </style>
    """,
    unsafe_allow_html=True,
)
initialize_database()


@st.cache_resource
def get_engine():
    connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
    return create_engine(settings.database_url, connect_args=connect_args, pool_pre_ping=True)


engine = get_engine()


def local_path(path: Path) -> Path:
    path = Path(path)
    return path if path.is_absolute() else PROJECT_ROOT / path


def load_jobs() -> pd.DataFrame:
    query = text(
        """
        SELECT
            id, job_id, company_name, role, required_skills,
            experience_level, application_email, application_url,
            company_domain, company_website_url, careers_url,
            recruiter_name, recruiter_linkedin_url, recruiter_company_candidate, recruiter_profile_source_url,
            employer_verification_status, employer_evidence_reviewed, employer_verified_at,
            vacancy_verification_status, vacancy_verified_url, vacancy_verified_at,
            source_channel, source_message_id, source_text,
            status, failure_reason, created_at, updated_at
        FROM jobs
        ORDER BY created_at DESC
        """
    )
    with engine.connect() as conn:
        return pd.read_sql(query, conn)


def load_applications() -> pd.DataFrame:
    query = text(
        """
        SELECT
            a.id, a.job_id, j.company_name, j.role,
            a.recipient_email, a.status, a.created_at,
            a.sent_at, a.error_message
        FROM application_attempts AS a
        LEFT JOIN jobs AS j ON j.id = a.job_id
        ORDER BY a.created_at DESC
        """
    )
    with engine.connect() as conn:
        return pd.read_sql(query, conn)


def load_telegram_queue() -> pd.DataFrame:
    query = text(
        """
        SELECT
            id, source_channel, source_message_id, source_message_date,
            status, attempt_count, next_retry_at, last_error,
            source_url, source_text, captured_at, processed_at
        FROM telegram_messages
        ORDER BY captured_at DESC
        LIMIT 200
        """
    )
    with engine.connect() as conn:
        return pd.read_sql(query, conn)


def load_logs(lines: int = 300) -> str:
    path = local_path(settings.log_file)
    if not path.exists():
        return "No log file found yet."
    return "\n".join(path.read_text(encoding="utf-8", errors="replace").splitlines()[-lines:])


def readable(value) -> str:
    if value is None or pd.isna(value):
        return "Not provided"
    text_value = str(value).strip()
    return text_value if text_value else "Not provided"


def build_employer_evidence(row, candidate_name: str) -> list[dict[str, str]]:
    """Build source-family evidence records; links are leads to inspect, not automatic proof."""
    evidence: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()

    def add(family: str, label: str, url: str, detail: str) -> None:
        clean_url = (url or "").strip()
        if not is_http_url(clean_url) or (family, clean_url) in seen:
            return
        seen.add((family, clean_url))
        evidence.append({
            "key": evidence_key(family, clean_url),
            "family": family,
            "label": label,
            "url": clean_url,
            "detail": detail,
        })

    source_text = readable(row.get("source_text"))
    channel = readable(row.get("source_channel"))
    message_id = readable(row.get("source_message_id"))
    if candidate_name and candidate_name.lower() in source_text.lower() and message_id.isdigit() and channel != "Not provided":
        public_channel = channel.lstrip("@")
        if not public_channel.startswith("-100"):
            add("telegram_post", "Original Telegram post", f"https://t.me/{public_channel}/{message_id}",
                "The post contains this employer name. Check the complete post and contact details.")

    domain_source = readable(row.get("company_candidate_source_url"))
    website_url = readable(row.get("company_website_url"))
    domain_url = domain_source if domain_source != "Not provided" else website_url
    if domain_url != "Not provided":
        add("company_domain", "Company website / email domain", domain_url,
            "Compare the domain, company identity, and recruiter email. A domain match alone is not proof.")

    careers_url = readable(row.get("careers_url"))
    if careers_url != "Not provided":
        add("company_domain", "Company careers page", careers_url,
            "A careers page is company-level evidence, not proof that this exact vacancy is active.")

    recruiter_url = readable(row.get("recruiter_linkedin_url"))
    recruiter_source = readable(row.get("recruiter_profile_source_url"))
    profile_url = recruiter_url if recruiter_url != "Not provided" else recruiter_source
    if profile_url != "Not provided":
        add("recruiter_profile", "Recruiter professional profile", profile_url,
            "Check the person's identity and whether their profile associates them with this employer.")

    application_url = readable(row.get("application_url"))
    if application_url != "Not provided":
        add("vacancy_listing", "Application / vacancy page candidate", application_url,
            "Check exact title, employer, location, and whether applications remain open.")

    return evidence


def upload_resume() -> Path:
    resume_path = local_path(settings.resume_path)
    resume_path.parent.mkdir(parents=True, exist_ok=True)
    uploaded = st.file_uploader(
        "Upload or replace your resume (PDF)",
        type=["pdf"],
        key="resume_upload",
        help="Your PDF is saved locally and excluded from Git.",
    )
    if uploaded is not None:
        payload = uploaded.getvalue()
        digest = hashlib.sha256(payload).hexdigest()
        if st.session_state.get("resume_upload_hash") != digest:
            if not payload.startswith(b"%PDF-"):
                st.error("The uploaded file does not appear to be a valid PDF.")
            else:
                resume_path.write_bytes(payload)
                st.session_state["resume_upload_hash"] = digest
                st.success(f"Resume saved locally: {resume_path.name}")

    if resume_path.exists() and resume_path.is_file():
        st.caption(f"Active resume: {resume_path.name}")
    else:
        st.warning("No resume found. Upload a PDF before sending an application.")
    return resume_path


st.title("💼 Telegram Job Assistant")
st.caption("Telegram → Groq extraction → SQLite + CSV → review one job → optional manual email")
st.info(
    "Jobs are collected and saved automatically. Email generation, enrichment, and sending happen only for the job you select. "
    f"Email dry-run is currently {'ON — no email will be sent' if settings.email_dry_run else 'OFF — SMTP sending is enabled'}."
)

if st.button("🔄 Refresh inbox", type="secondary"):
    st.rerun()

tab_inbox, tab_history, tab_collector, tab_logs = st.tabs(
    ["📥 Job Inbox", "📨 Application History", "📡 Collector Health", "📜 Logs"]
)

with tab_inbox:
    jobs = load_jobs()
    st.subheader("All Telegram jobs")
    c1, c2, c3 = st.columns(3)
    c1.metric("Jobs in database", len(jobs))
    c2.metric(
        "Need review",
        int(jobs["status"].astype(str).str.upper().isin(["PENDING", "ENRICHED", "FAILED"]).sum())
        if not jobs.empty else 0,
    )
    c3.metric(
        "Applied",
        int((jobs["status"].astype(str).str.upper() == "APPLIED").sum())
        if not jobs.empty else 0,
    )
    if not jobs.empty:
        st.caption("Verification overview")
        v1, v2, v3, v4 = st.columns(4)
        employer_states = jobs["employer_verification_status"].fillna("unverified").astype(str).str.lower()
        vacancy_states = jobs["vacancy_verification_status"].fillna("unverified").astype(str).str.lower()
        v1.metric("Employer candidates", int((employer_states == "candidate_found").sum()))
        v2.metric("Corroborated", int((employer_states == "corroborated").sum()))
        v3.metric("Employer confirmed", int((employer_states == "user_confirmed").sum()))
        v4.metric("Vacancy confirmed", int((vacancy_states == "user_confirmed").sum()))

    if jobs.empty:
        st.warning("No jobs have been collected yet. Start the Telegram listener with python -m app.main.")
    else:
        show_closed_jobs = st.checkbox(
            "Show applied and archived jobs",
            value=False,
            help="Off by default: completed applications and archived jobs are hidden from both the table and job selector.",
        )
        search_text = st.text_input("Search company, role, skill, or channel")
        all_statuses = sorted(jobs["status"].fillna("PENDING").astype(str).str.upper().unique().tolist())
        hidden_statuses = {"APPLIED", "ARCHIVED"}
        statuses = all_statuses if show_closed_jobs else [
            status for status in all_statuses if status not in hidden_statuses
        ]
        selected_statuses = st.multiselect(
            "Filter by status",
            statuses,
            default=statuses,
            key="job_status_filter",
        )

        visible = jobs.copy()
        visible["status_display"] = visible["status"].astype(str).str.upper()
        visible = visible[visible["status_display"].isin(selected_statuses)]
        if search_text.strip():
            searchable = (
                visible["company_name"].fillna("").astype(str) + " "
                + visible["role"].fillna("").astype(str) + " "
                + visible["required_skills"].fillna("").astype(str) + " "
                + visible["source_channel"].fillna("").astype(str)
            )
            visible = visible[
                searchable.str.contains(search_text.strip(), case=False, regex=False)
            ]

        table_columns = [
            "id", "company_name", "role", "required_skills",
            "experience_level", "application_email", "application_url",
            "careers_url", "source_channel", "status_display", "created_at",
        ]
        st.dataframe(
            visible[table_columns],
            width="stretch",
            hide_index=True,
            column_config={
                "id": st.column_config.NumberColumn("ID", width="small"),
                "company_name": st.column_config.TextColumn("Company"),
                "role": st.column_config.TextColumn("Role"),
                "application_url": st.column_config.LinkColumn("Application URL"),
                "careers_url": st.column_config.LinkColumn("Company careers"),
                "status_display": st.column_config.TextColumn("Status"),
            },
        )

        if visible.empty:
            if show_closed_jobs:
                st.info("No jobs match the current search/status filters.")
            else:
                st.info(
                    "No active jobs to review. Applied and archived jobs are hidden. "
                    "Turn on 'Show applied and archived jobs' to inspect or restore them."
                )
        else:
            st.divider()
            st.subheader("Preview and apply to one selected job")
            selection_source = visible if not visible.empty else jobs
            labels = {
                int(row["id"]): (
                    f"#{int(row['id'])} · {readable(row['company_name'])} — "
                    f"{readable(row['role'])} [{readable(row['status']).upper()}]"
                )
                for _, row in selection_source.iterrows()
            }
            selected_id = st.selectbox(
                "Choose a job to inspect",
                options=list(labels.keys()),
                format_func=lambda value: labels[value],
                key="selected_job_id",
            )
            selected = jobs.loc[jobs["id"] == selected_id].iloc[0]
            selected_status = readable(selected["status"]).upper()

            left, right = st.columns([2, 1])
            with left:
                st.markdown(f"### {readable(selected['role'])}")
                employer_state = readable(selected.get("employer_verification_status")).lower()
                company_record = readable(selected["company_name"])
                if employer_state == "user_confirmed":
                    st.success(f"Employer confirmed by you: {company_record}")
                elif company_record != "Not provided":
                    st.warning(f"Employer name in record (not confirmed): {company_record}")
                else:
                    st.warning("Employer identity is not confirmed yet.")
                st.write(f"**Skills:** {readable(selected['required_skills'])}")
                st.write(f"**Experience:** {readable(selected['experience_level'])}")
                st.write(f"**Status:** {selected_status}")
                st.write(f"**Source channel:** {readable(selected['source_channel'])}")
                st.write(f"**Application email:** {readable(selected['application_email'])}")
                st.write(f"**Company domain:** {readable(selected['company_domain'])}")
                st.write(f"**Recruiter:** {readable(selected['recruiter_name'])}")
                st.write(f"**Company candidate from recruiter email:** {readable(selected['recruiter_company_candidate'])}")
                recruiter_link = readable(selected["recruiter_linkedin_url"])
                if recruiter_link != "Not provided":
                    st.link_button("Open recruiter LinkedIn profile candidate", recruiter_link)
                    st.caption("Found from a public search for the recruiter email. Verify the profile and employer before using it.")
                recruiter_source = readable(selected["recruiter_profile_source_url"])
                if recruiter_source != "Not provided":
                    st.link_button("Open recruiter search evidence", recruiter_source)

                application_url = readable(selected["application_url"])
                if application_url != "Not provided" and application_url.startswith(("https://", "http://")):
                    st.link_button("Open official application page", application_url)

                careers_url = readable(selected["careers_url"])
                website_url = readable(selected["company_website_url"])
                if careers_url != "Not provided" and careers_url.startswith(("https://", "http://")):
                    st.link_button("Open company careers page", careers_url)
                    st.caption("Company careers portal found by enrichment. Check that this exact vacancy is still listed.")
                elif website_url != "Not provided" and website_url.startswith(("https://", "http://")):
                    st.link_button("Open company website", website_url)
                    st.caption("Official company website candidate found. Open it and look for Careers/Jobs; a role-specific application link was not confirmed.")

            with right:
                resume_path = upload_resume()
                st.caption(f"Email duplicate protection: {settings.duplicate_window_days} days")

            with st.expander("Original Telegram post", expanded=True):
                source_text = readable(selected["source_text"])
                st.text(source_text if source_text != "Not provided" else "Original post text was not stored for this record.")

            with st.container(border=True):
                st.subheader("🔐 Employer identity verification")
                employer_status = readable(selected.get("employer_verification_status")).lower()
                candidate = readable(selected.get("company_name_candidate"))
                if candidate == "Not provided":
                    candidate = readable(selected.get("recruiter_company_candidate"))
                if candidate == "Not provided":
                    candidate = readable(selected.get("company_name"))

                status_names = {
                    "unverified": "Unverified",
                    "candidate_found": "Candidate found",
                    "corroborated": "Corroborated",
                    "user_confirmed": "User confirmed",
                }
                st.markdown(f"**Status:** {status_names.get(employer_status, 'Unverified')}")
                if employer_status == "user_confirmed":
                    st.success(f"Confirmed employer: {readable(selected['company_name'])}")
                elif employer_status == "corroborated":
                    st.info("Two or more independent evidence families were reviewed. Final employer confirmation is still required.")
                elif candidate != "Not provided":
                    st.warning(f"Employer candidate: {candidate}. Candidate status does not authorize sending.")
                else:
                    st.info("No employer candidate yet. Run enrichment or inspect the original post.")

                evidence = build_employer_evidence(selected, candidate)
                reviewed = parse_reviewed_evidence(selected.get("employer_evidence_reviewed"))
                if evidence:
                    st.caption("Open each source yourself and tick only the sources that independently support the employer identity.")
                    with st.form(key=f"employer_evidence_form_{selected_id}"):
                        choices = {}
                        for item in evidence:
                            c_check, c_label, c_detail = st.columns([0.75, 1.7, 4.5])
                            choices[item["key"]] = c_check.checkbox(
                                "Supports",
                                value=item["key"] in reviewed,
                                key=f"evidence_{selected_id}_{item['key']}",
                            )
                            c_label.markdown(f"**{item['label']}**")
                            c_detail.markdown(f"[Open source]({item['url']})  \n{item['detail']}")
                        save_review = st.form_submit_button("Save evidence review")
                    if save_review:
                        selected_keys = {key for key, value in choices.items() if value}
                        families = distinct_reviewed_families(evidence, selected_keys)
                        next_status = employer_status
                        if employer_status != "user_confirmed":
                            if len(families) >= 2:
                                next_status = "corroborated"
                            elif candidate != "Not provided":
                                next_status = "candidate_found"
                            else:
                                next_status = "unverified"
                        JobRepository().update(
                            int(selected_id),
                            employer_evidence_reviewed=json.dumps(sorted(selected_keys)),
                            employer_verification_status=next_status,
                        )
                        st.success(f"Saved review of {len(selected_keys)} source(s) across {len(families)} independent source family/families.")
                        st.rerun()
                else:
                    st.info("No evidence links stored yet. Enrich this job to discover a company website or recruiter profile.")

                st.markdown("#### Confirm the employer")
                employer_default = readable(selected["company_name"]) if employer_status == "user_confirmed" else candidate
                if employer_default == "Not provided":
                    employer_default = ""
                employer_input = st.text_input(
                    "Employer name",
                    value=employer_default,
                    key=f"employer_name_{selected_id}",
                )
                employer_ack = st.checkbox(
                    "I independently checked the sources and confirm this is the employer for this job.",
                    key=f"employer_ack_{selected_id}",
                )
                if st.button(
                    "✅ Confirm employer",
                    type="primary",
                    disabled=not employer_ack or not employer_input.strip(),
                    key=f"confirm_employer_{selected_id}",
                ):
                    JobRepository().update(
                        int(selected_id),
                        company_name=employer_input.strip(),
                        employer_verification_status="user_confirmed",
                        employer_verified_at=datetime.now(timezone.utc),
                    )
                    st.session_state.pop("email_preview_body", None)
                    st.session_state.pop("email_preview_job_id", None)
                    st.success("Employer confirmed. Generate a new email draft.")
                    st.rerun()

            with st.container(border=True):
                st.subheader("🎯 Exact vacancy verification")
                vacancy_status = readable(selected.get("vacancy_verification_status")).lower()
                if vacancy_status == "user_confirmed":
                    st.success("Exact vacancy confirmed by you.")
                    confirmed_url = readable(selected.get("vacancy_verified_url"))
                    if confirmed_url != "Not provided":
                        st.markdown(f"[Open confirmed vacancy listing]({confirmed_url})")
                    verified_at = readable(selected.get("vacancy_verified_at"))
                    if verified_at != "Not provided":
                        st.caption(f"Confirmed at: {verified_at}")
                else:
                    if vacancy_status == "candidate_found":
                        st.warning("An application URL was discovered, but the exact vacancy is not confirmed.")
                    else:
                        st.info("Exact vacancy is not confirmed.")
                    st.caption("A company homepage or general careers page is not an exact vacancy. Check the role-specific page against the Telegram post.")
                vacancy_default = readable(selected.get("vacancy_verified_url"))
                if vacancy_default == "Not provided":
                    vacancy_default = readable(selected.get("application_url"))
                if vacancy_default == "Not provided":
                    vacancy_default = ""
                with st.form(key=f"vacancy_form_{selected_id}"):
                    vacancy_url = st.text_input("Exact role-specific vacancy URL", value=vacancy_default, key=f"vacancy_url_{selected_id}")
                    vacancy_ack = st.checkbox(
                        "I opened this exact job listing and checked the employer, role, location, and application status.",
                        key=f"vacancy_ack_{selected_id}",
                    )
                    # Streamlit form values are sent to Python only when the form
                    # is submitted. Do not disable this button based on values of
                    # widgets inside the same form, or it can remain disabled forever.
                    confirm_vacancy = st.form_submit_button("Confirm exact vacancy")
                if confirm_vacancy:
                    if not vacancy_ack:
                        st.error("Tick the confirmation checkbox after reviewing the exact job listing.")
                    elif not vacancy_url.strip():
                        st.error("Enter the exact role-specific vacancy URL.")
                    elif not is_http_url(vacancy_url):
                        st.error("Enter a valid absolute HTTP or HTTPS vacancy URL.")
                    else:
                        JobRepository().update(
                            int(selected_id),
                            vacancy_verified_url=vacancy_url.strip(),
                            vacancy_verification_status="user_confirmed",
                            vacancy_verified_at=datetime.now(timezone.utc),
                        )
                        st.success("Exact vacancy marked as user-confirmed.")
                        st.rerun()

            with st.expander("Archive / restore this job"):
                if selected_status == "ARCHIVED":
                    st.caption("This job is hidden from the inbox by default. Restore it to make it visible in the review queue again.")
                    if st.button("↩️ Restore this job", key=f"restore_{selected_id}"):
                        try:
                            JobRepository().restore(int(selected_id))
                            st.success("Job restored to the review queue.")
                            st.rerun()
                        except Exception as exc:
                            st.error(f"Could not restore this job: {exc}")
                elif selected_status == "APPLIED":
                    st.info("This job has a recorded application and is kept visible for application history.")
                else:
                    st.caption(
                        "Archiving removes this job from the default active-inbox view, but keeps the local SQLite/CSV record. "
                        "The duplicate check will continue to recognize it during future Telegram backfills."
                    )
                    if st.button("📥 Archive this job", key=f"archive_{selected_id}"):
                        try:
                            JobRepository().archive(int(selected_id))
                            st.success("Job archived. It is hidden from the default inbox view.")
                            st.rerun()
                        except Exception as exc:
                            st.error(f"Could not archive this job: {exc}")

            with st.expander(
                "Enrich this selected job only",
                expanded=readable(selected["company_name"]) == "Not provided",
            ):
                st.caption(
                    "Checks supplied application links and known company pages. "
                    "When both the HR email and application URL are missing, it also searches for the company's official website/careers portal. "
                    "Search matches are suggestions to verify, not a guarantee that this vacancy remains open."
                )
                if st.button("🔎 Enrich selected job", key=f"enrich_{selected_id}"):
                    try:
                        repository = JobRepository()
                        job_record = repository.get_by_id(int(selected_id))
                        if job_record is None:
                            st.error("Job no longer exists.")
                        else:
                            service = JobEnrichmentService(repository)
                            with st.spinner("Checking job details and searching official company careers links..."):
                                success = service.enrich(job_record)
                            if success:
                                st.session_state.pop("email_preview_body", None)
                                st.success("Enrichment finished. Review the recruiter and employer candidates, confirm the company, then generate a fresh email draft.")
                            else:
                                st.warning("Could not enrich this job. Existing job details have been retained.")
                            st.rerun()
                    except Exception as exc:
                        st.error(f"Enrichment failed: {exc}")

            st.markdown("### ✉️ Generate and review an email")
            if readable(selected.get("employer_verification_status")).lower() != "user_confirmed":
                st.warning("Sending is blocked until you explicitly confirm the employer above.")
            if readable(selected.get("vacancy_verification_status")).lower() != "user_confirmed":
                st.info("Employer identity and vacancy identity are separate. The exact job listing is not user-confirmed; recheck the original post and recipient.")
            current_job_id = int(selected_id)
            if st.session_state.get("email_preview_job_id") != current_job_id:
                st.session_state.pop("email_preview_body", None)
                st.session_state["email_preview_job_id"] = current_job_id

            if st.button("✍️ Generate email preview with Groq", type="primary", key=f"generate_{current_job_id}"):
                try:
                    service = ManualApplicationService()
                    with st.spinner("Generating a draft for this selected job..."):
                        draft = service.generate_preview(current_job_id)
                    st.session_state["email_preview_body"] = draft
                    st.success("Draft generated. Review and edit it before sending.")
                except Exception as exc:
                    st.error(f"Could not generate email: {exc}")

            preview_body = st.session_state.get("email_preview_body")
            if preview_body:
                st.caption("The recipient and email body are editable. Verify that the recipient is an official application/recruiting address.")
                default_recipient = readable(selected["application_email"])
                if default_recipient == "Not provided":
                    default_recipient = ""
                recipient = st.text_input(
                    "Recruiter / application email",
                    value=default_recipient,
                    key=f"recipient_{current_job_id}",
                )
                subject = st.text_input(
                    "Subject",
                    value=f"Application for {readable(selected['role'])}",
                    key=f"subject_{current_job_id}",
                )
                body = st.text_area(
                    "Email body (editable)",
                    value=preview_body,
                    height=260,
                    key=f"body_{current_job_id}",
                )
                confirm = st.checkbox(
                    "I have checked the recipient, the email content, and the PDF resume.",
                    key=f"confirm_send_{current_job_id}",
                )
                if st.button(
                    "📤 Send email for this job",
                    type="primary",
                    disabled=not confirm,
                    key=f"send_{current_job_id}",
                ):
                    try:
                        service = ManualApplicationService()
                        with st.spinner("Processing this one application..."):
                            result = service.send_now(
                                job_id=current_job_id,
                                recipient_email=recipient,
                                subject=subject,
                                body=body,
                                resume_path=resume_path,
                            )
                        if result.status == "sent":
                            st.success(f"✅ {result.message}")
                            st.session_state.pop("email_preview_body", None)
                            st.session_state.pop("email_preview_job_id", None)
                            st.rerun()
                        elif result.status == "dry_run":
                            st.warning(f"🧪 {result.message}")
                        elif result.status == "duplicate":
                            st.error(result.message)
                        elif result.status == "failed":
                            st.error(f"Email failed: {result.message}")
                        else:
                            st.error(result.message)
                    except Exception as exc:
                        st.error(f"Application could not be processed: {exc}")
            else:
                st.caption("Generate a draft to review it before the send action becomes available.")


    st.divider()
    st.subheader("CSV export")
    try:
        csv_path = local_path(settings.jobs_csv_path)
        if st.button("🔄 Rebuild jobs.csv from SQLite", key="rebuild_csv"):
            with st.spinner("Rebuilding CSV from all database jobs..."):
                exported = JobRepository().export_all_to_csv()
            st.success(f"CSV rebuilt: {exported.name}")
            st.rerun()
        if csv_path.exists():
            st.download_button(
                "⬇️ Download jobs.csv",
                data=csv_path.read_bytes(),
                file_name="jobs.csv",
                mime="text/csv",
            )
            st.caption(f"Local CSV mirror: {csv_path}")
        else:
            st.caption("The CSV is created automatically when new jobs are stored.")
    except Exception as exc:
        st.warning(f"CSV export is unavailable: {exc}")

with tab_history:
    st.subheader("Application attempts")
    try:
        applications = load_applications()
        if applications.empty:
            st.info("No application attempts yet.")
        else:
            applications["status"] = applications["status"].astype(str).str.upper()
            st.dataframe(applications, width="stretch", hide_index=True)
            sent = int((applications["status"] == "SENT").sum())
            dry_runs = int((applications["status"] == "DRY_RUN").sum())
            st.caption(f"Confirmed sent: {sent} · Dry runs (not sent): {dry_runs}")
    except Exception as exc:
        st.error(f"Could not load application history: {exc}")

with tab_collector:
    st.subheader("Telegram collector and processing queue")
    try:
        queue_repository = TelegramIngestionRepository()
        queue_counts = queue_repository.get_queue_counts()
        pending_count = queue_counts.get("pending", 0)
        processing_count = queue_counts.get("processing", 0)
        retry_count = queue_counts.get("retry", 0)
        dead_letter_count = queue_counts.get("dead_letter", 0)
        processed_count = queue_counts.get("processed", 0)
        ignored_count = queue_counts.get("ignored", 0)

        q1, q2, q3, q4, q5 = st.columns(5)
        q1.metric("Pending", pending_count)
        q2.metric("Processing", processing_count)
        q3.metric("Waiting for retry", retry_count)
        q4.metric("Dead letter", dead_letter_count)
        q5.metric("Processed", processed_count)

        queue = load_telegram_queue()
        if queue.empty:
            st.info("No Telegram messages have been captured yet.")
        else:
            display_columns = [
                "id", "source_channel", "source_message_id", "source_message_date",
                "status", "attempt_count", "next_retry_at", "last_error", "source_url",
            ]
            st.dataframe(
                queue[display_columns],
                width="stretch",
                hide_index=True,
                column_config={
                    "id": st.column_config.NumberColumn("Queue ID", width="small"),
                    "source_channel": st.column_config.TextColumn("Channel"),
                    "source_message_id": st.column_config.TextColumn("Message ID"),
                    "status": st.column_config.TextColumn("Queue status"),
                    "source_url": st.column_config.LinkColumn("Original Telegram post"),
                },
            )

            dead_letters = queue[
                queue["status"].astype(str).str.lower() == "dead_letter"
            ]
            if not dead_letters.empty:
                st.divider()
                st.subheader("Failed messages that need attention")
                dead_letter_labels = {
                    int(row["id"]): (
                        f"#{int(row['id'])} · {readable(row['source_channel'])} · "
                        f"message {readable(row['source_message_id'])}"
                    )
                    for _, row in dead_letters.iterrows()
                }
                dead_letter_id = st.selectbox(
                    "Choose a dead-letter message",
                    options=list(dead_letter_labels.keys()),
                    format_func=lambda value: dead_letter_labels[value],
                    key="dead_letter_selection",
                )
                selected_dead = dead_letters.loc[
                    dead_letters["id"] == dead_letter_id
                ].iloc[0]
                st.caption(f"Last error: {readable(selected_dead['last_error'])}")
                with st.expander("Original message text"):
                    st.text(readable(selected_dead["source_text"]))
                if st.button(
                    "↻ Retry this message",
                    key=f"retry_dead_letter_{dead_letter_id}",
                ):
                    if queue_repository.retry_dead_letter(int(dead_letter_id)):
                        st.success("Message returned to the pending queue.")
                        st.rerun()
                    else:
                        st.warning("This message is no longer in the dead-letter state.")
            elif dead_letter_count == 0:
                st.success("No messages are currently in the dead-letter queue.")

        st.caption(
            f"Queue states: pending {pending_count} · retry {retry_count} · "
            f"processed {processed_count} · ignored {ignored_count}"
        )
    except Exception as exc:
        st.error(f"Could not load Telegram queue health: {exc}")

with tab_logs:
    st.subheader("Application logs")
    st.code(load_logs(500), language="text")
    st.caption("Refresh the dashboard to load the latest log entries.")
