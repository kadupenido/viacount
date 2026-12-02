const LABELS = {
  car: "Carros",
  motorcycle: "Motos",
  bus: "Ônibus",
  truck: "Caminhões",
};

const CLASS_ICONS = {
  car: "icon-car",
  motorcycle: "icon-moto",
  bus: "icon-bus",
  truck: "icon-truck",
};

const CONGESTION_LABELS = {
  low: "Baixo",
  medium: "Médio",
  high: "Alto",
};

const accumulatedLabelEl = document.getElementById("accumulated-label");
const accumulatedLabelStripEl = document.getElementById("accumulated-label-strip");
const labelInEl = document.getElementById("label-in");
const labelOutEl = document.getElementById("label-out");
const labelInStripEl = document.getElementById("label-in-strip");
const labelOutStripEl = document.getElementById("label-out-strip");
const totalEl = document.getElementById("total");
const totalStripEl = document.getElementById("total-strip");
const inEl = document.getElementById("in");
const inStripEl = document.getElementById("in-strip");
const outEl = document.getElementById("out");
const outStripEl = document.getElementById("out-strip");
const classesEl = document.getElementById("classes");
const fpsEl = document.getElementById("fps");
const latencyEl = document.getElementById("latency");
const deviceEl = document.getElementById("device");
const cameraEl = document.getElementById("camera");
const cameraStatusText = cameraEl?.querySelector(".status-text");
const errorEl = document.getElementById("error");
const calibStatus = document.getElementById("calib-status");
const video = document.getElementById("video");

const trafficVehiclesEl = document.getElementById("traffic-vehicles");
const trafficStoppedEl = document.getElementById("traffic-stopped");
const trafficSpeedEl = document.getElementById("traffic-speed");
const trafficCongestionEl = document.getElementById("traffic-congestion");
const recentEl = document.getElementById("recent");
const recentEmptyEl = document.getElementById("recent-empty");

function setCameraStatus(text, state) {
  if (cameraStatusText) cameraStatusText.textContent = text;
  else if (cameraEl) cameraEl.textContent = text;
  if (!cameraEl) return;
  cameraEl.classList.remove("ok", "bad");
  if (state) cameraEl.classList.add(state);
}

function setTextPair(primary, secondary, value) {
  if (primary) primary.textContent = value;
  if (secondary) secondary.textContent = value;
}

function setLabelPair(primary, secondary, value) {
  if (primary && value) primary.textContent = value;
  if (secondary && value) secondary.textContent = value;
}

function classOrder(byClass) {
  const preferred = Object.keys(LABELS);
  const names = Object.keys(byClass || {});
  const ordered = preferred.filter((name) => names.includes(name));
  for (const name of names) {
    if (!ordered.includes(name)) ordered.push(name);
  }
  return ordered;
}

const ACCUMULATED_LABELS = {
  line: "Acumulado na linha",
  motion: "Acumulado na via",
};

function formatRelativeTime(iso) {
  if (!iso) return "";
  const then = Date.parse(iso);
  if (Number.isNaN(then)) return "";
  const sec = Math.max(0, Math.floor((Date.now() - then) / 1000));
  if (sec < 5) return "agora";
  if (sec < 60) return `${sec}s`;
  const min = Math.floor(sec / 60);
  if (min < 60) return `${min} min`;
  return `${Math.floor(min / 60)} h`;
}

function directionChipClass(ev) {
  const dir = (ev.direction || "").toLowerCase();
  if (dir === "in" || dir === "entrada") return "chip-in";
  if (dir === "out" || dir === "saida" || dir === "saída") return "chip-out";
  const label = (ev.direction_label || "").toLowerCase();
  if (label.includes("→") && label.indexOf("direita") === 0) return "chip-out";
  if (label.includes("←") || label.includes("esquerda")) return "chip-in";
  return "chip-in";
}

function renderTraffic(traffic, calibrated) {
  if (!trafficVehiclesEl) return;
  if (!traffic) {
    trafficVehiclesEl.textContent = "—";
    trafficStoppedEl.textContent = "—";
    trafficSpeedEl.textContent = "—";
    trafficCongestionEl.textContent = "—";
    return;
  }
  trafficVehiclesEl.textContent = String(traffic.vehicles_in_roi ?? "—");
  trafficStoppedEl.textContent = String(traffic.stopped_in_roi ?? "—");
  const kmh = traffic.avg_speed_kmh;
  if (kmh != null) {
    trafficSpeedEl.textContent = `${kmh} km/h`;
  } else if (calibrated) {
    trafficSpeedEl.textContent = "—";
  } else {
    trafficSpeedEl.textContent = "Sem escala";
  }
  const level = traffic.congestion_level;
  trafficCongestionEl.replaceChildren();
  if (level && CONGESTION_LABELS[level]) {
    const badge = document.createElement("span");
    badge.className = `congestion-badge ${level}`;
    badge.textContent = CONGESTION_LABELS[level];
    trafficCongestionEl.append(badge);
  } else {
    trafficCongestionEl.textContent = "—";
  }
}

