from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel

from api.auth import (
    SESSION_COOKIE_NAME,
    create_session_token,
    verify_credentials,
    verify_session_token,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])

SESSION_MAX_AGE_SECONDS = 60 * 60 * 24 * 14


class LoginRequest(BaseModel):
    username: str
    password: str


@router.post("/login")
async def login(body: LoginRequest, response: Response) -> dict:
    if not await verify_credentials(body.username, body.password):
        raise HTTPException(
            status_code=401,
            detail={
                "error": {
                    "code": "invalid_credentials",
                    "message": "Invalid credentials.",
                }
            },
        )

    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=create_session_token(),
        max_age=SESSION_MAX_AGE_SECONDS,
        httponly=True,
        secure=True,
        samesite="lax",
    )
    return {"ok": True}


@router.post("/logout")
async def logout(response: Response) -> dict:
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        httponly=True,
        secure=True,
        samesite="lax",
    )
    return {"ok": True}


@router.get("/session")
async def session(request: Request) -> dict:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if verify_session_token(token or ""):
        return {"authenticated": True}
    raise HTTPException(status_code=401, detail={"authenticated": False})
