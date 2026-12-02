"""Credenciais e parâmetros de sessão lidos do ambiente."""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

from app.config import ROOT

DEFAULT_SESSION_MAX_AGE = 86_400


@dataclass(frozen=True)
class AuthSettings:
    username: str
    password: str
    session_secret: str
    session_max_age: int


def load_auth_settings() -> AuthSettings:
    load_dotenv(ROOT / ".env")

    username = os.getenv("VIACOUNT_AUTH_USER", "").strip()
    password = os.getenv("VIACOUNT_AUTH_PASSWORD", "")
    secret = os.getenv("VIACOUNT_SESSION_SECRET", "").strip()
    max_age_raw = os.getenv("VIACOUNT_SESSION_MAX_AGE", "").strip()

    missing: list[str] = []
    if not username:
        missing.append("VIACOUNT_AUTH_USER")
    if not password:
        missing.append("VIACOUNT_AUTH_PASSWORD")
    if not secret:
        missing.append("VIACOUNT_SESSION_SECRET")
    if missing:
        raise RuntimeError(
            "Autenticação obrigatória: defina no .env: "
            + ", ".join(missing)
        )

    if len(secret) < 16:
        raise RuntimeError(
            "VIACOUNT_SESSION_SECRET deve ter pelo menos 16 caracteres"
        )

    session_max_age = DEFAULT_SESSION_MAX_AGE
    if max_age_raw:
        try:
            session_max_age = int(max_age_raw)
        except ValueError as exc:
            raise RuntimeError(
                "VIACOUNT_SESSION_MAX_AGE deve ser um inteiro (segundos)"
            ) from exc
        if session_max_age < 60:
            raise RuntimeError("VIACOUNT_SESSION_MAX_AGE deve ser >= 60")

    return AuthSettings(
        username=username,
        password=password,
        session_secret=secret,
        session_max_age=session_max_age,
    )