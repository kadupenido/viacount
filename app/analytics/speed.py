"""Conversão de velocidade em pixels por segundo para km/h."""

from __future__ import annotations

import math

from app.calibration.schema import CalibrationData, ScaleCalibration

MIN_SCALE_HORIZONTAL_PX = 20.0


def pixel_distance(
    p1: tuple[float, float],
    p2: tuple[float, float],
    width: int,
    height: int,
) -> float:
    dx = (p2[0] - p1[0]) * width
    dy = (p2[1] - p1[1]) * height
    return math.hypot(dx, dy)


def scale_normalized_dx(scale: ScaleCalibration) -> float:
    return abs(scale.p2[0] - scale.p1[0])


def scale_normalized_dy(scale: ScaleCalibration) -> float:
    return abs(scale.p2[1] - scale.p1[1])


def scale_horizontal_span_px(scale: ScaleCalibration) -> float:
    return scale_normalized_dx(scale) * scale.frame_width


def meters_per_pixel_from_scale(scale: ScaleCalibration) -> float:
    dist_px = pixel_distance(scale.p1, scale.p2, scale.frame_width, scale.frame_height)
    if dist_px < 1.0:
        raise ValueError("segmento de calibração muito curto em pixels")
    return scale.distance_m / dist_px


def meters_per_pixel_horizontal(scale: ScaleCalibration) -> float:
    dist_px = scale_horizontal_span_px(scale)
    if dist_px < MIN_SCALE_HORIZONTAL_PX:
        raise ValueError("segmento horizontal de calibração muito curto em pixels")
    return scale.distance_m / dist_px


def scale_orientation_ok(scale: ScaleCalibration) -> bool:
    dx = scale_normalized_dx(scale)
    dy = scale_normalized_dy(scale)
    if dx < 1e-6:
        return False
    return dy <= 2.0 * dx


def scale_orientation_warning(scale: ScaleCalibration | None) -> str | None:
    if scale is None:
        return None
    dx = scale_normalized_dx(scale)
    dy = scale_normalized_dy(scale)
    if dx < 1e-6 or dy > 2.0 * dx:
        return (
            "Alinhe os pontos da escala na direção do tráfego (horizontal na imagem), "
            "com a distância real medida ao longo da via."
        )
    if scale_horizontal_span_px(scale) < MIN_SCALE_HORIZONTAL_PX:
        return "Afaste os pontos da escala na horizontal — segmento muito curto para calibrar."
    return None


def speed_px_s_to_kmh(speed_px_s: float | None, meters_per_pixel: float | None) -> float | None:
    if speed_px_s is None or meters_per_pixel is None:
        return None
    mps = speed_px_s * meters_per_pixel
    return mps * 3.6


def speed_within_limit(
    speed_kmh: float | None,
    max_speed_kmh: float | None,
) -> bool:
    if speed_kmh is None:
        return True
    if max_speed_kmh is None or max_speed_kmh <= 0:
        return True
    return speed_kmh <= max_speed_kmh


def resolve_meters_per_pixel(
    yaml_meters_per_pixel: float | None,
    calibration: CalibrationData | None,
    counting_mode: str = "line",
) -> float | None:
    """YAML explícito prevalece; senão usa escala salva na calibração."""
    if yaml_meters_per_pixel is not None:
        return yaml_meters_per_pixel
    if calibration is None or calibration.scale is None:
        return None
    scale = calibration.scale
    try:
        if counting_mode == "motion":
            if not scale_orientation_ok(scale):
                return None
            return meters_per_pixel_horizontal(scale)
        return meters_per_pixel_from_scale(scale)
    except ValueError:
        return None


def default_scale_for_roi(
    roi: tuple[float, float, float, float],
    frame_width: int,
    frame_height: int,
) -> ScaleCalibration:
    """Segmento horizontal sugerido no meio da ROI (distância a preencher na UI)."""
    x1, y1, x2, y2 = roi
    mid_y = (y1 + y2) / 2
    span = max(0.1, (x2 - x1) * 0.5)
    cx = (x1 + x2) / 2
    p1_x = max(0.0, min(1.0, cx - span / 2))
    p2_x = max(0.0, min(1.0, cx + span / 2))
    return ScaleCalibration(
        p1=(p1_x, mid_y),
        p2=(p2_x, mid_y),
        distance_m=10.0,
        frame_width=frame_width,
        frame_height=frame_height,
    )