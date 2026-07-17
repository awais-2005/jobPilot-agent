from typing import TypedDict, Optional, Annotated
import operator


class JobRecord(TypedDict):
    job_id: str
    dedupe_key: str
    source: str
    title: str
    company: str
    url: str
    description: str
    location: Optional[str]
    remote: bool
    posted_date: Optional[str]
    salary_text: Optional[str]
    match_score: float
    contact_email: Optional[str]


class AgentState(TypedDict):
    run_id: str
    raw_jobs: Annotated[list[JobRecord], operator.add]
    filtered_jobs: list[JobRecord]
    current_job: Optional[JobRecord]
    job_requirements: Optional[dict]
    already_applied: bool
    active_resume_docx_key: str
    tailored_docx_key: Optional[str]
    tailored_cover_letter: Optional[str]
    evidence_trace: list[dict]
    submitted_pdf_key: Optional[str]
    application_result: Optional[dict]
    outreach_result: Optional[dict]
    application_results: Annotated[list[dict], operator.add]
    outreach_results: Annotated[list[dict], operator.add]
    manual_followups: Annotated[list[dict], operator.add]
    paused: bool
    errors: Annotated[list[str], operator.add]


class InboxState(TypedDict):
    since_timestamp: str
    new_messages: Annotated[list[dict], operator.add]
    current_message: Optional[dict]
    classification_result: Optional[dict]
    processed_count: int
    errors: Annotated[list[str], operator.add]


class DigestState(TypedDict):
    digest_date: str      # UTC calendar date this digest covers, e.g. "2026-07-16"
    stats: Optional[dict]
    errors: Annotated[list[str], operator.add]
