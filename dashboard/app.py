from __future__ import annotations

from pathlib import Path
from typing import Optional, Dict, Any, Tuple
import time

import pandas as pd
from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware

# ----------------------------
# Paths
# ----------------------------
BASE_DIR = Path(__file__).resolve().parents[1]  # .../environment
DATA_DIR = BASE_DIR / "data_processed"

DAILY_FILE = DATA_DIR / "weather_daily_dashboard_optimized.parquet"
MONTHLY_FILE = DATA_DIR / "weather_monthly_dashboard_optimized.parquet"

# ----------------------------
# App + CORS
# ----------------------------
app = FastAPI(title="MetBoard API", version="0.3.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # dev only
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ----------------------------
# In-memory data (loaded once)
# ----------------------------
DF_DAILY: Optional[pd.DataFrame] = None
DF_MONTHLY: Optional[pd.DataFrame] = None
DF_YEARLY: Optional[pd.DataFrame] = None  # pre-aggregated for speed

# ----------------------------
# Simple in-memory response cache
# key -> (timestamp, data)
# ----------------------------
CACHE: Dict[Tuple[Any, ...], Tuple[float, Any]] = {}
CACHE_TTL_SECONDS = 60  # 1 minute cache (enough to make Apply feel fast)


def _cache_get(key: Tuple[Any, ...]):
    item = CACHE.get(key)
    if not item:
        return None
    ts, data = item
    if (time.time() - ts) > CACHE_TTL_SECONDS:
        CACHE.pop(key, None)
        return None
    return data


def _cache_set(key: Tuple[Any, ...], data: Any):
    CACHE[key] = (time.time(), data)


def _safe_str(x) -> str:
    if pd.isna(x):
        return ""
    return str(x)


def _load_data_once():
    """Load parquet once to speed up every request."""
    global DF_DAILY, DF_MONTHLY, DF_YEARLY

    if DF_DAILY is None:
        if not DAILY_FILE.exists():
            raise FileNotFoundError(f"Missing file: {DAILY_FILE}")
        DF_DAILY = pd.read_parquet(DAILY_FILE)

        # Normalize date column
        if "date" in DF_DAILY.columns:
            DF_DAILY["date"] = pd.to_datetime(DF_DAILY["date"])
        else:
            raise ValueError("Daily parquet missing 'date' column")

    if DF_MONTHLY is None:
        if not MONTHLY_FILE.exists():
            raise FileNotFoundError(f"Missing file: {MONTHLY_FILE}")
        DF_MONTHLY = pd.read_parquet(MONTHLY_FILE)

        # Normalize month/date column
        if "month" in DF_MONTHLY.columns:
            DF_MONTHLY["month"] = pd.to_datetime(DF_MONTHLY["month"])
        elif "date" in DF_MONTHLY.columns:
            DF_MONTHLY["date"] = pd.to_datetime(DF_MONTHLY["date"])
        else:
            raise ValueError("Monthly parquet missing month/date column")

    # Build yearly aggregates once (FAST yearly view)
    if DF_YEARLY is None:
        df = DF_DAILY.copy()

        # Find columns
        temp_col = None
        if "tavg" in df.columns:
            temp_col = "tavg"
        elif "avg_temp_c" in df.columns:
            temp_col = "avg_temp_c"

        prcp_col = None
        if "prcp" in df.columns:
            prcp_col = "prcp"
        elif "precipitation_mm" in df.columns:
            prcp_col = "precipitation_mm"

        # ✅ IMPORTANT: try to find tmax
        tmax_col = None
        if "tmax" in df.columns:
            tmax_col = "tmax"
        elif "max_temp_c" in df.columns:
            tmax_col = "max_temp_c"
        elif "tmax_c" in df.columns:
            tmax_col = "tmax_c"

        if not temp_col or not prcp_col:
            raise ValueError("Daily parquet missing required temp/prcp columns")

        df["year"] = df["date"].dt.year

        agg_dict = {
            temp_col: "mean",
            prcp_col: "sum",
        }
        if tmax_col:
            agg_dict[tmax_col] = "max"

        yearly = (
            df.groupby(["station_id", "year"], as_index=False)
            .agg(agg_dict)
            .rename(columns={
                temp_col: "tavg",
                prcp_col: "prcp_total",
                (tmax_col or "tmax"): "tmax" if tmax_col else "tmax",
            })
        )

        # If no tmax column exists, create it as NaN
        if "tmax" not in yearly.columns:
            yearly["tmax"] = None

        DF_YEARLY = yearly


@app.on_event("startup")
def startup():
    _load_data_once()


@app.get("/")
def root():
    return {
        "message": "MetBoard API running",
        "endpoints": ["/docs", "/cities", "/weather", "/weather-monthly", "/weather-yearly"],
        "files": {"daily": str(DAILY_FILE), "monthly": str(MONTHLY_FILE)},
        "cache_ttl_seconds": CACHE_TTL_SECONDS,
    }


# ----------------------------
# Cities (LIMITED list)
# ----------------------------
@app.get("/cities")
def get_cities(
    limit: int = Query(300, ge=1, le=2000),
    q: Optional[str] = Query(None, description="Search text for city_name"),
    country: Optional[str] = Query(None),
    continent: Optional[str] = Query(None),
):
    _load_data_once()
    key = ("cities", limit, q, country, continent)
    cached = _cache_get(key)
    if cached is not None:
        return cached

    df = DF_DAILY

    needed = ["station_id", "city_name", "country", "continent"]
    missing = [c for c in needed if c not in df.columns]
    if missing:
        return {"error": f"Missing columns: {missing}", "columns_found": df.columns.tolist()}

    cities = df[needed].dropna(subset=["station_id", "city_name"]).drop_duplicates()

    if continent:
        cities = cities[cities["continent"] == continent]
    if country:
        cities = cities[cities["country"] == country]
    if q:
        q_low = q.strip().lower()
        cities = cities[cities["city_name"].str.lower().str.contains(q_low, na=False)]

    cities = cities.sort_values(["country", "city_name"]).head(limit)

    result = [
        {
            "station_id": int(r["station_id"]),
            "city_name": _safe_str(r["city_name"]),
            "country": _safe_str(r["country"]),
            "continent": _safe_str(r["continent"]),
        }
        for _, r in cities.iterrows()
    ]

    _cache_set(key, result)
    return result


# ----------------------------
# Daily weather (NOW INCLUDES tmax if available)
# ----------------------------
@app.get("/weather")
def get_weather(
    station_id: int = Query(...),
    start: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end: Optional[str] = Query(None, description="YYYY-MM-DD"),
):
    _load_data_once()
    key = ("weather", station_id, start, end)
    cached = _cache_get(key)
    if cached is not None:
        return cached

    df = DF_DAILY

    # Required: date
    if "date" not in df.columns:
        return {"error": "Missing 'date' column", "columns_found": df.columns.tolist()}

    # pick temp column
    if "tavg" in df.columns:
        temp_col = "tavg"
    elif "avg_temp_c" in df.columns:
        temp_col = "avg_temp_c"
    else:
        return {"error": "Missing temperature column", "columns_found": df.columns.tolist()}

    # pick precip column
    if "prcp" in df.columns:
        prcp_col = "prcp"
    elif "precipitation_mm" in df.columns:
        prcp_col = "precipitation_mm"
    else:
        return {"error": "Missing precipitation column", "columns_found": df.columns.tolist()}

    # ✅ pick tmax column (important for heat-record logic)
    tmax_col = None
    if "tmax" in df.columns:
        tmax_col = "tmax"
    elif "max_temp_c" in df.columns:
        tmax_col = "max_temp_c"
    elif "tmax_c" in df.columns:
        tmax_col = "tmax_c"

    city_cols = [c for c in ["city_name", "country", "continent"] if c in df.columns]

    out = df[df["station_id"] == station_id].copy()

    if start:
        out = out[out["date"] >= pd.to_datetime(start)]
    if end:
        out = out[out["date"] <= pd.to_datetime(end)]

    out = out.sort_values("date")

    rows = []
    for _, r in out.iterrows():
        item = {
            "station_id": int(r["station_id"]),
            "date": r["date"].date().isoformat(),
            "tavg": None if pd.isna(r[temp_col]) else float(r[temp_col]),
            "prcp": None if pd.isna(r[prcp_col]) else float(r[prcp_col]),
        }

        # ✅ include tmax if exists
        if tmax_col:
            item["tmax"] = None if pd.isna(r[tmax_col]) else float(r[tmax_col])
        else:
            item["tmax"] = None

        for c in city_cols:
            item[c] = _safe_str(r[c])

        rows.append(item)

    _cache_set(key, rows)
    return rows


# ----------------------------
# Monthly weather
# ----------------------------
@app.get("/weather-monthly")
def get_weather_monthly(
    station_id: int = Query(...),
    start: Optional[str] = Query(None, description="YYYY-MM"),
    end: Optional[str] = Query(None, description="YYYY-MM"),
):
    _load_data_once()
    key = ("weather-monthly", station_id, start, end)
    cached = _cache_get(key)
    if cached is not None:
        return cached

    df = DF_MONTHLY

    # normalize date/month column
    if "month" in df.columns:
        date_col = "month"
    elif "date" in df.columns:
        date_col = "date"
    else:
        return {"error": "Missing month/date column", "columns_found": df.columns.tolist()}

    temp_col = "tavg" if "tavg" in df.columns else ("avg_temp_c" if "avg_temp_c" in df.columns else None)
    prcp_col = "prcp" if "prcp" in df.columns else ("precipitation_mm" if "precipitation_mm" in df.columns else None)

    if not temp_col or not prcp_col:
        return {"error": "Missing temp/prcp columns", "columns_found": df.columns.tolist()}

    out = df[df["station_id"] == station_id].copy()

    if start:
        out = out[out[date_col] >= pd.to_datetime(start)]
    if end:
        out = out[out[date_col] <= pd.to_datetime(end)]

    out = out.sort_values(date_col)

    rows = []
    for _, r in out.iterrows():
        rows.append(
            {
                "station_id": int(r["station_id"]),
                "month": r[date_col].strftime("%Y-%m"),
                "tavg": None if pd.isna(r[temp_col]) else float(r[temp_col]),
                "prcp": None if pd.isna(r[prcp_col]) else float(r[prcp_col]),
            }
        )

    _cache_set(key, rows)
    return rows


# ----------------------------
# ✅ NEW: Yearly weather (FAST)
# ----------------------------
@app.get("/weather-yearly")
def get_weather_yearly(
    station_id: int = Query(...),
    start_year: int = Query(2013, ge=1800, le=2100),
    end_year: int = Query(2023, ge=1800, le=2100),
):
    """
    FAST yearly aggregates:
    - tavg (mean of daily averages)
    - prcp_total (sum)
    - tmax (max daily temp in that year, if available)
    """
    _load_data_once()

    if end_year < start_year:
        start_year, end_year = end_year, start_year

    key = ("weather-yearly", station_id, start_year, end_year)
    cached = _cache_get(key)
    if cached is not None:
        return cached

    out = DF_YEARLY[
        (DF_YEARLY["station_id"] == station_id)
        & (DF_YEARLY["year"] >= start_year)
        & (DF_YEARLY["year"] <= end_year)
    ].sort_values("year")

    rows = []
    for _, r in out.iterrows():
        rows.append({
            "station_id": int(r["station_id"]),
            "year": int(r["year"]),
            "tavg": None if pd.isna(r["tavg"]) else float(r["tavg"]),
            "prcp_total": None if pd.isna(r["prcp_total"]) else float(r["prcp_total"]),
            "tmax": None if pd.isna(r["tmax"]) else float(r["tmax"]),
        })

    _cache_set(key, rows)
    return rows