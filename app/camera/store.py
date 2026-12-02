"""Persistência da URL RTSP em config/camera.json."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from app.config import ROOT

logger = logging.getLogger(__name__)

CAMERA_PATH = Path(ROOT / "config" / "camera.json")


def camera_path() -> Path:
    return CAMERA_PATH


def mask_rtsp_url(url: str) -> str:
    """Oculta a senha em rtsp://user:pass@host/..."""
    raw = url.strip()
    if not raw:
        return ""
    try:
        parts = urlsplit(raw)
    except ValueError:
        return raw
    if not parts.scheme or not parts.netloc:
        return raw
    userinfo = parts.username
    if userinfo is None and parts.password is None:
        return raw
    host = parts.hostname or ""
    if parts.port is not None:
        host = f"{host}:{parts.port}"
    masked_user = parts.username or ""
    if parts.username is not None:
        masked_user = f"{parts.username}:***"
    elif parts.password is not None:
        masked_user = "***"
    netloc = f"{masked_user}@{host}" if masked_user else host
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))


def load_camera_url() -> str | None:
    path = camera_path()
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        url = str(raw.get("rtsp_url") or "").strip()
        if not url:
            logger.warning("%s sem rtsp_url", path)
            return None
        return url
    except Exception:
        logger.exception("Falha ao ler %s", path)
        return None


def save_camera_url(url: str) -> None:
    path = camera_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "rtsp_url": url.strip(),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    logger.info("URL RTSP gravada em %s", path)


def camera_exists() -> bool:
    url = load_camera_url()
    return bool(url)