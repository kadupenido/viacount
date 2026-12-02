"""Leitura RTSP em thread separada, guardando só o último frame."""

from __future__ import annotations

import logging
import os
import threading

import cv2
import numpy as np

logger = logging.getLogger(__name__)


def _ensure_tcp_transport() -> None:
    """OpenCV lê OPENCV_FFMPEG_CAPTURE_OPTIONS na abertura do VideoCapture."""
    current = os.environ.get("OPENCV_FFMPEG_CAPTURE_OPTIONS", "")
    if "rtsp_transport" in current:
        return
    option = "rtsp_transport;tcp"
    os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = (
        option if not current else f"{current}|{option}"
    )


class RtspReader:
    def __init__(self, url: str, reconnect_sec: float = 2.0) -> None:
        self.url = url
        self.reconnect_sec = max(0.5, float(reconnect_sec))
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._frame: np.ndarray | None = None
        self._seq = 0
        self._ok = False
        self._empty_logged = False

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        _ensure_tcp_transport()
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="rtsp-reader", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=3)
            self._thread = None

    def get_frame(self) -> tuple[int, np.ndarray | None, bool]:
        with self._lock:
            frame = None if self._frame is None else self._frame.copy()
            return self._seq, frame, self._ok

    def _open(self) -> cv2.VideoCapture:
        capture = cv2.VideoCapture(self.url, cv2.CAP_FFMPEG)
        capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        capture.set(cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 5000)
        capture.set(cv2.CAP_PROP_READ_TIMEOUT_MSEC, 5000)
        return capture

    def _loop(self) -> None:
        capture: cv2.VideoCapture | None = None
        try:
            while not self._stop.is_set():
                if not self.url:
                    if not self._empty_logged:
                        logger.error(
                            "URL RTSP vazia. Configure no painel web ou em config/camera.json."
                        )
                        self._empty_logged = True
                    with self._lock:
                        self._ok = False
                    self._stop.wait(self.reconnect_sec)
                    continue

                if capture is None or not capture.isOpened():
                    if capture is not None:
                        capture.release()
                    logger.info("Abrindo RTSP (TCP)")
                    capture = self._open()
                    if not capture.isOpened():
                        logger.warning(
                            "Não foi possível abrir a câmera; nova tentativa em %.1fs",
                            self.reconnect_sec,
                        )
                        with self._lock:
                            self._ok = False
                        capture.release()
                        capture = None
                        self._stop.wait(self.reconnect_sec)
                        continue

                ok, frame = capture.read()
                if not ok or frame is None:
                    logger.warning(
                        "Leitura RTSP falhou; reconectando em %.1fs", self.reconnect_sec
                    )
                    with self._lock:
                        self._ok = False
                    capture.release()
                    capture = None
                    self._stop.wait(self.reconnect_sec)
                    continue

                with self._lock:
                    # Copia aqui: o buffer do VideoCapture pode ser reutilizado no próximo read.
                    self._frame = frame.copy()
                    self._seq += 1
                    self._ok = True
        finally:
            if capture is not None:
                capture.release()
            with self._lock:
                self._ok = False
