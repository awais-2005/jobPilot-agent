import json
from datetime import datetime, timezone
from typing import Any

import httpx

from config.config import get_settings as get_app_settings
from core.errors import ConflictError, NotFoundError, ValidationError


DEFAULT_ENABLED_SOURCES = [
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

DEFAULT_CONFIG: dict[str, Any] = {
    "daily_application_cap": 10,
    "daily_email_cap": 5,
    "match_score_threshold": 65.0,
    "enabled_sources": DEFAULT_ENABLED_SOURCES,
    "paused": False,
    "active_resume_docx_key": None,
}


async def d1_execute(sql: str, params: list | None = None) -> list[dict]:
    settings = get_app_settings()
    url = (
        "https://api.cloudflare.com/client/v4/accounts/"
        f"{settings.CLOUDFLARE_ACCOUNT_ID}/d1/database/"
        f"{settings.D1_DATABASE_ID}/query"
    )
    headers = {"Authorization": f"Bearer {settings.CLOUDFLARE_API_TOKEN}"}
    payload = {"sql": sql, "params": params or []}

    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.post(url, headers=headers, json=payload)

    if response.status_code < 200 or response.status_code >= 300:
        raise RuntimeError(response.text)

    body = response.json()
    if not body.get("success"):
        raise RuntimeError(response.text)

    result = body.get("result") or []
    if not result:
        return []
    return result[0].get("results") or []


async def insert_job(job: dict) -> None:
    await d1_execute(
        """
        INSERT OR IGNORE INTO jobs (
            job_id, dedupe_key, source, title, company, url, location, remote,
            posted_date, salary_text, match_score, contact_email, discovered_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            job["job_id"],
            job["dedupe_key"],
            job["source"],
            job["title"],
            job["company"],
            job["url"],
            job.get("location"),
            _bool_to_int(job.get("remote", False)),
            job.get("posted_date"),
            job.get("salary_text"),
            float(job.get("match_score", 0.0)),
            job.get("contact_email"),
            job.get("discovered_at") or _now_iso(),
        ],
    )


async def get_job(job_id: str) -> dict | None:
    return await _fetch_one("SELECT * FROM jobs WHERE job_id = ? LIMIT 1", [job_id])


async def get_job_by_dedupe_key(dedupe_key: str) -> dict | None:
    return await _fetch_one(
        "SELECT * FROM jobs WHERE dedupe_key = ? LIMIT 1",
        [dedupe_key],
    )


async def list_jobs(
    page: int,
    page_size: int,
    source: str | None = None,
    search: str | None = None,
) -> tuple[list[dict], int]:
    where, params = _build_job_filters(source, search)
    rows = await d1_execute(
        f"""
        SELECT * FROM jobs
        {where}
        ORDER BY discovered_at DESC, job_id DESC
        LIMIT ? OFFSET ?
        """,
        [*params, page_size, _offset(page, page_size)],
    )
    total = await _count(f"SELECT COUNT(*) AS total FROM jobs {where}", params)
    return rows, total


async def update_job_match_score(job_id: str, match_score: float) -> None:
    await d1_execute(
        "UPDATE jobs SET match_score = ? WHERE job_id = ?",
        [match_score, job_id],
    )


async def insert_application(app: dict) -> None:
    await d1_execute(
        """
        INSERT INTO applications (
            application_id, job_id, dedupe_key, resume_docx_key,
            submitted_pdf_key, cover_letter, status, screenshot_key,
            applied_at, run_id
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            app["application_id"],
            app["job_id"],
            app["dedupe_key"],
            app["resume_docx_key"],
            app.get("submitted_pdf_key"),
            app.get("cover_letter"),
            app["status"],
            app.get("screenshot_key"),
            app.get("applied_at"),
            app.get("run_id"),
        ],
    )


async def get_application(application_id: str) -> dict | None:
    return await _fetch_one(
        "SELECT * FROM applications WHERE application_id = ? LIMIT 1",
        [application_id],
    )


async def get_application_by_dedupe_key(dedupe_key: str) -> dict | None:
    return await _fetch_one(
        "SELECT * FROM applications WHERE dedupe_key = ? LIMIT 1",
        [dedupe_key],
    )


async def list_applications(
    page: int,
    page_size: int,
    status: str | None = None,
    source: str | None = None,
    search: str | None = None,
) -> tuple[list[dict], int]:
    where, params = _build_application_filters(status, source, search)
    base = "FROM applications a LEFT JOIN jobs j ON a.job_id = j.job_id"
    rows = await d1_execute(
        f"""
        SELECT a.* {base}
        {where}
        ORDER BY a.applied_at DESC, a.application_id DESC
        LIMIT ? OFFSET ?
        """,
        [*params, page_size, _offset(page, page_size)],
    )
    total = await _count(f"SELECT COUNT(*) AS total {base} {where}", params)
    return rows, total


async def update_application(application_id: str, fields: dict) -> None:
    await _update_fields(
        "applications",
        "application_id",
        application_id,
        fields,
        {
            "submitted_pdf_key",
            "cover_letter",
            "status",
            "screenshot_key",
            "applied_at",
            "run_id",
            "resume_docx_key",
        },
    )


async def insert_outreach(o: dict) -> None:
    await d1_execute(
        """
        INSERT INTO outreach (
            outreach_id, job_id, recipient_email, resume_pdf_key,
            sent_at, gmail_message_id, run_id
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        [
            o["outreach_id"],
            o["job_id"],
            o["recipient_email"],
            o.get("resume_pdf_key"),
            o.get("sent_at"),
            o.get("gmail_message_id"),
            o.get("run_id"),
        ],
    )


async def get_outreach(outreach_id: str) -> dict | None:
    return await _fetch_one(
        "SELECT * FROM outreach WHERE outreach_id = ? LIMIT 1",
        [outreach_id],
    )


async def get_outreach_by_recipient(recipient_email: str) -> dict | None:
    return await _fetch_one(
        "SELECT * FROM outreach WHERE recipient_email = ? LIMIT 1",
        [recipient_email],
    )


async def list_outreach(
    page: int,
    page_size: int,
    search: str | None = None,
) -> tuple[list[dict], int]:
    where, params = _build_outreach_filters(search)
    base = "FROM outreach o LEFT JOIN jobs j ON o.job_id = j.job_id"
    rows = await d1_execute(
        f"""
        SELECT o.* {base}
        {where}
        ORDER BY o.sent_at DESC, o.outreach_id DESC
        LIMIT ? OFFSET ?
        """,
        [*params, page_size, _offset(page, page_size)],
    )
    total = await _count(f"SELECT COUNT(*) AS total {base} {where}", params)
    return rows, total


async def insert_email_thread(t: dict) -> None:
    await d1_execute(
        """
        INSERT INTO email_threads (
            thread_id, application_id, outreach_id, classification, confidence,
            received_at, is_urgent, needs_manual_review
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            t["thread_id"],
            t.get("application_id"),
            t.get("outreach_id"),
            t["classification"],
            float(t.get("confidence", 0.0)),
            t["received_at"],
            _bool_to_int(t.get("is_urgent", False)),
            _bool_to_int(t.get("needs_manual_review", False)),
        ],
    )


async def get_email_thread(thread_id: str) -> dict | None:
    return await _fetch_one(
        "SELECT * FROM email_threads WHERE thread_id = ? LIMIT 1",
        [thread_id],
    )


async def list_email_threads(
    page: int,
    page_size: int,
    needs_manual_review: bool | None = None,
    is_urgent: bool | None = None,
) -> tuple[list[dict], int]:
    filters: list[str] = []
    params: list[Any] = []
    if needs_manual_review is not None:
        filters.append("needs_manual_review = ?")
        params.append(_bool_to_int(needs_manual_review))
    if is_urgent is not None:
        filters.append("is_urgent = ?")
        params.append(_bool_to_int(is_urgent))
    where = _where(filters)

    rows = await d1_execute(
        f"""
        SELECT * FROM email_threads
        {where}
        ORDER BY received_at DESC, thread_id DESC
        LIMIT ? OFFSET ?
        """,
        [*params, page_size, _offset(page, page_size)],
    )
    total = await _count(
        f"SELECT COUNT(*) AS total FROM email_threads {where}",
        params,
    )
    return rows, total


async def update_email_thread_classification(
    thread_id: str,
    classification: str,
) -> dict:
    await d1_execute(
        """
        UPDATE email_threads
        SET classification = ?, needs_manual_review = 0
        WHERE thread_id = ?
        """,
        [classification, thread_id],
    )
    thread = await get_email_thread(thread_id)
    if thread is None:
        raise NotFoundError("Email thread not found.")
    return thread


async def insert_run(run_id: str, started_at: str) -> None:
    await d1_execute(
        """
        INSERT INTO runs (
            run_id, started_at, finished_at, jobs_discovered, jobs_tailored,
            applications_submitted, emails_sent, duplicates_skipped, errors
        ) VALUES (?, ?, NULL, 0, 0, 0, 0, 0, ?)
        """,
        [run_id, started_at, json.dumps([])],
    )


async def update_run(run_id: str, fields: dict) -> None:
    normalized = dict(fields)
    if "errors" in normalized and not isinstance(normalized["errors"], str):
        normalized["errors"] = json.dumps(normalized["errors"])
    await _update_fields(
        "runs",
        "run_id",
        run_id,
        normalized,
        {
            "started_at",
            "finished_at",
            "jobs_discovered",
            "jobs_tailored",
            "applications_submitted",
            "emails_sent",
            "duplicates_skipped",
            "errors",
        },
    )


async def get_run(run_id: str) -> dict | None:
    row = await _fetch_one("SELECT * FROM runs WHERE run_id = ? LIMIT 1", [run_id])
    return _normalize_run(row) if row is not None else None


async def list_runs(page: int, page_size: int) -> tuple[list[dict], int]:
    rows = await d1_execute(
        """
        SELECT * FROM runs
        ORDER BY started_at DESC, run_id DESC
        LIMIT ? OFFSET ?
        """,
        [page_size, _offset(page, page_size)],
    )
    total = await _count("SELECT COUNT(*) AS total FROM runs", [])
    return [_normalize_run(row) for row in rows], total


async def get_active_run() -> dict | None:
    row = await _fetch_one(
        """
        SELECT * FROM runs
        WHERE finished_at IS NULL
        ORDER BY started_at DESC, run_id DESC
        LIMIT 1
        """,
        [],
    )
    return _normalize_run(row) if row is not None else None


async def insert_resume_version(r: dict) -> None:
    await d1_execute(
        """
        INSERT INTO resume_versions (
            resume_id, r2_key, filename, uploaded_at, is_active
        ) VALUES (?, ?, ?, ?, ?)
        """,
        [
            r["resume_id"],
            r["r2_key"],
            r["filename"],
            r["uploaded_at"],
            _bool_to_int(r.get("is_active", False)),
        ],
    )


async def list_resume_versions() -> list[dict]:
    return await d1_execute(
        """
        SELECT * FROM resume_versions
        ORDER BY uploaded_at DESC, resume_id DESC
        """,
        [],
    )


async def get_resume_version(resume_id: str) -> dict | None:
    return await _fetch_one(
        "SELECT * FROM resume_versions WHERE resume_id = ? LIMIT 1",
        [resume_id],
    )


async def activate_resume_version(resume_id: str) -> dict:
    row = await get_resume_version(resume_id)
    if row is None:
        raise NotFoundError("Resume version not found.")

    await d1_execute("UPDATE resume_versions SET is_active = 0", [])
    await d1_execute(
        "UPDATE resume_versions SET is_active = 1 WHERE resume_id = ?",
        [resume_id],
    )
    await update_settings({"active_resume_docx_key": row["r2_key"]})

    activated = await get_resume_version(resume_id)
    if activated is None:
        raise NotFoundError("Resume version not found.")
    return activated


async def delete_resume_version(resume_id: str) -> None:
    row = await get_resume_version(resume_id)
    if row is None:
        raise NotFoundError("Resume version not found.")
    if bool(row.get("is_active")):
        raise ConflictError("Cannot delete the active resume version.")
    await d1_execute("DELETE FROM resume_versions WHERE resume_id = ?", [resume_id])


async def get_settings() -> dict:
    rows = await d1_execute("SELECT key, value FROM config", [])
    values = {row["key"]: row.get("value") for row in rows}

    enabled_sources_raw = values.get("enabled_sources")
    try:
        enabled_sources = (
            json.loads(enabled_sources_raw)
            if enabled_sources_raw
            else DEFAULT_ENABLED_SOURCES
        )
    except json.JSONDecodeError:
        enabled_sources = DEFAULT_ENABLED_SOURCES

    active_resume_docx_key = values.get("active_resume_docx_key") or None

    return {
        "daily_application_cap": _parse_int(
            values.get("daily_application_cap"),
            DEFAULT_CONFIG["daily_application_cap"],
        ),
        "daily_email_cap": _parse_int(
            values.get("daily_email_cap"),
            DEFAULT_CONFIG["daily_email_cap"],
        ),
        "match_score_threshold": _parse_float(
            values.get("match_score_threshold"),
            DEFAULT_CONFIG["match_score_threshold"],
        ),
        "enabled_sources": enabled_sources,
        "paused": _parse_bool(values.get("paused"), DEFAULT_CONFIG["paused"]),
        "active_resume_docx_key": active_resume_docx_key,
    }


async def update_settings(partial: dict) -> dict:
    allowed = set(DEFAULT_CONFIG)
    unknown = sorted(set(partial) - allowed)
    if unknown:
        raise ValidationError(f"Unsupported settings keys: {', '.join(unknown)}")

    for key, value in partial.items():
        await d1_execute(
            """
            INSERT INTO config (key, value)
            VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            [key, _serialize_setting(key, value)],
        )
    return await get_settings()


async def set_paused(paused: bool) -> None:
    await update_settings({"paused": paused})


async def compute_dashboard_summary() -> dict:
    today = datetime.now(timezone.utc).date().isoformat()
    like_today = f"{today}%"

    jobs_discovered = await _count(
        "SELECT COUNT(*) AS total FROM jobs WHERE discovered_at LIKE ?",
        [like_today],
    )
    applications_submitted = await _count(
        """
        SELECT COUNT(*) AS total FROM applications
        WHERE status = 'Applied' AND applied_at LIKE ?
        """,
        [like_today],
    )
    emails_sent = await _count(
        "SELECT COUNT(*) AS total FROM outreach WHERE sent_at LIKE ?",
        [like_today],
    )
    # Phase 4/6/7 skip rows should set applied_at to now so skipped jobs
    # are visible in the same daily dashboard and digest windows.
    duplicates_skipped = await _count(
        """
        SELECT COUNT(*) AS total FROM applications
        WHERE status LIKE 'Skipped%' AND applied_at LIKE ?
        """,
        [like_today],
    )
    replies_received = await _count(
        "SELECT COUNT(*) AS total FROM email_threads WHERE received_at LIKE ?",
        [like_today],
    )
    settings = await get_settings()
    last_run_row = await _fetch_one(
        """
        SELECT * FROM runs
        ORDER BY started_at DESC, run_id DESC
        LIMIT 1
        """,
        [],
    )

    return {
        "today": {
            "jobs_discovered": jobs_discovered,
            "applications_submitted": applications_submitted,
            "emails_sent": emails_sent,
            "duplicates_skipped": duplicates_skipped,
            "replies_received": replies_received,
        },
        "paused": settings["paused"],
        "last_run": _normalize_run(last_run_row) if last_run_row else None,
    }


async def _fetch_one(sql: str, params: list | None = None) -> dict | None:
    rows = await d1_execute(sql, params)
    return rows[0] if rows else None


async def _count(sql: str, params: list | None = None) -> int:
    rows = await d1_execute(sql, params)
    if not rows:
        return 0
    return int(rows[0].get("total", 0) or 0)


async def _update_fields(
    table: str,
    id_column: str,
    id_value: str,
    fields: dict,
    allowed_fields: set[str],
) -> None:
    if not fields:
        return

    unknown = sorted(set(fields) - allowed_fields)
    if unknown:
        raise ValidationError(f"Unsupported fields: {', '.join(unknown)}")

    assignments = ", ".join(f"{field} = ?" for field in fields)
    await d1_execute(
        f"UPDATE {table} SET {assignments} WHERE {id_column} = ?",
        [*fields.values(), id_value],
    )


def _build_job_filters(
    source: str | None,
    search: str | None,
) -> tuple[str, list[Any]]:
    filters: list[str] = []
    params: list[Any] = []
    if source:
        filters.append("source = ?")
        params.append(source)
    if search:
        _add_search_filter(filters, params, search, ["title", "company", "location"])
    return _where(filters), params


def _build_application_filters(
    status: str | None,
    source: str | None,
    search: str | None,
) -> tuple[str, list[Any]]:
    filters: list[str] = []
    params: list[Any] = []
    if status:
        filters.append("a.status = ?")
        params.append(status)
    if source:
        filters.append("j.source = ?")
        params.append(source)
    if search:
        _add_search_filter(
            filters,
            params,
            search,
            ["j.title", "j.company", "a.application_id"],
        )
    return _where(filters), params


def _build_outreach_filters(search: str | None) -> tuple[str, list[Any]]:
    filters: list[str] = []
    params: list[Any] = []
    if search:
        _add_search_filter(
            filters,
            params,
            search,
            ["j.title", "j.company", "o.recipient_email"],
        )
    return _where(filters), params


def _add_search_filter(
    filters: list[str],
    params: list[Any],
    search: str,
    columns: list[str],
) -> None:
    like = f"%{search.strip()}%"
    filters.append("(" + " OR ".join(f"{column} LIKE ?" for column in columns) + ")")
    params.extend([like] * len(columns))


def _where(filters: list[str]) -> str:
    return "WHERE " + " AND ".join(filters) if filters else ""


def _offset(page: int, page_size: int) -> int:
    safe_page = max(page, 1)
    safe_page_size = max(page_size, 1)
    return (safe_page - 1) * safe_page_size


def _normalize_run(row: dict) -> dict:
    normalized = dict(row)
    errors = normalized.get("errors")
    if isinstance(errors, str):
        try:
            parsed = json.loads(errors)
            normalized["errors"] = parsed if isinstance(parsed, list) else []
        except json.JSONDecodeError:
            normalized["errors"] = [errors] if errors else []
    elif errors is None:
        normalized["errors"] = []

    for key in (
        "jobs_discovered",
        "jobs_tailored",
        "applications_submitted",
        "emails_sent",
        "duplicates_skipped",
    ):
        normalized[key] = int(normalized.get(key) or 0)
    return normalized


def _serialize_setting(key: str, value: Any) -> str:
    if key == "enabled_sources":
        return json.dumps(value or [])
    if key == "paused":
        return "true" if bool(value) else "false"
    if key == "active_resume_docx_key":
        return "" if value is None else str(value)
    return str(value)


def _parse_bool(value: Any, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _parse_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _parse_float(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _bool_to_int(value: Any) -> int:
    return 1 if bool(value) else 0


def _now_iso() -> str:
    return (
        datetime.now(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )
