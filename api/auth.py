import secrets
from typing import Any

from fastapi import HTTPException, Request
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from config.config import get_settings


SESSION_COOKIE_NAME = "jobpilot_session"


async def verify_credentials(username: str, password: str) -> bool:
    settings = get_settings()
    username_ok = secrets.compare_digest(username or "", settings.ADMIN_USERNAME)
    password_ok = secrets.compare_digest(password or "", settings.ADMIN_PASSWORD)
    return username_ok and password_ok


def create_session_token() -> str:
    serializer = _serializer()
    return serializer.dumps({"admin": True})


def verify_session_token(
    token: str,
    max_age_seconds: int = 60 * 60 * 24 * 14,
) -> bool:
    if not token:
        return False
    try:
        data = _serializer().loads(token, max_age=max_age_seconds)
    except (BadSignature, SignatureExpired):
        return False
    return bool(data.get("admin"))


async def require_session(request: Request) -> None:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not verify_session_token(token or ""):
        raise _invalid_credentials()


async def require_scheduler_secret(request: Request) -> None:
    settings = get_settings()
    supplied = request.headers.get("X-Cron-Secret", "")
    if not secrets.compare_digest(supplied, settings.CRON_SHARED_SECRET):
        raise _invalid_credentials()


async def require_session_or_scheduler_secret(request: Request) -> None:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if verify_session_token(token or ""):
        return

    settings = get_settings()
    supplied = request.headers.get("X-Cron-Secret", "")
    if secrets.compare_digest(supplied, settings.CRON_SHARED_SECRET):
        return

    raise _invalid_credentials()


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(get_settings().SESSION_SECRET_KEY)


def _invalid_credentials() -> HTTPException:
    return HTTPException(
        status_code=401,
        detail=_error_envelope("invalid_credentials", "Invalid credentials."),
    )


def _error_envelope(code: str, message: str) -> dict[str, Any]:
    return {"error": {"code": code, "message": message}}
