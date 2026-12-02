"""Heurística para propor ROI da via a partir de um frame."""

from __future__ import annotations

import cv2
import numpy as np

from app.calibration.schema import CalibrationData

_DEFAULT_ROI = (0.05, 0.30, 0.95, 0.90)
_TARGET_WIDTH = 640


def propose_calibration(
    frame: np.ndarray,
    current: CalibrationData | None = None,
) -> CalibrationData:
    if current is not None:
        return current
    return CalibrationData(roi=_detect_road_roi(frame))


def _detect_road_roi(frame: np.ndarray) -> tuple[float, float, float, float]:
    height, width = frame.shape[:2]
    if width <= 0 or height <= 0:
        return _DEFAULT_ROI

    scale = _TARGET_WIDTH / width
    small = frame if scale >= 1.0 else cv2.resize(frame, None, fx=scale, fy=scale)
    sh, sw = small.shape[:2]

    y_start = int(sh * 0.45)
    crop = small[y_start:, :]
    if crop.size == 0:
        return _DEFAULT_ROI

    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    sat = hsv[:, :, 1]
    val = hsv[:, :, 2]
    mask = ((sat < 70) & (val > 35) & (val < 200)).astype(np.uint8) * 255
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel, iterations=2)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=3)

    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return _DEFAULT_ROI

    contour = max(contours, key=cv2.contourArea)
    area = cv2.contourArea(contour)
    if area < sh * sw * 0.02:
        return _DEFAULT_ROI

    x, y, w, h = cv2.boundingRect(contour)
    margin_x = max(2, int(w * 0.03))
    margin_y = max(2, int(h * 0.03))
    x = max(0, x - margin_x)
    y = max(0, y - margin_y)
    w = min(sw - x, w + 2 * margin_x)
    h = min(crop.shape[0] - y, h + 2 * margin_y)

    full_y = y + y_start
    x1 = x / sw
    y1 = full_y / sh
    x2 = (x + w) / sw
    y2 = (full_y + h) / sh

    x1 = float(np.clip(x1, 0.0, 1.0))
    y1 = float(np.clip(y1, 0.0, 1.0))
    x2 = float(np.clip(x2, 0.0, 1.0))
    y2 = float(np.clip(y2, 0.0, 1.0))
    if x2 - x1 < 0.08 or y2 - y1 < 0.08:
        return _DEFAULT_ROI
    return (x1, y1, x2, y2)