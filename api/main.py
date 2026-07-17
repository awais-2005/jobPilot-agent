import logging
import re

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from api.routes import (
    applications,
    auth,
    dashboard,
    email_threads,
    jobs,
    outreach,
    resume,
    runs,
    settings as settings_routes,
)
from config.config import get_settings
from core.errors import (
    AgentAlreadyRunningError,
    AgentPausedError,
    ConflictError,
    NotFoundError,
    ValidationError,
)

logger = logging.getLogger(__name__)

app = FastAPI(title="JobPilot Backend")
settings = get_settings()

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.FRONTEND_ORIGIN],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(NotFoundError)
@app.exception_handler(ConflictError)
@app.exception_handler(ValidationError)
@app.exception_handler(AgentPausedError)
@app.exception_handler(AgentAlreadyRunningError)
async def jobpilot_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    status_code, code = _core_error_status_and_code(exc)
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": str(exc)}},
    )


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    content = exc.detail if isinstance(exc.detail, dict) else {"error": exc.detail}
    return JSONResponse(status_code=exc.status_code, content=content, headers=exc.headers)


@app.exception_handler(RequestValidationError)
async def request_validation_exception_handler(
    request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": "validation_error",
                "message": "Request validation failed.",
            }
        },
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled API error", exc_info=exc)
    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "code": "internal_error",
                "message": "Internal server error.",
            }
        },
    )


@app.get("/healthz")
async def healthz() -> dict:
    return {"status": "ok"}


for router in (
    auth.router,
    dashboard.router,
    runs.router,
    jobs.router,
    applications.router,
    outreach.router,
    email_threads.router,
    resume.router,
    settings_routes.router,
):
    app.include_router(router)


def _core_error_status_and_code(exc: Exception) -> tuple[int, str]:
    if isinstance(exc, NotFoundError):
        return 404, "not_found"
    if isinstance(exc, ValidationError):
        return 422, "validation_error"
    if isinstance(exc, (ConflictError, AgentPausedError, AgentAlreadyRunningError)):
        return 409, "conflict"
    return 500, _snake_case_error_name(type(exc).__name__)


def _snake_case_error_name(name: str) -> str:
    if name.endswith("Error"):
        name = name[:-5]
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()
