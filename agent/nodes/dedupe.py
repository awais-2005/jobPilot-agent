import logging

from agent.state import AgentState
from storage import d1_client

logger = logging.getLogger(__name__)


async def dedupe_across_sources(state: AgentState) -> dict:
    seen_job_ids: set[str] = set()
    seen_dedupe_keys: set[str] = set()
    deduped: list[dict] = []
    errors: list[str] = []

    for job in state["raw_jobs"]:
        job_id = job["job_id"]
        dedupe_key = job["dedupe_key"]
        if job_id in seen_job_ids or dedupe_key in seen_dedupe_keys:
            continue
        seen_job_ids.add(job_id)
        seen_dedupe_keys.add(dedupe_key)
        deduped.append(job)

    for job in deduped:
        try:
            await d1_client.get_job_by_dedupe_key(job["dedupe_key"])
        except Exception as exc:
            message = f"Failed D1 dedupe lookup for {job['dedupe_key']}: {exc}"
            logger.warning(message)
            errors.append(message)

    update: dict = {"filtered_jobs": deduped}
    if errors:
        update["errors"] = errors
    return update


async def check_already_applied(state: AgentState) -> dict:
    job = state["current_job"]
    if job is None:
        return {"already_applied": False}

    existing = await d1_client.get_application_by_dedupe_key(job["dedupe_key"])
    existing_outreach = (
        await d1_client.get_outreach_by_recipient(job["contact_email"])
        if job.get("contact_email")
        else None
    )
    return {"already_applied": bool(existing or existing_outreach)}
