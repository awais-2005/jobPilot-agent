from __future__ import annotations

import json
import logging
import re
from email.utils import parseaddr
from typing import Any

import httpx

from agent import ids
from agent.state import InboxState
from config.config import get_settings
from integrations import discord_client, gmail_client
from storage import d1_client

logger = logging.getLogger(__name__)

CONFIDENCE_THRESHOLD = 0.7
GEMINI_MODEL = "gemini-2.0-flash"
GEMINI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
GEMINI_TIMEOUT_SECONDS = 30.0
CLASSIFICATION_MAX_OUTPUT_TOKENS = 160
EMAIL_CLASSIFICATIONS = {
    "interview_invite",
    "oa_test",
    "rejection",
    "more_info",
    "offer",
    "other",
}


async def poll_inbox(state: InboxState) -> dict:
    messages = await gmail_client.list_new_messages(state["since_timestamp"])
    matched_messages: list[dict] = []
    errors: list[str] = []

    for message in messages:
        try:
            match = await match_message_to_record(message)
        except Exception as exc:  # noqa: BLE001 - one malformed message should not stop polling
            errors.append(f"Failed to match Gmail message {message.get('id')}: {exc}")
            continue
        if match is not None:
            enriched = dict(message)
            enriched["match"] = match
            matched_messages.append(enriched)

    update: dict = {"new_messages": matched_messages}
    if errors:
        update["errors"] = errors
    return update


async def match_message_to_record(message: dict) -> dict | None:
    sender_email = _sender_email(message)
    sender_domain = _email_domain(sender_email)
    subject = str(message.get("subject") or "")
    if not sender_domain:
        return None

    outreach_match = await _match_outreach(sender_domain, subject)
    if outreach_match is not None:
        return outreach_match

    application_match = await _match_application(sender_domain, subject)
    if application_match is not None:
        return application_match

    return None


async def classify_reply(state: InboxState) -> dict:
    message = state["current_message"]
    if message is None:
        return {"classification_result": {"classification": "other", "confidence": 0.0}}

    try:
        result = await _classify_with_gemini(message)
    except Exception:  # noqa: BLE001 - fall back to deterministic conservative classification
        logger.warning("Reply classification failed for %s; using fallback", message.get("id"))
        result = _fallback_classification(message)

    return {"classification_result": _normalize_classification(result)}


async def flag_if_urgent(state: InboxState) -> dict:
    # Phase 10 must wire classify_reply -> flag_if_urgent ->
    # update_application_status so update_application_status can persist the
    # is_urgent value on the email_threads row in the same insert.
    result = state["classification_result"] or {"classification": "other", "confidence": 0.0}
    is_urgent = result.get("classification") in ("interview_invite", "oa_test")
    return {"classification_result": {**result, "is_urgent": is_urgent}}


async def update_application_status(state: InboxState) -> dict:
    message = state["current_message"]
    result = state["classification_result"] or {}
    if message is None:
        return {"processed_count": 0}

    match = message.get("match") or await match_message_to_record(message)
    if match is None:
        return {"processed_count": 0}

    classification = str(result.get("classification") or "other")
    confidence = float(result.get("confidence") or 0.0)
    # Kept as a module constant because the fixed frontend Settings contract
    # has no reply_confidence_threshold field.
    needs_review = confidence < CONFIDENCE_THRESHOLD
    is_urgent = bool(result.get("is_urgent", False))

    await d1_client.insert_email_thread(
        {
            "thread_id": ids.new_id("thread"),
            "application_id": match.get("application_id"),
            "outreach_id": match.get("outreach_id"),
            "classification": classification,
            "confidence": confidence,
            "received_at": _normalize_received_at(message.get("internal_date")),
            "is_urgent": is_urgent,
            "needs_manual_review": needs_review,
        }
    )

    if not needs_review and match.get("application_id"):
        mapped_status = _classification_to_application_status(classification)
        if mapped_status is not None:
            await d1_client.update_application(match["application_id"], {"status": mapped_status})

    return {"processed_count": 1}


async def notify(state: InboxState) -> dict:
    result = state["classification_result"] or {}
    if not result.get("is_urgent"):
        return {}

    message = state["current_message"] or {}
    subject = message.get("subject") or "(no subject)"
    await discord_client.send_discord_message(f"Urgent reply: {subject}")
    return {}


async def _match_outreach(sender_domain: str, subject: str) -> dict | None:
    rows = await d1_client.d1_execute(
        """
        SELECT o.outreach_id, o.recipient_email, j.company, j.title
        FROM outreach o
        LEFT JOIN jobs j ON o.job_id = j.job_id
        ORDER BY o.sent_at DESC
        LIMIT 200
        """,
        [],
    )
    subject_norm = _normalize_text(subject)
    for row in rows:
        recipient_domain = _email_domain(row.get("recipient_email"))
        if sender_domain == recipient_domain:
            return {"application_id": None, "outreach_id": row["outreach_id"]}
        if recipient_domain and sender_domain.endswith(f".{recipient_domain}"):
            return {"application_id": None, "outreach_id": row["outreach_id"]}
        if _subject_mentions_job(subject_norm, row):
            return {"application_id": None, "outreach_id": row["outreach_id"]}
    return None


