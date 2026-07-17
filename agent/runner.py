import json
from datetime import datetime, timezone, timedelta
from agent.ids import new_run_id, now_iso
from core.errors import AgentAlreadyRunningError, AgentPausedError
from storage import d1_client
from agent.state import AgentState
from agent import graph

LOOKBACK_HOURS = 2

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

    active_resume_key = settings.get("active_resume_docx_key")
    if not active_resume_key:
        raise AgentPausedError(
            "No active resume uploaded. Upload one in Settings before starting a run."
        )

    initial_state: AgentState = {
        "run_id": run_id,
        "raw_jobs": [],
        "filtered_jobs": [],
        "current_job": None,
        "job_requirements": None,
        "already_applied": False,
        "active_resume_docx_key": active_resume_key,
        "tailored_docx_key": None,
        "tailored_cover_letter": None,
        "evidence_trace": [],
        "submitted_pdf_key": None,
        "application_result": None,
        "outreach_result": None,
        "application_results": [],
        "outreach_results": [],
        "manual_followups": [],
        "paused": False,
        "errors": []
    }

    try:
        await graph.main_graph.ainvoke(
            initial_state,
            config={"configurable": {"thread_id": run_id}}
        )
    except Exception as e:
        await d1_client.update_run(
            run_id,
            {
                "finished_at": now_iso(),
                "errors": json.dumps([str(e)])
            }
        )

    return {"run_id": run_id, "status": "started"}

async def execute_poll_inbox() -> dict:
    since = datetime.now(timezone.utc) - timedelta(hours=LOOKBACK_HOURS)
    since_timestamp = since.replace(microsecond=0).isoformat().replace("+00:00", "Z")

    result = await graph.poll_inbox_graph.ainvoke(
        {
            "since_timestamp": since_timestamp,
            "new_messages": [],
            "current_message": None,
            "classification_result": None,
            "processed_count": 0,
            "errors": []
        },
        config={"configurable": {"thread_id": "poll_inbox"}}
    )
    return {"status": "ok", "threads_processed": result.get("processed_count", 0)}

async def execute_daily_digest() -> dict:
    digest_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    await graph.daily_digest_graph.ainvoke(
        {
            "digest_date": digest_date,
            "stats": None,
            "errors": []
        },
        config={"configurable": {"thread_id": "daily_digest"}}
    )
    return {"status": "ok"}
