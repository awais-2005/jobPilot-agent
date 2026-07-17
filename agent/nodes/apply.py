from __future__ import annotations

import asyncio
import logging
import os
import random
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from agent import ids
from agent.nodes.dedupe import check_already_applied
from agent.recipes import detect_recipe, generic_fallback_selectors
from agent.state import AgentState
from config.config import get_settings
from documents.docx_tailor import extract_resume_structure
from documents.docx_to_pdf import convert_docx_to_pdf
from storage import d1_client, r2_client

logger = logging.getLogger(__name__)

PDF_CONTENT_TYPE = "application/pdf"
DOCX_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
PNG_CONTENT_TYPE = "image/png"
TEXT_CONTENT_TYPE = "text/plain; charset=utf-8"

NAVIGATION_TIMEOUT_MS = 45_000
FORM_TIMEOUT_MS = 5_000
POST_SUBMIT_WAIT_MS = 4_000

CAPTCHA_SELECTORS = (
    "iframe[src*='recaptcha' i]",
    "iframe[src*='hcaptcha' i]",
    "div.g-recaptcha",
    "div.h-captcha",
    "[data-sitekey]",
)
LOGIN_SELECTORS = (
    "input[type='password']",
    "form[action*='login' i]",
    "a[href*='login' i]",
    "button:has-text('Sign in')",
    "button:has-text('Log in')",
)
ERROR_SELECTORS = (
    "[role='alert']",
    ".error",
    ".errors",
    ".alert-error",
    ".validation-error",
)
SUCCESS_TEXT = re.compile(
    r"thank you|application submitted|successfully submitted|we received your application",
    re.IGNORECASE,
)


async def recheck_dedupe(state: AgentState) -> dict:
    return await check_already_applied(state)


async def automate_apply(state: AgentState) -> dict:
    job = state["current_job"]
    if job is None:
        return _application_update("Manual Follow-up Needed", None, "missing current job")

    if state["already_applied"]:
        return _application_update("Skipped - Duplicate", None, None)

    settings_row = await d1_client.get_settings()
    applied_today = await _applied_count_today()
    if applied_today >= int(settings_row["daily_application_cap"]):
        return _application_update("Manual Follow-up Needed", None, "daily cap reached")

    tailored_docx_key = state.get("tailored_docx_key")
    if not tailored_docx_key:
        return _application_update("Manual Follow-up Needed", None, "missing tailored resume docx")

    pdf_temp_key = f"pdf-temp/{job['job_id']}.pdf"
    try:
        docx_bytes = await r2_client.download_file(tailored_docx_key)
        profile = _applicant_profile_from_resume(docx_bytes)
        missing_profile = _missing_required_profile(profile)
        if missing_profile:
            return _application_update(
                "Manual Follow-up Needed",
                None,
                f"could not extract applicant profile fields from resume: {', '.join(missing_profile)}",
            )
        pdf_bytes = await convert_docx_to_pdf(docx_bytes)
        await r2_client.upload_file(pdf_temp_key, pdf_bytes, PDF_CONTENT_TYPE)
    except Exception as exc:  # noqa: BLE001 - node-level failure should be logged, not raised
        logger.warning("PDF conversion failed for %s: %s", job["job_id"], exc)
        return _application_update("Manual Follow-up Needed", None, str(exc))

    screenshot_key: str | None = None
    try:
        from playwright.async_api import async_playwright

        with tempfile.TemporaryDirectory() as tmpdir:
            pdf_path = Path(tmpdir) / "resume.pdf"
            cover_letter_path = Path(tmpdir) / "cover_letter.txt"
            pdf_path.write_bytes(pdf_bytes)
            cover_letter_path.write_text(state.get("tailored_cover_letter") or "", encoding="utf-8")

            async with async_playwright() as playwright:
                browser = await playwright.chromium.launch(headless=_headless_browser())
                context = await browser.new_context()
                page = await context.new_page()
                try:
                    await _polite_delay()
                    before_url = page.url
                    await page.goto(job["url"], wait_until="domcontentloaded", timeout=NAVIGATION_TIMEOUT_MS)
                    await _polite_delay()

                    blocked_reason = await _blocked_reason(page)
                    if blocked_reason:
                        screenshot_key = await _upload_screenshot(page, job["job_id"])
                        return _application_update("Manual Follow-up Needed", screenshot_key, blocked_reason)

                    recipe = detect_recipe(job["url"])
                    filled = False
                    if recipe is not None:
                        filled = await _fill_with_recipe(
                            page,
                            recipe,
                            profile,
                            pdf_path,
                            cover_letter_path,
                            state.get("tailored_cover_letter") or "",
                        )
                    if not filled:
                        filled = await _fill_with_generic_fallback(
                            page,
                            profile,
                            pdf_path,
                            state.get("tailored_cover_letter") or "",
                        )
                    if not filled:
                        screenshot_key = await _upload_screenshot(page, job["job_id"])
                        return _application_update(
                            "Manual Follow-up Needed",
                            screenshot_key,
                            "no recognizable application form fields",
                        )

                    screenshot_key = await _upload_screenshot(page, job["job_id"])
                    submit = _submit_locator(page, recipe)
                    if await submit.count() == 0:
                        return _application_update(
                            "Manual Follow-up Needed",
                            screenshot_key,
                            "no submit button found",
                        )

                    await submit.first.click(timeout=FORM_TIMEOUT_MS)
                    await page.wait_for_timeout(POST_SUBMIT_WAIT_MS)
                    confirmation = await _submission_confirmation(page, before_url)
                    if not confirmation:
                        page_error = await _visible_error_text(page)
                        if page_error:
                            return _application_update("Manual Follow-up Needed", screenshot_key, page_error)

                    return {
                        "application_result": {
                            "status": "Applied",
                            "screenshot_key": screenshot_key,
                            "error": None,
                        },
                        "submitted_pdf_key": pdf_temp_key,
                    }
                finally:
                    await context.close()
                    await browser.close()
    except Exception as exc:  # noqa: BLE001 - Playwright must never crash the graph
        logger.warning("Application automation failed for %s: %s", job["job_id"], exc)
        return _application_update("Manual Follow-up Needed", screenshot_key, str(exc))


