"""Phase 5: resume tailoring, evidence-trace validation, cover letter drafting.

Gemini is called directly over its REST API via httpx (same low-level-HTTP
style already used by storage.d1_client for Cloudflare) rather than pulling
in a separate SDK dependency.
"""

from __future__ import annotations

import json
import logging
from typing import Any

import httpx

from agent.state import AgentState
from config.config import get_settings
from documents.docx_tailor import apply_edits_to_docx, extract_resume_structure
from storage import r2_client

logger = logging.getLogger(__name__)

GEMINI_MODEL = "gemini-2.0-flash"
GEMINI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
GEMINI_TIMEOUT_SECONDS = 30.0

REQUIREMENTS_MAX_OUTPUT_TOKENS = 512
TAILORING_MAX_OUTPUT_TOKENS = 1024
COVER_LETTER_MAX_OUTPUT_TOKENS = 400


# ---------------------------------------------------------------------------
# parse_job_requirements
# ---------------------------------------------------------------------------


async def parse_job_requirements(state: AgentState) -> dict:
    job = state["current_job"]
    if job is None:
        return {"job_requirements": _empty_requirements()}

    base_prompt = _requirements_prompt(job["description"])

    try:
        raw = await _call_gemini_json(base_prompt, REQUIREMENTS_MAX_OUTPUT_TOKENS)
        return {"job_requirements": _validate_requirements_shape(json.loads(raw))}
    except Exception as first_exc:  # noqa: BLE001 - deliberate: retry once, then degrade gracefully
        logger.warning("Requirements parse attempt 1 failed for %s: %s", job["job_id"], first_exc)

    strict_prompt = base_prompt + "\n\nReturn ONLY valid JSON. No prose, no markdown code fences."
    try:
        raw = await _call_gemini_json(strict_prompt, REQUIREMENTS_MAX_OUTPUT_TOKENS)
        return {"job_requirements": _validate_requirements_shape(json.loads(raw))}
    except Exception as second_exc:  # noqa: BLE001
        message = f"Failed to parse job requirements for {job['job_id']} after retry: {second_exc}"
        logger.warning(message)
        return {"job_requirements": _empty_requirements(), "errors": [message]}


def _empty_requirements() -> dict:
    return {
        "must_have": [],
        "nice_to_have": [],
        "seniority_signal": "unknown",
        "ats_keywords": [],
    }


def _validate_requirements_shape(parsed: Any) -> dict:
    if not isinstance(parsed, dict):
        raise ValueError("Gemini requirements response was not a JSON object")
    return {
        "must_have": _string_list(parsed.get("must_have")),
        "nice_to_have": _string_list(parsed.get("nice_to_have")),
        "seniority_signal": str(parsed.get("seniority_signal") or "unknown"),
        "ats_keywords": _string_list(parsed.get("ats_keywords")),
    }


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if isinstance(item, (str, int, float))]


def _requirements_prompt(description: str) -> str:
    return (
        "You are analyzing a job posting to extract structured requirements. "
        "Only extract what is actually stated or clearly implied in the text below "
        "-- never invent a requirement that isn't there.\n\n"
        f"Job description:\n{description}\n\n"
        "Return a JSON object with exactly these keys:\n"
        '{"must_have": [string], "nice_to_have": [string], '
        '"seniority_signal": string, "ats_keywords": [string]}\n'
        "must_have: skills/qualifications explicitly required.\n"
        "nice_to_have: skills/qualifications mentioned as a bonus/plus.\n"
        'seniority_signal: one short phrase (e.g. "entry-level", "mid-level", '
        '"senior", "unclear") describing the seniority level implied.\n'
        "ats_keywords: notable keywords an ATS keyword scan would look for."
    )


# ---------------------------------------------------------------------------
# tailor_docx_resume
# ---------------------------------------------------------------------------


