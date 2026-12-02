"""Protege rotas do painel; redireciona páginas HTML não autenticadas para /login."""

from __future__ import annotations

from urllib.parse import quote

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse, Response

from app.auth.session import SESSION_COOKIE_NAME, verify_session_token
from app.auth.settings import AuthSettings

_PUBLIC_HTML = frozenset({"/", "/login"})
_PROTECTED_HTML = frozenset({"/live", "/dashboard"})


def _is_public_http(path: str, method: str) -> bool:
    if path in _PUBLIC_HTML:
        return True
    if path.startswith("/static/"):
        return True
    if path == "/api/auth/login" and method == "POST":
        return True
    if path == "/api/auth/logout" and method in ("POST", "GET"):
        return True
    return False


def _settings(request: Request) -> AuthSettings | None:
    return getattr(request.app.state, "auth_settings", None)


def _session_user(request: Request) -> str | None:
    settings = _settings(request)
    if settings is None:
        return None
    token = request.cookies.get(SESSION_COOKIE_NAME)
    return verify_session_token(token, settings.session_secret)


class AuthMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        if request.scope.get("type") != "http":
            return await call_next(request)

        path = request.url.path
        method = request.method.upper()

        if _is_public_http(path, method):
            return await call_next(request)

        user = _session_user(request)
        if user is not None:
            return await call_next(request)

        if path in _PROTECTED_HTML:
            next_path = quote(path, safe="/?=&")
            return RedirectResponse(url=f"/login?next={next_path}", status_code=302)

        if path.startswith("/api/") or path in ("/stream", "/ws"):
            return JSONResponse(
                status_code=401,
                content={"detail": "Não autenticado"},
            )

        return JSONResponse(
            status_code=401,
            content={"detail": "Não autenticado"},
        )