async def log_application(state: AgentState) -> dict:
    job = state["current_job"]
    if job is None:
        return {"application_results": []}

    result = state.get("application_result") or {
        "status": "Manual Follow-up Needed",
        "screenshot_key": None,
        "error": "missing application_result",
    }
    application_id = ids.new_id("application")
    final_docx_key = f"applications/{application_id}/tailored.docx"
    final_pdf_key = f"applications/{application_id}/submitted.pdf"
    final_screenshot_key = f"applications/{application_id}/screenshot.png"

    resume_docx_key = await _copy_r2_object(
        state.get("tailored_docx_key") or state.get("active_resume_docx_key"),
        final_docx_key,
        DOCX_CONTENT_TYPE,
    )
    submitted_pdf_key = await _copy_r2_object(
        state.get("submitted_pdf_key"),
        final_pdf_key,
        PDF_CONTENT_TYPE,
    )
    screenshot_key = await _copy_r2_object(
        result.get("screenshot_key"),
        final_screenshot_key,
        PNG_CONTENT_TYPE,
    )

    row = {
        "application_id": application_id,
        "job_id": job["job_id"],
        "dedupe_key": job["dedupe_key"],
        "resume_docx_key": resume_docx_key or state.get("active_resume_docx_key"),
        "submitted_pdf_key": submitted_pdf_key,
        "cover_letter": state.get("tailored_cover_letter"),
        "status": result["status"],
        "screenshot_key": screenshot_key,
        "applied_at": ids.now_iso(),
        "run_id": state["run_id"],
    }

    try:
        await d1_client.insert_application(row)
    except Exception as exc:  # noqa: BLE001 - D1 reports uniqueness through provider-specific text
        if _is_unique_dedupe_failure(exc):
            logger.warning("Skipped duplicate application row for %s: %s", job["dedupe_key"], exc)
            return {"application_results": [row]}
        raise

    return {"application_results": [row]}


async def _applied_count_today() -> int:
    today = datetime.now(timezone.utc).date().isoformat()
    rows = await d1_client.d1_execute(
        """
        SELECT COUNT(*) AS total FROM applications
        WHERE status = 'Applied' AND applied_at LIKE ?
        """,
        [f"{today}%"],
    )
    if not rows:
        return 0
    return int(rows[0].get("total", 0) or 0)


def _application_update(status: str, screenshot_key: str | None, error: str | None) -> dict:
    return {
        "application_result": {
            "status": status,
            "screenshot_key": screenshot_key,
            "error": error,
        }
    }


def _applicant_profile_from_resume(docx_bytes: bytes) -> dict[str, str]:
    settings = get_settings()
    full_text = extract_resume_structure(docx_bytes)["full_text"]
    lines = [line.strip() for line in full_text.splitlines() if line.strip()]
    full_name = _extract_name(lines)
    first_name, last_name = _split_name(full_name)
    return {
        "first_name": first_name,
        "last_name": last_name,
        "full_name": full_name,
        "email": _extract_email(full_text),
        "phone": _extract_phone(full_text),
        "address_line1": (settings.APPLICANT_ADDRESS_LINE1 or "").strip(),
        "address_line2": (settings.APPLICANT_ADDRESS_LINE2 or "").strip(),
        "city": (settings.APPLICANT_CITY or "").strip(),
        "state": (settings.APPLICANT_STATE or "").strip(),
        "postal_code": (settings.APPLICANT_POSTAL_CODE or "").strip(),
        "country": (settings.APPLICANT_COUNTRY or "").strip(),
        "linkedin": _extract_url(full_text, "linkedin.com"),
        "github": _extract_url(full_text, "github.com"),
        "portfolio": _extract_portfolio_url(full_text),
    }


