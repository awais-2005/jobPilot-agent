import httpx

from adapters.base import extract_items, make_job, looks_remote, safe_fetch_json
from config.config import get_settings

SOURCE = "theirstack"


async def fetch_jobs(keywords: list[str], limit: int = 10) -> list[dict]:
    """TheirStack consumes credits per returned job; call this adapter sparingly."""
    settings = get_settings()
    if not settings.THEIRSTACK_API_KEY:
        return []

    headers = {
        "Authorization": f"Bearer {settings.THEIRSTACK_API_KEY}",
        "Content-Type": "application/json",
    }
    body = {
        "job_title_or": keywords or ["Software Engineer"],
        "posted_at_max_age_days": 14,
        "limit": min(limit, 10),
    }

    async with httpx.AsyncClient(timeout=30.0, headers=headers) as client:
        payload = await safe_fetch_json(
            client,
            "https://api.theirstack.com/v1/jobs/search",
            method="POST",
            json=body,
        )

    jobs: list[dict] = []
    for item in extract_items(payload, "data", "jobs", "results"):
        title = item.get("job_title") or item.get("title")
        company = _company_name(item)
        job_url = item.get("url") or item.get("final_url") or item.get("apply_url")
        if not title or not company or not job_url:
            continue
        description = item.get("description") or item.get("job_description")
        location = item.get("location") or item.get("job_location")
        jobs.append(
            make_job(
                source=SOURCE,
                title=title,
                company=company,
                url=job_url,
                description=description,
                location=location,
                remote=looks_remote(title, description, location, explicit=item.get("remote")),
                posted_date=item.get("posted_at") or item.get("date_posted"),
                salary_text=item.get("salary") or item.get("salary_string"),
                contact_email=_hiring_team_email(item),
            )
        )
        if len(jobs) >= limit:
            break
    return jobs


def _company_name(item: dict) -> str | None:
    company = item.get("company")
    if isinstance(company, dict):
        return company.get("name") or company.get("company_name")
    return item.get("company_name") or company


def _hiring_team_email(item: dict) -> str | None:
    hiring_team = item.get("hiring_team")
    if isinstance(hiring_team, list):
        for contact in hiring_team:
            if isinstance(contact, dict) and (contact.get("email") or contact.get("work_email")):
                return contact.get("email") or contact.get("work_email")
    return item.get("contact_email") or item.get("email")
