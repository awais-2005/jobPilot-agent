"""
Resolved decision for job processing path:
always attempt apply first if a URL exists; only fall back to email-only outreach for jobs with no application URL at all.
"""
import json
from langgraph.graph import StateGraph, START, END
from langgraph.types import Send
from langgraph.checkpoint.memory import MemorySaver

from agent.state import AgentState, InboxState, DigestState
from storage import d1_client

# Main graph nodes
from agent.nodes.discovery import discover_jobs
from agent.nodes.dedupe import dedupe_across_sources, check_already_applied
from agent.nodes.filtering import filter_and_score
from agent.nodes.tailoring import parse_job_requirements, tailor_docx_resume, draft_cover_letter
from agent.nodes.apply import recheck_dedupe, automate_apply, log_application
from agent.nodes.outreach import recheck_dedupe_for_recipient, send_cold_email, log_outreach

# Inbox graph nodes
from agent.nodes.inbox import poll_inbox, classify_reply, flag_if_urgent, update_application_status, notify

# Digest graph nodes
from agent.nodes.digest import aggregate_daily_stats, send_discord_digest

from agent.ids import now_iso

# --- PER-JOB SUBGRAPH ---

async def skip_duplicate(state: AgentState) -> dict:
    job = state["current_job"]
    return {"application_results": [{"status": "Skipped - Duplicate", "job_id": job["job_id"]}]}

async def log_manual_followup(state: AgentState) -> dict:
    job = state["current_job"]
    return {"manual_followups": [{"job_id": job["job_id"], "reason": "no apply URL or contact email"}]}

def route_after_already_applied(state: AgentState):
    if state.get("already_applied"):
        return "skip_duplicate"
    return "parse_job_requirements"

def route_action(state: AgentState):
    job = state["current_job"]
    if job.get("url"):
        return "recheck_dedupe"
    elif job.get("contact_email"):
        return "recheck_dedupe_for_recipient"
    else:
        return "log_manual_followup"

job_builder = StateGraph(AgentState)
job_builder.add_node("check_already_applied", check_already_applied)
job_builder.add_node("skip_duplicate", skip_duplicate)
job_builder.add_node("parse_job_requirements", parse_job_requirements)
job_builder.add_node("tailor_docx_resume", tailor_docx_resume)
job_builder.add_node("draft_cover_letter", draft_cover_letter)
job_builder.add_node("recheck_dedupe", recheck_dedupe)
job_builder.add_node("automate_apply", automate_apply)
job_builder.add_node("log_application", log_application)
job_builder.add_node("recheck_dedupe_for_recipient", recheck_dedupe_for_recipient)
job_builder.add_node("send_cold_email", send_cold_email)
job_builder.add_node("log_outreach", log_outreach)
job_builder.add_node("log_manual_followup", log_manual_followup)

job_builder.add_edge(START, "check_already_applied")
job_builder.add_conditional_edges("check_already_applied", route_after_already_applied, ["skip_duplicate", "parse_job_requirements"])
job_builder.add_edge("skip_duplicate", END)

job_builder.add_edge("parse_job_requirements", "tailor_docx_resume")
job_builder.add_edge("tailor_docx_resume", "draft_cover_letter")
job_builder.add_conditional_edges("draft_cover_letter", route_action, ["recheck_dedupe", "recheck_dedupe_for_recipient", "log_manual_followup"])

# Apply chain
job_builder.add_edge("recheck_dedupe", "automate_apply")
job_builder.add_edge("automate_apply", "log_application")
job_builder.add_edge("log_application", END)

# Outreach chain
job_builder.add_edge("recheck_dedupe_for_recipient", "send_cold_email")
job_builder.add_edge("send_cold_email", "log_outreach")
job_builder.add_edge("log_outreach", END)

job_builder.add_edge("log_manual_followup", END)

process_job_graph = job_builder.compile()


# --- MAIN GRAPH ---

def route_run_cycle(state: AgentState):
    if state.get("paused"):
        return "write_run_summary"
    return "discover_jobs"

def map_jobs(state: AgentState):
    jobs = state.get("filtered_jobs", [])
    if not jobs:
        return "write_run_summary"
    sends = []
    for job in jobs:
        branch_state = state.copy()
        branch_state["current_job"] = job
        sends.append(Send("process_job", branch_state))
    return sends

