"""Carrega config/default.yaml e resolve a URL RTSP (painel, YAML ou ambiente)."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path

import yaml
from dotenv import load_dotenv

logger = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class AppConfig:
    rtsp_url: str
    model: str
    tensorrt_engine: str
    vehicle_classes: dict[str, int]
    counting_mode: str
    line_p1: tuple[float, float]
    line_p2: tuple[float, float]
    count_bidirectional: bool
    line_label_in: str
    line_label_out: str
    line_rearm_frames: int
    motion_roi: tuple[float, float, float, float]
    motion_label_in: str
    motion_label_out: str
    motion_min_displacement: float
    motion_min_frames: int
    motion_min_speed_px: float
    motion_rearm_frames: int
    motion_stale_frames: int
    motion_lane_divider: float | None
    motion_lane_left_dir: str
    motion_lane_right_dir: str
    imgsz: int
    conf: float
    iou: float
    device: int | str
    half: bool
    reconnect_sec: float
    jpeg_quality: int
    tracker: str
    analytics_enabled: bool
    analytics_sample_interval_sec: float
    analytics_meters_per_pixel: float | None
    analytics_meters_per_pixel_yaml: float | None
    analytics_max_speed_kmh: float | None
    congestion_occupancy_high: int
    congestion_speed_low_px_s: float
    camera_id: str
    site_name: str
    database_url: str | None

    @property
    def class_ids(self) -> list[int]:
        return list(self.vehicle_classes.values())

    @property
    def class_names(self) -> list[str]:
        return list(self.vehicle_classes.keys())


def _point(raw: object, name: str) -> tuple[float, float]:
    if not isinstance(raw, (list, tuple)) or len(raw) != 2:
        raise ValueError(f"{name} deve ser uma lista de dois números")
    return (float(raw[0]), float(raw[1]))


def _roi(raw: object, name: str) -> tuple[float, float, float, float]:
    if not isinstance(raw, (list, tuple)) or len(raw) != 4:
        raise ValueError(f"{name} deve ser [x1, y1, x2, y2] normalizado")
    x1, y1, x2, y2 = (float(raw[0]), float(raw[1]), float(raw[2]), float(raw[3]))
    if x1 >= x2 or y1 >= y2:
        raise ValueError(f"{name}: exige x1 < x2 e y1 < y2")
    return (x1, y1, x2, y2)


def resolve_rtsp_url(yaml_rtsp_url: str) -> tuple[str, str]:
    """Retorna (url, fonte) com prioridade camera.json > yaml > RTSP_URL."""
    from app.camera.store import load_camera_url

    panel_url = load_camera_url()
    if panel_url:
        return panel_url, "panel"

    yaml_url = str(yaml_rtsp_url or "").strip()
    if yaml_url:
        return yaml_url, "yaml"

    env_url = os.getenv("RTSP_URL", "").strip()
    if env_url:
        return env_url, "env"

    return "", "none"


def infer_rtsp_source(url: str) -> str:
    """Infere de onde veio a URL em uso (para a API)."""
    cleaned = url.strip()
    if not cleaned:
        return "none"
    from app.camera.store import load_camera_url

    panel_url = load_camera_url()
    if panel_url and panel_url == cleaned:
        return "panel"
    env_url = os.getenv("RTSP_URL", "").strip()
    if env_url and env_url == cleaned:
        return "env"
    return "yaml"


def _resolve_existing(path_value: str) -> str:
    if not path_value:
        return ""
    path = Path(path_value)
    if path.is_file():
        return str(path)
    candidate = ROOT / path_value
    if candidate.is_file():
        return str(candidate)
    return path_value


def load_config() -> AppConfig:
    load_dotenv(ROOT / ".env")
    config_path = Path(os.getenv("CONFIG_PATH", ROOT / "config" / "default.yaml"))
    if not config_path.is_file():
        raise FileNotFoundError(f"Arquivo de configuração não encontrado: {config_path}")

    with config_path.open(encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}

    rtsp_url, _rtsp_source = resolve_rtsp_url(str(data.get("rtsp_url") or ""))

    classes_raw = data.get("vehicle_classes") or {}
    if not isinstance(classes_raw, dict) or not classes_raw:
        raise ValueError("vehicle_classes precisa mapear nome → id COCO")
    vehicle_classes = {str(name): int(class_id) for name, class_id in classes_raw.items()}

    line = data.get("line") or {}
    p1 = _point(line.get("p1"), "line.p1")
    p2 = _point(line.get("p2"), "line.p2")
    if p1 == p2:
        raise ValueError("line.p1 e line.p2 não podem ser o mesmo ponto")
    if any(value < 0 or value > 1 for value in (*p1, *p2)):
        logger.warning(
            "Linha fora do intervalo 0–1 (%s → %s). Use coordenadas normalizadas.",
            p1,
            p2,
        )

    device = data.get("device", 0)
    if isinstance(device, str) and device.isdigit():
        device = int(device)

    model = _resolve_existing(
        os.getenv("YOLO_MODEL", "").strip() or str(data.get("model") or "yolo11s.pt")
    )
    engine = str(data.get("tensorrt_engine") or "").strip()
    if engine:
        engine = _resolve_existing(engine)

    counting = data.get("counting") or {}
    counting_mode = str(counting.get("mode") or "line").strip().lower()
    if counting_mode not in ("line", "motion"):
        raise ValueError("counting.mode deve ser 'line' ou 'motion'")

    motion = data.get("motion") or {}
    motion_roi = _roi(
        motion.get("roi") or [0.05, 0.30, 0.95, 0.90],
        "motion.roi",
    )
    if any(value < 0 or value > 1 for value in motion_roi):
        logger.warning(
            "motion.roi fora do intervalo 0–1 (%s). Use coordenadas normalizadas.",
            motion_roi,
        )

    lane_divider: float | None = None
    lane_left_dir = "in"
    lane_right_dir = "out"
    from app.calibration.store import load_calibration

    calib = load_calibration()
    if calib is not None:
        motion_roi = calib.roi

    analytics = data.get("analytics") or {}
    congestion = analytics.get("congestion") or {}
    from app.analytics.speed import resolve_meters_per_pixel

    meters_raw = analytics.get("meters_per_pixel")
    yaml_meters_per_pixel: float | None = None
    if meters_raw is not None and str(meters_raw).strip().lower() not in ("", "null", "none"):
        yaml_meters_per_pixel = float(meters_raw)
    meters_per_pixel = resolve_meters_per_pixel(
        yaml_meters_per_pixel, calib, counting_mode
    )
    max_speed_raw = analytics.get("max_speed_kmh")
    analytics_max_speed_kmh: float | None = None
    if max_speed_raw is not None and str(max_speed_raw).strip().lower() not in (
        "",
        "null",
        "none",
    ):
        analytics_max_speed_kmh = float(max_speed_raw)

    db_url = os.getenv("DATABASE_URL", "").strip() or None

    return AppConfig(
        rtsp_url=rtsp_url,
        model=model,
        tensorrt_engine=engine,
        vehicle_classes=vehicle_classes,
        counting_mode=counting_mode,
        line_p1=p1,
        line_p2=p2,
        count_bidirectional=bool(data.get("count_bidirectional", True)),
        line_label_in=str(line.get("label_in") or "D→E"),
        line_label_out=str(line.get("label_out") or "E→D"),
        line_rearm_frames=int(data.get("line_rearm_frames", 20)),
        motion_roi=motion_roi,
        motion_label_in=str(motion.get("label_in") or "D→E"),
        motion_label_out=str(motion.get("label_out") or "E→D"),
        motion_min_displacement=float(motion.get("min_displacement", 0.10)),
        motion_min_frames=int(motion.get("min_frames", 12)),
        motion_min_speed_px=float(motion.get("min_speed_px", 0.0)),
        motion_rearm_frames=int(motion.get("rearm_frames", 20)),
        motion_stale_frames=int(motion.get("stale_frames", 90)),
        motion_lane_divider=lane_divider,
        motion_lane_left_dir=lane_left_dir,
        motion_lane_right_dir=lane_right_dir,
        imgsz=int(data.get("imgsz", 640)),
        conf=float(data.get("conf", 0.35)),
        iou=float(data.get("iou", 0.5)),
        device=device,
        half=bool(data.get("half", True)),
        reconnect_sec=float(data.get("reconnect_sec", 2.0)),
        jpeg_quality=int(data.get("jpeg_quality", 80)),
        tracker=str(data.get("tracker") or "bytetrack.yaml"),
        analytics_enabled=bool(analytics.get("enabled", True)),
        analytics_sample_interval_sec=float(analytics.get("sample_interval_sec", 5)),
        analytics_meters_per_pixel=meters_per_pixel,
        analytics_meters_per_pixel_yaml=yaml_meters_per_pixel,
        analytics_max_speed_kmh=analytics_max_speed_kmh,
        congestion_occupancy_high=int(congestion.get("occupancy_high", 8)),
        congestion_speed_low_px_s=float(congestion.get("speed_low_px_s", 15)),
        camera_id=os.getenv("CAMERA_ID", "default").strip() or "default",
        site_name=os.getenv("SITE_NAME", "local").strip() or "local",
        database_url=db_url,
    )
