"""Exporta YOLO11 para TensorRT FP16 (.engine).

Uso, a partir da raiz do projeto, com o venv ativo e CUDA disponível:

    python scripts/export_tensorrt.py --model yolo11s.pt --imgsz 640

Depois aponte tensorrt_engine no config/default.yaml para o arquivo gerado.
"""

from __future__ import annotations

import argparse

from ultralytics import YOLO


def main() -> None:
    parser = argparse.ArgumentParser(description="Exporta YOLO11 para TensorRT FP16")
    parser.add_argument("--model", default="yolo11s.pt")
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--device", default="0")
    args = parser.parse_args()

    model = YOLO(args.model)
    exported = model.export(
        format="engine",
        quantize=16,
        imgsz=args.imgsz,
        device=args.device,
    )
    print(exported)
    print("Defina tensorrt_engine no config/default.yaml com o caminho acima.")


if __name__ == "__main__":
    main()