def _missing_required_profile(profile: dict[str, str]) -> list[str]:
    required = ("first_name", "last_name", "email", "phone")
    return [field for field in required if not profile.get(field)]


async def _polite_delay() -> None:
    await asyncio.sleep(random.uniform(1.0, 2.8))


def _headless_browser() -> bool:
    return os.getenv("JOBPILOT_PLAYWRIGHT_HEADLESS", "true").strip().lower() not in {
        "0",
        "false",
        "no",
        "off",
    }


async def _blocked_reason(page: Any) -> str | None:
    if await _any_visible(page, CAPTCHA_SELECTORS):
        return "captcha detected"
    if await _any_visible(page, LOGIN_SELECTORS):
        return "login wall detected"
    return None


async def _any_visible(page: Any, selectors: tuple[str, ...]) -> bool:
    for selector in selectors:
        try:
            locator = page.locator(selector)
            if await locator.count() > 0 and await locator.first.is_visible(timeout=1_000):
                return True
        except Exception:  # noqa: BLE001 - individual selector failures should not block detection
            continue
    return False


async def _fill_with_recipe(
    page: Any,
    recipe: dict,
    profile: dict[str, str],
    pdf_path: Path,
    cover_letter_path: Path,
    cover_letter: str,
) -> bool:
    selectors = recipe.get("selectors") or {}
    touched = False

    full_name_selector = selectors.get("full_name")
    if await _fill_selector(page, full_name_selector, profile["full_name"]):
        touched = True
    else:
        touched = await _fill_selector(page, selectors.get("first_name"), profile["first_name"]) or touched
        touched = await _fill_selector(page, selectors.get("last_name"), profile["last_name"]) or touched

    for field in (
        "email",
        "phone",
        "address_line1",
        "address_line2",
        "city",
        "state",
        "postal_code",
        "country",
        "linkedin",
        "github",
        "portfolio",
    ):
        touched = await _fill_selector(page, selectors.get(field), profile.get(field, "")) or touched

    resume_uploaded = await _set_file_selector(page, selectors.get("resume_upload"), pdf_path)
    cover_uploaded = await _set_file_selector(page, selectors.get("cover_letter_upload"), cover_letter_path)
    if not cover_uploaded:
        touched = await _fill_selector(page, selectors.get("cover_letter_text"), cover_letter) or touched

    return touched or resume_uploaded


async def _fill_with_generic_fallback(
    page: Any,
    profile: dict[str, str],
    pdf_path: Path,
    cover_letter: str,
) -> bool:
    patterns = generic_fallback_selectors()
    touched = False
    for field in (
        "first_name",
        "last_name",
        "full_name",
        "email",
        "phone",
        "address_line1",
        "address_line2",
        "city",
        "state",
        "postal_code",
        "country",
        "linkedin",
        "github",
        "portfolio",
    ):
        touched = await _fill_labeled(page, patterns[field], profile.get(field, "")) or touched
    touched = await _fill_labeled(page, patterns["cover_letter"], cover_letter, multiline=True) or touched
    resume_uploaded = await _set_labeled_file(page, patterns["resume_upload"], pdf_path)
    return touched or resume_uploaded


async def _fill_selector(page: Any, selector: str | None, value: str) -> bool:
    if not selector or not value:
        return False
    try:
        locator = page.locator(selector)
        if await locator.count() == 0:
            return False
        target = locator.first
        if not await target.is_visible(timeout=FORM_TIMEOUT_MS):
            return False
        await target.fill(value, timeout=FORM_TIMEOUT_MS)
        return True
    except Exception:  # noqa: BLE001 - one field miss should not stop the whole form
        return False


async def _fill_labeled(page: Any, pattern: str, value: str, multiline: bool = False) -> bool:
    if not value:
        return False
    try:
        label = re.compile(pattern, re.IGNORECASE)
        locator = page.get_by_label(label)
        if await locator.count() > 0:
            await locator.first.fill(value, timeout=FORM_TIMEOUT_MS)
            return True
    except Exception:  # noqa: BLE001
        pass

    selector = "textarea" if multiline else "input:not([type=file]):not([type=hidden])"
    try:
        locator = page.locator(selector).filter(has_text=re.compile(pattern, re.IGNORECASE))
        if await locator.count() > 0:
            await locator.first.fill(value, timeout=FORM_TIMEOUT_MS)
            return True
    except Exception:  # noqa: BLE001
        return False
    return False


