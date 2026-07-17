import asyncio
import logging
from collections.abc import Callable, Awaitable

from adapters import (
    adzuna,
    arbeitnow,
    himalayas,
    jobicy,
    jooble,
    remoteok,
    remotive,
    serpapi,
    theirstack,
)
from agent.ids import compute_dedupe_key, compute_job_id, now_iso
from agent.state import AgentState, JobRecord
from storage import d1_client

logger = logging.getLogger(__name__)

DEFAULT_KEYWORDS = [
    "react native",
    "node.js",
    "express",
    "javascript",
    "typescript",
    "full stack",
    "full-stack developer",
]

AdapterFetch = Callable[[list[str]], Awaitable[list[dict]]]

ADAPTERS: dict[str, AdapterFetch] = {
    "adzuna": adzuna.fetch_jobs,
    "jooble": jooble.fetch_jobs,
    "serpapi": serpapi.fetch_jobs,
    "remoteok": remoteok.fetch_jobs,
    "remotive": remotive.fetch_jobs,
    "arbeitnow": arbeitnow.fetch_jobs,
    "himalayas": himalayas.fetch_jobs,
    "jobicy": jobicy.fetch_jobs,
    "theirstack": theirstack.fetch_jobs,
}


async def discover_jobs(state: AgentState) -> dict:
    settings = await d1_client.get_settings()
    enabled = settings["enabled_sources"]
    fetchers = [ADAPTERS[source] for source in enabled if source in ADAPTERS]

    results = await asyncio.gather(
        *(fetcher(DEFAULT_KEYWORDS) for fetcher in fetchers),
        return_exceptions=True,
    )

    errors: list[str] = []
    raw_jobs: list[JobRecord] = []
    discovered_at = now_iso()

    for result in results:
        if isinstance(result, Exception):
            message = f"Discovery adapter failed: {result}"
            logger.warning(message)
            errors.append(message)
            continue
        for item in result:
            try:
                job = _to_job_record(item, discovered_at)
            except (KeyError, TypeError, ValueError) as exc:
                message = f"Invalid discovery payload skipped: {exc}"
                logger.warning(message)
                errors.append(message)
                continue
            raw_jobs.append(job)
            try:
                await d1_client.insert_job(job)
            except Exception as exc:
                message = f"Failed to persist discovered job {job['job_id']}: {exc}"
                logger.warning(message)
                errors.append(message)

    update: dict = {"raw_jobs": raw_jobs}
    if errors:
        update["errors"] = errors
    return update


def _to_job_record(item: dict, discovered_at: str) -> JobRecord:
    source = item["source"]
    company = item["company"]
    title = item["title"]
    return {
        "job_id": compute_job_id(source, company, title),
        "dedupe_key": compute_dedupe_key(company, title),
        "source": source,
        "title": title,
        "company": company,
        "url": item["url"],
        "description": item["description"],
        "location": item.get("location"),
        "remote": bool(item.get("remote")),
        "posted_date": item.get("posted_date"),
        "salary_text": item.get("salary_text"),
        "match_score": 0.0,
        "contact_email": item.get("contact_email"),
        "discovered_at": discovered_at,
    }
