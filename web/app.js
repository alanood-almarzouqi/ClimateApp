const API_BASE = "http://127.0.0.1:8000";

// UI elements
const citiesCountEl = document.getElementById("citiesCount");
const citiesListEl = document.getElementById("citiesList");
const citySearchEl = document.getElementById("citySearch");
const countrySelectEl = document.getElementById("countrySelect");
const yearStartEl = document.getElementById("yearStart");
const yearEndEl = document.getElementById("yearEnd");
const thresholdEl = document.getElementById("threshold");
const applyBtn = document.getElementById("applyBtn");

const cityTitleEl = document.getElementById("cityTitle");
const cityMetaEl = document.getElementById("cityMeta");
const dataAvailableEl = document.getElementById("dataAvailable");
const heatBadgeEl = document.getElementById("heatBadge");

const kpiTempEl = document.getElementById("kpiTemp");
const kpiPrcpEl = document.getElementById("kpiPrcp");
const kpiRowsEl = document.getElementById("kpiRows");
const heatListEl = document.getElementById("heatList");

let allCities = [];
let tempChart = null;
let prcpChart = null;

// -------- helpers --------
async function fetchJSON(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`HTTP ${res.status} - ${url}`);
  return res.json();
}

function unique(arr) {
  return [...new Set(arr)];
}

function toISODateRange(yStart, yEnd) {
  const start = `${yStart}-01-01`;
  const end = `${yEnd}-12-31`;
  return { start, end };
}

function safeNumber(x) {
  const n = Number(x);
  return Number.isFinite(n) ? n : null;
}

// -------- load cities --------
async function loadCities() {
  // Your API must return: [{station_id, city_name, country, continent}, ...]
  const cities = await fetchJSON(`${API_BASE}/cities?limit=2000`);
  allCities = cities;

  citiesCountEl.textContent = `${cities.length} cities loaded`;

  // Fill datalist for autocomplete
  citiesListEl.innerHTML = "";
  for (const c of cities) {
    const opt = document.createElement("option");
    opt.value = c.city_name;
    citiesListEl.appendChild(opt);
  }

  // Fill country dropdown
  const countries = unique(cities.map(c => c.country).filter(Boolean)).sort();
  countrySelectEl.innerHTML = `<option value="ALL">All Countries</option>`;
  for (const country of countries) {
    const opt = document.createElement("option");
    opt.value = country;
    opt.textContent = country;
    countrySelectEl.appendChild(opt);
  }
}

function getSelectedCity() {
  const typed = citySearchEl.value.trim();
  if (!typed) return null;

  const country = countrySelectEl.value;
  let candidates = allCities.filter(c => c.city_name === typed);

  if (country !== "ALL") {
    candidates = candidates.filter(c => c.country === country);
  }

  // if multiple same city name, take first
  return candidates.length ? candidates[0] : null;
}

// -------- weather fetch + render --------
async function loadWeather(station_id, start, end) {
  // CHANGE THIS if your API uses different params.
  // Expected API: /weather?station_id=123&start=YYYY-MM-DD&end=YYYY-MM-DD&freq=daily
  const url = `${API_BASE}/weather?station_id=${encodeURIComponent(station_id)}&start=${start}&end=${end}&freq=daily`;
  return fetchJSON(url);
}

function drawLineChart(canvasId, labels, values, labelName) {
  const ctx = document.getElementById(canvasId);

  const chart = new Chart(ctx, {
    type: "line",
    data: {
      labels,
      datasets: [{
        label: labelName,
        data: values
      }]
    },
    options: {
      responsive: true,
      plugins: { legend: { display: true } },
      scales: {
        x: { ticks: { maxTicksLimit: 10 } }
      }
    }
  });

  return chart;
}

function renderKPI(rows) {
  const tavg = rows.map(r => safeNumber(r.tavg)).filter(v => v !== null);
  const prcp = rows.map(r => safeNumber(r.prcp)).filter(v => v !== null);

  const avgTemp = tavg.length ? (tavg.reduce((a,b)=>a+b,0) / tavg.length) : null;
  const totalPrcp = prcp.length ? prcp.reduce((a,b)=>a+b,0) : null;

  kpiTempEl.textContent = avgTemp === null ? "—" : avgTemp.toFixed(2);
  kpiPrcpEl.textContent = totalPrcp === null ? "—" : totalPrcp.toFixed(2);
  kpiRowsEl.textContent = rows.length.toLocaleString();
}

function renderHeatRecords(rows, threshold) {
  heatListEl.innerHTML = "";

  const hits = rows
    .filter(r => safeNumber(r.tavg) !== null && r.tavg > threshold)
    .slice(0, 30); // show only first 30

  if (hits.length > 0) {
    heatBadgeEl.classList.remove("hidden");
  } else {
    heatBadgeEl.classList.add("hidden");
  }

  if (hits.length === 0) {
    heatListEl.innerHTML = `<li class="text-gray-500">No heat records above ${threshold}°C in this range.</li>`;
    return;
  }

  for (const h of hits) {
    const li = document.createElement("li");
    li.textContent = `${h.date} — ${Number(h.tavg).toFixed(1)}°C`;
    heatListEl.appendChild(li);
  }
}

async function applyFilters() {
  const city = getSelectedCity();
  if (!city) {
    alert("Please select a valid city from the list.");
    return;
  }

  const yStart = Number(yearStartEl.value);
  const yEnd = Number(yearEndEl.value);
  if (!Number.isFinite(yStart) || !Number.isFinite(yEnd) || yStart > yEnd) {
    alert("Invalid year range.");
    return;
  }

  const threshold = Number(thresholdEl.value);

  // city header
  cityTitleEl.textContent = city.city_name;
  cityMetaEl.textContent = `${city.country || ""} | ${city.continent || ""}`;
  dataAvailableEl.textContent = `Data range: ${yStart} → ${yEnd}`;

  const { start, end } = toISODateRange(yStart, yEnd);
  const rows = await loadWeather(city.station_id, start, end);

  renderKPI(rows);
  renderHeatRecords(rows, threshold);

  const labels = rows.map(r => r.date);
  const tempValues = rows.map(r => safeNumber(r.tavg));
  const prcpValues = rows.map(r => safeNumber(r.prcp));

  // recreate charts
  if (tempChart) tempChart.destroy();
  if (prcpChart) prcpChart.destroy();

  tempChart = drawLineChart("tempChart", labels, tempValues, "Avg Temp (°C)");
  prcpChart = drawLineChart("prcpChart", labels, prcpValues, "Precip (mm)");
}

// -------- init --------
(async function init() {
  try {
    await loadCities();
  } catch (e) {
    citiesCountEl.textContent = "Failed to load cities (check API).";
    console.error(e);
    alert("API not reachable. Make sure uvicorn is running on 127.0.0.1:8000");
  }

  applyBtn.addEventListener("click", applyFilters);
})();