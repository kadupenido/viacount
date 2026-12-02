"""Modelos de calibração da via."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator


Direction = Literal["in", "out"]


class LaneCalibration(BaseModel):
    direction: Direction = "in"


class LanesCalibration(BaseModel):
    left: LaneCalibration = Field(default_factory=lambda: LaneCalibration(direction="in"))
    right: LaneCalibration = Field(default_factory=lambda: LaneCalibration(direction="out"))


class ScaleCalibration(BaseModel):
    """Dois pontos na imagem e a distância real entre eles, para metros por pixel."""

    p1: tuple[float, float]
    p2: tuple[float, float]
    distance_m: float
    frame_width: int
    frame_height: int

    @field_validator("p1", "p2")
    @classmethod
    def validate_point(cls, value: tuple[float, float]) -> tuple[float, float]:
        x, y = value
        if x < 0 or x > 1 or y < 0 or y > 1:
            raise ValueError("pontos da escala devem estar entre 0 e 1")
        return (float(x), float(y))

    @field_validator("distance_m")
    @classmethod
    def validate_distance(cls, value: float) -> float:
        if value <= 0:
            raise ValueError("distance_m deve ser positiva")
        return float(value)

    @field_validator("frame_width", "frame_height")
    @classmethod
    def validate_frame_size(cls, value: int) -> int:
        if value < 1:
            raise ValueError("dimensões do frame devem ser positivas")
        return int(value)


class CalibrationData(BaseModel):
    roi: tuple[float, float, float, float]
    # Opcional: divisão por faixa (desligado — sentido só pelo movimento na ROI).
    divider: float | None = None
    lanes: LanesCalibration | None = None
    scale: ScaleCalibration | None = None

    @field_validator("roi")
    @classmethod
    def validate_roi(cls, value: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
        x1, y1, x2, y2 = value
        if x1 >= x2 or y1 >= y2:
            raise ValueError("roi exige x1 < x2 e y1 < y2")
        for coord in value:
            if coord < 0 or coord > 1:
                raise ValueError("roi deve estar entre 0 e 1")
        return value

    @field_validator("divider")
    @classmethod
    def validate_divider(cls, value: float | None) -> float | None:
        if value is None:
            return None
        if value < 0.05 or value > 0.95:
            raise ValueError("divider deve estar entre 0.05 e 0.95")
        return float(value)