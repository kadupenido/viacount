"""YOLO11 com ByteTrack. FP16 na GPU; cai para CPU se CUDA não existir."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import torch
from ultralytics import YOLO

from app.config import AppConfig

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Detection:
    track_id: int | None
    class_id: int
    class_name: str
    conf: float
    xyxy: tuple[float, float, float, float]

    @property
    def centroid(self) -> tuple[float, float]:
        x1, y1, x2, y2 = self.xyxy
        return ((x1 + x2) / 2, (y1 + y2) / 2)


class DetectionEngine:
    def __init__(self, cfg: AppConfig) -> None:
        self.class_ids = cfg.class_ids
        self.id_to_name = {class_id: name for name, class_id in cfg.vehicle_classes.items()}
        self.cuda_ok = torch.cuda.is_available()
        self.using_engine = False

        use_gpu = self.cuda_ok and str(cfg.device).lower() != "cpu"
        if use_gpu:
            self.device: int | str = cfg.device
            self.half = bool(cfg.half)
            index = cfg.device if isinstance(cfg.device, int) else 0
            logger.info("CUDA disponível: %s", torch.cuda.get_device_name(index))
        else:
            self.device = "cpu"
            self.half = False
            if self.cuda_ok:
                logger.warning("device=cpu; inferência em CPU com half=False")
            else:
                logger.warning("CUDA indisponível; inferência em CPU com half=False")
            self.cuda_ok = False

        engine_path = Path(cfg.tensorrt_engine) if cfg.tensorrt_engine else None
        if engine_path is not None and engine_path.is_file() and self.cuda_ok:
            logger.info("Carregando TensorRT: %s", engine_path)
            self.model = YOLO(str(engine_path))
            self.using_engine = True
            self.half = False
        else:
            if cfg.tensorrt_engine:
                logger.warning(
                    "TensorRT ignorado (arquivo ausente ou sem CUDA): %s",
                    cfg.tensorrt_engine,
                )
            logger.info("Carregando modelo %s", cfg.model)
            self.model = YOLO(cfg.model)

        self._kwargs: dict[str, object] = {
            "persist": True,
            "tracker": cfg.tracker,
            "conf": cfg.conf,
            "iou": cfg.iou,
            "imgsz": cfg.imgsz,
            "device": self.device,
            "classes": self.class_ids,
            "verbose": False,
        }
        if not self.using_engine and self.half:
            # Ultralytics 8.4: quantize=16 é FP16. O flag antigo `half` só emite aviso.
            self._kwargs["quantize"] = 16

        self.device_label = self._device_label()

    def _device_label(self) -> str:
        if self.using_engine:
            return f"TensorRT {self.device}"
        if self.cuda_ok:
            precision = "FP16" if self.half else "FP32"
            return f"CUDA:{self.device} {precision}"
        return "CPU"

    def track(self, frame: np.ndarray) -> list[Detection]:
        results = self.model.track(frame, **self._kwargs)
        if not results:
            return []
        boxes = results[0].boxes
        if boxes is None or len(boxes) == 0:
            return []

        xyxy = boxes.xyxy.detach().cpu().numpy()
        class_ids = boxes.cls.int().detach().cpu().tolist()
        confs = boxes.conf.detach().cpu().tolist()
        if boxes.id is None:
            track_ids: list[int | None] = [None] * len(class_ids)
        else:
            track_ids = boxes.id.int().detach().cpu().tolist()

        detections: list[Detection] = []
        for index, class_id in enumerate(class_ids):
            x1, y1, x2, y2 = (float(v) for v in xyxy[index])
            detections.append(
                Detection(
                    track_id=None if track_ids[index] is None else int(track_ids[index]),
                    class_id=int(class_id),
                    class_name=self.id_to_name.get(int(class_id), str(class_id)),
                    conf=float(confs[index]),
                    xyxy=(x1, y1, x2, y2),
                )
            )
        return detections
