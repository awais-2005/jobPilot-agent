from fastapi import APIRouter, Body, Depends

from api.auth import require_session
from core.errors import ValidationError
from storage import d1_client
from storage.models import EmailThreadModel

router = APIRouter(prefix="/api", tags=["email_threads"])

ALLOWED_CLASSIFICATIONS = {
    "interview_invite",
    "oa_test",
    "rejection",
    "more_info",
    "offer",
    "other",
}


@router.get("/email-threads", dependencies=[Depends(require_session)])
async def list_email_threads(
    page: int = 1,
    page_size: int = 20,
    needs_manual_review: bool | None = None,
    is_urgent: bool | None = None,
) -> dict:
    rows, total = await d1_client.list_email_threads(
        page,
        page_size,
        needs_manual_review,
        is_urgent,
    )
    return {
        "items": [EmailThreadModel(**row).model_dump() for row in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.patch("/email-threads/{thread_id}", dependencies=[Depends(require_session)])
async def update_email_thread(
    thread_id: str,
    body: dict = Body(...),
) -> dict:
    classification = body.get("classification")
    if classification not in ALLOWED_CLASSIFICATIONS:
        raise ValidationError("Invalid email classification.")
    row = await d1_client.update_email_thread_classification(
        thread_id,
        classification,
    )
    return EmailThreadModel(**row).model_dump()
