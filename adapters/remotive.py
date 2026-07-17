import httpx

from adapters.base import join_keywords, make_job, safe_fetch_json

SOURCE = "remotive"


async def fetch_jobs(keywords: list[str], limit: int = 50) -> list[dict]:
    params = {"limit": limit}
    query = join_keywords(keywords)
    if query:
        params["search"] = query

    async with httpx.AsyncClient(timeout=20.0) as client:
        payload = await safe_fetch_json(
            client,
            "https://remotive.com/api/remote-jobs",
            params=params,
        )

    if not isinstance(payload, dict):
        return []

    jobs: list[dict] = []
    for item in payload.get("jobs", []):
        if not isinstance(item, dict):
            continue
        title = item.get("title")
        company = item.get("company_name")
        job_url = item.get("url")
        if not title or not company or not job_url:
            continue
        jobs.append(
            make_job(
                source=SOURCE,
                title=title,
                company=company,
                url=job_url,
                description=item.get("description"),
                location=item.get("candidate_required_location") or "Remote",
                remote=True,
                posted_date=item.get("publication_date"),
                salary_text=item.get("salary"),
                contact_email=item.get("contact_email") or item.get("email"),
            )
        )
        if len(jobs) >= limit:
            break
    return jobs
