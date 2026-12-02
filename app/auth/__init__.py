"""Autenticação por sessão assinada (credenciais no .env)."""

from app.auth.settings import AuthSettings, load_auth_settings

__all__ = ["AuthSettings", "load_auth_settings"]