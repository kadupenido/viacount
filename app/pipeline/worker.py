"""Loop de inferência: último frame → track → linha → JPEG e métricas."""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from dataclasses import replace
from datetime import UTC, datetime

import cv2
import numpy as np

from app.calibration.schema import CalibrationData
from app.calibration.store import calibration_exists, save_calibration
from app.camera.store import save_camera_url
from app.capture.rtsp import RtspReader
from app.config import AppConfig
from app.counting.line import LineCounter, TrackPoint
from app.counting.motion import MotionCounter
from app.analytics.color import classify_vehicle_color
from app.analytics.speed import (
    resolve_meters_per_pixel,
    speed_px_s_to_kmh,
    speed_within_limit,
)
from app.analytics.congestion import sample_line, sample_motion
from app.counting.events import CrossingEvent
from app.db.writer import CrossingInsert, DbWriter, TrafficSampleInsert
from app.detection.engine import Detection, DetectionEngine

logger = logging.getLogger(__name__)

_COLORS = {
    "car": (80, 170, 255),
    "motorcycle": (80, 210, 255),
    "bus": (90, 200, 120),
    "truck": (180, 130, 255),
}
_LINE_COLOR = (80, 220, 255)
_IN_COLOR = (120, 230, 140)
_OUT_COLOR = (80, 170, 255)


