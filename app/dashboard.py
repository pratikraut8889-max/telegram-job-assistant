from __future__ import annotations

import asyncio
import sys
from pathlib import Path

# Add project root to Python path so "app.*" imports work.
PROJECT_ROOT = Path(__file__).resolve().parent.parent

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import pandas as pd
import streamlit as st
from sqlalchemy import create_engine, text

from app.config import settings
from app.services.enrichment_service import EnrichmentWorker
from pathlib import Path

from app.services.manual_application_service import (
    ManualApplicationService,
)



# ---------------------------------------------------------
# Page configuration
# ---------------------------------------------------------

st.set_page_config(
    page_title="Autonomous Job Application Dashboard",
    page_icon="💼",
    layout="wide",
)

st.title("💼 Autonomous Job Application System")
st.caption("Telegram → Groq → SQLite → Enrichment → Email")

# Single refresh button.
if st.button("🔄 Refresh Dashboard"):
    st.rerun()


# ---------------------------------------------------------
# Tabs
# ---------------------------------------------------------

tab_overview, tab_enrichment, tab_applications, tab_logs = st.tabs(
    [
        "📊 Overview",
        "🔎 Enrichment",
        "📨 Applications",
        "📜 Logs",
    ]
)


# ---------------------------------------------------------
# Database
# ---------------------------------------------------------

engine = create_engine(
    settings.database_url,
    connect_args=(
        {"check_same_thread": False}
        if settings.database_url.startswith("sqlite")
        else {}
    ),
)


# ---------------------------------------------------------
# Data loaders
# ---------------------------------------------------------

def load_jobs() -> pd.DataFrame:
    query = text(
        """
        SELECT
            id,
            company_name,
            role,
            required_skills,
            experience_level,
            application_email,
            application_url,
            source_channel,
            status,
            created_at
        FROM jobs
        ORDER BY created_at DESC
        LIMIT 200
        """
    )

    with engine.connect() as conn:
        return pd.read_sql(query, conn)


def load_applications() -> pd.DataFrame:
    query = text(
        """
        SELECT
            a.id,
            j.company_name,
            j.role,
            a.recipient_email,
            a.status,
            a.scheduled_at,
            a.sent_at,
            a.error_message
        FROM application_attempts a
        LEFT JOIN jobs j
            ON j.id = a.job_id
        ORDER BY a.created_at DESC
        LIMIT 200
        """
    )

    with engine.connect() as conn:
        return pd.read_sql(query, conn)


def load_job_status_counts() -> pd.DataFrame:
    query = text(
        """
        SELECT
            status,
            COUNT(*) AS count
        FROM jobs
        GROUP BY status
        ORDER BY count DESC
        """
    )

    with engine.connect() as conn:
        return pd.read_sql(query, conn)


def load_logs(lines: int = 200) -> str:
    path = Path(settings.log_file)

    if not path.exists():
        return "No log file found."

    content = path.read_text(
        encoding="utf-8",
        errors="replace",
    )

    return "\n".join(content.splitlines()[-lines:])


# ---------------------------------------------------------
# Load common data
# ---------------------------------------------------------

jobs = pd.DataFrame()
applications = pd.DataFrame()
status_df = pd.DataFrame()

database_error: str | None = None

try:
    jobs = load_jobs()
    applications = load_applications()
    status_df = load_job_status_counts()

except Exception as exc:
    database_error = str(exc)


# ---------------------------------------------------------
# OVERVIEW TAB
# ---------------------------------------------------------

