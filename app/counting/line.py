"""Contagem por cruzamento de linha.

O lado positivo é o semiplano em que (p2 - p1) × (ponto - p1) é positivo.
Linha horizontal (esq.→dir.): positivo abaixo. Linha vertical (topo→base):
positivo à esquerda. Cruzar do negativo para o positivo conta como entrada.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from app.counting.events import CrossingEvent


@dataclass(frozen=True)
class TrackPoint:
    track_id: int
    class_name: str
    cx: float
    cy: float


class LineCounter:
    def __init__(
        self,
        p1: tuple[float, float],
        p2: tuple[float, float],
        class_names: list[str],
        bidirectional: bool = True,
        margin: float = 0.012,
        stale_frames: int = 90,
        rearm_frames: int = 20,
        label_in: str = "D→E",
        label_out: str = "E→D",
    ) -> None:
        self.p1 = p1
        self.p2 = p2
        self.bidirectional = bidirectional
        self.margin = margin
        self.stale_frames = stale_frames
        self.rearm_frames = max(1, int(rearm_frames))
        self.label_in = label_in
        self.label_out = label_out
        self.class_names = list(class_names)
        self._prev_side: dict[int, int] = {}
        self._last_seen: dict[int, int] = {}
        self._counted_in: set[int] = set()
        self._counted_out: set[int] = set()
        self._rearm_in: dict[int, int] = {}
        self._rearm_out: dict[int, int] = {}
        self._prev_cx: dict[int, float] = {}
        self.in_count = 0
        self.out_count = 0
        self.by_class = {name: 0 for name in self.class_names}
        self._frame = 0
        dx = p2[0] - p1[0]
        dy = p2[1] - p1[1]
        self._dx = dx
        self._dy = dy
        self._length = math.hypot(dx, dy) or 1.0

    def signed_distance(self, x: float, y: float) -> float:
        cross = self._dx * (y - self.p1[1]) - self._dy * (x - self.p1[0])
        return cross / self._length

    def update(
        self, tracks: list[TrackPoint], width: int, height: int, fps: float = 1.0
    ) -> list[CrossingEvent]:
        _ = fps
        self._frame += 1
        events: list[CrossingEvent] = []
        if width <= 0 or height <= 0:
            return events
        for track in tracks:
            self._last_seen[track.track_id] = self._frame
            prev_cx = self._prev_cx.get(track.track_id)
            self._prev_cx[track.track_id] = track.cx
            dist = self.signed_distance(track.cx / width, track.cy / height)
            sign = 1 if dist > 0 else -1
            if abs(dist) < self.margin:
                prev_side = self._prev_side.get(track.track_id)
                if prev_side is not None:
                    self._maybe_rearm(track.track_id, prev_side)
                continue
            prev = self._prev_side.get(track.track_id)
            self._prev_side[track.track_id] = sign
            self._maybe_rearm(track.track_id, sign)
            if prev is None or prev == sign:
                continue
            direction = "in" if prev < 0 and sign > 0 else "out"
            speed_px_s: float | None = None
            if prev_cx is not None:
                speed_px_s = abs(track.cx - prev_cx)
            event = self._increment(track.track_id, direction, track.class_name, speed_px_s)
            if event is not None:
                events.append(event)
        self._prune()
        return events

    def _increment(
        self,
        track_id: int,
        direction: str,
        class_name: str,
        speed_px_per_frame: float | None,
    ) -> CrossingEvent | None:
        if direction == "out" and not self.bidirectional:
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
            speed_px_s=speed_px_per_frame,
        )

    def _maybe_rearm(self, track_id: int, sign: int) -> None:
        """Libera nova contagem no mesmo sentido após o veículo voltar ao lado de origem."""
        if track_id in self._counted_in:
            if sign < 0:
                ticks = self._rearm_in.get(track_id, 0) + 1
                self._rearm_in[track_id] = ticks
                if ticks >= self.rearm_frames:
                    self._counted_in.discard(track_id)
                    self._rearm_in.pop(track_id, None)
            else:
                self._rearm_in.pop(track_id, None)
        if track_id in self._counted_out:
            if sign > 0:
                ticks = self._rearm_out.get(track_id, 0) + 1
                self._rearm_out[track_id] = ticks
                if ticks >= self.rearm_frames:
                    self._counted_out.discard(track_id)
                    self._rearm_out.pop(track_id, None)
            else:
                self._rearm_out.pop(track_id, None)

    def _prune(self) -> None:
        stale = [
            track_id
            for track_id, frame in self._last_seen.items()
            if self._frame - frame > self.stale_frames
        ]
        for track_id in stale:
            self._last_seen.pop(track_id, None)
            self._prev_side.pop(track_id, None)
            self._counted_in.discard(track_id)
            self._counted_out.discard(track_id)
            self._rearm_in.pop(track_id, None)
            self._rearm_out.pop(track_id, None)
            self._prev_cx.pop(track_id, None)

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

    def pixel_line(self, width: int, height: int) -> tuple[tuple[int, int], tuple[int, int]]:
        start = (int(round(self.p1[0] * width)), int(round(self.p1[1] * height)))
        end = (int(round(self.p2[0] * width)), int(round(self.p2[1] * height)))
        return start, end

    def label_points(
        self, width: int, height: int, offset_px: int = 28
    ) -> tuple[tuple[int, int], tuple[int, int]]:
        """Pontos de texto IN (lado positivo) e OUT (lado negativo), em pixels."""
        (x1, y1), (x2, y2) = self.pixel_line(width, height)
        mid_x = (x1 + x2) / 2
        mid_y = (y1 + y2) / 2
        norm = math.hypot(self._dx, self._dy) or 1.0
        nx = -self._dy / norm
        ny = self._dx / norm
        pixel_x = nx * width
        pixel_y = ny * height
        pixel_norm = math.hypot(pixel_x, pixel_y) or 1.0
        pixel_x = pixel_x / pixel_norm * offset_px
        pixel_y = pixel_y / pixel_norm * offset_px
        inward = (int(round(mid_x + pixel_x)), int(round(mid_y + pixel_y)))
        outward = (int(round(mid_x - pixel_x)), int(round(mid_y - pixel_y)))
        return inward, outward
