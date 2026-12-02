"""Dependências FastAPI para rotas autenticadas."""

from __future__ import annotations

from fastapi import HTTPException, Request, WebSocket

from app.auth.session import (
    SESSION_COOKIE_NAME,
    username_from_cookie_header,
    verify_session_token,
)
from app.auth.settings import AuthSettings


def get_auth_settings(request: Request) -> AuthSettings:
    settings = getattr(request.app.state, "auth_settings", None)
    if settings is None:
        raise HTTPException(status_code=503, detail="Autenticação não inicializada")
    return settings


def get_current_user(request: Request) -> str:
    settings = get_auth_settings(request)
    token = request.cookies.get(SESSION_COOKIE_NAME)
    username = verify_session_token(token, settings.session_secret)
    if username is None:
        raise HTTPException(status_code=401, detail="Não autenticado")
    return username


def get_websocket_user(websocket: WebSocket) -> str | None:
    settings = getattr(websocket.app.state, "auth_settings", None)
    if settings is None:
        return None
    return username_from_cookie_header(
        websocket.headers.get("cookie"), settings.session_secret
    )