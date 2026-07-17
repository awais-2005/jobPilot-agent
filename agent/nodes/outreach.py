from __future__ import annotations

import logging
import re
from datetime import datetime, timezone

import httpx

from agent import ids
from agent.state import AgentState
from config.config import get_settings
from documents.docx_to_pdf import convert_docx_to_pdf
from integrations import gmail_client
from storage import d1_client, r2_client

logger = logging.getLogger(__name__)

PDF_CONTENT_TYPE = "application/pdf"
GEMINI_MODEL = "gemini-2.0-flash"
GEMINI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
GEMINI_TIMEOUT_SECONDS = 30.0
OUTREACH_MAX_OUTPUT_TOKENS = 260


async def recheck_dedupe_for_recipient(state: AgentState) -> dict:
    job = state["current_job"]
    if job is None or not job.get("contact_email"):
        return {"already_applied": False}

    existing = await d1_client.get_outreach_by_recipient(_normalize_email(job["contact_email"]))
    return {"already_applied": bool(existing)}


async def send_cold_email(state: AgentState) -> dict:
    job = state["current_job"]
    if job is None:
        return _outreach_update("failed", "missing current job")

    recipient = _normalize_email(job.get("contact_email"))
    if not recipient or state["already_applied"]:
        return _outreach_update("skipped", None)

    settings_row = await d1_client.get_settings()
    sent_today = await _emails_sent_today()
    if sent_today >= int(settings_row["daily_email_cap"]):
        return _outreach_update("capped", "daily cap reached")

    try:
        pdf_bytes = await _pdf_bytes_for_outreach(state)
        pdf_temp_key = f"pdf-temp/{job['job_id']}.pdf"
        await r2_client.upload_file(pdf_temp_key, pdf_bytes, PDF_CONTENT_TYPE)
    except Exception as exc:  # noqa: BLE001 - node failure becomes structured state
        logger.warning("Outreach PDF preparation failed for %s: %s", job["job_id"], exc)
        return _outreach_update("failed", str(exc))

    subject = f"Application for {job['title']} at {job['company']}"
    try:
        body = await _draft_outreach_email(job, state.get("evidence_trace") or [])
    except Exception as exc:  # noqa: BLE001 - keep outreach truthful even if LLM is unavailable
        logger.warning("Outreach body generation failed for %s: %s", job["job_id"], exc)
        body = _fallback_outreach_body(job, state.get("evidence_trace") or [])

    try:
        message_id = await gmail_client.send_email(
            recipient,
            subject,
            body,
            pdf_bytes,
            f"{_safe_filename_part(job['company'])}_resume.pdf",
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("Gmail send failed for %s: %s", recipient, exc)
        return _outreach_update("failed", str(exc))

    return {
        "outreach_result": {
            "status": "sent",
            "message_id": message_id,
            "pdf_key_temp": pdf_temp_key,
            "error": None,
        }
    }


async def log_outreach(state: AgentState) -> dict:
    job = state["current_job"]
    result = state.get("outreach_result") or {}
    if job is None or result.get("status") != "sent":
        return {"outreach_results": []}

    outreach_id = ids.new_id("outreach")
    final_pdf_key = f"outreach/{outreach_id}/resume.pdf"
    resume_pdf_key = await _copy_r2_object(result.get("pdf_key_temp"), final_pdf_key, PDF_CONTENT_TYPE)
    row = {
        "outreach_id": outreach_id,
        "job_id": job["job_id"],
        "recipient_email": _normalize_email(job["contact_email"]),
        "resume_pdf_key": resume_pdf_key,
        "sent_at": ids.now_iso(),
        "gmail_message_id": result["message_id"],
        "run_id": state["run_id"],
    }

    try:
        await d1_client.insert_outreach(row)
    except Exception as exc:  # noqa: BLE001 - provider-specific uniqueness text
        if _is_unique_recipient_failure(exc):
            logger.warning("Skipped duplicate outreach row for %s: %s", row["recipient_email"], exc)
            return {"outreach_results": [row]}
        raise

    return {"outreach_results": [row]}


async def _emails_sent_today() -> int:
    today = datetime.now(timezone.utc).date().isoformat()
    rows = await d1_client.d1_execute(
        "SELECT COUNT(*) AS total FROM outreach WHERE sent_at LIKE ?",
        [f"{today}%"],
    )
    if not rows:
        return 0
    return int(rows[0].get("total", 0) or 0)


async def _pdf_bytes_for_outreach(state: AgentState) -> bytes:
    submitted_pdf_key = state.get("submitted_pdf_key")
    if submitted_pdf_key:
        return await r2_client.download_file(submitted_pdf_key)

    tailored_docx_key = state.get("tailored_docx_key")
    if not tailored_docx_key:
        raise RuntimeError("missing tailored resume docx")
    docx_bytes = await r2_client.download_file(tailored_docx_key)
    return await convert_docx_to_pdf(docx_bytes)


async def _draft_outreach_email(job: dict, evidence_trace: list[dict]) -> str:
    settings = get_settings()
    if not settings.GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY is not configured")

    prompt = _outreach_prompt(job, evidence_trace)
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "maxOutputTokens": OUTREACH_MAX_OUTPUT_TOKENS,
        },
    }
    async with httpx.AsyncClient(timeout=GEMINI_TIMEOUT_SECONDS) as client:
        response = await client.post(
            GEMINI_ENDPOINT.format(model=GEMINI_MODEL),
            params={"key": settings.GEMINI_API_KEY},
            json=payload,
        )
        response.raise_for_status()
        data = response.json()

    body = data["candidates"][0]["content"]["parts"][0]["text"].strip()
    return _trim_words(_strip_markdown_fences(body), 150)


