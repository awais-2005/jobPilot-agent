"""Docx -> PDF conversion: CloudConvert primary, LibreOffice headless fallback.

Verify CloudConvert's current job/task API shape against their live docs
(https://cloudconvert.com/api/v2) before relying on this in production --
free-tier conversion APIs like this do change their exact endpoints/payloads
over time. The shape implemented here follows their documented v2 "Jobs"
workflow: an import/upload task, a convert task, and an export/url task.
"""

from __future__ import annotations

import asyncio
import logging
import tempfile
from pathlib import Path

import httpx

from config.config import get_settings

logger = logging.getLogger(__name__)

CLOUDCONVERT_BASE_URL = "https://api.cloudconvert.com/v2"
CLOUDCONVERT_POLL_ATTEMPTS = 30
CLOUDCONVERT_POLL_DELAY_SECONDS = 2
DOCX_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


async def convert_docx_to_pdf(docx_bytes: bytes) -> bytes:
    """Convert a .docx file's bytes to PDF bytes.

    Tries CloudConvert first if CLOUDCONVERT_API_KEY is configured. Any
    failure there (quota exhausted, network error, unexpected response
    shape) is logged as a WARNING and falls through to a self-hosted
    LibreOffice headless conversion. If that ALSO fails, raises
    RuntimeError -- there is no third fallback; the calling node (Phase
    6/7) must catch that and treat it as a node-level failure rather than
    crash the run.
    """
    settings = get_settings()
    if settings.CLOUDCONVERT_API_KEY:
        try:
            return await _convert_via_cloudconvert(docx_bytes, settings.CLOUDCONVERT_API_KEY)
        except Exception as exc:  # noqa: BLE001 - deliberate broad catch, see docstring
            logger.warning("CloudConvert conversion failed, falling back to LibreOffice: %s", exc)

    return await _convert_via_libreoffice(docx_bytes)


async def _convert_via_cloudconvert(docx_bytes: bytes, api_key: str) -> bytes:
    headers = {"Authorization": f"Bearer {api_key}"}
    async with httpx.AsyncClient(timeout=60.0) as client:
        job = await _create_cloudconvert_job(client, headers)
        await _upload_to_cloudconvert(client, job, docx_bytes)
        export_url = await _wait_for_cloudconvert_export(client, headers, job["id"])
        pdf_response = await client.get(export_url)
        pdf_response.raise_for_status()
        return pdf_response.content


async def _create_cloudconvert_job(client: httpx.AsyncClient, headers: dict) -> dict:
    response = await client.post(
        f"{CLOUDCONVERT_BASE_URL}/jobs",
        headers=headers,
        json={
            "tasks": {
                "import-docx": {"operation": "import/upload"},
                "convert-pdf": {
                    "operation": "convert",
                    "input": "import-docx",
                    "input_format": "docx",
                    "output_format": "pdf",
                },
                "export-pdf": {"operation": "export/url", "input": "convert-pdf"},
            },
        },
    )
    response.raise_for_status()
    return response.json()["data"]


async def _upload_to_cloudconvert(client: httpx.AsyncClient, job: dict, docx_bytes: bytes) -> None:
    import_task = next(task for task in job["tasks"] if task["name"] == "import-docx")
    upload_form = import_task["result"]["form"]
    upload_response = await client.post(
        upload_form["url"],
        data=upload_form["parameters"],
        files={"file": ("resume.docx", docx_bytes, DOCX_CONTENT_TYPE)},
    )
    upload_response.raise_for_status()


async def _wait_for_cloudconvert_export(client: httpx.AsyncClient, headers: dict, job_id: str) -> str:
    for _ in range(CLOUDCONVERT_POLL_ATTEMPTS):
        await asyncio.sleep(CLOUDCONVERT_POLL_DELAY_SECONDS)
        response = await client.get(f"{CLOUDCONVERT_BASE_URL}/jobs/{job_id}", headers=headers)
        response.raise_for_status()
        status_job = response.json()["data"]
        status = status_job.get("status")
        if status == "finished":
            export_task = next(task for task in status_job["tasks"] if task["name"] == "export-pdf")
            files = export_task["result"]["files"]
            return files[0]["url"]
        if status == "error":
            raise RuntimeError(f"CloudConvert job failed: {status_job}")
    raise RuntimeError("CloudConvert job did not finish within the polling window")


async def _convert_via_libreoffice(docx_bytes: bytes) -> bytes:
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_docx_path = Path(tmpdir) / "resume.docx"
        tmp_docx_path.write_bytes(docx_bytes)

        process = await asyncio.create_subprocess_exec(
            "soffice",
            "--headless",
            "--convert-to",
            "pdf",
            "--outdir",
            tmpdir,
            str(tmp_docx_path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _stdout, stderr = await process.communicate()

        if process.returncode != 0:
            raise RuntimeError(
                f"LibreOffice conversion failed (exit code {process.returncode}): "
                f"{stderr.decode(errors='ignore')}"
            )

        tmp_pdf_path = tmp_docx_path.with_suffix(".pdf")
        if not tmp_pdf_path.exists():
            raise RuntimeError("LibreOffice did not produce an output PDF file")

        return tmp_pdf_path.read_bytes()
