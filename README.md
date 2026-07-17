# JobPilot Backend

JobPilot is a single-user, fully autonomous AI job-search agent. Designed to run on free-tier services, JobPilot automatically discovers, tailors, applies, and conducts cold outreach for job listings with zero manual intervention required. 

A Next.js dashboard (built separately) pairs with this backend to allow you to log in, review runs, adjust settings, and pause/resume the agent.

## 🚀 Features

- **Autonomous Discovery**: Integrates with ~9 free/freemium job APIs (Adzuna, Jooble, SerpAPI, RemoteOK, Remotive, Arbeitnow, Himalayas, Jobicy, Theirstack) to find new listings.
- **Deduplication & Scoring**: Automatically dedupes listings against previously seen jobs and scores them against your active resume.
- **Evidence-Based Tailoring**: Modifies your `.docx` resume and drafts custom cover letters using Gemini Flash. Includes a strict **evidence-trace validator** to ensure no fabricated experience is ever added.
- **Automated Applying**: Uses headless Playwright to automatically fill out and submit ATS forms.
- **Cold Outreach**: Sends personalized cold emails via the Gmail API when contact details are found but no apply URL is available (or in parallel).
- **Inbox Polling**: Polls your Gmail inbox, uses LLMs to classify replies (e.g., "Interview Scheduled", "Rejected"), updates the dashboard, and immediately notifies you of urgent replies.
- **Daily Digest**: Aggregates daily activity (jobs found, applications submitted, emails sent, replies received) and posts a summary to Discord.
- **100% Serverless/Free-Tier Architecture**: Data is stored in Cloudflare D1 (SQLite) and files in Cloudflare R2. Orchestration relies on FastAPI + LangGraph.

## 🛠️ Tech Stack

- **Language:** Python 3.11+
- **API Framework:** FastAPI
- **Agent Orchestration:** LangGraph (`StateGraph`)
- **LLM Engine:** Google Gemini API (Flash-tier) for structured JSON generation
- **Browser Automation:** Playwright (Python, async, headless)
- **Database:** Cloudflare D1 (accessed via HTTP `/query` REST API)
- **File Storage:** Cloudflare R2 (accessed via S3-compatible `boto3` client)
- **Document Processing:** `python-docx` for parsing/editing, CloudConvert API for `.docx` to `.pdf` conversion.
- **Integrations:** Gmail API (OAuth2) and Discord Webhooks.

## 📁 Project Structure

```text
jobpilot-backend/
├── adapters/          # Job board API integration clients
├── agent/             # Core autonomous logic
│   ├── graph.py       # LangGraph definitions (Main, Inbox, Digest)
│   ├── runner.py      # Entrypoint for kicking off LangGraph runs
│   ├── state.py       # TypedDict schemas for LangGraph states
│   ├── recipes.py     # Fallback and specific Playwright ATS recipes
│   └── nodes/         # Individual graph nodes (Discovery, Apply, Tailoring, etc.)
├── api/               # FastAPI layer
│   ├── main.py        # App initialization and CORS setup
│   └── routes/        # Dashboard, settings, runs, auth, resume endpoints
├── config/            # Environment settings and configuration handling
├── core/              # Shared components (e.g., custom exceptions)
├── documents/         # Utilities for .docx manipulation and PDF conversion
├── integrations/      # Clients for external services (Gmail, Discord)
├── migrations/        # Cloudflare D1 SQL schema definitions
└── storage/           # Direct data layer (D1 REST, R2 S3 compatibility)
```

## ⚙️ Setup & Installation

### 1. Prerequisites
- Python 3.11 or higher
- A Cloudflare Account (for D1 and R2)
- Gemini API Key
- Google Cloud Console Project (for Gmail API OAuth credentials)
- Discord Server Webhook (for daily digests)

### 2. Install Dependencies
Clone the repository and install the Python dependencies:

```bash
git clone <repo-url>
cd jobPilot-backend
pip install -r requirements.txt
```

### 3. Install Playwright Browsers
Install the headless browsers required for automated applications:

```bash
playwright install chromium
```

### 4. Environment Variables
Copy the `.env.example` file to `.env` and fill in your actual credentials.

```bash
cp .env.example .env
```
Key required fields include your Cloudflare Account ID, API Token, D1 Database ID, R2 credentials, Gemini API key, Admin credentials, and optional API keys for job boards and CloudConvert.

### 5. Database Initialization
Execute the schema provided in `migrations/schema.sql` against your Cloudflare D1 database. 

## 🏃 Running the Application

Start the FastAPI development server:

```bash
uvicorn api.main:app --host 0.0.0.0 --port 8000
```

The API will be available at `http://localhost:8000`. You can access the automatic Swagger UI documentation at `http://localhost:8000/docs`.

## ⏱️ Scheduling

JobPilot relies on an external scheduler (like `cron-jobs.com` or a local cron daemon) to trigger agent workflows automatically.

You must configure scheduled `POST` requests to the following endpoints, authenticated via the `CRON_SHARED_SECRET` in the `Authorization` or custom shared secret header:

- `POST /api/run-cycle`: Triggers a full run (discovery, tailoring, apply, outreach). Recommended: Every 4–6 hours.
- `POST /api/poll-inbox`: Checks Gmail for replies and categorizes them. Recommended: Every 1-2 hours.
- `POST /api/daily-digest`: Aggregates the day's events and posts to Discord. Recommended: Once daily.

## 🛡️ Safety & Guardrails

- **Strict Deduplication:** D1 enforces unique constraints to guarantee that the agent never applies to the same job or emails the same contact twice.
- **Evidence Trace:** LLM interactions must cite existing text in your original resume. Any bullet point or cover letter claim without a resolving `evidence_from` pointer is silently stripped.
- **Hard Rate Limits:** Adheres strictly to the `daily_application_cap` and `daily_email_cap` values defined in your Settings.
- **Zero Hallucination Tolerance:** The blocked-form fallback detects CAPTCHAs, un-parsable multi-step wizards, or login walls, gracefully skipping the job and moving it to "Manual Follow-up Needed" rather than guessing. 