async def _set_file_selector(page: Any, selector: str | None, path: Path) -> bool:
    if not selector:
        return False
    try:
        locator = page.locator(selector)
        if await locator.count() == 0:
            return False
        await locator.first.set_input_files(str(path), timeout=FORM_TIMEOUT_MS)
        return True
    except Exception:  # noqa: BLE001
        return False


async def _set_labeled_file(page: Any, pattern: str, path: Path) -> bool:
    try:
        locator = page.get_by_label(re.compile(pattern, re.IGNORECASE))
        if await locator.count() > 0:
            await locator.first.set_input_files(str(path), timeout=FORM_TIMEOUT_MS)
            return True
    except Exception:  # noqa: BLE001
        pass

    try:
        file_inputs = page.locator("input[type=file]")
        count = await file_inputs.count()
        if count == 1:
            await file_inputs.first.set_input_files(str(path), timeout=FORM_TIMEOUT_MS)
            return True
    except Exception:  # noqa: BLE001
        return False
    return False


def _submit_locator(page: Any, recipe: dict | None) -> Any:
    if recipe is not None:
        selector = (recipe.get("selectors") or {}).get("submit")
        if selector:
            return page.locator(selector)
    return page.locator(
        "button[type=submit], input[type=submit], "
        "button:has-text('Submit'), button:has-text('Apply'), input[value*='Apply' i]"
    )


async def _upload_screenshot(page: Any, job_id: str) -> str:
    key = f"screenshots-temp/{job_id}.png"
    data = await page.screenshot(full_page=True)
    await r2_client.upload_file(key, data, PNG_CONTENT_TYPE)
    return key


async def _submission_confirmation(page: Any, before_url: str) -> bool:
    try:
        if page.url and page.url != before_url:
            return True
        if await page.get_by_text(SUCCESS_TEXT).count() > 0:
            return True
    except Exception:  # noqa: BLE001
        return False
    return False


async def _visible_error_text(page: Any) -> str | None:
    for selector in ERROR_SELECTORS:
        try:
            locator = page.locator(selector)
            if await locator.count() == 0:
                continue
            target = locator.first
            if await target.is_visible(timeout=1_000):
                text = (await target.inner_text(timeout=1_000)).strip()
                if text:
                    return text[:500]
        except Exception:  # noqa: BLE001
            continue
    return None


async def _copy_r2_object(source_key: str | None, final_key: str, content_type: str) -> str | None:
    if not source_key:
        return None
    data = await r2_client.download_file(source_key)
    return await r2_client.upload_file(final_key, data, content_type)


def _is_unique_dedupe_failure(exc: Exception) -> bool:
    message = str(exc).lower()
    return "unique" in message and ("dedupe_key" in message or "constraint" in message)


def _extract_name(lines: list[str]) -> str:
    for line in lines[:8]:
        lowered = line.lower()
        if "@" in line or "http" in lowered or "linkedin" in lowered or "github" in lowered:
            continue
        if re.search(r"\d", line):
            continue
        words = re.findall(r"[A-Za-z][A-Za-z'.-]*", line)
        if 2 <= len(words) <= 5:
            return " ".join(words)
    return ""


def _split_name(full_name: str) -> tuple[str, str]:
    parts = full_name.split()
    if not parts:
        return "", ""
    if len(parts) == 1:
        return parts[0], ""
    return parts[0], " ".join(parts[1:])


def _extract_email(text: str) -> str:
    match = re.search(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", text)
    return match.group(0) if match else ""


def _extract_phone(text: str) -> str:
    match = re.search(r"(?:\+?\d[\d\s().-]{7,}\d)", text)
    return match.group(0).strip() if match else ""


def _extract_url(text: str, domain: str) -> str:
    pattern = rf"(?:https?://)?(?:www\.)?{re.escape(domain)}/[^\s,;)\]]+"
    match = re.search(pattern, text, re.IGNORECASE)
    if not match:
        return ""
    url = match.group(0).rstrip(".")
    return url if url.startswith(("http://", "https://")) else f"https://{url}"


def _extract_portfolio_url(text: str) -> str:
    pattern = re.compile(r"(?:https?://)?(?:www\.)?[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?:/[^\s,;)\]]*)?")
    for match in pattern.finditer(text):
        if match.start() > 0 and text[match.start() - 1] == "@":
            continue
        url = match.group(0)
        lowered = url.lower()
        if "linkedin.com" in lowered or "github.com" in lowered:
            continue
        if "@" in lowered:
            continue
        cleaned = url.rstrip(".")
        return cleaned if cleaned.startswith(("http://", "https://")) else f"https://{cleaned}"
    return ""
