"""Servidor local: página, stream MJPEG e métricas por WebSocket."""

from __future__ import annotations

import asyncio
import base64
import logging
from contextlib import asynccontextmanager

import cv2
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from app.analytics.speed import (
    default_scale_for_roi,
    resolve_meters_per_pixel,
    scale_orientation_warning,
)
from app.calibration.road_detect import propose_calibration
from app.calibration.schema import CalibrationData
from app.calibration.store import load_calibration
from app.camera.schema import CameraUrlBody
from app.camera.store import mask_rtsp_url
from app.config import ROOT, infer_rtsp_source, load_config
from app.api.auth import router as auth_router
from app.api.dashboard import router as dashboard_router
from app.auth.middleware import AuthMiddleware
from app.auth.settings import load_auth_settings
from app.auth.dependencies import get_websocket_user
from app.db.writer import DbWriter
from app.pipeline.worker import PipelineWorker

STATIC_DIR = ROOT / "web" / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.auth_settings = load_auth_settings()
    cfg = load_config()
    db_writer = DbWriter()
    db_writer.start()
    worker = PipelineWorker(cfg, db_writer=db_writer)
    app.state.worker = worker
    app.state.db_writer = db_writer
    worker.start()
    try:
        yield
    finally:
        worker.stop()
        db_writer.stop()


app = FastAPI(title="ViaCount", lifespan=lifespan)
app.add_middleware(AuthMiddleware)
app.include_router(auth_router)
app.include_router(dashboard_router)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
def landing_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "landing.html")


@app.get("/login")
def login_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "login.html")


@app.get("/live")
def live_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/dashboard")
def dashboard_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "dashboard.html")


def _worker() -> PipelineWorker:
    return app.state.worker


@app.get("/api/camera")
def get_camera() -> dict[str, object]:
    worker = _worker()
    url = worker.cfg.rtsp_url.strip()
    configured = bool(url)
    source = infer_rtsp_source(url) if configured else "none"
    return {
        "configured": configured,
        "rtsp_url_masked": mask_rtsp_url(url) if configured else "",
        "source": source,
    }


@app.post("/api/camera")
def set_camera(body: CameraUrlBody) -> dict[str, object]:
    worker = _worker()
    worker.apply_rtsp_url(body.rtsp_url)
    masked = mask_rtsp_url(body.rtsp_url)
    return {
        "ok": True,
        "rtsp_url_masked": masked,
        "source": "panel",
    }


@app.get("/api/calibration")
def get_calibration() -> dict[str, object]:
    worker = _worker()
    current = worker.get_calibration()
    if current is None:
        return {"active": False, "scale_configured": False}
    mpp = worker.cfg.analytics_meters_per_pixel
    warning = scale_orientation_warning(current.scale)
    return {
        "active": True,
        **current.model_dump(),
        "meters_per_pixel": mpp,
        "scale_configured": current.scale is not None and mpp is not None,
        "scale_warning": warning,
    }


@app.post("/api/calibration/propose")
def propose_calibration_endpoint() -> dict[str, object]:
    worker = _worker()
    frame = worker.get_calibration_frame()
    if frame is None:
        raise HTTPException(status_code=503, detail="Nenhum frame da câmera disponível")
    saved = load_calibration()
    if saved is not None:
        proposal = saved
    else:
        proposal = propose_calibration(frame, None)
    height, width = frame.shape[:2]
    if proposal.scale is None:
        proposal = proposal.model_copy(
            update={"scale": default_scale_for_roi(proposal.roi, width, height)}
        )
    ok, buffer = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
    if not ok:
        raise HTTPException(status_code=500, detail="Falha ao codificar snapshot")
    image_b64 = base64.b64encode(buffer.tobytes()).decode("ascii")
    return {
        "proposal": proposal.model_dump(),
        "image_base64": image_b64,
        "counting_mode": worker.cfg.counting_mode,
    }


@app.post("/api/calibration/apply")
def apply_calibration_endpoint(body: CalibrationData) -> dict[str, object]:
    worker = _worker()
    if worker.cfg.counting_mode != "motion":
        raise HTTPException(
            status_code=400,
            detail="Calibração de faixas exige counting.mode: motion no config",
        )
    worker.apply_calibration(body)
    mpp = resolve_meters_per_pixel(
        worker.cfg.analytics_meters_per_pixel_yaml,
        body,
        worker.cfg.counting_mode,
    )
    return {
        "ok": True,
        "calibration": body.model_dump(),
        "meters_per_pixel": mpp,
        "scale_configured": body.scale is not None and mpp is not None,
        "scale_warning": scale_orientation_warning(body.scale),
    }


@app.get("/stream")
async def stream() -> StreamingResponse:
    worker: PipelineWorker = app.state.worker
    return StreamingResponse(
        _mjpeg(worker),
        media_type="multipart/x-mixed-replace; boundary=frame",
        headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
    )


@app.websocket("/ws")
async def metrics_ws(websocket: WebSocket) -> None:
    if get_websocket_user(websocket) is None:
        await websocket.close(code=4401, reason="Não autenticado")
        return
    worker: PipelineWorker = app.state.worker
    await websocket.accept()
    try:
        while True:
            await websocket.send_json(worker.metrics())
            await asyncio.sleep(0.1)
    except WebSocketDisconnect:
        return
    except RuntimeError:
        return


async def _mjpeg(worker: PipelineWorker):
    last_seq = -1
    while True:
        seq, jpeg = worker.get_jpeg()
        if not jpeg or seq == last_seq:
            await asyncio.sleep(0.02)
            continue
        last_seq = seq
        header = (
            b"--frame\r\n"
            b"Content-Type: image/jpeg\r\n"
            b"Content-Length: " + str(len(jpeg)).encode() + b"\r\n\r\n"
        )
        yield header + jpeg + b"\r\n"


def main() -> None:
    import uvicorn

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=False)


if __name__ == "__main__":
    main()
