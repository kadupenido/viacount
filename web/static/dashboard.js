const CLASS_LABELS = {
  car: "Carros",
  motorcycle: "Motos",
  bus: "Ônibus",
  truck: "Caminhões",
};

const COLOR_MAP = {
  white: "#e8eedf",
  black: "#2a2a2a",
  gray: "#9aa58e",
  silver: "#c5cfc0",
  red: "#e07a62",
  orange: "#f0b15a",
  yellow: "#d6ef6a",
  green: "#9be07a",
  blue: "#6a9fd8",
  brown: "#8a6a4a",
  unknown: "#666",
};

let CHART_PALETTE = {
  lime: "#d6ef6a",
  limeDim: "rgba(214, 239, 106, 0.35)",
  in: "#9be07a",
  out: "#f0b15a",
  blue: "#6a9fd8",
  grid: "#2c3526",
  muted: "#9aa58e",
  panel: "#1a2016",
};

const charts = {};

function cssVar(name, fallback) {
  const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return v || fallback;
}

function hexToRgba(hex, alpha) {
  const h = hex.replace("#", "");
  const full = h.length === 3 ? h.split("").map((c) => c + c).join("") : h;
  const n = parseInt(full, 16);
  const r = (n >> 16) & 255;
  const g = (n >> 8) & 255;
  const b = n & 255;
  return `rgba(${r}, ${g}, ${b}, ${alpha})`;
}

function readThemePalette() {
  const accent = cssVar("--accent", "#d6ef6a");
  const inC = cssVar("--in", "#9be07a");
  const outC = cssVar("--out", "#f0b15a");
  const grid = cssVar("--line", "#2c3526");
  const muted = cssVar("--muted", "#9aa58e");
  const panel = cssVar("--panel", "#1a2016");
  CHART_PALETTE = {
    lime: accent,
    limeDim: hexToRgba(accent, 0.35),
    in: inC,
    out: outC,
    blue: "#6a9fd8",
    grid,
    muted,
    panel,
  };
}

function isMobileChart() {
  return window.matchMedia("(max-width: 640px)").matches;
}

function rangeBounds(preset) {
  const to = new Date();
  const from = new Date(to);
  if (preset === "7d") {
    from.setDate(from.getDate() - 7);
  } else {
    from.setHours(from.getHours() - 24);
  }
  return { from, to };
}

function rangeQuery(preset) {
  const { from, to } = rangeBounds(preset);
  const qs = new URLSearchParams({
    from: from.toISOString(),
    to: to.toISOString(),
  });
  return qs.toString();
}

function formatPeriodLabel(preset) {
  const { from, to } = rangeBounds(preset);
  const fmt = (d) =>
    d.toLocaleString("pt-BR", {
      day: "2-digit",
      month: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
    });
  const suffix = preset === "7d" ? "últimos 7 dias" : "últimas 24 h";
  return `${fmt(from)} → ${fmt(to)} (${suffix})`;
}

async function fetchJson(path, preset) {
  const url = `${path}?${rangeQuery(preset)}`;
  const res = await fetch(url);
  if (!res.ok) {
    const detail = await res.text();
    throw new Error(detail || res.statusText);
  }
  return res.json();
}

function chartDefaults() {
  readThemePalette();
  Chart.defaults.color = CHART_PALETTE.muted;
  Chart.defaults.borderColor = CHART_PALETTE.grid;
  Chart.defaults.font.family = '"Plus Jakarta Sans", "Segoe UI", sans-serif';
}

