import httpx

from adapters.base import make_job, looks_remote, safe_fetch_json
from config.config import get_settings

SOURCE = "serpapi"


async def fetch_jobs(keywords: list[str], limit: int = 50) -> list[dict]:
    settings = get_settings()
    if not settings.SERPAPI_KEY:
        return []

    params = {
        "engine": "google_jobs",
        "q": " ".join(keywords),
        "api_key": settings.SERPAPI_KEY,
        "hl": "en",
    }
    async with httpx.AsyncClient(timeout=20.0) as client:
        payload = await safe_fetch_json(
            client,
            "https://serpapi.com/search.json",
            params=params,
        )

    if not isinstance(payload, dict):
        return []

    jobs: list[dict] = []
    for item in payload.get("jobs_results", []):
        if not isinstance(item, dict):
            continue
        title = item.get("title")
        company = item.get("company_name")
        job_url = _first_apply_link(item) or item.get("share_link")
        if not title or not company or not job_url:
            continue
        description = item.get("description")
        location = item.get("location")
        detected = item.get("detected_extensions") or {}
        jobs.append(
            make_job(
                source=SOURCE,
                title=title,
                company=company,
                url=job_url,
                description=description,
                location=location,
                remote=looks_remote(title, description, location),
                posted_date=detected.get("posted_at"),
                salary_text=detected.get("salary"),
                contact_email=item.get("contact_email") or item.get("email"),
            )
        )
        if len(jobs) >= limit:
            break
    return jobs


def _first_apply_link(item: dict) -> str | None:
    apply_options = item.get("apply_options")
    if not isinstance(apply_options, list):
        return None
    for option in apply_options:
        if isinstance(option, dict) and option.get("link"):
            return str(option["link"])
    return None
