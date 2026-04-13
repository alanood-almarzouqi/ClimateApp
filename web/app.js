const API_BASE = "http://127.0.0.1:8000";

const cache = new Map();

async function cachedFetchJson(url) {
  if (cache.has(url)) return cache.get(url);

  const promise = fetch(url).then(async (res) => {
    if (!res.ok) throw new Error(`Fetch failed ${res.status}: ${url}`);
    return res.json();
  });

  cache.set(url, promise);
  return promise;
}

let cities = [];
let selectedCity = null;
let mode = "daily";
let currentHeatBaseData = [];

const el = (id) => document.getElementById(id);

const statusText = el("statusText");
const hintText = el("hintText");

const cityInput = el("cityInput");
const cityList = el("cityList");
const countrySelect = el("countrySelect");
const startYear = el("startYear");
const endYear = el("endYear");
const threshold = el("threshold");
const applyBtn = el("applyBtn");

const cityTitle = el("cityTitle");
const citySub = el("citySub");
const rangeText = el("rangeText");
const badge = el("badge");

const kpiTemp = el("kpiTemp");
const kpiPrcp = el("kpiPrcp");
const kpiCount = el("kpiCount");

const normalsBody = el("normalsBody");
const heatSubtitle = el("heatSubtitle");
const heatYearBody = el("heatYearBody");
const heatDateList = el("heatDateList");

const tempCtx = el("tempChart");
const prcpCtx = el("prcpChart");

let tempChart = null;
let prcpChart = null;

function yearSpan() {
  const s = Number(startYear.value || 2013);
  const e = Number(endYear.value || 2023);
  return Math.abs(e - s) + 1;
}

function setMode(newMode) {
  mode = newMode;

  el("btnDaily").className = "px-3 py-1 rounded-full text-sm " + (mode === "daily" ? "bg-blue-600 text-white" : "bg-slate-200 text-slate-800");
  el("btnMonthly").className = "px-3 py-1 rounded-full text-sm " + (mode === "monthly" ? "bg-blue-600 text-white" : "bg-slate-200 text-slate-800");
  el("btnYearly").className = "px-3 py-1 rounded-full text-sm " + (mode === "yearly" ? "bg-blue-600 text-white" : "bg-slate-200 text-slate-800");

  if (mode === "daily") {
    hintText.textContent = "Daily view is best for up to 2 years";
  } else if (mode === "monthly") {
    hintText.textContent = "Monthly aggregates";
  } else {
    hintText.textContent = "Yearly aggregates";
  }

  if (selectedCity) runQuery();
}

function isoStartEndFromYears() {
  let s = Number(startYear.value || 2013);
  let e = Number(endYear.value || 2023);

  if (e < s) [s, e] = [e, s];

  startYear.value = s;
  endYear.value = e;

  return {
    startISO: `${s}-01-01`,
    endISO: `${e}-12-31`,
  };
}

function monthName(m) {
  return ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"][m - 1] || String(m);
}

function renderCityContext() {
  const { startISO, endISO } = isoStartEndFromYears();

  if (!selectedCity) {
    cityTitle.textContent = "Select a city";
    citySub.textContent = "—";
    rangeText.textContent = "";
    return;
  }

  cityTitle.textContent = selectedCity.city_name;
  citySub.textContent = `${selectedCity.country} | ${selectedCity.continent}`;
  rangeText.textContent = `Data range: ${startISO} → ${endISO}`;
}

