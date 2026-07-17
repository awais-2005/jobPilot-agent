import httpx

from adapters.base import make_job, looks_remote, safe_fetch_json, salary_range_text
from config.config import get_settings

SOURCE = "adzuna"
COUNTRY = "us"


async def fetch_jobs(keywords: list[str], limit: int = 50) -> list[dict]:
    settings = get_settings()
    if not settings.ADZUNA_APP_ID or not settings.ADZUNA_APP_KEY:
        return []

    params = {
        "app_id": settings.ADZUNA_APP_ID,
        "app_key": settings.ADZUNA_APP_KEY,
        "what": " ".join(keywords),
        "where": "remote",
        "results_per_page": min(limit, 50),
        "content-type": "application/json",
    }
    url = f"https://api.adzuna.com/v1/api/jobs/{COUNTRY}/search/1"
    async with httpx.AsyncClient(timeout=20.0) as client:
        payload = await safe_fetch_json(client, url, params=params)

    if not isinstance(payload, dict):
        return []

    jobs: list[dict] = []
    for item in payload.get("results", []):
        if not isinstance(item, dict):
            continue
        company = item.get("company") or {}
        location = item.get("location") or {}
        title = item.get("title")
        company_name = company.get("display_name")
        job_url = item.get("redirect_url")
        if not title or not company_name or not job_url:
            continue
        description = item.get("description")
        location_text = location.get("display_name")
        jobs.append(
            make_job(
                source=SOURCE,
                title=title,
                company=company_name,
                url=job_url,
                description=description,
                location=location_text,
                remote=looks_remote(title, description, location_text),
                posted_date=item.get("created"),
                salary_text=salary_range_text(item.get("salary_min"), item.get("salary_max")),
                contact_email=item.get("contact_email") or item.get("email"),
            )
        )
        if len(jobs) >= limit:
            break
    return jobs
