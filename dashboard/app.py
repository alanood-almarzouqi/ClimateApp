from __future__ import annotations

from pathlib import Path
from typing import Optional, List, Dict, Any

import pandas as pd
from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware

# ----------------------------
# Paths (adjust if needed)
# ----------------------------
BASE_DIR = Path(__file__).resolve().parents[1]  # .../environment
DATA_DIR = BASE_DIR / "data_processed"

DAILY_FILE = DATA_DIR / "weather_daily_dashboard_optimized.parquet"
MONTHLY_FILE = DATA_DIR / "weather_monthly_dashboard_optimized.parquet"

# ----------------------------
# App + CORS (important for Live Server)
# ----------------------------
app = FastAPI(title="MetBoard API", version="0.2.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # dev only
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ----------------------------
# Helpers
# ----------------------------
def _read_parquet(path: Path) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(f"Missing file: {path}")
    return pd.read_parquet(path)


def _safe_str(x) -> str:
    if pd.isna(x):
        return ""
    return str(x)


@app.get("/")
def root():
    return {
        "message": "MetBoard API running",
        "endpoints": ["/docs", "/cities", "/weather", "/weather-monthly"],
        "files": {
            "daily": str(DAILY_FILE),
            "monthly": str(MONTHLY_FILE),
        },
    }


# ----------------------------
# Cities (LIMITED list for dropdown/autocomplete)
# ----------------------------
@app.get("/cities")
def get_cities(
    limit: int = Query(300, ge=1, le=2000),
    q: Optional[str] = Query(None, description="Search text for city_name"),
    country: Optional[str] = Query(None),
    continent: Optional[str] = Query(None),
):
    """
    Returns a LIMITED list of unique cities for filters/autocomplete.
    Fields: station_id, city_name, country, continent
    """

    df = _read_parquet(DAILY_FILE)

    # Make sure columns exist (handle small differences)
    # expected: station_id, city_name, country, continent
    needed = ["station_id", "city_name", "country", "continent"]
    missing = [c for c in needed if c not in df.columns]
    if missing:
        return {
            "error": f"Missing columns in daily parquet: {missing}",
            "columns_found": df.columns.tolist(),
        }

    cities = df[needed].dropna(subset=["station_id", "city_name"]).drop_duplicates()

    # Optional filters
    if continent:
        cities = cities[cities["continent"] == continent]
    if country:
        cities = cities[cities["country"] == country]
    if q:
        q_low = q.strip().lower()
        cities = cities[cities["city_name"].str.lower().str.contains(q_low, na=False)]

    cities = cities.sort_values(["country", "city_name"]).head(limit)

    return [
        {
            "station_id": int(r["station_id"]),
            "city_name": _safe_str(r["city_name"]),
            "country": _safe_str(r["country"]),
            "continent": _safe_str(r["continent"]),
        }
        for _, r in cities.iterrows()
    ]


# ----------------------------
# Daily weather
# ----------------------------
@app.get("/weather")
def get_weather(
    station_id: int = Query(...),
    start: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end: Optional[str] = Query(None, description="YYYY-MM-DD"),
):
    """
    Returns daily records for one city/station_id.
    Expected columns: date, tavg, prcp (or avg_temp_c, precipitation_mm)
    """
    df = _read_parquet(DAILY_FILE)

    # normalize columns (support both naming styles)
    # required minimum: station_id, date, tavg/prcp OR avg_temp_c/precipitation_mm
    if "date" not in df.columns:
        return {"error": "Missing 'date' column", "columns_found": df.columns.tolist()}

    df["date"] = pd.to_datetime(df["date"])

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

    city_cols = [c for c in ["city_name", "country", "continent"] if c in df.columns]

    out = df[df["station_id"] == station_id].copy()

    if start:
        out = out[out["date"] >= pd.to_datetime(start)]
    if end:
        out = out[out["date"] <= pd.to_datetime(end)]

    out = out.sort_values("date")

    # build response
    rows = []
    for _, r in out.iterrows():
        item = {
            "station_id": int(r["station_id"]),
            "date": r["date"].date().isoformat(),
            "tavg": None if pd.isna(r[temp_col]) else float(r[temp_col]),
            "prcp": None if pd.isna(r[prcp_col]) else float(r[prcp_col]),
        }
        for c in city_cols:
            item[c] = _safe_str(r[c])
        rows.append(item)

    return rows


# ----------------------------
# Monthly weather (optional)
# ----------------------------
@app.get("/weather-monthly")
def get_weather_monthly(
    station_id: int = Query(...),
    start: Optional[str] = Query(None, description="YYYY-MM"),
    end: Optional[str] = Query(None, description="YYYY-MM"),
):
    """
    Returns monthly records for one city/station_id.
    Expected columns: month OR date, tavg/prcp (or avg_temp_c/precipitation_mm)
    """
    df = _read_parquet(MONTHLY_FILE)

    # normalize date/month column
    if "month" in df.columns:
        df["month"] = pd.to_datetime(df["month"])
        date_col = "month"
    elif "date" in df.columns:
        df["date"] = pd.to_datetime(df["date"])
        date_col = "date"
    else:
        return {"error": "Missing month/date column", "columns_found": df.columns.tolist()}

    # normalize metric cols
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
    return rows