with tab_overview:

    st.subheader("Pipeline")

    if database_error:
        st.error(f"Database error: {database_error}")

    status_counts: dict[str, int] = {}

    if not status_df.empty:
        status_counts = {
            str(row["status"]).upper(): int(row["count"])
            for _, row in status_df.iterrows()
        }

    pending = status_counts.get("PENDING", 0)
    enriched = status_counts.get("ENRICHED", 0)
    queued_jobs = status_counts.get("QUEUED", 0)
    applied = status_counts.get("APPLIED", 0)
    failed_jobs = status_counts.get("FAILED", 0)

    pipeline_cols = st.columns(5)

    pipeline_cols[0].metric(
        "Pending",
        pending,
    )

    pipeline_cols[1].metric(
        "Enriched",
        enriched,
    )

    pipeline_cols[2].metric(
        "Queued",
        queued_jobs,
    )

    pipeline_cols[3].metric(
        "Applied",
        applied,
    )

    pipeline_cols[4].metric(
        "Failed",
        failed_jobs,
    )

    st.divider()

    # -----------------------------------------------------
    # Application metrics
    # -----------------------------------------------------

    queued = 0
    sent = 0
    failed = 0

    if not applications.empty:
        application_status = (
            applications["status"]
            .astype(str)
            .str.upper()
        )

        queued = int(
            (application_status == "QUEUED").sum()
        )

        sent = int(
            (application_status == "SENT").sum()
        )

        failed = int(
            (application_status == "FAILED").sum()
        )

    total_jobs = len(jobs)

    metric_cols = st.columns(4)

    metric_cols[0].metric(
        "Total Jobs",
        total_jobs,
    )

    metric_cols[1].metric(
        "Applications Queued",
        queued,
    )

    metric_cols[2].metric(
        "Applications Sent",
        sent,
    )

    metric_cols[3].metric(
        "Application Failures",
        failed,
    )

    # -----------------------------------------------------
    # System health
    # -----------------------------------------------------

    st.subheader("System Health")

    health_cols = st.columns(3)

    # Database
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))

        health_cols[0].success(
            "🟢 Database: HEALTHY"
        )

    except Exception as exc:
        health_cols[0].error(
            f"🔴 Database: ERROR\n{exc}"
        )

    # Groq
    log_text = load_logs(500)

    if "429 Too Many Requests" in log_text:
        health_cols[1].warning(
            "🟡 Groq: RATE LIMITED"
        )
    elif "api.groq.com" in log_text:
        health_cols[1].success(
            "🟢 Groq: ACTIVE"
        )
    else:
        health_cols[1].info(
            "⚪ Groq: NO RECENT ACTIVITY"
        )

    # Telegram
    if "Telegram job listener started" in log_text:
        health_cols[2].success(
            "🟢 Telegram: RUNNING"
        )
    elif "Telegram connected" in log_text:
        health_cols[2].warning(
            "🟡 Telegram: CONNECTED"
        )
    else:
        health_cols[2].warning(
            "⚪ Telegram: UNKNOWN"
        )

    # -----------------------------------------------------
    # Jobs
    # -----------------------------------------------------

    st.subheader("Recent Jobs")

    if jobs.empty:
        st.info("No jobs stored yet.")
    else:
        st.dataframe(
            jobs,
            use_container_width=True,
            hide_index=True,
        )


# ---------------------------------------------------------
# ENRICHMENT TAB
# ---------------------------------------------------------

with tab_enrichment:

    st.subheader("🔎 Job Enrichment")

    st.write(
        "Find missing company, domain, application URL, "
        "and application email information."
    )

    try:
        enrichment_jobs = load_jobs()

        pending_jobs = enrichment_jobs[
            enrichment_jobs["status"]
            .astype(str)
            .str.upper()
            == "PENDING"
        ].copy()

        total_pending = len(pending_jobs)

        missing_company = int(
            pending_jobs["company_name"].isna().sum()
        )

        missing_email = int(
            pending_jobs["application_email"].isna().sum()
        )

        missing_url = int(
            pending_jobs["application_url"].isna().sum()
        )

        c1, c2, c3, c4 = st.columns(4)

        c1.metric(
            "Pending Jobs",
            total_pending,
        )

        c2.metric(
            "Missing Company",
            missing_company,
        )

        c3.metric(
            "Missing Email",
            missing_email,
        )

        c4.metric(
            "Missing Application URL",
            missing_url,
        )

        st.divider()

        if total_pending == 0:

            st.success(
                "✅ No pending jobs require enrichment."
            )

        else:

            st.warning(
                f"{total_pending} jobs are waiting for enrichment."
            )

            st.dataframe(
                pending_jobs[
                    [
                        "id",
                        "company_name",
                        "role",
                        "application_email",
                        "application_url",
                        "source_channel",
                        "created_at",
                    ]
                ],
                use_container_width=True,
                hide_index=True,
            )

            st.divider()

            enrichment_limit = st.number_input(
                "Jobs to process",
                min_value=1,
                max_value=50,
                value=min(10, total_pending),
                step=1,
            )

            if st.button(
                "🚀 Run Enrichment",
                type="primary",
                use_container_width=True,
            ):

                progress = st.progress(0)
                status_message = st.empty()

                status_message.info(
                    f"Enriching up to {enrichment_limit} jobs..."
                )

                try:
                    worker = EnrichmentWorker()

                    processed = asyncio.run(
                        worker.run_once(
                            limit=int(enrichment_limit)
                        )
                    )

                    progress.progress(100)

                    status_message.success(
                        f"✅ Enrichment finished. "
                        f"{processed} jobs processed."
                    )

                    st.rerun()

                except Exception as exc:

                    progress.progress(100)

                    status_message.error(
                        f"❌ Enrichment failed: {exc}"
                    )

    except Exception as exc:

        st.error(
            f"Unable to load enrichment data: {exc}"
        )


