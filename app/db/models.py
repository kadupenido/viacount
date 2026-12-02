"""Modelos SQLAlchemy espelhando o schema."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Float, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class CrossingEventRow(Base):
    __tablename__ = "crossing_events"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    camera_id: Mapped[str] = mapped_column(Text, nullable=False, default="default")
    counting_mode: Mapped[str] = mapped_column(Text, nullable=False)
    direction: Mapped[str] = mapped_column(Text, nullable=False)
    direction_label: Mapped[str] = mapped_column(Text, nullable=False)
    vehicle_class: Mapped[str] = mapped_column(Text, nullable=False)
    track_id: Mapped[int] = mapped_column(Integer, nullable=False)
    confidence: Mapped[float | None] = mapped_column(Float)
    speed_px_s: Mapped[float | None] = mapped_column(Float)
    speed_kmh: Mapped[float | None] = mapped_column(Float)
    color_label: Mapped[str | None] = mapped_column(Text)
    color_hsv: Mapped[dict | None] = mapped_column(JSONB)


class TrafficSampleRow(Base):
    __tablename__ = "traffic_samples"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    sampled_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    camera_id: Mapped[str] = mapped_column(Text, nullable=False, default="default")
    vehicles_in_roi: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    stopped_in_roi: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    avg_speed_px_s: Mapped[float | None] = mapped_column(Float)
    congestion_level: Mapped[str] = mapped_column(Text, nullable=False, default="low")