import html
import logging
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Protocol

import httpx

JOB_KEYS = (
    "source",
    "title",
    "company",
    "url",
    "description",
    "location",
    "remote",
    "posted_date",
    "salary_text",
    "contact_email",
)

logger = logging.getLogger(__name__)


class JobAdapter(Protocol):
    async def fetch_jobs(self, keywords: list[str], limit: int = 50) -> list[dict]:
        """Fetch and normalize jobs into the shared JobPilot adapter contract."""


async def safe_fetch_json(
    client: "httpx.AsyncClient",
    url: str,
    **kwargs,
) -> dict | list | None:
    method = kwargs.pop("method", "GET")
    try:
        response = await client.request(method, url, **kwargs)
    except httpx.HTTPError as exc:
        logger.warning("Job source request failed for %s: %s", url, exc)
        return None

    if response.status_code < 200 or response.status_code >= 300:
        logger.warning(
            "Job source returned HTTP %s for %s",
            response.status_code,
            url,
        )
        return None

    try:
        return response.json()
    except ValueError as exc:
        logger.warning("Job source returned invalid JSON for %s: %s", url, exc)
        return None


def make_job(
    *,
    source: str,
    title: Any,
    company: Any,
    url: Any,
    description: Any,
    location: Any = None,
    remote: Any = False,
    posted_date: Any = None,
    salary_text: Any = None,
    contact_email: Any = None,
) -> dict:
    return {
        "source": str(source),
        "title": text_or_empty(title),
        "company": text_or_empty(company),
        "url": text_or_empty(url),
        "description": clean_html(description),
        "location": text_or_none(location),
        "remote": bool(remote),
        "posted_date": iso_datetime_or_none(posted_date),
        "salary_text": text_or_none(salary_text),
        "contact_email": explicit_contact_email(contact_email),
    }


def text_or_empty(value: Any) -> str:
    text = text_or_none(value)
    return text or ""


def text_or_none(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, list):
        value = ", ".join(str(item) for item in value if item is not None)
    text = str(value).strip()
    return text or None


def clean_html(value: Any) -> str:
    text = text_or_none(value) or ""
    text = re.sub(r"<\s*br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"</p\s*>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def join_keywords(keywords: list[str]) -> str:
    return " ".join(keyword.strip() for keyword in keywords if keyword.strip())


def matches_keywords(job: dict, keywords: list[str]) -> bool:
    if not keywords:
        return True
    haystack = " ".join(
        str(value)
        for value in (
            job.get("title"),
            job.get("company"),
            job.get("description"),
            job.get("tags"),
            job.get("category"),
            job.get("jobIndustry"),
            job.get("jobExcerpt"),
        )
        if value
    ).lower()
    return any(keyword.strip().lower() in haystack for keyword in keywords if keyword.strip())


def looks_remote(*values: Any, explicit: Any = None) -> bool:
    if explicit is not None:
        if isinstance(explicit, str):
            return explicit.strip().lower() in {"1", "true", "yes", "remote"}
        return bool(explicit)
    haystack = " ".join(str(value) for value in values if value).lower()
    return any(marker in haystack for marker in ("remote", "worldwide", "anywhere"))


def iso_datetime_or_none(value: Any) -> str | None:
    if value is None or value == "":
        return None

    if isinstance(value, (int, float)):
        timestamp = float(value)
        if timestamp > 10_000_000_000:
            timestamp = timestamp / 1000
        return (
            datetime.fromtimestamp(timestamp, tz=timezone.utc)
            .replace(microsecond=0)
            .isoformat()
            .replace("+00:00", "Z")
        )

    text = str(value).strip()
    if not text:
        return None

    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        try:
            parsed = parsedate_to_datetime(text)
        except (TypeError, ValueError):
            return None

    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return (
        parsed.astimezone(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def salary_range_text(
    minimum: Any,
    maximum: Any,
    currency: Any = None,
    period: Any = None,
) -> str | None:
    if minimum in (None, "") and maximum in (None, ""):
        return None

    currency_text = text_or_none(currency)
    period_text = text_or_none(period)
    pieces = []
    if minimum not in (None, "") and maximum not in (None, ""):
        pieces.append(f"{minimum}-{maximum}")
    elif minimum not in (None, ""):
        pieces.append(f"{minimum}+")
    else:
        pieces.append(f"up to {maximum}")

    if currency_text:
        pieces.append(currency_text)
    if period_text:
        pieces.append(f"per {period_text}")
    return " ".join(pieces)


def explicit_contact_email(value: Any) -> str | None:
    text = text_or_none(value)
    if not text:
        return None
    match = re.search(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", text)
    return match.group(0).lower() if match else None


def extract_items(payload: dict | list | None, *keys: str) -> list[dict]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if not isinstance(payload, dict):
        return []
    for key in keys:
        value = payload.get(key)
        if isinstance(value, list):
            return [item for item in value if isinstance(item, dict)]
    return []
