"""Persistência de calibration.json."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path

from app.calibration.schema import (
    CalibrationData,
    LaneCalibration,
    LanesCalibration,
    ScaleCalibration,
)
from app.config import ROOT

logger = logging.getLogger(__name__)

CALIBRATION_PATH = Path(ROOT / "config" / "calibration.json")


def calibration_path() -> Path:
    return CALIBRATION_PATH


def load_calibration() -> CalibrationData | None:
    path = calibration_path()
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        roi = raw.get("roi")
        if not isinstance(roi, list) or len(roi) != 4:
            logger.warning("calibration.json inválido: roi ausente")
            return None
        divider_raw = raw.get("divider")
        divider = float(divider_raw) if divider_raw is not None else None
        lanes_raw = raw.get("lanes")
        lanes: LanesCalibration | None = None
        if isinstance(lanes_raw, dict) and divider is not None:
            left = (lanes_raw.get("left") or {}).get("direction", "in")
            right = (lanes_raw.get("right") or {}).get("direction", "out")
            lanes = LanesCalibration(
                left=LaneCalibration(direction=left),
                right=LaneCalibration(direction=right),
            )
        scale: ScaleCalibration | None = None
        scale_raw = raw.get("scale")
        if isinstance(scale_raw, dict):
            p1_raw = scale_raw.get("p1")
            p2_raw = scale_raw.get("p2")
            if (
                isinstance(p1_raw, list)
                and len(p1_raw) == 2
                and isinstance(p2_raw, list)
                and len(p2_raw) == 2
            ):
                try:
                    scale = ScaleCalibration(
                        p1=(float(p1_raw[0]), float(p1_raw[1])),
                        p2=(float(p2_raw[0]), float(p2_raw[1])),
                        distance_m=float(scale_raw.get("distance_m", 0)),
                        frame_width=int(scale_raw.get("frame_width", 1)),
                        frame_height=int(scale_raw.get("frame_height", 1)),
                    )
                except ValueError:
                    logger.warning("scale em calibration.json inválida; ignorando")
                    scale = None

        data = CalibrationData(
            roi=(float(roi[0]), float(roi[1]), float(roi[2]), float(roi[3])),
            divider=divider,
            lanes=lanes,
            scale=scale,
        )
        logger.info("Calibração carregada de %s (roi=%s)", path, data.roi)
        return data
    except Exception:
        logger.exception("Falha ao ler %s", path)
        return None


def save_calibration(data: CalibrationData) -> None:
    path = calibration_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, object] = {
        "roi": list(data.roi),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    if data.divider is not None and data.lanes is not None:
        payload["divider"] = data.divider
        payload["lanes"] = {
            "left": {"direction": data.lanes.left.direction},
            "right": {"direction": data.lanes.right.direction},
        }
    if data.scale is not None:
        payload["scale"] = {
            "p1": list(data.scale.p1),
            "p2": list(data.scale.p2),
            "distance_m": data.scale.distance_m,
            "frame_width": data.scale.frame_width,
            "frame_height": data.scale.frame_height,
        }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    logger.info("Calibração gravada em %s (roi=%s)", path, data.roi)


def calibration_exists() -> bool:
    return calibration_path().is_file()