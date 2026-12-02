"""Login, logout e status da sessão."""

from __future__ import annotations

import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.auth.dependencies import get_auth_settings, get_current_user
from app.auth.session import SESSION_COOKIE_NAME, create_session_token
from app.auth.settings import AuthSettings

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginBody(BaseModel):
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=256)


def _set_session_cookie(
    response: Response,
    request: Request,
    settings: AuthSettings,
    username: str,
) -> None:
    token = create_session_token(
        username, settings.session_secret, settings.session_max_age
    )
    secure = request.url.scheme == "https"
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=settings.session_max_age,
        httponly=True,
        samesite="lax",
        secure=secure,
        path="/",
    )


@router.post("/login")
def login(
    body: LoginBody,
    request: Request,
    response: Response,
    settings: AuthSettings = Depends(get_auth_settings),
) -> dict[str, object]:
    user_ok = secrets.compare_digest(body.username, settings.username)
    pass_ok = secrets.compare_digest(body.password, settings.password)
    if not (user_ok and pass_ok):
        raise HTTPException(status_code=401, detail="Usuário ou senha inválidos")
    _set_session_cookie(response, request, settings, settings.username)
    return {"ok": True, "username": settings.username}


@router.post("/logout")
def logout(response: Response) -> dict[str, bool]:
    response.delete_cookie(SESSION_COOKIE_NAME, path="/")
    return {"ok": True}


@router.get("/me")
def me(username: str = Depends(get_current_user)) -> dict[str, object]:
    return {"authenticated": True, "username": username}