async def tailor_docx_resume(state: AgentState) -> dict:
    job = state["current_job"]
    assert job is not None, "tailor_docx_resume requires state['current_job'] to be set"

    resume_bytes = await r2_client.download_file(state["active_resume_docx_key"])
    structure = extract_resume_structure(resume_bytes)
    job_requirements = state.get("job_requirements") or _empty_requirements()

    errors: list[str] = []
    proposed_edits: list[dict] = []
    try:
        prompt = _tailoring_prompt(structure["paragraphs"], job_requirements)
        raw = await _call_gemini_json(prompt, TAILORING_MAX_OUTPUT_TOKENS)
        proposed_edits = _parse_edit_list(json.loads(raw))
    except Exception as exc:  # noqa: BLE001 - a tailoring failure should degrade, not crash the branch
        message = f"Tailoring LLM call failed for {job['job_id']}: {exc}"
        logger.warning(message)
        errors.append(message)

    valid_edits, rejected_edits = validate_evidence(proposed_edits, structure["full_text"])
    for rejected in rejected_edits:
        message = (
            f"Rejected unevidenced tailoring claim for {job['job_id']}: "
            f"{rejected.get('new_text', rejected)!r}"
        )
        logger.warning(message)
        errors.append(message)

    new_docx_bytes = apply_edits_to_docx(resume_bytes, valid_edits)
    temp_key = f"tailored-temp/{job['job_id']}.docx"
    await r2_client.upload_file(
        temp_key,
        new_docx_bytes,
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )

    # Only replace_text edits carry a claim/evidence pair; reorder edits
    # don't introduce new claims so they're excluded from the trace.
    evidence_trace = [
        {"claim": edit["new_text"], "evidence_from": edit["evidence_from"]}
        for edit in valid_edits
        if edit.get("action") == "replace_text"
    ]

    update: dict = {"tailored_docx_key": temp_key, "evidence_trace": evidence_trace}
    if errors:
        update["errors"] = errors
    return update


def validate_evidence(edits: list[dict], full_text: str) -> tuple[list[dict], list[dict]]:
    """Split edits into (valid, rejected) based on the evidence-trace rule.

    This is THE single most important safety function in the whole system
    (Master Context Block SS3.7): every replace_text edit's `evidence_from`
    must resolve to a case-insensitive substring match somewhere in the
    original resume's full text, or it is rejected outright. No fuzzy
    matching, no partial credit. reorder edits don't introduce new claims
    so they don't need an evidence_from and always pass through as valid.
    Anything with an unrecognized/missing action is rejected.
    """
    normalized_source = full_text.lower()
    valid: list[dict] = []
    rejected: list[dict] = []

    for edit in edits:
        action = edit.get("action")
        if action == "reorder":
            valid.append(edit)
            continue
        if action != "replace_text":
            rejected.append(edit)
            continue
        evidence = edit.get("evidence_from")
        if isinstance(evidence, str) and evidence.strip() and evidence.lower() in normalized_source:
            valid.append(edit)
        else:
            rejected.append(edit)

    return valid, rejected


def _parse_edit_list(parsed: Any) -> list[dict]:
    if isinstance(parsed, dict):
        parsed = parsed.get("edits", [])
    if not isinstance(parsed, list):
        return []

    edits: list[dict] = []
    for item in parsed:
        if not isinstance(item, dict):
            continue
        action = item.get("action")
        if (
            action == "replace_text"
            and "paragraph_index" in item
            and "new_text" in item
            and "evidence_from" in item
        ):
            try:
                edits.append(
                    {
                        "action": "replace_text",
                        "paragraph_index": int(item["paragraph_index"]),
                        "new_text": str(item["new_text"]),
                        "evidence_from": str(item["evidence_from"]),
                    }
                )
            except (TypeError, ValueError):
                continue
        elif action == "reorder" and "from_index" in item and "to_index" in item:
            try:
                edits.append(
                    {
                        "action": "reorder",
                        "from_index": int(item["from_index"]),
                        "to_index": int(item["to_index"]),
                    }
                )
            except (TypeError, ValueError):
                continue
    return edits