async def write_run_summary(state: AgentState) -> dict:
    run_id = state["run_id"]
    errors = state.get("errors", [])
    app_results = state.get("application_results", [])
    outreach_results = state.get("outreach_results", [])
    manual_results = state.get("manual_followups", [])
    
    finished_at = now_iso()
    
    jobs_discovered = len(state.get("raw_jobs", []))
    
    duplicates_skipped = sum(1 for x in app_results if x.get("status", "").startswith("Skipped - Duplicate"))
    duplicates_skipped += sum(1 for x in outreach_results if x.get("status", "").startswith("Skipped - Duplicate"))
    
    jobs_tailored = len(app_results) + len(outreach_results) + len(manual_results) - duplicates_skipped
    
    applications_submitted = sum(1 for x in app_results if x.get("status") == "Applied")
    emails_sent = sum(1 for x in outreach_results if x.get("status") == "sent")
    
    await d1_client.update_run(run_id, {
        "finished_at": finished_at,
        "jobs_discovered": jobs_discovered,
        "jobs_tailored": jobs_tailored,
        "applications_submitted": applications_submitted,
        "emails_sent": emails_sent,
        "duplicates_skipped": duplicates_skipped,
        "errors": json.dumps(errors)
    })
    return {}

main_builder = StateGraph(AgentState)
main_builder.add_node("discover_jobs", discover_jobs)
main_builder.add_node("dedupe_across_sources", dedupe_across_sources)
main_builder.add_node("filter_and_score", filter_and_score)
main_builder.add_node("process_job", process_job_graph)
main_builder.add_node("write_run_summary", write_run_summary)

main_builder.add_conditional_edges(START, route_run_cycle, ["write_run_summary", "discover_jobs"])
main_builder.add_edge("discover_jobs", "dedupe_across_sources")
main_builder.add_edge("dedupe_across_sources", "filter_and_score")
main_builder.add_conditional_edges("filter_and_score", map_jobs, ["process_job", "write_run_summary"])
main_builder.add_edge("process_job", "write_run_summary")
main_builder.add_edge("write_run_summary", END)

main_graph = main_builder.compile(checkpointer=MemorySaver())


# --- INBOX GRAPH ---

def map_inbox_messages(state: InboxState):
    messages = state.get("new_messages", [])
    if not messages:
        return "__end__"
    sends = []
    for msg in messages:
        branch_state = state.copy()
        branch_state["current_message"] = msg
        sends.append(Send("process_message", branch_state))
    return sends

inbox_msg_builder = StateGraph(InboxState)
inbox_msg_builder.add_node("classify_reply", classify_reply)
inbox_msg_builder.add_node("flag_if_urgent", flag_if_urgent)
inbox_msg_builder.add_node("update_application_status", update_application_status)
inbox_msg_builder.add_node("notify", notify)

inbox_msg_builder.add_edge(START, "classify_reply")
inbox_msg_builder.add_edge("classify_reply", "flag_if_urgent")
inbox_msg_builder.add_edge("flag_if_urgent", "update_application_status")
inbox_msg_builder.add_edge("update_application_status", "notify")
inbox_msg_builder.add_edge("notify", END)

process_message_graph = inbox_msg_builder.compile()

inbox_builder = StateGraph(InboxState)
inbox_builder.add_node("poll_inbox", poll_inbox)
inbox_builder.add_node("process_message", process_message_graph)

inbox_builder.add_edge(START, "poll_inbox")
inbox_builder.add_conditional_edges("poll_inbox", map_inbox_messages, {"process_message": "process_message", "__end__": END})
inbox_builder.add_edge("process_message", END)

poll_inbox_graph = inbox_builder.compile(checkpointer=MemorySaver())


# --- DAILY DIGEST GRAPH ---

digest_builder = StateGraph(DigestState)
digest_builder.add_node("aggregate_daily_stats", aggregate_daily_stats)
digest_builder.add_node("send_discord_digest", send_discord_digest)

digest_builder.add_edge(START, "aggregate_daily_stats")
digest_builder.add_edge("aggregate_daily_stats", "send_discord_digest")
digest_builder.add_edge("send_discord_digest", END)

daily_digest_graph = digest_builder.compile(checkpointer=MemorySaver())
