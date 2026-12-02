const calibrateBtn = document.getElementById("calibrate-btn");
const calibModal = document.getElementById("calib-modal");
const calibImg = document.getElementById("calib-img");
const calibCanvas = document.getElementById("calib-canvas");
const calibError = document.getElementById("calib-error");
const calibWarn = document.getElementById("calib-warn");
const calibSave = document.getElementById("calib-save");
const calibCancel = document.getElementById("calib-cancel");
const calibDistanceM = document.getElementById("calib-distance-m");
const videoEl = document.getElementById("video");

let state = null;
let drag = null;
let ctx = null;
let countingMode = "motion";

function handleThreshold() {
  if (window.matchMedia("(pointer: coarse)").matches || window.matchMedia("(max-width: 640px)").matches) {
    return 0.045;
  }
  return 0.028;
}

function normFromEvent(event) {
  const rect = calibCanvas.getBoundingClientRect();
  const x = (event.clientX - rect.left) / rect.width;
  const y = (event.clientY - rect.top) / rect.height;
  return {
    x: Math.min(1, Math.max(0, x)),
    y: Math.min(1, Math.max(0, y)),
  };
}

function hitTest(point) {
  if (!state?.scale) return null;
  const scaleHandles = [
    { id: "scale_p1", x: state.scale.p1[0], y: state.scale.p1[1] },
    { id: "scale_p2", x: state.scale.p2[0], y: state.scale.p2[1] },
  ];
  for (const handle of scaleHandles) {
    if (
      Math.abs(point.x - handle.x) < handleThreshold() &&
      Math.abs(point.y - handle.y) < handleThreshold()
    ) {
      return handle.id;
    }
  }
  const handles = [
    { id: "tl", x: state.roi[0], y: state.roi[1] },
    { id: "tr", x: state.roi[2], y: state.roi[1] },
    { id: "bl", x: state.roi[0], y: state.roi[3] },
    { id: "br", x: state.roi[2], y: state.roi[3] },
  ];
  for (const handle of handles) {
    if (
      Math.abs(point.x - handle.x) < handleThreshold() &&
      Math.abs(point.y - handle.y) < handleThreshold()
    ) {
      return handle.id;
    }
  }
  return null;
}

function scaleOrientationWarning(scale) {
  if (!scale) return null;
  const dx = Math.abs(scale.p2[0] - scale.p1[0]);
  const dy = Math.abs(scale.p2[1] - scale.p1[1]);
  if (dy > 2 * dx) {
    return "Alinhe os pontos na direção do tráfego (horizontal na imagem).";
  }
  if (dx < 0.01) {
    return "Afaste os pontos na horizontal — segmento muito curto para calibrar.";
  }
  return null;
}

function updateScaleWarn() {
  if (!calibWarn || !state?.scale) return;
  const msg = scaleOrientationWarning(state.scale);
  if (msg) {
    calibWarn.hidden = false;
    calibWarn.textContent = msg;
  } else if (countingMode === "motion") {
    calibWarn.hidden = true;
    calibWarn.textContent = "";
  }
}

function draw() {
  if (!ctx || !state) return;
  const w = calibCanvas.width;
  const h = calibCanvas.height;
  ctx.clearRect(0, 0, w, h);
  const [x1, y1, x2, y2] = state.roi;
  const left = x1 * w;
  const top = y1 * h;
  const right = x2 * w;
  const bottom = y2 * h;

  ctx.fillStyle = "rgba(214, 239, 106, 0.08)";
  ctx.fillRect(left, top, right - left, bottom - top);
  ctx.strokeStyle = "rgba(125, 220, 255, 0.95)";
  ctx.lineWidth = 2;
  ctx.strokeRect(left, top, right - left, bottom - top);

  const corners = [
    [left, top],
    [right, top],
    [left, bottom],
    [right, bottom],
  ];
  ctx.fillStyle = "rgba(214, 239, 106, 0.95)";
  for (const [cx, cy] of corners) {
    ctx.beginPath();
    ctx.arc(cx, cy, 7, 0, Math.PI * 2);
    ctx.fill();
  }

  if (state.scale) {
    const [p1x, p1y] = state.scale.p1;
    const [p2x, p2y] = state.scale.p2;
    const sx1 = p1x * w;
    const sy1 = p1y * h;
    const sx2 = p2x * w;
    const sy2 = p2y * h;
    ctx.strokeStyle = "rgba(240, 177, 90, 0.95)";
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.moveTo(sx1, sy1);
    ctx.lineTo(sx2, sy2);
    ctx.stroke();
    ctx.fillStyle = "rgba(224, 122, 98, 0.98)";
    for (const [cx, cy] of [
      [sx1, sy1],
      [sx2, sy2],
    ]) {
      ctx.beginPath();
      ctx.arc(cx, cy, 8, 0, Math.PI * 2);
      ctx.fill();
    }
  }
  updateScaleWarn();
}

