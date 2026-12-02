"""Testes de sessão, settings e API de autenticação."""

from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.auth import router as auth_router
from app.auth.middleware import AuthMiddleware
from app.auth.session import create_session_token, verify_session_token
from app.auth.settings import AuthSettings, load_auth_settings


class SessionTokenTests(unittest.TestCase):
    def test_roundtrip(self) -> None:
        secret = "x" * 32
        token = create_session_token("admin", secret, max_age=3600)
        self.assertEqual(verify_session_token(token, secret), "admin")

    def test_invalid_signature(self) -> None:
        secret = "x" * 32
        token = create_session_token("admin", secret, max_age=3600)
        parts = token.split(".")
        self.assertIsNone(verify_session_token(f"{parts[0]}.bad", secret))

    def test_expired_token(self) -> None:
        secret = "x" * 32
        with patch("app.auth.session.time") as mock_time:
            mock_time.time.return_value = 1_000_000
            token = create_session_token("admin", secret, max_age=1)
            mock_time.time.return_value = 1_000_010
            self.assertIsNone(verify_session_token(token, secret))


class LoadAuthSettingsTests(unittest.TestCase):
    def test_missing_vars(self) -> None:
        env = {
            "VIACOUNT_AUTH_USER": "",
            "VIACOUNT_AUTH_PASSWORD": "",
            "VIACOUNT_SESSION_SECRET": "",
        }
        with patch.dict(os.environ, env, clear=False):
            with self.assertRaises(RuntimeError):
                load_auth_settings()

    def test_load_ok(self) -> None:
        env = {
            "VIACOUNT_AUTH_USER": "ops",
            "VIACOUNT_AUTH_PASSWORD": "pass123",
            "VIACOUNT_SESSION_SECRET": "a" * 24,
        }
        with patch.dict(os.environ, env, clear=False):
            settings = load_auth_settings()
            self.assertEqual(settings.username, "ops")
            self.assertEqual(settings.session_max_age, 86_400)


def _mini_app(settings: AuthSettings) -> FastAPI:
    app = FastAPI()
    app.state.auth_settings = settings
    app.add_middleware(AuthMiddleware)
    app.include_router(auth_router)

    @app.get("/live")
    def live_stub() -> dict[str, str]:
        return {"page": "live"}

    @app.get("/api/camera")
    def camera_stub() -> dict[str, bool]:
        return {"ok": True}

    return app


class AuthApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.settings = AuthSettings(
            username="admin",
            password="secret",
            session_secret="z" * 32,
            session_max_age=3600,
        )
        self.client = TestClient(_mini_app(self.settings))

    def test_login_and_access_protected(self) -> None:
        guest = TestClient(_mini_app(self.settings))
        self.assertEqual(guest.get("/api/camera").status_code, 401)

        bad = guest.post(
            "/api/auth/login",
            json={"username": "admin", "password": "wrong"},
        )
        self.assertEqual(bad.status_code, 401)

        login = guest.post(
            "/api/auth/login",
            json={"username": "admin", "password": "secret"},
        )
        self.assertEqual(login.status_code, 200)
        self.assertTrue(guest.cookies.get("viacount_session"))

        self.assertEqual(guest.get("/api/camera").status_code, 200)

        me = guest.get("/api/auth/me")
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()["username"], "admin")

    def test_logout_clears_session(self) -> None:
        guest = TestClient(_mini_app(self.settings))
        guest.post(
            "/api/auth/login",
            json={"username": "admin", "password": "secret"},
        )
        guest.post("/api/auth/logout")
        self.assertEqual(guest.get("/api/camera").status_code, 401)


if __name__ == "__main__":
    unittest.main()