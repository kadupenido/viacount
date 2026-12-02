"""Consultas agregadas para o dashboard."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, select, text

from app.config import load_config
from app.db.connection import get_engine
from app.db.models import CrossingEventRow, TrafficSampleRow

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])

HEAVY = ("bus", "truck")
CLASS_LABELS = {
    "car": "Carros",
    "motorcycle": "Motos",
    "bus": "Ônibus",
    "truck": "Caminhões",
}


def _camera_id() -> str:
    return os.getenv("CAMERA_ID", "default").strip() or "default"


def _parse_range(
    from_ts: datetime | None, to_ts: datetime | None
) -> tuple[datetime, datetime]:
    now = datetime.now(timezone.utc)
    end = to_ts.astimezone(timezone.utc) if to_ts else now
    if from_ts:
        start = from_ts.astimezone(timezone.utc)
    else:
        start = end - timedelta(hours=24)
    if start > end:
        start, end = end, start
    return start, end


def _require_engine():
    engine = get_engine()
    if engine is None:
        raise HTTPException(status_code=503, detail="DATABASE_URL não configurada")
    return engine


def _bucket_expr(bucket: str) -> str:
    if bucket == "minute":
        return "date_trunc('minute', occurred_at)"
    if bucket == "day":
        return "date_trunc('day', occurred_at)"
    return "date_trunc('hour', occurred_at)"


@router.get("/health")
def dashboard_health() -> dict[str, object]:
    engine = get_engine()
    return {"database_configured": engine is not None}


@router.get("/summary")
def summary(
    from_ts: datetime | None = Query(None, alias="from"),
    to_ts: datetime | None = Query(None, alias="to"),
) -> dict[str, object]:
    engine = _require_engine()
    start, end = _parse_range(from_ts, to_ts)
    camera = _camera_id()
    with engine.connect() as conn:
        total = conn.execute(
            select(func.count()).select_from(CrossingEventRow).where(
                CrossingEventRow.camera_id == camera,
                CrossingEventRow.occurred_at >= start,
                CrossingEventRow.occurred_at <= end,
            )
        ).scalar_one()
        in_count = conn.execute(
            select(func.count()).select_from(CrossingEventRow).where(
                CrossingEventRow.camera_id == camera,
                CrossingEventRow.direction == "in",
                CrossingEventRow.occurred_at >= start,
                CrossingEventRow.occurred_at <= end,
            )
        ).scalar_one()
        out_count = conn.execute(
            select(func.count()).select_from(CrossingEventRow).where(
                CrossingEventRow.camera_id == camera,
                CrossingEventRow.direction == "out",
                CrossingEventRow.occurred_at >= start,
                CrossingEventRow.occurred_at <= end,
            )
        ).scalar_one()
        by_class_rows = conn.execute(
            select(CrossingEventRow.vehicle_class, func.count())
            .where(
                CrossingEventRow.camera_id == camera,
                CrossingEventRow.occurred_at >= start,
                CrossingEventRow.occurred_at <= end,
            )
            .group_by(CrossingEventRow.vehicle_class)
        ).all()
        heavy = conn.execute(
            select(func.count()).select_from(CrossingEventRow).where(
                CrossingEventRow.camera_id == camera,
                CrossingEventRow.vehicle_class.in_(HEAVY),
                CrossingEventRow.occurred_at >= start,
                CrossingEventRow.occurred_at <= end,
            )
        ).scalar_one()
        direction_labels = _fetch_direction_labels(conn, camera)
    by_class = {row[0]: int(row[1]) for row in by_class_rows}
    heavy_pct = (heavy / total * 100.0) if total else 0.0
    return {
        "from": start.isoformat(),
        "to": end.isoformat(),
        "total": int(total),
        "in": int(in_count),
        "out": int(out_count),
        "by_class": by_class,
        "heavy_count": int(heavy),
        "heavy_pct": round(heavy_pct, 1),
        "direction_labels": direction_labels,
    }


def _fetch_direction_labels(conn, camera: str) -> dict[str, str]:
    labels = {"in": "D→E", "out": "E→D"}
    for direction in ("in", "out"):
        row = conn.execute(
            select(CrossingEventRow.direction_label)
            .where(
                CrossingEventRow.camera_id == camera,
                CrossingEventRow.direction == direction,
            )
            .order_by(CrossingEventRow.occurred_at.desc())
            .limit(1)
        ).first()
        if row and row[0]:
            labels[direction] = str(row[0])
    return labels


@router.get("/flow")
def flow(
    from_ts: datetime | None = Query(None, alias="from"),
    to_ts: datetime | None = Query(None, alias="to"),
    bucket: str = Query("hour", pattern="^(minute|hour|day)$"),
) -> dict[str, object]:
    engine = _require_engine()
    start, end = _parse_range(from_ts, to_ts)
    camera = _camera_id()
    bucket_sql = _bucket_expr(bucket)
    query = text(
        f"""
        SELECT {bucket_sql} AS bucket,
               direction_label,
               COUNT(*) AS n
        FROM crossing_events
        WHERE camera_id = :camera
          AND occurred_at >= :start
          AND occurred_at <= :end
        GROUP BY 1, 2
        ORDER BY 1
        """
    )
    with engine.connect() as conn:
        rows = conn.execute(
            query, {"camera": camera, "start": start, "end": end}
        ).all()
    series: dict[str, list[dict[str, object]]] = {}
    for row in rows:
        label = str(row[1])
        series.setdefault(label, []).append(
            {"t": row[0].isoformat() if row[0] else None, "count": int(row[2])}
        )
    return {"bucket": bucket, "series": series}


@router.get("/composition")
def composition(
    from_ts: datetime | None = Query(None, alias="from"),
    to_ts: datetime | None = Query(None, alias="to"),
    bucket: str = Query("hour", pattern="^(minute|hour|day)$"),
) -> dict[str, object]:
    engine = _require_engine()
    start, end = _parse_range(from_ts, to_ts)
    camera = _camera_id()
    bucket_sql = _bucket_expr(bucket).replace("occurred_at", "occurred_at")
    query = text(
        f"""
        SELECT {bucket_sql} AS bucket,
               vehicle_class,
               COUNT(*) AS n
        FROM crossing_events
        WHERE camera_id = :camera
          AND occurred_at >= :start
          AND occurred_at <= :end
        GROUP BY 1, 2
        ORDER BY 1
        """
    )
    heavy_query = text(
        f"""
        SELECT {bucket_sql} AS bucket,
               COUNT(*) FILTER (WHERE vehicle_class IN ('bus', 'truck')) AS heavy,
               COUNT(*) AS total
        FROM crossing_events
        WHERE camera_id = :camera
          AND occurred_at >= :start
          AND occurred_at <= :end
        GROUP BY 1
        ORDER BY 1
        """
    )
    with engine.connect() as conn:
        rows = conn.execute(
            query, {"camera": camera, "start": start, "end": end}
        ).all()
        heavy_rows = conn.execute(
            heavy_query, {"camera": camera, "start": start, "end": end}
        ).all()
    by_bucket: dict[str, dict[str, int]] = {}
    for row in rows:
        key = row[0].isoformat() if row[0] else ""
        by_bucket.setdefault(key, {})[str(row[1])] = int(row[2])
    heavy_series = []
    for row in heavy_rows:
        total = int(row[2]) or 0
        heavy = int(row[1]) or 0
        pct = (heavy / total * 100.0) if total else 0.0
        heavy_series.append(
            {"t": row[0].isoformat() if row[0] else None, "heavy_pct": round(pct, 1)}
        )
    return {
        "bucket": bucket,
        "by_class_timeline": by_bucket,
        "heavy_pct_series": heavy_series,
        "class_labels": CLASS_LABELS,
    }


@router.get("/colors")
def colors(
    from_ts: datetime | None = Query(None, alias="from"),
    to_ts: datetime | None = Query(None, alias="to"),
) -> dict[str, object]:
    engine = _require_engine()
    start, end = _parse_range(from_ts, to_ts)
    camera = _camera_id()
    with engine.connect() as conn:
        rows = conn.execute(
            select(CrossingEventRow.color_label, func.count())
            .where(
                CrossingEventRow.camera_id == camera,
                CrossingEventRow.occurred_at >= start,
                CrossingEventRow.occurred_at <= end,
                CrossingEventRow.color_label.isnot(None),
            )
            .group_by(CrossingEventRow.color_label)
        ).all()
    dist = {str(row[0]): int(row[1]) for row in rows if row[0]}
    return {"distribution": dist}


@router.get("/speed")
def speed_stats(
    from_ts: datetime | None = Query(None, alias="from"),
    to_ts: datetime | None = Query(None, alias="to"),
    bucket: str = Query("hour", pattern="^(minute|hour|day)$"),
) -> dict[str, object]:
    engine = _require_engine()
    mpp = load_config().analytics_meters_per_pixel
    if mpp is None:
        return {
            "bucket": bucket,
            "unit": "km/h",
            "calibrated": False,
            "series": [],
        }
    start, end = _parse_range(from_ts, to_ts)
    camera = _camera_id()
    bucket_sql = _bucket_expr(bucket)
    kmh_expr = f"COALESCE(speed_kmh, speed_px_s * {float(mpp)} * 3.6)"
    query = text(
        f"""
        SELECT {bucket_sql} AS bucket,
               AVG({kmh_expr}) AS avg_kmh,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY ({kmh_expr})) AS med_kmh
        FROM crossing_events
        WHERE camera_id = :camera
          AND occurred_at >= :start
          AND occurred_at <= :end
          AND speed_px_s IS NOT NULL
        GROUP BY 1
        ORDER BY 1
        """
    )
    with engine.connect() as conn:
        rows = conn.execute(
            query, {"camera": camera, "start": start, "end": end}
        ).all()
    series = []
    for row in rows:
        series.append(
            {
                "t": row[0].isoformat() if row[0] else None,
                "avg_speed_kmh": float(row[1]) if row[1] is not None else None,
                "median_speed_kmh": float(row[2]) if row[2] is not None else None,
            }
        )
    return {
        "bucket": bucket,
        "unit": "km/h",
        "calibrated": True,
        "series": series,
    }


DASHBOARD_TZ = "America/Sao_Paulo"


@router.get("/by-hour-of-day")
def by_hour_of_day(
    from_ts: datetime | None = Query(None, alias="from"),
    to_ts: datetime | None = Query(None, alias="to"),
) -> dict[str, object]:
    engine = _require_engine()
    start, end = _parse_range(from_ts, to_ts)
    camera = _camera_id()
    query = text(
        """
        SELECT EXTRACT(HOUR FROM occurred_at AT TIME ZONE :tz)::int AS hour_of_day,
               COUNT(*) AS n
        FROM crossing_events
        WHERE camera_id = :camera
          AND occurred_at >= :start
          AND occurred_at <= :end
        GROUP BY 1
        ORDER BY 1
        """
    )
    with engine.connect() as conn:
        rows = conn.execute(
            query,
            {"camera": camera, "start": start, "end": end, "tz": DASHBOARD_TZ},
        ).all()
    counts = {int(row[0]): int(row[1]) for row in rows if row[0] is not None}
    hours = [{"hour": h, "count": counts.get(h, 0)} for h in range(24)]
    peak = max(hours, key=lambda x: x["count"]) if any(h["count"] for h in hours) else None
    return {
        "timezone": DASHBOARD_TZ,
        "from": start.isoformat(),
        "to": end.isoformat(),
        "hours": hours,
        "peak": peak,
    }


@router.get("/congestion")
def congestion(
    from_ts: datetime | None = Query(None, alias="from"),
    to_ts: datetime | None = Query(None, alias="to"),
    limit: int = Query(200, ge=1, le=2000),
) -> dict[str, object]:
    engine = _require_engine()
    start, end = _parse_range(from_ts, to_ts)
    camera = _camera_id()
    stmt = (
        select(
            TrafficSampleRow.sampled_at,
            TrafficSampleRow.vehicles_in_roi,
            TrafficSampleRow.stopped_in_roi,
            TrafficSampleRow.avg_speed_px_s,
            TrafficSampleRow.congestion_level,
        )
        .where(
            TrafficSampleRow.camera_id == camera,
            TrafficSampleRow.sampled_at >= start,
            TrafficSampleRow.sampled_at <= end,
        )
        .order_by(TrafficSampleRow.sampled_at.desc())
        .limit(limit)
    )
    with engine.connect() as conn:
        rows = conn.execute(stmt).all()
    items = [
        {
            "t": row[0].isoformat(),
            "vehicles_in_roi": int(row[1]),
            "stopped_in_roi": int(row[2]),
            "avg_speed_px_s": row[3],
            "congestion_level": str(row[4]),
        }
        for row in reversed(rows)
    ]
    latest = items[-1] if items else None
    return {"latest": latest, "series": items}