CREATE TABLE jobs (
    job_id TEXT PRIMARY KEY,
    dedupe_key TEXT NOT NULL,
    source TEXT NOT NULL,
    title TEXT NOT NULL,
    company TEXT NOT NULL,
    url TEXT NOT NULL,
    location TEXT,
    remote INTEGER,
    posted_date TEXT,
    salary_text TEXT,
    match_score REAL,
    contact_email TEXT,
    discovered_at TEXT NOT NULL
);
CREATE INDEX idx_jobs_dedupe ON jobs(dedupe_key);

CREATE TABLE applications (
    application_id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL REFERENCES jobs(job_id),
    dedupe_key TEXT NOT NULL UNIQUE,
    resume_docx_key TEXT NOT NULL,
    submitted_pdf_key TEXT,
    cover_letter TEXT,
    status TEXT NOT NULL,
    screenshot_key TEXT,
    applied_at TEXT,
    run_id TEXT
);
CREATE INDEX idx_applications_status ON applications(status);
CREATE INDEX idx_applications_job ON applications(job_id);

CREATE TABLE outreach (
    outreach_id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL REFERENCES jobs(job_id),
    recipient_email TEXT NOT NULL UNIQUE,
    resume_pdf_key TEXT,
    sent_at TEXT,
    gmail_message_id TEXT,
    run_id TEXT
);

CREATE TABLE email_threads (
    thread_id TEXT PRIMARY KEY,
    application_id TEXT REFERENCES applications(application_id),
    outreach_id TEXT REFERENCES outreach(outreach_id),
    classification TEXT,
    confidence REAL,
    received_at TEXT,
    is_urgent INTEGER,
    needs_manual_review INTEGER
);

CREATE TABLE runs (
    run_id TEXT PRIMARY KEY,
    started_at TEXT,
    finished_at TEXT,
    jobs_discovered INTEGER,
    jobs_tailored INTEGER,
    applications_submitted INTEGER,
    emails_sent INTEGER,
    duplicates_skipped INTEGER,
    errors TEXT
);

CREATE TABLE resume_versions (
    resume_id TEXT PRIMARY KEY,
    r2_key TEXT NOT NULL,
    filename TEXT NOT NULL,
    uploaded_at TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE config (
    key TEXT PRIMARY KEY,
    value TEXT
    -- rows: daily_application_cap, daily_email_cap, match_score_threshold,
    --       enabled_sources (JSON list), paused ("true"/"false"), active_resume_docx_key
);
