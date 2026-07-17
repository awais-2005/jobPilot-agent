from fastapi import APIRouter, Depends

from api.auth import require_session
from core.errors import NotFoundError
from storage import d1_client, r2_client
from storage.models import ApplicationModel

router = APIRouter(prefix="/api", tags=["applications"])


@router.get("/applications", dependencies=[Depends(require_session)])
async def list_applications(
    page: int = 1,
    page_size: int = 20,
    status: str | None = None,
    source: str | None = None,
    search: str | None = None,
) -> dict:
    rows, total = await d1_client.list_applications(
        page,
        page_size,
        status,
        source,
        search,
    )
    items = [ApplicationModel(**await _with_job(row)).model_dump() for row in rows]
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.get("/applications/{application_id}", dependencies=[Depends(require_session)])
async def get_application(application_id: str) -> dict:
    row = await d1_client.get_application(application_id)
    if row is None:
        raise NotFoundError("Application not found.")
    return ApplicationModel(**await _with_job(row)).model_dump()


@router.get("/applications/{application_id}/files", dependencies=[Depends(require_session)])
async def get_application_files(application_id: str) -> dict:
    row = await d1_client.get_application(application_id)
    if row is None:
        raise NotFoundError("Application not found.")

    return {
        "resume_docx_url": await _signed_or_none(row.get("resume_docx_key")),
        "submitted_pdf_url": await _signed_or_none(row.get("submitted_pdf_key")),
        "screenshot_url": await _signed_or_none(row.get("screenshot_key")),
    }


async def _with_job(row: dict) -> dict:
    enriched = dict(row)
    enriched["job"] = await d1_client.get_job(row["job_id"])
    return enriched


async def _signed_or_none(key: str | None) -> str | None:
    if not key:
        return None
    return await r2_client.generate_signed_url(key)