function renderRecent(events) {
  if (!recentEl) return;
  const list = Array.isArray(events) ? events : [];
  recentEl.replaceChildren();
  if (recentEmptyEl) {
    recentEmptyEl.hidden = list.length > 0;
  }
  for (const ev of list) {
    const item = document.createElement("li");
    item.className = "recent-card";

    const iconWrap = document.createElement("div");
    iconWrap.className = "recent-card-icon";
    const iconId = CLASS_ICONS[ev.vehicle_class] || "icon-vehicle";
    iconWrap.innerHTML = `<svg class="icon" aria-hidden="true"><use href="/static/icons.svg#${iconId}"></use></svg>`;

    const body = document.createElement("div");
    body.className = "recent-card-body";
    const classSpan = document.createElement("div");
    classSpan.className = "recent-class";
    classSpan.textContent = LABELS[ev.vehicle_class] || ev.vehicle_class || "—";

    const dirText = ev.direction_label || ev.direction || "";
    if (dirText) {
      const chip = document.createElement("span");
      chip.className = `chip ${directionChipClass(ev)}`;
      chip.textContent = dirText.length > 28 ? dirText.slice(0, 26) + "…" : dirText;
      body.append(classSpan, chip);
    } else {
      body.append(classSpan);
    }

    const metaSpan = document.createElement("div");
    metaSpan.className = "recent-meta";
    if (ev.speed_kmh != null) {
      const speed = document.createElement("span");
      speed.className = "recent-speed";
      speed.textContent = `${ev.speed_kmh} km/h`;
      metaSpan.append(speed);
    }
    const rel = formatRelativeTime(ev.at);
    if (rel) {
      const time = document.createElement("span");
      time.textContent = rel;
      metaSpan.append(time);
    }
    if (!metaSpan.childNodes.length) metaSpan.textContent = "—";

    item.append(iconWrap, body, metaSpan);
    recentEl.append(item);
  }
}

function render(data) {
  const mode = data.counting_mode === "motion" ? "motion" : "line";
  const accLabel = ACCUMULATED_LABELS[mode];
  if (accumulatedLabelEl) accumulatedLabelEl.textContent = accLabel;
  if (accumulatedLabelStripEl) accumulatedLabelStripEl.textContent = accLabel;

  setTextPair(totalEl, totalStripEl, data.total ?? 0);
  setTextPair(inEl, inStripEl, data.in ?? 0);
  setTextPair(outEl, outStripEl, data.out ?? 0);
  const dir = data.direction_labels || {};
  setLabelPair(labelInEl, labelInStripEl, dir.in);
  setLabelPair(labelOutEl, labelOutStripEl, dir.out);

  const byClass = data.by_class || {};
  const ordered = classOrder(byClass);
  const maxVal = Math.max(1, ...ordered.map((n) => Number(byClass[n]) || 0));
  classesEl.replaceChildren();
  for (const name of ordered) {
    const count = byClass[name] ?? 0;
    const item = document.createElement("li");
    item.className = "class-row";
    item.style.setProperty("--bar-pct", String((count / maxVal) * 100));

    const label = document.createElement("span");
    label.className = "class-row-label";
    label.textContent = LABELS[name] || name;

    const value = document.createElement("strong");
    value.className = "class-row-value";
    value.textContent = count;

    const bar = document.createElement("div");
    bar.className = "class-row-bar";
    const fill = document.createElement("span");
    bar.append(fill);

    item.append(label, value, bar);
    classesEl.append(item);
  }

  renderTraffic(data.traffic, Boolean(data.calibrated));
  renderRecent(data.recent_crossings);

  if (fpsEl) fpsEl.textContent = data.fps ? `${data.fps.toFixed(1)} fps` : "—";
  if (latencyEl) latencyEl.textContent = data.latency_ms ? `${data.latency_ms.toFixed(0)} ms` : "—";
  if (deviceEl) deviceEl.textContent = data.device || "—";

  if (!data.ready && !data.error) {
    setCameraStatus("Carregando modelo", null);
  } else if (data.camera_ok) {
    setCameraStatus("Câmera online", "ok");
  } else {
    setCameraStatus("Câmera offline", "bad");
  }

  if (data.error) {
    errorEl.hidden = false;
    errorEl.textContent = data.error;
  } else if (errorEl) {
    errorEl.hidden = true;
  }

  if (calibStatus) {
    const show = Boolean(data.calibrated) && data.counting_mode === "motion";
    calibStatus.hidden = !show;
  }
}

function connect() {
  const protocol = location.protocol === "https:" ? "wss" : "ws";
  const socket = new WebSocket(`${protocol}://${location.host}/ws`);
  socket.addEventListener("message", (event) => {
    render(JSON.parse(event.data));
  });
  socket.addEventListener("close", (event) => {
    if (event.code === 4401) {
      const next = encodeURIComponent("/live");
      location.href = `/login?next=${next}`;
      return;
    }
    setCameraStatus("Reconectando", "bad");
    setTimeout(connect, 1000);
  });
}

video?.addEventListener("error", () => {
  window.setTimeout(() => {
    video.src = `/stream?t=${Date.now()}`;
  }, 1000);
});

connect();