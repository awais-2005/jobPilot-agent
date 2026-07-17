from fastapi import APIRouter, Depends

from api.auth import require_session
from storage import d1_client
from storage.models import JobModel

router = APIRouter(prefix="/api", tags=["jobs"])


@router.get("/jobs", dependencies=[Depends(require_session)])
async def list_jobs(
    page: int = 1,
    page_size: int = 20,
    source: str | None = None,
    search: str | None = None,
) -> dict:
    rows, total = await d1_client.list_jobs(page, page_size, source, search)
    return {
        "items": [JobModel(**row).model_dump() for row in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }
