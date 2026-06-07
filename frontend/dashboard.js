// Dashboard client: fetch metrics, draw Chart.js charts, refresh every 30s.
const REFRESH_MS = 30000;

const PROVIDER_COLORS = {
  openai: "#00b894",
  anthropic: "#ff7a18",
  gemini: "#4f9dff",
  mock: "#b388ff",
  unknown: "#999999",
};
const colorFor = (p) => PROVIDER_COLORS[p] || "#777";

Chart.defaults.font.family = "'JetBrains Mono', monospace";
Chart.defaults.font.size = 11;
Chart.defaults.color = "#333";

const charts = {};
let tableData = [];
let sortKey = "calls";
let sortDir = -1;

function makeOrUpdate(id, config) {
  if (charts[id]) {
    charts[id].data = config.data;
    charts[id].options = config.options;
    charts[id].update();
  } else {
    charts[id] = new Chart(document.getElementById(id), config);
  }
}

const baseScales = (stacked) => ({
  x: { stacked, grid: { display: false } },
  y: { stacked, beginAtZero: true, grid: { color: "#eee" } },
});

function renderCost(m) {
  makeOrUpdate("chart-cost", {
    type: "bar",
    data: {
      labels: m.labels,
      datasets: m.providers.map((p) => ({
        label: p,
        data: m.daily_cost[p],
        backgroundColor: colorFor(p),
        borderColor: "#0b0b0b",
        borderWidth: 1,
      })),
    },
    options: {
      responsive: true,
      plugins: { legend: { position: "bottom" } },
      scales: baseScales(true),
    },
  });
}

function renderLatency(m) {
  const series = [
    ["p50", "#0b0b0b"],
    ["p95", "#ff7a18"],
    ["p99", "#ff4d4d"],
  ];
  makeOrUpdate("chart-latency", {
    type: "line",
    data: {
      labels: m.labels,
      datasets: series.map(([k, c]) => ({
        label: k,
        data: m.latency[k],
        borderColor: c,
        backgroundColor: c,
        tension: 0.25,
        pointRadius: 0,
        borderWidth: 2,
      })),
    },
    options: {
      responsive: true,
      plugins: { legend: { position: "bottom" } },
      scales: baseScales(false),
    },
  });
}

function renderTokens(m) {
  makeOrUpdate("chart-tokens", {
    type: "line",
    data: {
      labels: m.labels,
      datasets: m.providers.map((p) => ({
        label: p,
        data: m.tokens[p],
        borderColor: colorFor(p),
        backgroundColor: colorFor(p) + "55",
        fill: true,
        tension: 0.25,
        pointRadius: 0,
        borderWidth: 2,
      })),
    },
    options: {
      responsive: true,
      plugins: { legend: { position: "bottom" } },
      scales: baseScales(true),
    },
  });
}

function renderErrors(m) {
  makeOrUpdate("chart-errors", {
    type: "line",
    data: {
      labels: m.labels,
      datasets: m.providers.map((p) => ({
        label: p,
        data: m.error_rate[p],
        borderColor: colorFor(p),
        backgroundColor: colorFor(p),
        tension: 0.25,
        pointRadius: 0,
        borderWidth: 2,
      })),
    },
    options: {
      responsive: true,
      plugins: { legend: { position: "bottom" } },
      scales: {
        x: { grid: { display: false } },
        y: { beginAtZero: true, suggestedMax: 100, grid: { color: "#eee" }, ticks: { callback: (v) => v + "%" } },
      },
    },
  });
}

function renderTable() {
  const rows = [...tableData].sort((a, b) => {
    const av = a[sortKey], bv = b[sortKey];
    if (typeof av === "string") return sortDir * av.localeCompare(bv);
    return sortDir * (av - bv);
  });
  const body = document.querySelector("#model-table tbody");
  body.innerHTML = rows
    .map(
      (r) => `<tr>
        <td>${r.model ?? "—"}</td>
        <td class="num">${r.calls.toLocaleString()}</td>
        <td class="num">${r.avg_cost.toFixed(6)}</td>
        <td class="num">${r.avg_latency.toLocaleString()}</td>
        <td class="num">${r.avg_tokens.toLocaleString()}</td>
      </tr>`
    )
    .join("");
}

function renderStats(t) {
  document.getElementById("stat-requests").textContent = t.requests.toLocaleString();
  document.getElementById("stat-cost").textContent = "$" + t.cost_usd.toFixed(2);
  document.getElementById("stat-latency").textContent = t.avg_latency_ms.toLocaleString() + " ms";
  document.getElementById("stat-errors").textContent = t.error_rate.toFixed(1) + "%";
}

async function refresh() {
  try {
    const m = await (await fetch("/api/metrics")).json();
    renderStats(m.totals);
    renderCost(m);
    renderLatency(m);
    renderTokens(m);
    renderErrors(m);
    tableData = m.model_table;
    renderTable();
  } catch (e) {
    console.error("metrics fetch failed", e);
  }
  try {
    const h = await (await fetch("/health")).json();
    const dot = document.getElementById("health-dot");
    dot.className = "dot " + (h.status === "ok" && h.db ? "ok" : "bad");
    dot.title = `db:${h.db} redis:${h.redis} providers:${h.providers.join(",")}`;
  } catch (e) {
    document.getElementById("health-dot").className = "dot bad";
  }
}

document.querySelectorAll("#model-table th").forEach((th) => {
  th.addEventListener("click", () => {
    const key = th.dataset.key;
    if (sortKey === key) sortDir *= -1;
    else { sortKey = key; sortDir = key === "model" ? 1 : -1; }
    renderTable();
  });
});

refresh();
setInterval(refresh, REFRESH_MS);
