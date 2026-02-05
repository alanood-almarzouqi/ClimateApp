# MetBoard — Technical Design Document

## 1. Purpose
MetBoard is an interactive dashboard designed to explore historical climate data.
It allows users to analyze temperature and precipitation trends by location and time.

The dashboard focuses on:
- Performance (large historical datasets)
- Simplicity of interaction
- Clear separation between data processing, API, and visualization

---

## 2. System Architecture

The project is divided into three main layers:

1. Data Processing (Jupyter / Pandas)
2. API Layer (FastAPI)
3. Visualization Layer (Streamlit)

Each layer has a single responsibility.

---

## 3. Data Layer

### 3.1 Source Data
- Raw weather data stored in Parquet format
- City and country metadata from CSV files

### 3.2 Processed Datasets
Optimized Parquet files are created for dashboard use:

- `weather_daily_dashboard_optimized.parquet`
- `weather_monthly_dashboard_optimized.parquet`

Optimizations applied:
- Column reduction (only required fields)
- Numeric type downcasting (float32, int32)
- Removal of unused metadata
- Pre-aggregation for monthly data

---

## 4. API Layer (FastAPI)

### 4.1 Purpose
The API acts as a data provider between processed files and the dashboard.
It prevents Streamlit from loading large files directly.

### 4.2 API Endpoints

#### Root