"""Contagem por deslocamento horizontal dentro de uma ROI na via."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from app.counting.events import CrossingEvent
from app.counting.line import TrackPoint


@dataclass
class _TrackState:
    anchor_cx: float
    anchor_cy: float
    anchor_time: float
    last_time: float
    frames_in_roi: int
    last_cx: float
    last_cy: float
    last_seen: int
    class_name: str
    recent_speed_px_s: list[float] = field(default_factory=list)
    rearm_in_ticks: int = 0
    rearm_out_ticks: int = 0


_INSTANT_SPEED_WINDOW = 5


class MotionCounter:
    def __init__(
        self,
        roi: tuple[float, float, float, float],
        class_names: list[str],
        bidirectional: bool = True,
        min_displacement: float = 0.10,
        min_frames: int = 12,
        min_speed_px: float = 0.0,
        rearm_frames: int = 20,
        stale_frames: int = 90,
        label_in: str = "D→E",
        label_out: str = "E→D",
        lane_divider: float | None = None,
        lane_left_dir: str = "in",
        lane_right_dir: str = "out",
    ) -> None:
        self.roi = roi
        self.lane_divider = lane_divider
        self.lane_left_dir = lane_left_dir
        self.lane_right_dir = lane_right_dir
        self.bidirectional = bidirectional
        self.min_displacement = max(0.001, float(min_displacement))
        self.min_frames = max(1, int(min_frames))
        self.min_speed_px = max(0.0, float(min_speed_px))
        self.rearm_frames = max(1, int(rearm_frames))
        self.stale_frames = max(1, int(stale_frames))
        self.label_in = label_in
        self.label_out = label_out
        self.class_names = list(class_names)
        self._tracks: dict[int, _TrackState] = {}
        self._counted_in: set[int] = set()
        self._counted_out: set[int] = set()
        self.in_count = 0
        self.out_count = 0
        self.by_class = {name: 0 for name in self.class_names}
        self._frame = 0
        self._half_disp = self.min_displacement * 0.5

    def _in_roi(self, cx: float, cy: float, width: int, height: int) -> bool:
        if width <= 0 or height <= 0:
            return False
        nx = cx / width
        ny = cy / height
        x1, y1, x2, y2 = self.roi
        return x1 <= nx <= x2 and y1 <= ny <= y2

    def update(
        self, tracks: list[TrackPoint], width: int, height: int, fps: float = 1.0
    ) -> list[CrossingEvent]:
        self._frame += 1
        events: list[CrossingEvent] = []
        fps_eff = max(1.0, float(fps))
        if width <= 0 or height <= 0:
            return events

        seen: set[int] = set()
        for track in tracks:
            if not self._in_roi(track.cx, track.cy, width, height):
                continue
            seen.add(track.track_id)
            state = self._tracks.get(track.track_id)
            now = time.perf_counter()
            if state is None:
                self._tracks[track.track_id] = _TrackState(
                    anchor_cx=track.cx,
                    anchor_cy=track.cy,
                    anchor_time=now,
                    last_time=now,
                    frames_in_roi=1,
                    last_cx=track.cx,
                    last_cy=track.cy,
                    last_seen=self._frame,
                    class_name=track.class_name,
                )
                continue

            speed_ok = True
            if self.min_speed_px > 0:
                speed_ok = abs(track.cx - state.last_cx) >= self.min_speed_px

            dt_frame = now - state.last_time
            if dt_frame > 1e-4:
                instant = abs(track.cx - state.last_cx) / dt_frame
                state.recent_speed_px_s.append(instant)
                if len(state.recent_speed_px_s) > _INSTANT_SPEED_WINDOW:
                    state.recent_speed_px_s.pop(0)

            state.last_seen = self._frame
            state.frames_in_roi += 1
            state.last_time = now
            state.last_cx = track.cx
            state.last_cy = track.cy
            state.class_name = track.class_name

            disp = (track.cx - state.anchor_cx) / width
            self._maybe_rearm(track.track_id, disp)

            if state.frames_in_roi < self.min_frames or not speed_ok:
                continue

            tid = track.track_id
            speed_px_s = self._estimate_speed_px_s(state, now)
            if tid not in self._counted_in and disp <= -self.min_displacement:
                event = self._increment(tid, "in", track.class_name, track.cy, height, speed_px_s)
                if event is not None:
                    events.append(event)
            elif (
                self.bidirectional
                and tid not in self._counted_out
                and disp >= self.min_displacement
            ):
                event = self._increment(tid, "out", track.class_name, track.cy, height, speed_px_s)
                if event is not None:
                    events.append(event)

        for track_id in list(self._tracks.keys()):
            if track_id not in seen:
                state = self._tracks[track_id]
                if self._frame - state.last_seen > self.stale_frames:
                    self._drop_track(track_id)
        return events

    def _estimate_speed_px_s(self, state: _TrackState, now: float) -> float:
        dt_anchor = max(now - state.anchor_time, 1e-3)
        anchor_speed = abs(state.last_cx - state.anchor_cx) / dt_anchor
        if len(state.recent_speed_px_s) >= 2:
            return sum(state.recent_speed_px_s) / len(state.recent_speed_px_s)
        return anchor_speed

    def _lane_side(self, cy: float, height: int) -> str:
        """Faixa superior (left) vs inferior (right) — divisor horizontal na ROI."""
        if self.lane_divider is None or height <= 0:
            return "any"
        _, y1, _, y2 = self.roi
        ny = cy / height
        mid = y1 + (y2 - y1) * self.lane_divider
        return "left" if ny < mid else "right"

    def _lane_allows(self, side: str, direction: str) -> bool:
        if side == "any":
            return True
        expected = self.lane_left_dir if side == "left" else self.lane_right_dir
        return expected == direction

    def _increment(
        self,
        track_id: int,
        direction: str,
        class_name: str,
        cy: float,
        height: int,
        speed_px_s: float,
    ) -> CrossingEvent | None:
        if direction == "out" and not self.bidirectional:
            return None
        side = self._lane_side(cy, height)
        if not self._lane_allows(side, direction):
            return None
        counted = self._counted_in if direction == "in" else self._counted_out
        if track_id in counted:
            return None
        counted.add(track_id)
        if direction == "in":
            self.in_count += 1
        else:
            self.out_count += 1
        self.by_class[class_name] = self.by_class.get(class_name, 0) + 1
        return CrossingEvent(
            track_id=track_id,
            direction=direction,
            vehicle_class=class_name,
            speed_px_s=speed_px_s,
        )

    def _maybe_rearm(self, track_id: int, disp: float) -> None:
        state = self._tracks.get(track_id)
        if state is None:
            return

        if track_id in self._counted_in:
            if disp > -self._half_disp:
                state.rearm_in_ticks += 1
                if state.rearm_in_ticks >= self.rearm_frames:
                    self._counted_in.discard(track_id)
                    state.rearm_in_ticks = 0
                    state.anchor_cx = state.last_cx
                    state.anchor_time = state.last_time
                    state.recent_speed_px_s.clear()
                    state.frames_in_roi = 1
            else:
                state.rearm_in_ticks = 0

        if track_id in self._counted_out:
            if disp < self._half_disp:
                state.rearm_out_ticks += 1
                if state.rearm_out_ticks >= self.rearm_frames:
                    self._counted_out.discard(track_id)
                    state.rearm_out_ticks = 0
                    state.anchor_cx = state.last_cx
                    state.anchor_time = state.last_time
                    state.recent_speed_px_s.clear()
                    state.frames_in_roi = 1
            else:
                state.rearm_out_ticks = 0

    def _drop_track(self, track_id: int) -> None:
        self._tracks.pop(track_id, None)
        self._counted_in.discard(track_id)
        self._counted_out.discard(track_id)

    @property
    def total(self) -> int:
        if self.bidirectional:
            return self.in_count + self.out_count
        return self.in_count

    def snapshot(self) -> dict[str, object]:
        ordered = {name: self.by_class.get(name, 0) for name in self.class_names}
        for name, value in self.by_class.items():
            if name not in ordered:
                ordered[name] = value
        return {
            "total": self.total,
            "in": self.in_count,
            "out": self.out_count,
            "by_class": ordered,
            "direction_labels": {"in": self.label_in, "out": self.label_out},
        }

    def pixel_roi(self, width: int, height: int) -> tuple[int, int, int, int]:
        x1, y1, x2, y2 = self.roi
        left = int(round(x1 * width))
        top = int(round(y1 * height))
        right = int(round(x2 * width))
        bottom = int(round(y2 * height))
        return left, top, right, bottom

    def pixel_divider_y(self, height: int) -> int | None:
        if self.lane_divider is None:
            return None
        _, y1, _, y2 = self.roi
        ny = y1 + (y2 - y1) * self.lane_divider
        return int(round(ny * height))

    def lane_arrow(
        self, width: int, height: int, side: str
    ) -> tuple[tuple[int, int], tuple[int, int], str]:
        left, top, right, bottom = self.pixel_roi(width, height)
        div_y = self.pixel_divider_y(height) if self.lane_divider is not None else (top + bottom) // 2
        center_x = (left + right) // 2
        span = max(40, (right - left) // 4)
        if side == "left":
            band_mid = (top + div_y) // 2
            direction = self.lane_left_dir
        else:
            band_mid = (div_y + bottom) // 2
            direction = self.lane_right_dir
        if direction == "in":
            start = (center_x + span // 2, band_mid)
            end = (center_x - span // 2, band_mid)
            label = self.label_in
        else:
            start = (center_x - span // 2, band_mid)
            end = (center_x + span // 2, band_mid)
            label = self.label_out
        return start, end, label