function syncCanvasSize() {
  if (!calibImg.naturalWidth) return;
  calibCanvas.width = calibImg.clientWidth;
  calibCanvas.height = calibImg.clientHeight;
  draw();
}

function setModalOpen(open) {
  if (!calibModal) return;
  calibModal.classList.toggle("is-open", open);
  calibModal.hidden = !open;
  calibModal.setAttribute("aria-hidden", open ? "false" : "true");
  videoEl?.classList.toggle("dimmed", open);
  if (!open && calibImg) {
    calibImg.removeAttribute("src");
    if (calibError) calibError.hidden = true;
    if (videoEl) {
      videoEl.src = `/stream?t=${Date.now()}`;
    }
  }
}

function initScaleFromProposal(proposal, roi) {
  const scale = proposal?.scale;
  if (scale && Array.isArray(scale.p1) && Array.isArray(scale.p2)) {
    return {
      p1: [scale.p1[0], scale.p1[1]],
      p2: [scale.p2[0], scale.p2[1]],
      distance_m: scale.distance_m ?? 10,
    };
  }
  const midY = (roi[1] + roi[3]) / 2;
  const span = Math.max(0.1, (roi[2] - roi[0]) * 0.5);
  const cx = (roi[0] + roi[2]) / 2;
  return {
    p1: [Math.max(0, cx - span / 2), midY],
    p2: [Math.min(1, cx + span / 2), midY],
    distance_m: 10,
  };
}

function openModal(payload) {
  const roi = payload.proposal?.roi;
  if (!roi) return;
  const scale = initScaleFromProposal(payload.proposal, roi);
  state = { roi: [...roi], scale };
  if (calibDistanceM) {
    calibDistanceM.value = String(scale.distance_m);
  }
  countingMode = payload.counting_mode || "motion";
  calibWarn.hidden = countingMode === "motion";
  if (countingMode !== "motion") {
    calibWarn.textContent =
      "O modo linha está ativo. A calibração da via só vale com counting.mode: motion.";
  }
  calibError.hidden = true;
  calibImg.src = `data:image/jpeg;base64,${payload.image_base64}`;
  setModalOpen(true);
  calibImg.onload = () => {
    syncCanvasSize();
    draw();
  };
}

function closeModal() {
  setModalOpen(false);
  state = null;
  drag = null;
}

async function startCalibration() {
  if (!calibrateBtn) return;
  calibrateBtn.disabled = true;
  try {
    const response = await fetch("/api/calibration/propose", { method: "POST" });
    if (!response.ok) {
      const detail = await response.json().catch(() => ({}));
      throw new Error(detail.detail || "Não foi possível obter o frame");
    }
    const payload = await response.json();
    openModal(payload);
  } catch (err) {
    setModalOpen(false);
    const globalError = document.getElementById("error");
    if (globalError) {
      globalError.hidden = false;
      globalError.textContent = err.message || String(err);
    }
  } finally {
    calibrateBtn.disabled = false;
  }
}

