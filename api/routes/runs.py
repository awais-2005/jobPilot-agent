from fastapi import APIRouter, Depends, status

from agent.runner import execute_daily_digest, execute_poll_inbox, execute_run_cycle
from api.auth import require_scheduler_secret, require_session, require_session_or_scheduler_secret
from core.errors import NotFoundError
from storage import d1_client
from storage.models import RunModel

router = APIRouter(prefix="/api", tags=["runs"])


@router.post(
    "/run-cycle",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(require_session_or_scheduler_secret)],
)
async def run_cycle() -> dict:
    return await execute_run_cycle()


@router.get("/runs", dependencies=[Depends(require_session)])
async def list_runs(page: int = 1, page_size: int = 20) -> dict:
    rows, total = await d1_client.list_runs(page, page_size)
    return {
        "items": [RunModel(**row).model_dump() for row in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/runs/{run_id}", dependencies=[Depends(require_session)])
async def get_run(run_id: str) -> dict:
    row = await d1_client.get_run(run_id)
    if row is None:
        raise NotFoundError("Run not found.")
    return RunModel(**row).model_dump()


@router.post("/poll-inbox", dependencies=[Depends(require_scheduler_secret)])
async def poll_inbox() -> dict:
    return await execute_poll_inbox()


@router.post("/daily-digest", dependencies=[Depends(require_scheduler_secret)])
async def daily_digest() -> dict:
    return await execute_daily_digest()
