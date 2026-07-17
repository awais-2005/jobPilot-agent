import httpx

from adapters.base import make_job, matches_keywords, safe_fetch_json, salary_range_text

SOURCE = "remoteok"


async def fetch_jobs(keywords: list[str], limit: int = 50) -> list[dict]:
    headers = {"User-Agent": "JobPilot/1.0 (+https://jobpilot.local)"}
    async with httpx.AsyncClient(timeout=20.0, headers=headers) as client:
        payload = await safe_fetch_json(client, "https://remoteok.com/api")

    if not isinstance(payload, list):
        return []

    jobs: list[dict] = []
    for item in payload:
        if not isinstance(item, dict) or not matches_keywords(item, keywords):
            continue
        title = item.get("position") or item.get("title")
        company = item.get("company")
        job_url = item.get("apply_url") or item.get("url")
        if isinstance(job_url, str) and job_url.startswith("/"):
            job_url = f"https://remoteok.com{job_url}"
        if not title or not company or not job_url:
            continue
        jobs.append(
            make_job(
                source=SOURCE,
                title=title,
                company=company,
                url=job_url,
                description=item.get("description"),
                location=item.get("location") or "Remote",
                remote=True,
                posted_date=item.get("date") or item.get("created_at") or item.get("epoch"),
                salary_text=item.get("salary")
                or salary_range_text(item.get("salary_min"), item.get("salary_max")),
                contact_email=item.get("contact_email") or item.get("email"),
            )
        )
        if len(jobs) >= limit:
            break
    return jobs
