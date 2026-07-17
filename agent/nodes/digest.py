from config.config import get_settings
from storage.d1_client import d1_execute
from agent.state import DigestState
from integrations.discord_client import send_discord_embed

async def aggregate_daily_stats(state: DigestState) -> dict:
    digest_date = state["digest_date"]
    like_date = f"{digest_date}%"
    
    # - jobs discovered that day
    jobs_res = await d1_execute(
        "SELECT COUNT(*) AS total FROM jobs WHERE discovered_at LIKE ?",
        [like_date],
    )
    jobs_discovered = int(jobs_res[0].get("total", 0) if jobs_res else 0)

    # - jobs tailored that day
    # count applications.applied_at is that day OR outreach.sent_at is that day
    # union/dedupe by job_id
    tailored_res = await d1_execute(
        """
        SELECT COUNT(DISTINCT job_id) AS total FROM (
            SELECT job_id FROM applications WHERE applied_at LIKE ?
            UNION
            SELECT job_id FROM outreach WHERE sent_at LIKE ?
        )
        """,
        [like_date, like_date],
    )
    jobs_tailored = int(tailored_res[0].get("total", 0) if tailored_res else 0)

    # - applications submitted
    apps_res = await d1_execute(
        """
        SELECT COUNT(*) AS total FROM applications
        WHERE status = 'Applied' AND applied_at LIKE ?
        """,
        [like_date],
    )
    applications_submitted = int(apps_res[0].get("total", 0) if apps_res else 0)

    # - cold emails sent
    emails_res = await d1_execute(
        "SELECT COUNT(*) AS total FROM outreach WHERE sent_at LIKE ?",
        [like_date],
    )
    emails_sent = int(emails_res[0].get("total", 0) if emails_res else 0)

    # - duplicates skipped
    dupes_res = await d1_execute(
        """
        SELECT COUNT(*) AS total FROM applications
        WHERE status LIKE 'Skipped%' AND applied_at LIKE ?
        """,
        [like_date],
    )
    duplicates_skipped = int(dupes_res[0].get("total", 0) if dupes_res else 0)

    # - replies received by category
    replies_res = await d1_execute(
        """
        SELECT classification, COUNT(*) AS total FROM email_threads
        WHERE received_at LIKE ?
        GROUP BY classification
        """,
        [like_date],
    )
    replies_received = {row["classification"]: int(row["total"]) for row in replies_res}

    # - anything needing manual attention
    manual_apps_res = await d1_execute(
        "SELECT COUNT(*) AS total FROM applications WHERE status = 'Manual Follow-up Needed'"
    )
    manual_apps = int(manual_apps_res[0].get("total", 0) if manual_apps_res else 0)

    manual_threads_res = await d1_execute(
        "SELECT COUNT(*) AS total FROM email_threads WHERE needs_manual_review = 1"
    )
    manual_threads = int(manual_threads_res[0].get("total", 0) if manual_threads_res else 0)

    stats = {
        "jobs_discovered": jobs_discovered,
        "jobs_tailored": jobs_tailored,
        "applications_submitted": applications_submitted,
        "emails_sent": emails_sent,
        "duplicates_skipped": duplicates_skipped,
        "replies_received": replies_received,
        "manual_attention_needed": manual_apps + manual_threads,
    }

    return {"stats": stats}

async def send_discord_digest(state: DigestState) -> dict:
    stats = state.get("stats")
    if not stats:
        return {}

    settings = get_settings()
    
    fields = {
        "Discovered": str(stats.get("jobs_discovered", 0)),
        "Tailored": str(stats.get("jobs_tailored", 0)),
        "Applied": str(stats.get("applications_submitted", 0)),
        "Cold Emailed": str(stats.get("emails_sent", 0)),
        "Duplicates Skipped": str(stats.get("duplicates_skipped", 0)),
        "Replies Received": str(sum(stats.get("replies_received", {}).values())),
        "Needs Manual Review": str(stats.get("manual_attention_needed", 0)),
    }

    if settings.FRONTEND_ORIGIN:
        fields["Dashboard"] = f"{settings.FRONTEND_ORIGIN}/runs"

    title = f"JobPilot Daily Digest — {state['digest_date']}"
    
    await send_discord_embed(title=title, fields=fields)

    return {}
