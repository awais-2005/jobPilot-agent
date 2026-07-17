from typing import Any

from fastapi import APIRouter, Body, Depends
from pydantic import ValidationError as PydanticValidationError

from api.auth import require_session
from core.errors import ValidationError
from storage import d1_client
from storage.models import SettingsModel

router = APIRouter(prefix="/api", tags=["settings"])


@router.get("/settings", dependencies=[Depends(require_session)])
async def get_settings() -> dict:
    settings = await d1_client.get_settings()
    return SettingsModel(**settings).model_dump()


@router.patch("/settings", dependencies=[Depends(require_session)])
async def update_settings(body: dict[str, Any] = Body(default_factory=dict)) -> dict:
    allowed = set(SettingsModel.model_fields)
    unknown = sorted(set(body) - allowed)
    if unknown:
        raise ValidationError(f"Unsupported settings keys: {', '.join(unknown)}")

    current = await d1_client.get_settings()
    try:
        SettingsModel(**{**current, **body})
    except PydanticValidationError as exc:
        raise ValidationError("Invalid settings payload.") from exc
    updated = await d1_client.update_settings(body)
    return SettingsModel(**updated).model_dump()


@router.post("/settings/pause", dependencies=[Depends(require_session)])
async def pause_agent() -> dict:
    await d1_client.set_paused(True)
    return {"paused": True}


@router.post("/settings/resume", dependencies=[Depends(require_session)])
async def resume_agent() -> dict:
    await d1_client.set_paused(False)
    return {"paused": False}