# ---------------------------------------------------------
# APPLICATIONS TAB
# ---------------------------------------------------------

# ---------------------------------------------------------
# APPLICATIONS TAB
# ---------------------------------------------------------

with tab_applications:

    st.subheader("📨 Applications")

    # -----------------------------------------------------
    # Resume upload
    # -----------------------------------------------------

    st.markdown("### 📄 Resume")

    resume_path = Path(settings.resume_path)

    uploaded_resume = st.file_uploader(
        "Upload your resume (PDF)",
        type=["pdf"],
        key="resume_uploader",
    )

    if uploaded_resume is not None:
        resume_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        resume_path.write_bytes(
            uploaded_resume.getbuffer()
        )

        st.success(
            f"✅ Active resume: {resume_path.name}"
        )

    elif resume_path.exists():
        st.success(
            f"✅ Active resume: {resume_path.name}"
        )

    else:
        st.warning(
            "⚠️ No resume uploaded yet."
        )

    st.divider()

    # -----------------------------------------------------
    # Find enriched jobs ready for application
    # -----------------------------------------------------

    st.markdown("### 🎯 Ready to Apply")

    try:
        application_jobs = load_jobs()

        application_jobs["status"] = (
            application_jobs["status"]
            .astype(str)
            .str.upper()
        )

        # Only enriched jobs with an application email.
        ready_jobs = application_jobs[
            (application_jobs["status"] == "ENRICHED")
            & (
                application_jobs["application_email"]
                .notna()
            )
            & (
                application_jobs["application_email"]
                .astype(str)
                .str.strip()
                != ""
            )
        ].copy()

        if ready_jobs.empty:

            st.info(
                "No enriched jobs with a valid application "
                "email are available yet."
            )

            st.write(
                "Go to **🔎 Enrichment** and run enrichment "
                "for your pending jobs first."
            )

        else:

            # -------------------------------------------------
            # Job selector
            # -------------------------------------------------

            ready_jobs["label"] = (
                ready_jobs["company_name"]
                .fillna("Unknown Company")
                .astype(str)
                + " — "
                + ready_jobs["role"]
                .fillna("Unknown Role")
                .astype(str)
                + " — "
                + ready_jobs["application_email"]
                .astype(str)
            )

            selected_label = st.selectbox(
                "Select job",
                ready_jobs["label"].tolist(),
                key="application_job_selector",
            )

            selected_job = ready_jobs[
                ready_jobs["label"] == selected_label
            ].iloc[0]

            selected_job_id = int(
                selected_job["id"]
            )

            # -------------------------------------------------
            # Job details
            # -------------------------------------------------

            st.markdown("### Job Details")

            d1, d2 = st.columns(2)

            with d1:

                st.write(
                    f"**Company:** "
                    f"{selected_job['company_name']}"
                )

                st.write(
                    f"**Role:** "
                    f"{selected_job['role']}"
                )

                st.write(
                    f"**Recruiter:** "
                    f"{selected_job['application_email']}"
                )

            with d2:

                st.write(
                    f"**Source:** "
                    f"{selected_job['source_channel']}"
                )

                application_url = (
                    selected_job["application_url"]
                )

                if (
                    pd.isna(application_url)
                    or not str(application_url).strip()
                ):
                    st.write(
                        "**Application URL:** Not found"
                    )
                else:
                    st.write(
                        f"**Application URL:** "
                        f"{application_url}"
                    )

            st.divider()

            # -------------------------------------------------
            # Email
            # -------------------------------------------------

            st.markdown("### ✉️ Application Email")

            # Store selected job ID.
            st.session_state[
                "selected_application_job_id"
            ] = selected_job_id

            # Generate preview button.
            if st.button(
                "✍️ Generate Email Preview",
                use_container_width=True,
                key="generate_email",
            ):

                try:

                    from app.email.composer import (
                        EmailComposer,
                    )

                    composer = EmailComposer()

                    skills = None

                    if "required_skills" in selected_job.index:
                        raw_skills = selected_job[
                            "required_skills"
                        ]

                        if not pd.isna(raw_skills):
                            skills = str(raw_skills)

                    preview_body = composer.compose(
                        company_name=str(
                            selected_job["company_name"]
                        ),
                        role=str(
                            selected_job["role"]
                        ),
                        skills=skills,
                    )

                    st.session_state[
                        "email_preview"
                    ] = preview_body

                    st.success(
                        "✅ Email generated."
                    )

                except Exception as exc:

                    st.error(
                        f"Could not generate email: {exc}"
                    )

            # -------------------------------------------------
            # Preview
            # -------------------------------------------------

            email_preview = st.session_state.get(
                "email_preview"
            )

            if email_preview:

                subject = (
                    f"Application for "
                    f"{selected_job['role']}"
                )

                st.text_input(
                    "Subject",
                    value=subject,
                    disabled=True,
                    key="email_subject_preview",
                )

                st.text_area(
                    "Email body",
                    value=email_preview,
                    height=300,
                    key="email_body_preview",
                )

                st.divider()

                # -------------------------------------------------
                # SEND BUTTON
                # -------------------------------------------------

                send_col1, send_col2 = st.columns(2)

                with send_col1:

                    if st.button(
                        "📤 SEND EMAIL NOW",
                        type="primary",
                        use_container_width=True,
                        key="send_email_now",
                    ):

                        if not resume_path.exists():

                            st.error(
                                "Please upload your PDF resume first."
                            )

                        elif (
                            resume_path.suffix.lower()
                            != ".pdf"
                        ):

                            st.error(
                                "Resume must be a PDF."
                            )

                        else:

                            try:

                                from app.services.manual_application_service import (
                                    ManualApplicationService,
                                )

                                service = (
                                    ManualApplicationService()
                                )

                                success, result = (
                                    service.send_now(
                                        job_id=selected_job_id,
                                        resume_path=resume_path,
                                    )
                                )

                                if success:

                                    if settings.email_dry_run:

                                        st.warning(
                                            "🧪 DRY RUN ENABLED — "
                                            "the email was NOT actually "
                                            "sent."
                                        )

                                        st.success(
                                            "✅ Email pipeline completed."
                                        )

                                    else:

                                        st.success(
                                            "✅ EMAIL SENT SUCCESSFULLY."
                                        )

                                    # Clear preview.
                                    st.session_state.pop(
                                        "email_preview",
                                        None,
                                    )

                                else:

                                    st.error(
                                        f"❌ Email failed: {result}"
                                    )

                            except Exception as exc:

                                st.error(
                                    f"❌ Send failed: {exc}"
                                )

                with send_col2:

                    if st.button(
                        "🧹 Clear Preview",
                        use_container_width=True,
                        key="clear_email",
                    ):

                        st.session_state.pop(
                            "email_preview",
                            None,
                        )

                        st.rerun()

    except Exception as exc:

        st.error(
            f"Unable to load application jobs: {exc}"
        )
# ---------------------------------------------------------
# LOGS TAB
# ---------------------------------------------------------

with tab_logs:

    st.subheader("📜 Live Logs")

    st.code(
        load_logs(300),
        language="text",
    )

    st.caption(
        "Click Refresh Dashboard to load the latest logs."
    )