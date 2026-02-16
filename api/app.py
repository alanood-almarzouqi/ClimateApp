from fastapi import FastAPI, Query
import pandas as pd
import numpy as np
from pathlib import Path
from fastapi.middleware.cors import CORSMiddleware 

app = FastAPI(title="MetBoard API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,  # Allow all origins for simplicity
    allow_methods=["*"],
    allow_headers=["*"],
)

# Paths
BASE_DIR = Path(__file__).resolve().parents[1]  # .../environment
DATA_DIR = BASE_DIR / "data_processed"

DAILY_FILE = DATA_DIR / "weather_daily_dashboard_optimized.parquet"
MONTHLY_FILE = DATA_DIR / "weather_monthly_dashboard_optimized.parquet"


def safe_json(df: pd.DataFrame) -> pd.DataFrame:
    """
    FastAPI/JSON cannot serialize NaN/Infinity.
    Convert them to None so the API can return JSON safely.
    """
    return df.replace([np.inf, -np.inf], np.nan).where(pd.notnull(df), None)


@app.get("/")
def root():
    return {
        "name": "MetBoard API",
        "endpoints": ["/docs", "/cities", "/weather", "/weather-monthly"],
    }


@app.get("/cities")
def get_cities(limit: int = Query(300, ge=1, le=5000)):
    """
    Returns a small list of unique cities for dropdowns.
    Use ?limit=300 (default) to keep it fast.
    """
    if not DAILY_FILE.exists():
        return {"error": f"File not found: {DAILY_FILE}"}

    df = pd.read_parquet(
        DAILY_FILE,
        columns=["station_id", "city_name", "country", "continent"],
    )

    cities = (
        df.drop_duplicates(subset=["station_id", "city_name", "country", "continent"])
          .sort_values(["country", "city_name"])
          .head(limit)
    )

    return safe_json(cities).to_dict(orient="records")


@app.get("/weather")
def get_weather(
    station_id: int | None = None,
    city_name: str | None = None,
    start: str | None = None,
    end: str | None = None,
    limit: int = Query(5000, ge=1, le=200000),
):
    """
    Returns daily weather data.
    Optional filters:
      - station_id
      - city_name
      - start (YYYY-MM-DD)
      - end (YYYY-MM-DD)
      - limit (default 5000)
    """
    if not DAILY_FILE.exists():
        return {"error": f"File not found: {DAILY_FILE}"}

    df = pd.read_parquet(DAILY_FILE)
    df["date"] = pd.to_datetime(df["date"], errors="coerce")

    if station_id is not None:
        df = df[df["station_id"] == station_id]

    if city_name is not None:
        df = df[df["city_name"].astype(str).str.lower() == city_name.lower()]

    if start is not None:
        df = df[df["date"] >= pd.to_datetime(start)]

    if end is not None:
        df = df[df["date"] <= pd.to_datetime(end)]

    df = df.sort_values("date").head(limit)

    return safe_json(df).to_dict(orient="records")


@app.get("/weather-monthly")
def get_weather_monthly(
    station_id: int | None = None,
    city_name: str | None = None,
    start: str | None = None,
    end: str | None = None,
    limit: int = Query(2000, ge=1, le=100000),
):
    """
    Returns monthly weather data (smaller + faster).
    """
    if not MONTHLY_FILE.exists():
        return {"error": f"File not found: {MONTHLY_FILE}"}

    df = pd.read_parquet(MONTHLY_FILE)
    df["month"] = pd.to_datetime(df["month"], errors="coerce")

    if station_id is not None:
        df = df[df["station_id"] == station_id]

    if city_name is not None:
        df = df[df["city_name"].astype(str).str.lower() == city_name.lower()]

    if start is not None:
        df = df[df["month"] >= pd.to_datetime(start)]

    if end is not None:
        df = df[df["month"] <= pd.to_datetime(end)]

    df = df.sort_values("month").head(limit)

    return safe_json(df).to_dict(orient="records")