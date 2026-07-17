from typing import Literal

from pydantic import BaseModel


JobSource = Literal[
    "adzuna",
    "jooble",
    "serpapi",
    "remoteok",
    "remotive",
    "arbeitnow",
    "himalayas",
    "jobicy",
    "theirstack",
]

ApplicationStatus = Literal[
    "Discovered",
    "Tailored",
    "Applied",
    "Cold Emailed",
    "Replied",
    "Interview Scheduled",
    "Rejected",
    "Manual Follow-up Needed",
    "Skipped - Duplicate",
    "Skipped - Below Threshold",
]

EmailClassification = Literal[
    "interview_invite",
    "oa_test",
    "rejection",
    "more_info",
    "offer",
    "other",
]


class JobModel(BaseModel):
    job_id: str
    dedupe_key: str
    source: JobSource
    title: str
    company: str
    url: str
    location: str | None
    remote: bool
    posted_date: str | None
    salary_text: str | None
    match_score: float
    contact_email: str | None
    discovered_at: str

    model_config = {"populate_by_name": True}


class ApplicationModel(BaseModel):
    application_id: str
    job_id: str
    dedupe_key: str
    resume_docx_key: str
    submitted_pdf_key: str | None
    cover_letter: str | None
    status: ApplicationStatus
    screenshot_key: str | None
    applied_at: str | None
    run_id: str | None
    job: JobModel | None = None

    model_config = {"populate_by_name": True}


class OutreachModel(BaseModel):
    outreach_id: str
    job_id: str
    recipient_email: str
    resume_pdf_key: str | None
    sent_at: str | None
    gmail_message_id: str | None
    run_id: str | None
    job: JobModel | None = None

    model_config = {"populate_by_name": True}


class EmailThreadModel(BaseModel):
    thread_id: str
    application_id: str | None
    outreach_id: str | None
    classification: EmailClassification
    confidence: float
    received_at: str
    is_urgent: bool
    needs_manual_review: bool

    model_config = {"populate_by_name": True}


class RunModel(BaseModel):
    run_id: str
    started_at: str
    finished_at: str | None
    jobs_discovered: int
    jobs_tailored: int
    applications_submitted: int
    emails_sent: int
    duplicates_skipped: int
    errors: list[str]

    model_config = {"populate_by_name": True}


class ResumeVersionModel(BaseModel):
    resume_id: str
    r2_key: str
    filename: str
    uploaded_at: str
    is_active: bool

    model_config = {"populate_by_name": True}


class SettingsModel(BaseModel):
    daily_application_cap: int
    daily_email_cap: int
    match_score_threshold: float
    enabled_sources: list[str]
    paused: bool
    active_resume_docx_key: str | None

    model_config = {"populate_by_name": True}


class DashboardTodayModel(BaseModel):
    jobs_discovered: int
    applications_submitted: int
    emails_sent: int
    duplicates_skipped: int
    replies_received: int

    model_config = {"populate_by_name": True}


class DashboardSummaryModel(BaseModel):
    today: DashboardTodayModel
    paused: bool
    last_run: RunModel | None

    model_config = {"populate_by_name": True}
