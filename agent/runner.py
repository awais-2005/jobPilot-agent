from agent.ids import new_run_id, now_iso
from core.errors import AgentAlreadyRunningError, AgentPausedError
from storage import d1_client


async def execute_run_cycle() -> dict:
    settings = await d1_client.get_settings()
    if settings["paused"]:
        raise AgentPausedError(
            "The agent is paused. Resume it in Settings before starting a run."
        )
    if await d1_client.get_active_run() is not None:
        raise AgentAlreadyRunningError("A run is already in progress.")

    run_id = new_run_id()
    started = now_iso()
    await d1_client.insert_run(run_id, started)
    await d1_client.update_run(
        run_id,
        {
            "finished_at": now_iso(),
            "jobs_discovered": 0,
            "jobs_tailored": 0,
            "applications_submitted": 0,
            "emails_sent": 0,
            "duplicates_skipped": 0,
            "errors": "[]",
        },
    )
    return {"run_id": run_id, "status": "started"}


async def execute_poll_inbox() -> dict:
    return {"status": "ok", "threads_processed": 0}


async def execute_daily_digest() -> dict:
    return {"status": "ok"}