async def _match_application(sender_domain: str, subject: str) -> dict | None:
    rows = await d1_client.d1_execute(
        """
        SELECT a.application_id, j.company, j.title
        FROM applications a
        LEFT JOIN jobs j ON a.job_id = j.job_id
        ORDER BY a.applied_at DESC
        LIMIT 200
        """,
        [],
    )
    subject_norm = _normalize_text(subject)
    for row in rows:
        company_tokens = _company_tokens(row.get("company") or "")
        if any(token in sender_domain for token in company_tokens):
            return {"application_id": row["application_id"], "outreach_id": None}
        if _subject_mentions_job(subject_norm, row):
            return {"application_id": row["application_id"], "outreach_id": None}
    return None


async def _classify_with_gemini(message: dict) -> dict:
    settings = get_settings()
    if not settings.GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY is not configured")

    prompt = _classification_prompt(message)
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "maxOutputTokens": CLASSIFICATION_MAX_OUTPUT_TOKENS,
            "responseMimeType": "application/json",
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

    text = data["candidates"][0]["content"]["parts"][0]["text"]
    return json.loads(text)


def _classification_prompt(message: dict) -> str:
    return (
        "Classify this recruiter or hiring-team email reply. "
        "Return ONLY valid JSON with exactly these keys: "
        '{"classification": "interview_invite|oa_test|rejection|more_info|offer|other", '
        '"confidence": 0.0}. Confidence must be between 0 and 1.\n\n'
        f"From: {message.get('from', '')}\n"
        f"Subject: {message.get('subject', '')}\n"
        f"Snippet: {message.get('snippet', '')}\n"
    )


def _fallback_classification(message: dict) -> dict:
    text = f"{message.get('subject', '')} {message.get('snippet', '')}".lower()
    if any(term in text for term in ("interview", "meet", "schedule a call", "calendly")):
        return {"classification": "interview_invite", "confidence": 0.72}
    if any(term in text for term in ("assessment", "coding test", "online test", "take-home", "oa")):
        return {"classification": "oa_test", "confidence": 0.72}
    if any(term in text for term in ("unfortunately", "not moving forward", "not selected", "reject")):
        return {"classification": "rejection", "confidence": 0.75}
    if any(term in text for term in ("offer", "congratulations")):
        return {"classification": "offer", "confidence": 0.75}
    if any(term in text for term in ("more information", "details", "clarify", "question")):
        return {"classification": "more_info", "confidence": 0.7}
    return {"classification": "other", "confidence": 0.5}


def _normalize_classification(result: dict) -> dict:
    classification = str(result.get("classification") or "other")
    if classification not in EMAIL_CLASSIFICATIONS:
        classification = "other"
    try:
        confidence = float(result.get("confidence", 0.0))
    except (TypeError, ValueError):
        confidence = 0.0
    return {"classification": classification, "confidence": max(0.0, min(1.0, confidence))}


def _classification_to_application_status(classification: str) -> str | None:
    if classification in {"interview_invite", "oa_test"}:
        return "Interview Scheduled"
    if classification == "rejection":
        return "Rejected"
    # The fixed ApplicationStatus enum has no "Offer" state, so a high
    # confidence offer maps to the closest positive status while the exact
    # offer classification remains visible on the email_threads row.
    if classification == "offer":
        return "Interview Scheduled"
    return None


def _sender_email(message: dict) -> str:
    _name, address = parseaddr(str(message.get("from") or ""))
    return address.lower()


def _email_domain(email: str | None) -> str:
    value = (email or "").strip().lower()
    if "@" not in value:
        return ""
    return value.rsplit("@", 1)[1]


def _company_tokens(company: str) -> list[str]:
    stopwords = {"inc", "llc", "ltd", "limited", "corp", "corporation", "company", "co", "labs", "technologies", "technology"}
    tokens = re.findall(r"[a-z0-9]+", company.lower())
    return [token for token in tokens if len(token) >= 3 and token not in stopwords]


def _subject_mentions_job(subject_norm: str, row: dict) -> bool:
    company_tokens = _company_tokens(row.get("company") or "")
    title_tokens = [token for token in re.findall(r"[a-z0-9]+", (row.get("title") or "").lower()) if len(token) >= 4]
    if company_tokens and any(token in subject_norm for token in company_tokens):
        return True
    if title_tokens and sum(1 for token in title_tokens if token in subject_norm) >= min(2, len(title_tokens)):
        return True
    return False


def _normalize_text(value: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", value.lower()))


def _normalize_received_at(value: Any) -> str:
    text = str(value or "")
    if not text:
        return ids.now_iso()
    if text.isdigit():
        from datetime import datetime, timezone

        return datetime.fromtimestamp(int(text) / 1000, timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    return text
