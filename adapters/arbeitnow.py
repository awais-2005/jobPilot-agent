import httpx

from adapters.base import make_job, matches_keywords, safe_fetch_json

SOURCE = "arbeitnow"


async def fetch_jobs(keywords: list[str], limit: int = 50) -> list[dict]:
    jobs: list[dict] = []
    page = 1

    async with httpx.AsyncClient(timeout=20.0) as client:
        while len(jobs) < limit and page <= 3:
            payload = await safe_fetch_json(
                client,
                "https://www.arbeitnow.com/api/job-board-api",
                params={"page": page},
            )
            if not isinstance(payload, dict):
                break

            for item in payload.get("data", []):
                if not isinstance(item, dict) or not matches_keywords(item, keywords):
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
                        location=item.get("location"),
                        remote=bool(item.get("remote")),
                        posted_date=item.get("created_at"),
                        salary_text=item.get("salary"),
                        contact_email=item.get("contact_email") or item.get("email"),
                    )
                )
                if len(jobs) >= limit:
                    break

            links = payload.get("links") or {}
            if not links.get("next"):
                break
            page += 1

    return jobs
