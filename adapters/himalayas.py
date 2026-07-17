import httpx

from adapters.base import (
    extract_items,
    join_keywords,
    make_job,
    safe_fetch_json,
    salary_range_text,
)

SOURCE = "himalayas"


async def fetch_jobs(keywords: list[str], limit: int = 50) -> list[dict]:
    jobs: list[dict] = []
    query = join_keywords(keywords)
    page = 1

    async with httpx.AsyncClient(timeout=20.0) as client:
        while len(jobs) < limit and page <= 3:
            payload = await safe_fetch_json(
                client,
                "https://himalayas.app/jobs/api/search",
                params={"q": query, "sort": "recent", "page": page},
            )
            items = extract_items(payload, "jobs", "data", "items", "results")
            if not items:
                break

            for item in items:
                title = item.get("title")
                company = item.get("companyName") or item.get("company")
                job_url = item.get("applicationLink") or item.get("url")
                if not title or not company or not job_url:
                    continue
                location = item.get("locationRestrictions") or item.get("location")
                jobs.append(
                    make_job(
                        source=SOURCE,
                        title=title,
                        company=company,
                        url=job_url,
                        description=item.get("description") or item.get("excerpt"),
                        location=location or "Remote",
                        remote=True,
                        posted_date=item.get("pubDate") or item.get("publishedAt"),
                        salary_text=salary_range_text(
                            item.get("minSalary"),
                            item.get("maxSalary"),
                            item.get("currency"),
                            item.get("salaryPeriod"),
                        ),
                        contact_email=item.get("contactEmail") or item.get("email"),
                    )
                )
                if len(jobs) >= limit:
                    break

            page += 1

    return jobs
