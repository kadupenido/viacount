"""Eventos emitidos pelos contadores ao registrar uma passagem."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CrossingEvent:
    track_id: int
    direction: str
    vehicle_class: str
    speed_px_s: float | None
    confidence: float | None = None