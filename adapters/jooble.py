import httpx

from adapters.base import make_job, looks_remote, safe_fetch_json
from config.config import get_settings

SOURCE = "jooble"


async def fetch_jobs(keywords: list[str], limit: int = 50) -> list[dict]:
    settings = get_settings()
    if not settings.JOOBLE_API_KEY:
        return []

    url = f"https://jooble.org/api/{settings.JOOBLE_API_KEY}"
    body = {
        "keywords": " ".join(keywords),
        "location": "Remote",
        "ResultOnPage": min(limit, 50),
        "page": 1,
    }
    async with httpx.AsyncClient(timeout=20.0) as client:
        payload = await safe_fetch_json(client, url, method="POST", json=body)

    if not isinstance(payload, dict):
        return []

    jobs: list[dict] = []
    for item in payload.get("jobs", []):
        if not isinstance(item, dict):
            continue
        title = item.get("title")
        company = item.get("company")
        job_url = item.get("link")
        if not title or not company or not job_url:
            continue
        description = item.get("snippet") or item.get("description")
        location = item.get("location")
        jobs.append(
            make_job(
                source=SOURCE,
                title=title,
                company=company,
                url=job_url,
                description=description,
                location=location,
                remote=looks_remote(title, description, location),
                posted_date=item.get("updated"),
                salary_text=item.get("salary"),
                contact_email=item.get("contact_email") or item.get("email"),
            )
        )
        if len(jobs) >= limit:
            break
    return jobs
