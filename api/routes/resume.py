from fastapi import APIRouter, Depends, File, UploadFile, status

from agent.ids import new_id, now_iso
from api.auth import require_session
from core.errors import ValidationError
from storage import d1_client, r2_client
from storage.models import ResumeVersionModel

router = APIRouter(prefix="/api", tags=["resume"])

DOCX_CONTENT_TYPE = (
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
)


@router.post(
    "/resume",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_session)],
)
async def upload_resume(file: UploadFile = File(...)) -> dict:
    data = await file.read()
    filename = file.filename or ""
    if not filename.lower().endswith(".docx") or not data.startswith(b"PK\x03\x04"):
        raise ValidationError("Only .docx files are accepted.")

    resume_id = new_id("resume")
    r2_key = f"resumes/{resume_id}.docx"
    await r2_client.upload_file(r2_key, data, DOCX_CONTENT_TYPE)
    await d1_client.insert_resume_version(
        {
            "resume_id": resume_id,
            "r2_key": r2_key,
            "filename": filename,
            "uploaded_at": now_iso(),
            "is_active": False,
        }
    )
    row = await d1_client.activate_resume_version(resume_id)
    return ResumeVersionModel(**row).model_dump()


@router.get("/resume", dependencies=[Depends(require_session)])
async def list_resume_versions() -> dict:
    rows = await d1_client.list_resume_versions()
    return {"items": [ResumeVersionModel(**row).model_dump() for row in rows]}


@router.patch("/resume/{resume_id}/activate", dependencies=[Depends(require_session)])
async def activate_resume(resume_id: str) -> dict:
    row = await d1_client.activate_resume_version(resume_id)
    return ResumeVersionModel(**row).model_dump()


@router.delete("/resume/{resume_id}", dependencies=[Depends(require_session)])
async def delete_resume(resume_id: str) -> dict:
    await d1_client.delete_resume_version(resume_id)
    return {"ok": True}
