from fastapi import APIRouter, Depends

from api.auth import require_session
from core.errors import NotFoundError
from storage import d1_client
from storage.models import OutreachModel

router = APIRouter(prefix="/api", tags=["outreach"])


@router.get("/outreach", dependencies=[Depends(require_session)])
async def list_outreach(
    page: int = 1,
    page_size: int = 20,
    search: str | None = None,
) -> dict:
    rows, total = await d1_client.list_outreach(page, page_size, search)
    items = [OutreachModel(**await _with_job(row)).model_dump() for row in rows]
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.get("/outreach/{outreach_id}", dependencies=[Depends(require_session)])
async def get_outreach(outreach_id: str) -> dict:
    row = await d1_client.get_outreach(outreach_id)
    if row is None:
        raise NotFoundError("Outreach not found.")
    return OutreachModel(**await _with_job(row)).model_dump()


async def _with_job(row: dict) -> dict:
    enriched = dict(row)
    enriched["job"] = await d1_client.get_job(row["job_id"])
    return enriched
