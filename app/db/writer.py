"""Fila de escritas no PostgreSQL (thread separada)."""

from __future__ import annotations

import logging
import queue
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import insert

from app.db.connection import ensure_schema, get_engine
from app.db.models import CrossingEventRow, TrafficSampleRow

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CrossingInsert:
    camera_id: str
    counting_mode: str
    direction: str
    direction_label: str
    vehicle_class: str
    track_id: int
    confidence: float | None
    speed_px_s: float | None
    speed_kmh: float | None
    color_label: str | None
    color_hsv: dict[str, float] | None
    occurred_at: datetime | None = None


@dataclass(frozen=True)
class TrafficSampleInsert:
    camera_id: str
    vehicles_in_roi: int
    stopped_in_roi: int
    avg_speed_px_s: float | None
    congestion_level: str
    sampled_at: datetime | None = None


class DbWriter:
    def __init__(self) -> None:
        self._queue: queue.Queue[Any] = queue.Queue(maxsize=2000)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._ok = False
        self._enabled = False

    @property
    def ok(self) -> bool:
        return self._ok

    @property
    def enabled(self) -> bool:
        return self._enabled

    def start(self) -> None:
        engine = get_engine()
        if engine is None:
            logger.info("DATABASE_URL não definida; persistência desligada")
            self._ok = False
            self._enabled = False
            return
        self._enabled = True
        try:
            ensure_schema(engine)
            self._ok = True
        except Exception:
            logger.exception("Falha ao inicializar PostgreSQL")
            self._ok = False
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="db-writer", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None

    def enqueue_crossing(self, row: CrossingInsert) -> None:
        if not self._enabled:
            return
        try:
            self._queue.put_nowait(("crossing", row))
        except queue.Full:
            logger.warning("Fila DB cheia; evento de contagem descartado")

    def enqueue_sample(self, row: TrafficSampleInsert) -> None:
        if not self._enabled:
            return
        try:
            self._queue.put_nowait(("sample", row))
        except queue.Full:
            logger.warning("Fila DB cheia; amostra de tráfego descartada")

    def _run(self) -> None:
        engine = get_engine()
        if engine is None:
            return
        pending: list[tuple[str, Any]] = []
        while not self._stop.is_set():
            try:
                item = self._queue.get(timeout=0.5)
                pending.append(item)
            except queue.Empty:
                pass
            if len(pending) >= 10 or (pending and self._queue.empty()):
                self._flush(engine, pending)
                pending.clear()
            elif not pending:
                self._stop.wait(0.05)
        if pending:
            self._flush(engine, pending)

    def _flush(self, engine, pending: list[tuple[str, Any]]) -> None:
        crossings = [p[1] for p in pending if p[0] == "crossing"]
        samples = [p[1] for p in pending if p[0] == "sample"]
        try:
            with engine.begin() as conn:
                if crossings:
                    conn.execute(
                        insert(CrossingEventRow),
                        [_crossing_dict(c) for c in crossings],
                    )
                if samples:
                    conn.execute(
                        insert(TrafficSampleRow),
                        [_sample_dict(s) for s in samples],
                    )
            self._ok = True
        except Exception:
            logger.exception("Falha ao gravar no PostgreSQL")
            self._ok = False
            for _ in pending:
                time.sleep(0)


def _crossing_dict(row: CrossingInsert) -> dict[str, object]:
    occurred = row.occurred_at or datetime.now(timezone.utc)
    return {
        "occurred_at": occurred,
        "camera_id": row.camera_id,
        "counting_mode": row.counting_mode,
        "direction": row.direction,
        "direction_label": row.direction_label,
        "vehicle_class": row.vehicle_class,
        "track_id": row.track_id,
        "confidence": row.confidence,
        "speed_px_s": row.speed_px_s,
        "speed_kmh": row.speed_kmh,
        "color_label": row.color_label,
        "color_hsv": row.color_hsv,
    }


def _sample_dict(row: TrafficSampleInsert) -> dict[str, object]:
    sampled = row.sampled_at or datetime.now(timezone.utc)
    return {
        "sampled_at": sampled,
        "camera_id": row.camera_id,
        "vehicles_in_roi": row.vehicles_in_roi,
        "stopped_in_roi": row.stopped_in_roi,
        "avg_speed_px_s": row.avg_speed_px_s,
        "congestion_level": row.congestion_level,
    }