"""Testes de conversão e filtro de velocidade."""

from __future__ import annotations

import unittest

from app.analytics.speed import (
    meters_per_pixel_horizontal,
    resolve_meters_per_pixel,
    scale_orientation_ok,
    scale_orientation_warning,
    speed_px_s_to_kmh,
    speed_within_limit,
)
from app.calibration.schema import CalibrationData, ScaleCalibration


def _scale(
    *,
    p1: tuple[float, float] = (0.25, 0.5),
    p2: tuple[float, float] = (0.75, 0.5),
    distance_m: float = 10.0,
    width: int = 1920,
    height: int = 1080,
) -> ScaleCalibration:
    return ScaleCalibration(
        p1=p1,
        p2=p2,
        distance_m=distance_m,
        frame_width=width,
        frame_height=height,
    )


class SpeedTests(unittest.TestCase):
    def test_meters_per_pixel_horizontal(self) -> None:
        scale = _scale()
        mpp = meters_per_pixel_horizontal(scale)
        self.assertAlmostEqual(mpp, 10.0 / (0.5 * 1920))

    def test_scale_orientation_warns_vertical(self) -> None:
        scale = _scale(p1=(0.5, 0.1), p2=(0.52, 0.8))
        self.assertFalse(scale_orientation_ok(scale))
        self.assertIsNotNone(scale_orientation_warning(scale))

    def test_resolve_meters_per_pixel_motion_uses_horizontal(self) -> None:
        calib = CalibrationData(
            roi=(0.0, 0.3, 1.0, 0.9),
            scale=_scale(distance_m=9.0),
        )
        mpp = resolve_meters_per_pixel(None, calib, counting_mode="motion")
        self.assertAlmostEqual(mpp, 9.0 / (0.5 * 1920))

    def test_resolve_motion_rejects_vertical_scale(self) -> None:
        calib = CalibrationData(
            roi=(0.0, 0.3, 1.0, 0.9),
            scale=_scale(p1=(0.5, 0.1), p2=(0.52, 0.8), distance_m=9.0),
        )
        self.assertIsNone(resolve_meters_per_pixel(None, calib, counting_mode="motion"))

    def test_speed_px_s_to_kmh(self) -> None:
        mpp = 0.05
        px_s = 100.0
        self.assertAlmostEqual(speed_px_s_to_kmh(px_s, mpp), 100 * 0.05 * 3.6)

    def test_speed_within_limit(self) -> None:
        self.assertTrue(speed_within_limit(85.0, 90.0))
        self.assertFalse(speed_within_limit(210.0, 90.0))
        self.assertTrue(speed_within_limit(210.0, None))


if __name__ == "__main__":
    unittest.main()