def _outreach_prompt(job: dict, evidence_trace: list[dict]) -> str:
    evidence = _evidence_claims(evidence_trace)
    evidence_block = "\n".join(f"- {claim}" for claim in evidence) or "- No specific evidence available."
    return (
        "Write a concise cold outreach email under 150 words. "
        "Do not invent any skills, employers, tools, metrics, credentials, or experience. "
        "Reference only the evidenced points below, and only if they are useful. "
        "No markdown, no placeholders, no subject line.\n\n"
        f"Role: {job['title']}\n"
        f"Company: {job['company']}\n"
        f"Evidenced resume points:\n{evidence_block}\n"
    )


def _fallback_outreach_body(job: dict, evidence_trace: list[dict]) -> str:
    claims = _evidence_claims(evidence_trace)[:2]
    evidence_sentence = ""
    if claims:
        evidence_sentence = " My resume highlights " + " and ".join(claims) + "."
    body = (
        f"Hi,\n\n"
        f"I am reaching out about the {job['title']} role at {job['company']}. "
        f"I have attached my tailored resume for your review.{evidence_sentence}\n\n"
        "Thank you for your time."
    )
    return _trim_words(body, 150)


def _evidence_claims(evidence_trace: list[dict]) -> list[str]:
    claims: list[str] = []
    for item in evidence_trace:
        claim = item.get("claim") if isinstance(item, dict) else None
        if isinstance(claim, str) and claim.strip():
            claims.append(claim.strip())
    return claims


async def _copy_r2_object(source_key: str | None, final_key: str, content_type: str) -> str | None:
    if not source_key:
        return None
    data = await r2_client.download_file(source_key)
    return await r2_client.upload_file(final_key, data, content_type)


def _outreach_update(status: str, error: str | None) -> dict:
    return {"outreach_result": {"status": status, "error": error}}


def _normalize_email(value: str | None) -> str:
    return (value or "").strip().lower()


def _safe_filename_part(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", value.strip())
    return cleaned.strip("._") or "jobpilot"


def _trim_words(text: str, limit: int) -> str:
    words = text.split()
    if len(words) <= limit:
        return text.strip()
    return " ".join(words[:limit]).strip()


def _strip_markdown_fences(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```[a-zA-Z]*\s*", "", stripped)
        stripped = re.sub(r"\s*```$", "", stripped)
    return stripped.strip()


def _is_unique_recipient_failure(exc: Exception) -> bool:
    message = str(exc).lower()
    return "unique" in message and ("recipient_email" in message or "constraint" in message)
