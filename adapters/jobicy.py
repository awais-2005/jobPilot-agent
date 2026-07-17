import httpx

from adapters.base import join_keywords, make_job, safe_fetch_json, salary_range_text

SOURCE = "jobicy"


async def fetch_jobs(keywords: list[str], limit: int = 50) -> list[dict]:
    params = {"count": min(max(limit, 1), 100)}
    query = join_keywords(keywords)
    if query:
        params["tag"] = query

    async with httpx.AsyncClient(timeout=20.0) as client:
        payload = await safe_fetch_json(
            client,
            "https://jobicy.com/api/v2/remote-jobs",
            params=params,
        )

    if not isinstance(payload, dict):
        return []

    jobs: list[dict] = []
    for item in payload.get("jobs", []):
        if not isinstance(item, dict):
            continue
        title = item.get("jobTitle")
        company = item.get("companyName")
        job_url = item.get("url")
        if not title or not company or not job_url:
            continue
        jobs.append(
            make_job(
                source=SOURCE,
                title=title,
                company=company,
                url=job_url,
                description=item.get("jobDescription") or item.get("jobExcerpt"),
                location=item.get("jobGeo") or "Remote",
                remote=True,
                posted_date=item.get("pubDate"),
                salary_text=salary_range_text(
                    item.get("salaryMin"),
                    item.get("salaryMax"),
                    item.get("salaryCurrency"),
                    item.get("salaryPeriod"),
                ),
                contact_email=item.get("contactEmail") or item.get("email"),
            )
        )
        if len(jobs) >= limit:
            break
    return jobs