def _placeholder_jpeg(message: str = "Aguardando camera") -> bytes:
    image = np.zeros((540, 960, 3), dtype=np.uint8)
    image[:] = (18, 22, 16)
    cv2.putText(
        image,
        message,
        (40, 280),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.9,
        (210, 220, 200),
        2,
        cv2.LINE_AA,
    )
    ok, buffer = cv2.imencode(".jpg", image, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
    if not ok:
        return b""
    return buffer.tobytes()


def _empty_counts(class_names: list[str]) -> dict[str, object]:
    return {
        "total": 0,
        "in": 0,
        "out": 0,
        "by_class": {name: 0 for name in class_names},
    }


class PipelineWorker:
    def __init__(self, cfg: AppConfig, db_writer: DbWriter | None = None) -> None:
        self.cfg = cfg
        self.db = db_writer
        self.reader = RtspReader(cfg.rtsp_url, cfg.reconnect_sec)
        self.engine: DetectionEngine | None = None
        self.counter: LineCounter | MotionCounter | None = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._jpeg_seq = 0
        self._jpeg = _placeholder_jpeg()
        self._fps = 0.0
        self._latency_ms = 0.0
        self._camera_ok = False
        self._ready = False
        self._error: str | None = None
        self._cuda = False
        self._device = "carregando"
        self._last_seq = -1
        self._last_status = 0.0
        self._last_sample = 0.0
        self._last_frame: np.ndarray | None = None
        self._recent_crossings: deque[dict[str, object]] = deque(maxlen=8)
        self._live_traffic: dict[str, object] | None = None
        self._metrics = self._build_metrics()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="inference", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None
        self.reader.stop()

    def get_jpeg(self) -> tuple[int, bytes]:
        with self._lock:
            return self._jpeg_seq, self._jpeg

    def get_calibration_frame(self) -> np.ndarray | None:
        with self._lock:
            if self._last_frame is None:
                return None
            return self._last_frame.copy()

    def get_calibration(self) -> CalibrationData | None:
        from app.calibration.store import load_calibration

        data = load_calibration()
        if data is not None:
            return data
        if self.cfg.counting_mode != "motion":
            return None
        return CalibrationData(roi=self.cfg.motion_roi)

    def apply_rtsp_url(self, url: str) -> None:
        cleaned = url.strip()
        save_camera_url(cleaned)
        self.reader.stop()
        self.cfg = replace(self.cfg, rtsp_url=cleaned)
        self.reader = RtspReader(self.cfg.rtsp_url, self.cfg.reconnect_sec)
        self.reader.start()
        with self._lock:
            self._camera_ok = False
            self._jpeg = _placeholder_jpeg("Conectando à câmera")
            self._jpeg_seq += 1
            self._error = None
            self._metrics = self._build_metrics()

    def apply_calibration(self, data: CalibrationData) -> None:
        save_calibration(data)
        mpp = resolve_meters_per_pixel(
            self.cfg.analytics_meters_per_pixel_yaml,
            data,
            self.cfg.counting_mode,
        )
        self.cfg = replace(
            self.cfg,
            motion_roi=data.roi,
            motion_lane_divider=None,
            analytics_meters_per_pixel=mpp,
        )
        with self._lock:
            previous = self.counter if isinstance(self.counter, MotionCounter) else None
            if self.cfg.counting_mode == "motion":
                self.counter = self._build_motion_counter(previous)
            self._metrics = self._build_metrics()

    def metrics(self) -> dict[str, object]:
        with self._lock:
            payload = dict(self._metrics)
        by_class = payload.get("by_class")
        if isinstance(by_class, dict):
            payload["by_class"] = dict(by_class)
        return payload

    def _build_metrics(self) -> dict[str, object]:
        counts = self.counter.snapshot() if self.counter else _empty_counts(self.cfg.class_names)
        return {
            **counts,
            "fps": round(self._fps, 1),
            "latency_ms": round(self._latency_ms, 1),
            "camera_ok": self._camera_ok,
            "cuda": self._cuda,
            "device": self._device,
            "ready": self._ready,
            "error": self._error,
            "bidirectional": self.cfg.count_bidirectional,
            "counting_mode": self.cfg.counting_mode,
            "calibrated": calibration_exists(),
            "db_ok": self.db.ok if self.db is not None else False,
            "db_enabled": self.db.enabled if self.db is not None else False,
            "site_name": self.cfg.site_name,
            "traffic": dict(self._live_traffic) if self._live_traffic else None,
            "recent_crossings": list(self._recent_crossings),
        }

    def _publish(self, jpeg: bytes | None = None) -> None:
        payload = self._build_metrics()
        with self._lock:
            self._metrics = payload
            if jpeg:
                self._jpeg = jpeg
                self._jpeg_seq += 1

    def _run(self) -> None:
        try:
            self.reader.start()
            self.engine = DetectionEngine(self.cfg)
            if self.cfg.counting_mode == "motion":
                self.counter = self._build_motion_counter()
            else:
                self.counter = LineCounter(
                    self.cfg.line_p1,
                    self.cfg.line_p2,
                    self.cfg.class_names,
                    bidirectional=self.cfg.count_bidirectional,
                    rearm_frames=self.cfg.line_rearm_frames,
                    label_in=self.cfg.line_label_in,
                    label_out=self.cfg.line_label_out,
                )
            self._cuda = self.engine.cuda_ok
            self._device = self.engine.device_label
            self._ready = True
            self._error = None
            self._publish()
            self._loop()
        except Exception as exc:
            logger.exception("Falha no pipeline")
            self._ready = False
            self._error = f"Falha ao iniciar o modelo: {exc}"
            self._publish(_placeholder_jpeg("Falha ao carregar o modelo"))
        finally:
            self.reader.stop()

    def _build_motion_counter(
        self, previous: MotionCounter | None = None
    ) -> MotionCounter:
        counter = MotionCounter(
            self.cfg.motion_roi,
            self.cfg.class_names,
            bidirectional=self.cfg.count_bidirectional,
            min_displacement=self.cfg.motion_min_displacement,
            min_frames=self.cfg.motion_min_frames,
            min_speed_px=self.cfg.motion_min_speed_px,
            rearm_frames=self.cfg.motion_rearm_frames,
            stale_frames=self.cfg.motion_stale_frames,
            label_in=self.cfg.motion_label_in,
            label_out=self.cfg.motion_label_out,
            lane_divider=self.cfg.motion_lane_divider,
            lane_left_dir=self.cfg.motion_lane_left_dir,
            lane_right_dir=self.cfg.motion_lane_right_dir,
        )
        if previous is not None:
            counter.in_count = previous.in_count
            counter.out_count = previous.out_count
            counter.by_class = dict(previous.by_class)
        return counter

    def _loop(self) -> None:
        assert self.engine is not None
        assert self.counter is not None
        while not self._stop.is_set():
            seq, frame, camera_ok = self.reader.get_frame()
            self._camera_ok = camera_ok
            if frame is None or seq == self._last_seq:
                now = time.perf_counter()
                if now - self._last_status > 0.2:
                    self._publish()
                    self._last_status = now
                self._stop.wait(0.01)
                continue

            self._last_seq = seq
            with self._lock:
                self._last_frame = frame.copy()
            started = time.perf_counter()
            try:
                detections = self.engine.track(frame)
            except Exception:
                logger.exception("Falha na inferência")
                self._publish()
                continue

            height, width = frame.shape[:2]
            points = [
                TrackPoint(det.track_id, det.class_name, det.centroid[0], det.centroid[1])
                for det in detections
                if det.track_id is not None
            ]
            before = (self.counter.in_count, self.counter.out_count)
            fps_eff = max(1.0, self._fps)
            crossing_events = self.counter.update(points, width, height, fps_eff)
            self._record_recent_crossings(crossing_events, fps_eff)
            self._persist_crossings(crossing_events, detections, frame, fps_eff)
            self._maybe_sample_traffic(points, width, height, fps_eff)
            if (self.counter.in_count, self.counter.out_count) != before:
                logger.info(
                    "Contagem in=%s out=%s total=%s",
                    self.counter.in_count,
                    self.counter.out_count,
                    self.counter.total,
                )

            annotated = _annotate(
                frame, detections, self.counter, self.cfg.counting_mode
            )
            elapsed = time.perf_counter() - started
            self._latency_ms = elapsed * 1000
            if elapsed > 0:
                instant = 1.0 / elapsed
                self._fps = instant if self._fps == 0 else (0.9 * self._fps + 0.1 * instant)

            ok, buffer = cv2.imencode(
                ".jpg",
                annotated,
                [int(cv2.IMWRITE_JPEG_QUALITY), self.cfg.jpeg_quality],
            )
            jpeg = buffer.tobytes() if ok else None
            self._publish(jpeg)
            self._last_status = time.perf_counter()

    def _direction_label(self, direction: str) -> str:
        if isinstance(self.counter, MotionCounter):
            return self.counter.label_in if direction == "in" else self.counter.label_out
        if isinstance(self.counter, LineCounter):
            return self.counter.label_in if direction == "in" else self.counter.label_out
        return direction

    def _speed_kmh(self, speed_px_s: float | None) -> float | None:
        return speed_px_s_to_kmh(speed_px_s, self.cfg.analytics_meters_per_pixel)

    def _sanitized_speeds(
        self, speed_px_s: float | None
    ) -> tuple[float | None, float | None]:
        if speed_px_s is None:
            return None, None
        kmh = self._speed_kmh(speed_px_s)
        if not speed_within_limit(kmh, self.cfg.analytics_max_speed_kmh):
            logger.debug(
                "Velocidade descartada (%.1f km/h > limite %s)",
                kmh,
                self.cfg.analytics_max_speed_kmh,
            )
            return None, None
        return speed_px_s, round(kmh, 1) if kmh is not None else None

    def _event_speed_px_s(self, event: CrossingEvent, fps_eff: float) -> float | None:
        speed_px_s = event.speed_px_s
        if speed_px_s is None:
            return None
        if isinstance(self.counter, LineCounter):
            return speed_px_s * fps_eff
        return speed_px_s

    def _record_recent_crossings(
        self, events: list[CrossingEvent], fps_eff: float
    ) -> None:
        if not events:
            return
        now = datetime.now(UTC).isoformat()
        for event in events:
            raw_px_s = self._event_speed_px_s(event, fps_eff)
            speed_px_s, speed_kmh = self._sanitized_speeds(raw_px_s)
            entry: dict[str, object] = {
                "vehicle_class": event.vehicle_class,
                "direction": event.direction,
                "direction_label": self._direction_label(event.direction),
                "speed_kmh": speed_kmh,
                "at": now,
            }
            with self._lock:
                self._recent_crossings.appendleft(entry)

    def _persist_crossings(
        self,
        events: list[CrossingEvent],
        detections: list[Detection],
        frame: np.ndarray,
        fps_eff: float,
    ) -> None:
        if not events or self.db is None or not self.cfg.analytics_enabled:
            return
        det_by_track = {
            det.track_id: det for det in detections if det.track_id is not None
        }
        for event in events:
            det = det_by_track.get(event.track_id)
            color_label: str | None = None
            color_hsv: dict[str, float] | None = None
            confidence: float | None = None
            if det is not None:
                confidence = det.conf
                color_label, color_hsv = classify_vehicle_color(frame, det.xyxy)
            raw_px_s = self._event_speed_px_s(event, fps_eff)
            speed_px_s, speed_kmh = self._sanitized_speeds(raw_px_s)
            self.db.enqueue_crossing(
                CrossingInsert(
                    camera_id=self.cfg.camera_id,
                    counting_mode=self.cfg.counting_mode,
                    direction=event.direction,
                    direction_label=self._direction_label(event.direction),
                    vehicle_class=event.vehicle_class,
                    track_id=event.track_id,
                    confidence=confidence,
                    speed_px_s=speed_px_s,
                    speed_kmh=speed_kmh,
                    color_label=color_label,
                    color_hsv=color_hsv,
                )
            )

    def _maybe_sample_traffic(
        self,
        points: list[TrackPoint],
        width: int,
        height: int,
        fps_eff: float,
    ) -> None:
        now = time.perf_counter()
        if now - self._last_sample < self.cfg.analytics_sample_interval_sec:
            return
        self._last_sample = now
        stopped_threshold = max(1.0, self.cfg.motion_min_speed_px) or 2.0
        if isinstance(self.counter, MotionCounter):
            sample = sample_motion(
                self.counter,
                points,
                width,
                height,
                fps_eff,
                self.cfg.congestion_occupancy_high,
                self.cfg.congestion_speed_low_px_s,
                stopped_threshold,
            )
        else:
            sample = sample_line(points, stopped_threshold)
        avg_kmh = self._speed_kmh(sample.avg_speed_px_s)
        live = {
            "vehicles_in_roi": sample.vehicles_in_roi,
            "stopped_in_roi": sample.stopped_in_roi,
            "congestion_level": sample.congestion_level,
            "avg_speed_kmh": round(avg_kmh, 1) if avg_kmh is not None else None,
        }
        with self._lock:
            self._live_traffic = live
        if self.db is None or not self.cfg.analytics_enabled:
            return
        self.db.enqueue_sample(
            TrafficSampleInsert(
                camera_id=self.cfg.camera_id,
                vehicles_in_roi=sample.vehicles_in_roi,
                stopped_in_roi=sample.stopped_in_roi,
                avg_speed_px_s=sample.avg_speed_px_s,
                congestion_level=sample.congestion_level,
            )
        )


def _annotate(
    frame: np.ndarray,
    detections: list[Detection],
    counter: LineCounter | MotionCounter,
    counting_mode: str,
) -> np.ndarray:
    height, width = frame.shape[:2]
    if counting_mode == "motion" and isinstance(counter, MotionCounter):
        left, top, right, bottom = counter.pixel_roi(width, height)
        cv2.rectangle(frame, (left, top), (right, bottom), _LINE_COLOR, 2, cv2.LINE_AA)
        if counter.lane_divider is not None:
            div_y = counter.pixel_divider_y(height)
            if div_y is not None:
                cv2.line(frame, (left, div_y), (right, div_y), (180, 200, 140), 2, cv2.LINE_AA)
            for side in ("left", "right"):
                start, end, label = counter.lane_arrow(width, height, side)
                color = _IN_COLOR if label == counter.label_in else _OUT_COLOR
                cv2.arrowedLine(frame, start, end, color, 2, tipLength=0.35)
                _text(frame, label, (start[0], start[1] - 8), color)
        else:
            mid_y = (top + bottom) // 2
            span = max(50, (right - left) // 5)
            center_x = (left + right) // 2
            cv2.arrowedLine(
                frame,
                (center_x + span // 2, mid_y),
                (center_x - span // 2, mid_y),
                _IN_COLOR,
                2,
                tipLength=0.35,
            )
            cv2.arrowedLine(
                frame,
                (center_x - span // 2, mid_y + 22),
                (center_x + span // 2, mid_y + 22),
                _OUT_COLOR,
                2,
                tipLength=0.35,
            )
            _text(frame, counter.label_in, (left + 4, top + 22), _IN_COLOR)
            _text(frame, counter.label_out, (right - 56, top + 22), _OUT_COLOR)
    elif isinstance(counter, LineCounter):
        (x1, y1), (x2, y2) = counter.pixel_line(width, height)
        cv2.line(frame, (x1, y1), (x2, y2), _LINE_COLOR, 2, cv2.LINE_AA)
        in_point, out_point = counter.label_points(width, height)
        _text(frame, counter.label_in, in_point, _IN_COLOR)
        _text(frame, counter.label_out, out_point, _OUT_COLOR)

    for det in detections:
        color = _COLORS.get(det.class_name, (220, 220, 220))
        left, top, right, bottom = (int(round(v)) for v in det.xyxy)
        left = max(0, min(width - 1, left))
        right = max(0, min(width - 1, right))
        top = max(0, min(height - 1, top))
        bottom = max(0, min(height - 1, bottom))
        cv2.rectangle(frame, (left, top), (right, bottom), color, 2, cv2.LINE_AA)
        label = det.class_name if det.track_id is None else f"{det.class_name} #{det.track_id}"
        _text(frame, label, (left, max(18, top - 2)), color)
    return frame


def _text(
    image: np.ndarray,
    text: str,
    origin: tuple[int, int],
    color: tuple[int, int, int],
) -> None:
    font = cv2.FONT_HERSHEY_SIMPLEX
    scale = 0.5
    thickness = 1
    (text_w, text_h), baseline = cv2.getTextSize(text, font, scale, thickness)
    height, width = image.shape[:2]
    x = max(0, min(width - text_w - 8, origin[0]))
    y = max(text_h + 6, min(height - baseline - 2, origin[1]))
    cv2.rectangle(
        image,
        (x, y - text_h - 6),
        (x + text_w + 8, y + baseline),
        (16, 18, 14),
        -1,
    )
    cv2.putText(image, text, (x + 4, y - 4), font, scale, color, thickness, cv2.LINE_AA)