function buildChartOptions(overrides = {}) {
  readThemePalette();
  const mobile = isMobileChart();
  const tickLimit = mobile ? 6 : 10;
  const fontSize = mobile ? 11 : 12;
  const base = {
    responsive: true,
    maintainAspectRatio: false,
    interaction: { mode: "index", intersect: false },
    plugins: {
      legend: {
        position: mobile ? "bottom" : "top",
        labels: {
          boxWidth: 10,
          padding: mobile ? 10 : 14,
          usePointStyle: true,
          font: { size: fontSize },
        },
      },
      tooltip: {
        backgroundColor: CHART_PALETTE.panel,
        borderColor: CHART_PALETTE.grid,
        borderWidth: 1,
        padding: 10,
        titleFont: { size: fontSize },
        bodyFont: { size: fontSize + 1 },
      },
    },
    scales: {
      x: {
        grid: { color: hexToRgba(CHART_PALETTE.grid, 0.6) },
        ticks: { maxRotation: 0, autoSkip: true, maxTicksLimit: tickLimit, font: { size: fontSize } },
      },
      y: {
        beginAtZero: true,
        grid: { color: hexToRgba(CHART_PALETTE.grid, 0.6) },
        ticks: { font: { size: fontSize } },
      },
    },
  };
  return deepMerge(base, overrides);
}

function deepMerge(target, source) {
  const out = { ...target };
  for (const key of Object.keys(source || {})) {
    const val = source[key];
    if (val && typeof val === "object" && !Array.isArray(val)) {
      out[key] = deepMerge(target[key] || {}, val);
    } else {
      out[key] = val;
    }
  }
  return out;
}