function buildCharts(labels, temps, prcps) {
  if (tempChart) tempChart.destroy();
  if (prcpChart) prcpChart.destroy();

  tempChart = new Chart(tempCtx, {
    type: "line",
    data: {
      labels,
      datasets: [{
        label: "Avg Temp (°C)",
        data: temps,
        tension: 0.25
      }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false
    }
  });

  prcpChart = new Chart(prcpCtx, {
    type: "bar",
    data: {
      labels,
      datasets: [{
        label: "Precip (mm)",
        data: prcps
      }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false
    }
  });
}

function renderKPIs(rows) {
  const temps = rows.map(r => r.tavg).filter(v => typeof v === "number");
  const prcps = rows.map(r => r.prcp).filter(v => typeof v === "number");

  const avgTemp = temps.length ? temps.reduce((a, b) => a + b, 0) / temps.length : null;
  const totalPrcp = prcps.length ? prcps.reduce((a, b) => a + b, 0) : null;

  kpiTemp.textContent = avgTemp === null ? "—" : avgTemp.toFixed(2);
  kpiPrcp.textContent = totalPrcp === null ? "—" : totalPrcp.toFixed(2);
  kpiCount.textContent = rows.length ? rows.length.toLocaleString() : "—";

  const th = Number(threshold.value || 45);
  const anyHot = rows.some(r => typeof r.tmax === "number" && r.tmax >= th);
  badge.classList.toggle("hidden", !anyHot);
}

function computeClimateNormals10y(dailyRows, endYearValue) {
  const endY = Number(endYearValue);
  const startY = endY - 9;

  const bucket = new Map();
  for (let m = 1; m <= 12; m++) bucket.set(m, { tSum: 0, tN: 0, pSum: 0, pN: 0 });

  for (const r of dailyRows) {
    if (!r.date) continue;
    const y = Number(String(r.date).slice(0, 4));
    if (y < startY || y > endY) continue;

    const m = Number(String(r.date).slice(5, 7));
    const b = bucket.get(m);

    if (typeof r.tavg === "number") {
      b.tSum += r.tavg;
      b.tN += 1;
    }
    if (typeof r.prcp === "number") {
      b.pSum += r.prcp;
      b.pN += 1;
    }
  }

  const out = [];
  for (let m = 1; m <= 12; m++) {
    const b = bucket.get(m);
    out.push({
      month: monthName(m),
      tavg: b.tN ? (b.tSum / b.tN) : null,
      prcp: b.pN ? (b.pSum / b.pN) : null
    });
  }
  return out;
}

function renderNormalsTable(normals) {
  normalsBody.innerHTML = "";
  for (const r of normals) {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td class="py-2 pr-2 font-semibold">${r.month}</td>
      <td class="py-2 pr-2">${r.tavg == null ? "—" : r.tavg.toFixed(1)}</td>
      <td class="py-2 pr-2">${r.prcp == null ? "—" : r.prcp.toFixed(1)}</td>
    `;
    normalsBody.appendChild(tr);
  }
}

function computeHeatRecords(dailyRows, th) {
  const byYear = new Map();
  const hotDates = [];
  const allDates = [];

  for (const r of dailyRows) {
    const temp = typeof r.tmax === "number" ? r.tmax : (typeof r.tavg === "number" ? r.tavg : null);
    if (!r.date || temp === null) continue;

    const y = String(r.date).slice(0, 4);
    allDates.push({ date: r.date, tmax: temp });

    if (!byYear.has(y)) {
      byYear.set(y, { year: y, maxTemp: temp, daysAbove: 0 });
    }

    const obj = byYear.get(y);
    if (temp > obj.maxTemp) obj.maxTemp = temp;
    if (temp >= th) obj.daysAbove += 1;

    if (temp >= th) {
      hotDates.push({ date: r.date, tmax: temp });
    }
  }

  const years = [...byYear.values()].sort((a, b) => a.year.localeCompare(b.year));
  hotDates.sort((a, b) => b.tmax - a.tmax);

  const fallback = hotDates.length === 0;
  if (fallback) {
    allDates.sort((a, b) => b.tmax - a.tmax);
    const fallbackYears = [...byYear.values()]
      .sort((a, b) => b.maxTemp - a.maxTemp)
      .slice(0, 10)
      .sort((a, b) => a.year.localeCompare(b.year));

    return {
      years: fallbackYears,
      hotDates: allDates.slice(0, 20),
      fallback: true,
    };
  }

  return { years, hotDates: hotDates.slice(0, 20), fallback: false };
}

function renderHeatRecords(th, heat) {
  heatSubtitle.textContent = heat.fallback
    ? `No days exceeded ${th}°C — showing hottest records instead`
    : `Records exceeding ${th}°C`;

  heatYearBody.innerHTML = "";
  if (!heat.years.length) {
    heatYearBody.innerHTML = `<tr><td class="py-2 text-slate-500" colspan="3">No heat-record years found.</td></tr>`;
  } else {
    for (const r of heat.years) {
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td class="py-2 pr-2 font-semibold">${r.year}</td>
        <td class="py-2 pr-2 text-red-600 font-semibold">${r.maxTemp.toFixed(1)}</td>
        <td class="py-2 pr-2">${r.daysAbove != null ? r.daysAbove : "—"}</td>
      `;
      heatYearBody.appendChild(tr);
    }
  }

  if (!heat.hotDates.length) {
    heatDateList.innerHTML = `<div class="text-slate-500">No records found.</div>`;
  } else {
    heatDateList.innerHTML = "";
    for (const r of heat.hotDates) {
      const div = document.createElement("div");
      div.className = "flex items-center justify-between px-4 py-3 rounded-lg bg-red-50 text-red-700 font-semibold";
      div.innerHTML = `<span>${r.date}</span><span>${r.tmax.toFixed(1)}°C</span>`;
      heatDateList.appendChild(div);
    }
  }
}

function aggregateYearlyFromDaily(rows) {
  const map = new Map();

  for (const r of rows) {
    const y = String(r.date).slice(0, 4);
    if (!map.has(y)) {
      map.set(y, { year: y, tSum: 0, tN: 0, pSum: 0, n: 0 });
    }

    const obj = map.get(y);

    if (typeof r.tavg === "number") {
      obj.tSum += r.tavg;
      obj.tN += 1;
    }
    if (typeof r.prcp === "number") {
      obj.pSum += r.prcp;
    }
    obj.n += 1;
  }

  return [...map.values()].sort((a, b) => a.year.localeCompare(b.year)).map(o => ({
    label: o.year,
    tavg: o.tN ? (o.tSum / o.tN) : null,
    prcp: o.pSum,
    records: o.n
  }));
}

async function loadCities() {
  try {
    statusText.textContent = "Loading cities…";
    const citiesUrl = `${API_BASE}/cities?limit=1500`;
    cities = await cachedFetchJson(citiesUrl);

    cityList.innerHTML = "";
    for (const c of cities) {
      const opt = document.createElement("option");
      opt.value = c.city_name;
      cityList.appendChild(opt);
    }

    const countries = [...new Set(cities.map(c => c.country).filter(Boolean))].sort();
    countrySelect.innerHTML = `<option value="">All Countries</option>`;
    for (const name of countries) {
      const opt = document.createElement("option");
      opt.value = name;
      opt.textContent = name;
      countrySelect.appendChild(opt);
    }

    statusText.textContent = `${cities.length} cities loaded`;
  } catch (err) {
    console.error(err);
    statusText.textContent = "Failed to load cities (check API)";
  }
}

function pickCityFromInput() {
  const name = cityInput.value?.trim();
  if (!name) return null;

  const country = countrySelect.value;

  if (country) {
    const inCountry = cities.find(c => c.city_name === name && c.country === country);
    if (inCountry) return inCountry;
  }

  return cities.find(c => c.city_name === name) || null;
}

function recomputeHeatOnly() {
  const th = Number(threshold.value || 45);
  if (!currentHeatBaseData || !currentHeatBaseData.length) return;

  renderHeatRecords(th, computeHeatRecords(currentHeatBaseData, th));
  const anyHot = currentHeatBaseData.some(r => typeof r.tmax === "number" && r.tmax >= th);
  badge.classList.toggle("hidden", !anyHot);
}

async function loadNormalsAndHeat(endY, th) {
  try {
    const normalsStart = `${endY - 9}-01-01`;
    const normalsEnd = `${endY}-12-31`;
    const daily10Url = `${API_BASE}/weather?station_id=${selectedCity.station_id}&start=${normalsStart}&end=${normalsEnd}`;
    currentHeatBaseData = await cachedFetchJson(daily10Url);

    renderNormalsTable(computeClimateNormals10y(currentHeatBaseData, endY));
    renderHeatRecords(th, computeHeatRecords(currentHeatBaseData, th));
    statusText.textContent = "OK";
  } catch (err) {
    console.error(err);
    statusText.textContent = "Loaded charts, but failed to load heat/normals";
  }
}

async function runQuery() {
  try {
    renderCityContext();
    if (!selectedCity) return;

    applyBtn.disabled = true;
    applyBtn.textContent = "Loading…";
    statusText.textContent = "Loading data…";

    const { startISO, endISO } = isoStartEndFromYears();
    const th = Number(threshold.value || 45);
    const endY = Number(endYear.value || 2023);
    const yearsCount = yearSpan();

    if (mode === "yearly") {
      const yearlyUrl = `${API_BASE}/weather-yearly?station_id=${selectedCity.station_id}&start_year=${startYear.value}&end_year=${endYear.value}`;
      let yearly = [];

      try {
        yearly = await cachedFetchJson(yearlyUrl);
      } catch (e) {
        yearly = [];
      }

      if (Array.isArray(yearly) && yearly.length) {
        const labels = yearly.map(r => String(r.year));
        const temps = yearly.map(r => r.tavg);
        const prcps = yearly.map(r => (typeof r.prcp_total === "number" ? r.prcp_total : r.prcp));

        renderKPIs(yearly.map(r => ({
          tavg: r.tavg,
          prcp: (typeof r.prcp_total === "number" ? r.prcp_total : r.prcp),
          tmax: r.tmax
        })));
        buildCharts(labels, temps, prcps);
      } else {
        const dailyUrl = `${API_BASE}/weather?station_id=${selectedCity.station_id}&start=${startISO}&end=${endISO}`;
        const daily = await cachedFetchJson(dailyUrl);
        const yearlyAgg = aggregateYearlyFromDaily(daily);

        const labels = yearlyAgg.map(r => r.label);
        const temps = yearlyAgg.map(r => r.tavg);
        const prcps = yearlyAgg.map(r => r.prcp);

        renderKPIs(yearlyAgg.map(r => ({ tavg: r.tavg, prcp: r.prcp, tmax: null })));
        buildCharts(labels, temps, prcps);
      }

      statusText.textContent = "Main charts loaded";
      setTimeout(() => loadNormalsAndHeat(endY, th), 50);
      return;
    }

    if (mode === "monthly") {
      const startM = `${startYear.value}-01`;
      const endM = `${endYear.value}-12`;

      const monthlyUrl = `${API_BASE}/weather-monthly?station_id=${selectedCity.station_id}&start=${startM}&end=${endM}`;
      const rows = await cachedFetchJson(monthlyUrl);

      const labels = rows.map(r => r.month);
      const temps = rows.map(r => r.tavg);
      const prcps = rows.map(r => r.prcp);

      renderKPIs(rows);
      buildCharts(labels, temps, prcps);

      statusText.textContent = "Main charts loaded";
      setTimeout(() => loadNormalsAndHeat(endY, th), 50);
      return;
    }

    if (mode === "daily" && yearsCount > 2) {
      statusText.textContent = "Daily range too large, using monthly aggregates for speed";

      const startM = `${startYear.value}-01`;
      const endM = `${endYear.value}-12`;

      const monthlyUrl = `${API_BASE}/weather-monthly?station_id=${selectedCity.station_id}&start=${startM}&end=${endM}`;
      const rows = await cachedFetchJson(monthlyUrl);

      const labels = rows.map(r => r.month);
      const temps = rows.map(r => r.tavg);
      const prcps = rows.map(r => r.prcp);

      renderKPIs(rows);
      buildCharts(labels, temps, prcps);

      setTimeout(() => loadNormalsAndHeat(endY, th), 50);
      return;
    }

    const dailyUrl = `${API_BASE}/weather?station_id=${selectedCity.station_id}&start=${startISO}&end=${endISO}`;
    const daily = await cachedFetchJson(dailyUrl);

    const labels = daily.map(r => r.date);
    const temps = daily.map(r => r.tavg);
    const prcps = daily.map(r => r.prcp);

    renderKPIs(daily);
    buildCharts(labels, temps, prcps);

    statusText.textContent = "Main charts loaded";

    setTimeout(async () => {
      try {
        const normalsStart = `${endY - 9}-01-01`;
        const normalsEnd = `${endY}-12-31`;

        let daily10 = daily;
        const dailyStart = String(daily?.[0]?.date || "");
        const dailyEnd = String(daily?.[daily.length - 1]?.date || "");

        if (!(dailyStart <= normalsStart && dailyEnd >= normalsEnd)) {
          const daily10Url = `${API_BASE}/weather?station_id=${selectedCity.station_id}&start=${normalsStart}&end=${normalsEnd}`;
          daily10 = await cachedFetchJson(daily10Url);
        }

        currentHeatBaseData = daily10;

        renderNormalsTable(computeClimateNormals10y(currentHeatBaseData, endY));
        renderHeatRecords(th, computeHeatRecords(currentHeatBaseData, th));
        statusText.textContent = "OK";
      } catch (err) {
        console.error(err);
        statusText.textContent = "Loaded charts, but failed to load heat/normals";
      }
    }, 50);

  } catch (err) {
    console.error(err);
    statusText.textContent = "Failed to load data (check API)";
  } finally {
    applyBtn.disabled = false;
    applyBtn.textContent = "Apply";
  }
}

cityInput.addEventListener("change", () => {
  selectedCity = pickCityFromInput();
  renderCityContext();
});

countrySelect.addEventListener("change", () => {
  selectedCity = pickCityFromInput();
  renderCityContext();
});

threshold.addEventListener("input", recomputeHeatOnly);

applyBtn.onclick = () => {
  selectedCity = pickCityFromInput();
  renderCityContext();
  runQuery();
};

el("btnDaily").onclick = () => setMode("daily");
el("btnMonthly").onclick = () => setMode("monthly");
el("btnYearly").onclick = () => setMode("yearly");

(async function init() {
  await loadCities();
  if (cities.length) {
    selectedCity = cities[0];
    cityInput.value = selectedCity.city_name;
    renderCityContext();
    runQuery();
  }
})();