async function saveCalibration() {
  if (!state) return;
  if (countingMode !== "motion") {
    calibError.hidden = false;
    calibError.textContent = "Altere para counting.mode: motion antes de salvar.";
    return;
  }
  const distance_m = calibDistanceM ? parseFloat(calibDistanceM.value, 10) : NaN;
  if (!Number.isFinite(distance_m) || distance_m <= 0) {
    calibError.hidden = false;
    calibError.textContent = "Informe a distância real entre os pontos (metros), maior que zero.";
    return;
  }
  const normLen = Math.hypot(
    state.scale.p2[0] - state.scale.p1[0],
    state.scale.p2[1] - state.scale.p1[1],
  );
  const orientWarn = scaleOrientationWarning(state.scale);
  if (orientWarn) {
    calibError.hidden = false;
    calibError.textContent = orientWarn;
    return;
  }
  if (normLen < 0.02) {
    calibError.hidden = false;
    calibError.textContent = "Afaste os dois pontos da escala na imagem.";
    return;
  }
  if (!calibImg.naturalWidth || !calibImg.naturalHeight) {
    calibError.hidden = false;
    calibError.textContent = "Aguarde o carregamento da imagem.";
    return;
  }
  calibSave.disabled = true;
  try {
    const body = {
      roi: state.roi,
      scale: {
        p1: state.scale.p1,
        p2: state.scale.p2,
        distance_m,
        frame_width: calibImg.naturalWidth,
        frame_height: calibImg.naturalHeight,
      },
    };
    const response = await fetch("/api/calibration/apply", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!response.ok) {
      const detail = await response.json().catch(() => ({}));
      throw new Error(detail.detail || "Falha ao salvar");
    }
    closeModal();
  } catch (err) {
    calibError.hidden = false;
    calibError.textContent = err.message || String(err);
  } finally {
    calibSave.disabled = false;
  }
}

function onPointerDown(event) {
  if (!state) return;
  const point = normFromEvent(event);
  const target = hitTest(point);
  if (!target) return;
  drag = { target, point };
  calibCanvas.setPointerCapture(event.pointerId);
  event.preventDefault();
}

function onPointerMove(event) {
  if (!drag || !state) return;
  const point = normFromEvent(event);
  if (drag.target === "scale_p1") {
    state.scale.p1 = [point.x, point.y];
  } else if (drag.target === "scale_p2") {
    state.scale.p2 = [point.x, point.y];
  } else {
    const [x1, y1, x2, y2] = state.roi;
    if (drag.target === "tl") {
      state.roi = [Math.min(point.x, x2 - 0.05), Math.min(point.y, y2 - 0.05), x2, y2];
    } else if (drag.target === "tr") {
      state.roi = [x1, Math.min(point.y, y2 - 0.05), Math.max(point.x, x1 + 0.05), y2];
    } else if (drag.target === "bl") {
      state.roi = [Math.min(point.x, x2 - 0.05), y1, x2, Math.max(point.y, y1 + 0.05)];
    } else if (drag.target === "br") {
      state.roi = [x1, y1, Math.max(point.x, x1 + 0.05), Math.max(point.y, y1 + 0.05)];
    }
    for (let i = 0; i < 4; i += 1) {
      state.roi[i] = Math.min(1, Math.max(0, state.roi[i]));
    }
  }
  draw();
}

function onPointerUp(event) {
  if (!drag) return;
  drag = null;
  try {
    calibCanvas.releasePointerCapture(event.pointerId);
  } catch {
    /* noop */
  }
}

function initCalibration() {
  if (!calibCanvas) return;
  ctx = calibCanvas.getContext("2d");
  calibrateBtn?.addEventListener("click", startCalibration);
  calibCancel?.addEventListener("click", closeModal);
  calibSave?.addEventListener("click", saveCalibration);
  calibCanvas.addEventListener("pointerdown", onPointerDown);
  calibCanvas.addEventListener("pointermove", onPointerMove);
  calibCanvas.addEventListener("pointerup", onPointerUp);
  calibCanvas.addEventListener("pointercancel", onPointerUp);
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && calibModal?.classList.contains("is-open")) {
      closeModal();
    }
  });
  window.addEventListener("resize", syncCanvasSize);
}

initCalibration();