function formatTimeLabel(iso, bucket) {
  if (!iso) return "";
  const d = new Date(iso);
  if (bucket === "day") {
    return d.toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" });
  }
  return d.toLocaleString("pt-BR", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function mergeSeriesBuckets(seriesMap) {
  const keys = new Set();
  Object.values(seriesMap || {}).forEach((rows) => {
    rows.forEach((row) => keys.add(row.t));
  });
  return [...keys].filter(Boolean).sort();
}

function upsertChart(id, config) {
  if (charts[id]) {
    charts[id].destroy();
  }
  const ctx = document.getElementById(id);
  if (!ctx) return;
  charts[id] = new Chart(ctx, config);
}

function setLoading(active) {
  const el = document.getElementById("dash-loading");
  if (el) el.hidden = !active;
}

function renderSummary(data) {
  document.getElementById("sum-total").textContent = String(data.total ?? 0);
  document.getElementById("sum-in").textContent = String(data.in ?? 0);
  document.getElementById("sum-out").textContent = String(data.out ?? 0);
  const labels = data.direction_labels || {};
  document.getElementById("sum-in-label").textContent = labels.in || "Entrada";
  document.getElementById("sum-out-label").textContent = labels.out || "Saída";
  const heavy = data.heavy_pct ?? 0;
  document.getElementById("sum-heavy-pct").textContent = `${heavy}%`;
  document.getElementById("sum-heavy").textContent =
    `${data.heavy_count ?? 0} veículos pesados`;
}

function renderHourOfDay(data) {
  const hours = data.hours || [];
  const labels = hours.map((h) => `${String(h.hour).padStart(2, "0")}h`);
  const values = hours.map((h) => h.count);
  const peakHour = data.peak?.hour;
  const bg = hours.map((h) =>
    h.hour === peakHour && h.count > 0 ? CHART_PALETTE.lime : CHART_PALETTE.limeDim
  );
  const peakNote =
    data.peak && data.peak.count > 0
      ? `Pico: ${String(data.peak.hour).padStart(2, "0")}h (${data.peak.count} veículos)`
      : null;

  upsertChart("chart-hour-of-day", {
    type: "bar",
    data: {
      labels,
      datasets: [
        {
          label: "Veículos",
          data: values,
          backgroundColor: bg,
          borderColor: CHART_PALETTE.lime,
          borderWidth: 1,
          borderRadius: 4,
        },
      ],
    },
    options: buildChartOptions({
      plugins: {
        legend: { display: false },
        tooltip: {
          callbacks: {
            title: (items) => {
              const idx = items[0]?.dataIndex;
              if (idx == null) return "";
              const h = hours[idx]?.hour;
              return `Horário ${String(h).padStart(2, "0")}:00–${String((h + 1) % 24).padStart(2, "0")}:00 (BRT)`;
            },
            afterBody: peakNote
              ? () => [peakNote]
              : undefined,
          },
        },
      },
      scales: {
        x: { ticks: { maxTicksLimit: 12 } },
      },
    }),
  });
}

function renderFlow(flowData, bucket) {
  const buckets = mergeSeriesBuckets(flowData.series);
  const lineColors = [CHART_PALETTE.in, CHART_PALETTE.out, CHART_PALETTE.blue, "#c5cfc0"];
  const datasets = Object.entries(flowData.series || {}).map(([label, rows], i) => {
    const byT = Object.fromEntries(rows.map((r) => [r.t, r.count]));
    return {
      label,
      data: buckets.map((t) => byT[t] ?? 0),
      tension: 0.3,
      fill: false,
      borderColor: lineColors[i % lineColors.length],
      pointRadius: 0,
      pointHoverRadius: 4,
    };
  });
  upsertChart("chart-flow", {
    type: "line",
    data: {
      labels: buckets.map((t) => formatTimeLabel(t, bucket)),
      datasets,
    },
    options: buildChartOptions(),
  });
}

function renderClassSummary(summary, composition, bucket) {
  const byClass = summary.by_class || {};
  const labels = Object.keys(byClass).map((k) => CLASS_LABELS[k] || k);
  const values = Object.values(byClass);
  upsertChart("chart-class", {
    type: "bar",
    data: {
      labels,
      datasets: [
        {
          label: "Contagem",
          data: values,
          backgroundColor: CHART_PALETTE.limeDim,
          borderColor: CHART_PALETTE.lime,
          borderWidth: 1,
          borderRadius: 4,
        },
      ],
    },
    options: buildChartOptions({
      indexAxis: "y",
      plugins: { legend: { display: false } },
      scales: { x: { beginAtZero: true }, y: { grid: { display: false } } },
    }),
  });

  const heavy = composition.heavy_pct_series || [];
  upsertChart("chart-heavy", {
    type: "line",
    data: {
      labels: heavy.map((r) => formatTimeLabel(r.t, bucket)),
      datasets: [
        {
          label: "% pesados",
          data: heavy.map((r) => r.heavy_pct),
          borderColor: CHART_PALETTE.out,
          backgroundColor: "rgba(240, 177, 90, 0.12)",
          fill: true,
          tension: 0.3,
          pointRadius: 0,
        },
      ],
    },
    options: buildChartOptions({
      scales: { y: { suggestedMax: 100, ticks: { callback: (v) => `${v}%` } } },
    }),
  });
}

function renderColors(colorsData) {
  const dist = colorsData.distribution || {};
  const labels = Object.keys(dist);
  const values = labels.map((k) => dist[k]);
  upsertChart("chart-color", {
    type: "doughnut",
    data: {
      labels,
      datasets: [
        {
          data: values,
          backgroundColor: labels.map((l) => COLOR_MAP[l] || "#888"),
          borderColor: CHART_PALETTE.grid,
          borderWidth: 2,
        },
      ],
    },
    options: buildChartOptions({
      plugins: {
        legend: { position: isMobileChart() ? "bottom" : "right" },
      },
      cutout: isMobileChart() ? "62%" : "55%",
    }),
  });
}

function renderSpeed(speedData, bucket) {
  const notice = document.getElementById("speed-notice");
  const series = speedData.series || [];
  const calibrated = speedData.calibrated === true;
  if (notice) {
    if (!calibrated) {
      notice.hidden = false;
      notice.textContent =
        "Velocidade em km/h requer calibração de escala na página ao vivo (Calibrar → distância em metros).";
    } else if (!series.length) {
      notice.hidden = false;
      notice.textContent = "Sem passagens com velocidade no período selecionado.";
    } else {
      notice.hidden = true;
      notice.textContent = "";
    }
  }
  upsertChart("chart-speed", {
    type: "line",
    data: {
      labels: series.map((r) => formatTimeLabel(r.t, bucket)),
      datasets: [
        {
          label: "Média (km/h)",
          data: calibrated ? series.map((r) => r.avg_speed_kmh) : [],
          borderColor: CHART_PALETTE.blue,
          tension: 0.3,
          pointRadius: 0,
        },
      ],
    },
    options: buildChartOptions({
      scales: {
        y: {
          title: { display: true, text: "km/h", color: CHART_PALETTE.muted },
        },
      },
    }),
  });
}

const CONGESTION_COLORS = { low: "#9be07a", medium: "#f0b15a", high: "#e07a62" };

function renderCongestion(data, bucket) {
  const series = data.series || [];
  const levels = series.map((r) => r.congestion_level);
  upsertChart("chart-congestion", {
    type: "bar",
    data: {
      labels: series.map((r) => formatTimeLabel(r.t, bucket)),
      datasets: [
        {
          label: "Veículos na via",
          data: series.map((r) => r.vehicles_in_roi),
          backgroundColor: levels.map((l) => CONGESTION_COLORS[l] || "#888"),
          borderRadius: 3,
        },
      ],
    },
    options: buildChartOptions({
      plugins: { legend: { display: false } },
      scales: { x: { ticks: { maxTicksLimit: 8 } } },
    }),
  });
  const latest = data.latest;
  const el = document.getElementById("congestion-latest");
  if (!latest) {
    el.textContent = "Sem amostras no período.";
    return;
  }
  el.textContent =
    `Última amostra: ${latest.vehicles_in_roi} veículos na via, ` +
    `${latest.stopped_in_roi} parados, nível ${latest.congestion_level}`;
}

async function refresh() {
  const preset = document.getElementById("range-preset").value;
  const errEl = document.getElementById("dash-error");
  const dbEl = document.getElementById("dash-db");
  const periodEl = document.getElementById("dash-period-label");
  const updatedEl = document.getElementById("dash-updated");

  errEl.hidden = true;
  periodEl.textContent = formatPeriodLabel(preset);
  setLoading(true);

  try {
    const health = await fetch("/api/dashboard/health").then((r) => r.json());
    if (!health.database_configured) {
      dbEl.hidden = false;
      dbEl.textContent =
        "PostgreSQL não configurado (DATABASE_URL). Inicie com docker compose ou defina a URL.";
      setLoading(false);
      return;
    }
    dbEl.hidden = true;

    const bucket = preset === "7d" ? "day" : "hour";
    const qs = rangeQuery(preset);
    const [
      summary,
      byHour,
      flow,
      composition,
      colors,
      speed,
      congestion,
    ] = await Promise.all([
      fetchJson("/api/dashboard/summary", preset),
      fetchJson("/api/dashboard/by-hour-of-day", preset),
      fetch(`/api/dashboard/flow?${qs}&bucket=${bucket}`).then((r) => r.json()),
      fetch(`/api/dashboard/composition?${qs}&bucket=${bucket}`).then((r) => r.json()),
      fetchJson("/api/dashboard/colors", preset),
      fetch(`/api/dashboard/speed?${qs}&bucket=${bucket}`).then((r) => r.json()),
      fetchJson("/api/dashboard/congestion", preset),
    ]);

    renderSummary(summary);
    renderHourOfDay(byHour);
    renderFlow(flow, bucket);
    renderClassSummary(summary, composition, bucket);
    renderColors(colors);
    renderSpeed(speed, bucket);
    renderCongestion(congestion, bucket === "day" ? "day" : "hour");

    const now = new Date();
    updatedEl.textContent = `Atualizado ${now.toLocaleTimeString("pt-BR", {
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    })}`;
  } catch (err) {
    errEl.hidden = false;
    errEl.textContent = `Falha ao carregar dashboard: ${err.message}`;
  } finally {
    setLoading(false);
  }
}

document.addEventListener("DOMContentLoaded", () => {
  chartDefaults();
  document.getElementById("range-preset").addEventListener("change", refresh);
  window.addEventListener("viacount-theme", () => {
    chartDefaults();
    refresh();
  });
  window.addEventListener("resize", () => {
    if (window.__dashResizeTimer) clearTimeout(window.__dashResizeTimer);
    window.__dashResizeTimer = setTimeout(refresh, 200);
  });
  refresh();
  setInterval(refresh, 60000);
});