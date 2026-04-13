
from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from pathlib import Path
import pandas as pd
import numpy as np
from typing import Any

app = FastAPI(title="MetBoard API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

BASE_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = BASE_DIR / "data_processed"

DAILY_FILE = DATA_DIR / "weather_daily_dashboard_optimized.parquet"
MONTHLY_FILE = DATA_DIR / "weather_monthly_dashboard_optimized.parquet"


def safe_json(df: pd.DataFrame) -> pd.DataFrame:
    return df.replace([np.inf, -np.inf], np.nan).where(pd.notnull(df), None)


def normalize_city_name(name: str | None) -> str:
    if name is None:
        return ""
    return str(name).strip().lower().replace("-", "").replace(" ", "")


def unify_weather_columns(df: pd.DataFrame) -> pd.DataFrame:
    """
    Support both schemas:
    1) tavg, tmin, tmax, prcp
    2) avg_temp_c, min_temp_c, max_temp_c, precipitation_mm
    """
    df = df.copy()

    rename_map = {}

    if "avg_temp_c" in df.columns and "tavg" not in df.columns:
        rename_map["avg_temp_c"] = "tavg"
    if "min_temp_c" in df.columns and "tmin" not in df.columns:
        rename_map["min_temp_c"] = "tmin"
    if "max_temp_c" in df.columns and "tmax" not in df.columns:
        rename_map["max_temp_c"] = "tmax"
    if "precipitation_mm" in df.columns and "prcp" not in df.columns:
        rename_map["precipitation_mm"] = "prcp"

    if rename_map:
        df = df.rename(columns=rename_map)

    for col in ["tavg", "tmin", "tmax", "prcp"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    if "tmax" not in df.columns and "tavg" in df.columns:
        df["tmax"] = df["tavg"].copy()

    return df


def load_daily_df() -> pd.DataFrame:
    if not DAILY_FILE.exists():
        raise FileNotFoundError(f"File not found: {DAILY_FILE}")

    df = pd.read_parquet(DAILY_FILE).copy()
    df = unify_weather_columns(df)

    if "date" in df.columns:
        df["date"] = pd.to_datetime(df["date"], errors="coerce")

    if "city_name" in df.columns:
        df["city_name"] = df["city_name"].astype(str)
        df["city_name_normalized"] = df["city_name"].apply(normalize_city_name)

    return df


def load_monthly_df() -> pd.DataFrame:
    if not MONTHLY_FILE.exists():
        raise FileNotFoundError(f"File not found: {MONTHLY_FILE}")

    df = pd.read_parquet(MONTHLY_FILE).copy()
    df = unify_weather_columns(df)

    if "month" in df.columns:
        df["month"] = pd.to_datetime(df["month"], errors="coerce")

    if "city_name" in df.columns:
        df["city_name"] = df["city_name"].astype(str)
        df["city_name_normalized"] = df["city_name"].apply(normalize_city_name)

    return df


@app.get("/")
def root() -> dict[str, Any]:
    return {
        "name": "MetBoard API",
        "status": "ok",
        "endpoints": [
            "/docs",
            "/cities",
            "/weather",
            "/weather-monthly",
            "/weather-yearly",
        ],
    }


@app.get("/cities")
def get_cities(limit: int = Query(300, ge=1, le=5000)) -> list[dict[str, Any]]:
    try:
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
    except FileNotFoundError as e:
        return {"error": str(e)}


@app.get("/weather")
def get_weather(
    station_id: int | None = None,
    city_name: str | None = None,
    start: str | None = None,
    end: str | None = None,
    limit: int = Query(5000, ge=1, le=200000),
) -> list[dict[str, Any]]:
    try:
        df = load_daily_df()

        if station_id is not None:
            df = df[df["station_id"] == station_id]

        if city_name is not None:
            city_normalized = normalize_city_name(city_name)
            df = df[df["city_name_normalized"] == city_normalized]

        if start is not None:
            df = df[df["date"] >= pd.to_datetime(start, errors="coerce")]

        if end is not None:
            df = df[df["date"] <= pd.to_datetime(end, errors="coerce")]

        df = df.dropna(subset=["date"]).sort_values("date").head(limit)

        cols = [
            "station_id",
            "city_name",
            "country",
            "continent",
            "date",
            "tavg",
            "tmin",
            "tmax",
            "prcp",
        ]
        cols = [c for c in cols if c in df.columns]

        out = df[cols].copy()
        out["date"] = out["date"].dt.strftime("%Y-%m-%d")

        return safe_json(out).to_dict(orient="records")
    except FileNotFoundError as e:
        return {"error": str(e)}


@app.get("/weather-monthly")
def get_weather_monthly(
    station_id: int | None = None,
    city_name: str | None = None,
    start: str | None = None,
    end: str | None = None,
    limit: int = Query(2000, ge=1, le=100000),
) -> list[dict[str, Any]]:
    try:
        df = load_monthly_df()

        if station_id is not None:
            df = df[df["station_id"] == station_id]

        if city_name is not None:
            city_normalized = normalize_city_name(city_name)
            df = df[df["city_name_normalized"] == city_normalized]

        if start is not None:
            df = df[df["month"] >= pd.to_datetime(start, errors="coerce")]

        if end is not None:
            df = df[df["month"] <= pd.to_datetime(end, errors="coerce")]

        df = df.dropna(subset=["month"]).sort_values("month").head(limit)

        cols = [
            "station_id",
            "city_name",
            "country",
            "continent",
            "month",
            "tavg",
            "tmin",
            "tmax",
            "prcp",
        ]
        cols = [c for c in cols if c in df.columns]

        out = df[cols].copy()
        out["month"] = out["month"].dt.strftime("%Y-%m")

        return safe_json(out).to_dict(orient="records")
    except FileNotFoundError as e:
        return {"error": str(e)}


@app.get("/weather-yearly")
def get_weather_yearly(
    station_id: int | None = None,
    city_name: str | None = None,
    start_year: int | None = None,
    end_year: int | None = None,
) -> list[dict[str, Any]]:
    try:
        df = load_daily_df()

        if station_id is not None:
            df = df[df["station_id"] == station_id]

        if city_name is not None:
            city_normalized = normalize_city_name(city_name)
            df = df[df["city_name_normalized"] == city_normalized]

        df = df.dropna(subset=["date"]).copy()
        df["year"] = df["date"].dt.year

        if start_year is not None:
            df = df[df["year"] >= start_year]

        if end_year is not None:
            df = df[df["year"] <= end_year]

        if df.empty:
            return []

        yearly = (
            df.groupby("year", as_index=False)
              .agg(
                  tavg=("tavg", "mean"),
                  tmin=("tmin", "mean"),
                  tmax=("tmax", "max"),
                  prcp_total=("prcp", "sum"),
                  records=("date", "count"),
              )
              .sort_values("year")
        )

        return safe_json(yearly).to_dict(orient="records")
    except FileNotFoundError as e:
        return {"error": str(e)}