def _tailoring_prompt(paragraphs: list[dict], job_requirements: dict) -> str:
    paragraph_lines = "\n".join(
        f"[{p['index']}] (section: {p['section'] or 'none'}, bullet: {p['is_bullet']}) {p['text']}"
        for p in paragraphs
        if p["text"].strip()
    )
    return (
        "You are tailoring an existing resume to better match a job's requirements. "
        "You may ONLY reorder or reword content that already exists in the resume below -- "
        "never invent a skill, employer, tool, metric, or experience that isn't already present.\n\n"
        f"Resume paragraphs (index, section, is a bullet, text):\n{paragraph_lines}\n\n"
        f"Job requirements:\n{json.dumps(job_requirements)}\n\n"
        'Propose edits as a JSON object: {"edits": [ ... ]}\n'
        "Each item in edits is one of:\n"
        '{"action": "replace_text", "paragraph_index": <int>, '
        '"new_text": "<reworded text using only existing facts>", '
        '"evidence_from": "<exact or near-exact quote from the resume paragraphs above '
        'that this edit is based on>"}\n'
        '{"action": "reorder", "from_index": <int>, "to_index": <int>}\n'
        "Only propose replace_text edits for bullet paragraphs whose content is directly "
        "relevant to the job's requirements. Do not touch headings, contact info, or section "
        "titles. Keep new_text roughly the same length as the original wording. If nothing "
        'meaningfully improves the match, return {"edits": []}.'
    )


# ---------------------------------------------------------------------------
# draft_cover_letter
# ---------------------------------------------------------------------------


async def draft_cover_letter(state: AgentState) -> dict:
    job = state["current_job"]
    assert job is not None, "draft_cover_letter requires state['current_job'] to be set"

    evidence_trace = state.get("evidence_trace") or []
    prompt = _cover_letter_prompt(job, evidence_trace)

    try:
        raw = await _call_gemini_text(prompt, COVER_LETTER_MAX_OUTPUT_TOKENS)
    except Exception as exc:  # noqa: BLE001 - a failed cover letter shouldn't crash the branch
        message = f"Cover letter generation failed for {job['job_id']}: {exc}"
        logger.warning(message)
        return {"tailored_cover_letter": "", "errors": [message]}

    return {"tailored_cover_letter": raw.strip()}


def _cover_letter_prompt(job: dict, evidence_trace: list[dict]) -> str:
    if evidence_trace:
        points = "\n".join(f"- {item['claim']}" for item in evidence_trace)
    else:
        points = "- (no specific evidenced points were available; keep it general and honest)"
    return (
        f"Write a cover letter for the role of {job['title']} at {job['company']}. "
        "Reference ONLY the evidenced points listed below -- do not invent any new skill, "
        "employer, tool, or achievement beyond what is listed.\n\n"
        f"Evidenced points:\n{points}\n\n"
        "Write 150-250 words, professional and warm in tone, no placeholder brackets, "
        "no markdown formatting, ready to send as-is."
    )


# ---------------------------------------------------------------------------
# Gemini REST helpers
# ---------------------------------------------------------------------------


async def _call_gemini_json(prompt: str, max_output_tokens: int) -> str:
    return await _call_gemini(prompt, max_output_tokens, response_mime_type="application/json")


async def _call_gemini_text(prompt: str, max_output_tokens: int) -> str:
    return await _call_gemini(prompt, max_output_tokens, response_mime_type=None)


async def _call_gemini(prompt: str, max_output_tokens: int, response_mime_type: str | None) -> str:
    settings = get_settings()
    url = GEMINI_ENDPOINT.format(model=GEMINI_MODEL)
    generation_config: dict[str, Any] = {"maxOutputTokens": max_output_tokens}
    if response_mime_type:
        generation_config["responseMimeType"] = response_mime_type

    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": generation_config,
    }

    async with httpx.AsyncClient(timeout=GEMINI_TIMEOUT_SECONDS) as client:
        response = await client.post(url, params={"key": settings.GEMINI_API_KEY}, json=payload)
        response.raise_for_status()
        data = response.json()

    return data["candidates"][0]["content"]["parts"][0]["text"]
