from fastapi import APIRouter, Depends

from api.auth import require_session
from storage import d1_client
from storage.models import DashboardSummaryModel

router = APIRouter(prefix="/api", tags=["dashboard"])


@router.get("/dashboard-summary", dependencies=[Depends(require_session)])
async def dashboard_summary() -> dict:
    summary = await d1_client.compute_dashboard_summary()
    return DashboardSummaryModel(**summary).model_dump()
