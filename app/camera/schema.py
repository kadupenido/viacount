"""Modelos da API de configuração da câmera."""

from __future__ import annotations

from pydantic import BaseModel, field_validator


class CameraUrlBody(BaseModel):
    rtsp_url: str

    @field_validator("rtsp_url")
    @classmethod
    def validate_rtsp_url(cls, value: str) -> str:
        url = value.strip()
        if not url:
            raise ValueError("URL RTSP não pode ser vazia")
        lower = url.lower()
        if not (lower.startswith("rtsp://") or lower.startswith("rtsps://")):
            raise ValueError("URL deve começar com rtsp:// ou rtsps://")
        return url