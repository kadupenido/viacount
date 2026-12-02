"""Amostragem de ocupação e nível de congestionamento."""

from __future__ import annotations

from dataclasses import dataclass

from app.counting.line import TrackPoint
from app.counting.motion import MotionCounter


@dataclass(frozen=True)
class CongestionSample:
    vehicles_in_roi: int
    stopped_in_roi: int
    avg_speed_px_s: float | None
    congestion_level: str


def sample_motion(
    counter: MotionCounter,
    tracks: list[TrackPoint],
    width: int,
    height: int,
    fps: float,
    occupancy_high: int,
    speed_low_px_s: float,
    stopped_threshold_px: float,
) -> CongestionSample:
    fps_eff = max(1.0, fps)
    in_roi = [
        t
        for t in tracks
        if counter._in_roi(t.cx, t.cy, width, height)
    ]
    vehicles = len(in_roi)
    state_by_id = counter._tracks
    speeds: list[float] = []
    stopped = 0
    for track in in_roi:
        state = state_by_id.get(track.track_id)
        if state is None:
            continue
        instant = abs(track.cx - state.last_cx)
        if instant < stopped_threshold_px:
            stopped += 1
        disp = abs(state.last_cx - state.anchor_cx) / max(1.0, state.frames_in_roi)
        speeds.append(disp * fps_eff)
    avg_speed = sum(speeds) / len(speeds) if speeds else None
    level = _level(vehicles, avg_speed, occupancy_high, speed_low_px_s)
    return CongestionSample(
        vehicles_in_roi=vehicles,
        stopped_in_roi=stopped,
        avg_speed_px_s=avg_speed,
        congestion_level=level,
    )


def sample_line(
    tracks: list[TrackPoint],
    stopped_threshold_px: float = 2.0,
) -> CongestionSample:
    """Fallback no modo linha: ocupações no quadro inteiro."""
    vehicles = len(tracks)
    stopped = 0
    _ = stopped_threshold_px
    avg = None
    if vehicles == 0:
        level = "low"
    elif vehicles >= 12:
        level = "high"
    elif vehicles >= 6:
        level = "medium"
    else:
        level = "low"
    return CongestionSample(
        vehicles_in_roi=vehicles,
        stopped_in_roi=stopped,
        avg_speed_px_s=avg,
        congestion_level=level,
    )


def _level(
    vehicles: int,
    avg_speed: float | None,
    occupancy_high: int,
    speed_low_px_s: float,
) -> str:
    if vehicles >= occupancy_high and (avg_speed is None or avg_speed < speed_low_px_s):
        return "high"
    if vehicles >= occupancy_high or (
        avg_speed is not None and avg_speed < speed_low_px_s and vehicles >= max(2, occupancy_high // 2)
    ):
        return "medium"
    return "low"