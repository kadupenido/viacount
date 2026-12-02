"""Classificação simples de cor do veículo a partir do recorte do bbox."""

from __future__ import annotations

import cv2
import numpy as np


def classify_vehicle_color(
    frame_bgr: np.ndarray,
    xyxy: tuple[float, float, float, float],
) -> tuple[str, dict[str, float]]:
    height, width = frame_bgr.shape[:2]
    x1, y1, x2, y2 = xyxy
    bw = max(1.0, x2 - x1)
    bh = max(1.0, y2 - y1)
    margin_x = bw * 0.10
    margin_y = bh * 0.10
    left = int(max(0, min(width - 1, x1 + margin_x)))
    right = int(max(0, min(width, x2 - margin_x)))
    top = int(max(0, min(height - 1, y1 + margin_y)))
    bottom = int(max(0, min(height, y2 - margin_y)))
    if right <= left or bottom <= top:
        left = int(max(0, min(width - 1, x1)))
        right = int(max(1, min(width, x2)))
        top = int(max(0, min(height - 1, y1)))
        bottom = int(max(1, min(height, y2)))
    crop = frame_bgr[top:bottom, left:right]
    if crop.size == 0:
        return "unknown", {"h": 0.0, "s": 0.0, "v": 0.0}

    ch, cw = crop.shape[:2]
    cx0, cx1 = cw // 4, (3 * cw) // 4
    cy0, cy1 = ch // 4, (3 * ch) // 4
    center = crop[cy0:cy1, cx0:cx1]
    if center.size == 0:
        center = crop

    mean_bgr = center.mean(axis=(0, 1))
    pixel = np.uint8([[mean_bgr]])
    hsv = cv2.cvtColor(pixel, cv2.COLOR_BGR2HSV)[0, 0]
    h, s, v = int(hsv[0]), int(hsv[1]), int(hsv[2])
    meta = {"h": float(h), "s": float(s), "v": float(v)}
    label = _bucket(h, s, v)
    return label, meta


def _bucket(h: int, s: int, v: int) -> str:
    if v < 45:
        return "black"
    if v > 210 and s < 40:
        return "white"
    if s < 35:
        if v > 170:
            return "silver"
        return "gray"
    if h < 10 or h >= 170:
        return "red"
    if h < 22:
        return "orange"
    if h < 34:
        return "yellow"
    if h < 85:
        return "green"
    if h < 130:
        return "blue"
    if h < 170:
        return "brown"
    return "unknown"