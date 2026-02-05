import requests
import pandas as pd
import streamlit as st

API_BASE = "http://127.0.0.1:8000"

st.set_page_config(page_title="MetBoard", layout="wide")

st.title("MetBoard — Historical Climate Insights")

# ---- Load cities for dropdown ----
@st.cache_data
def load_cities():
    r = requests.get(f"{API_BASE}/cities", timeout=60)
    r.raise_for_status()
    return pd.DataFrame(r.json())

cities_df = load_cities()

st.sidebar.header("Filters")

# continent -> country -> city dropdowns
continents = ["All"] + sorted([c for c in cities_df["continent"].dropna().unique()])
continent = st.sidebar.selectbox("Continent", continents)

filtered = cities_df.copy()
if continent != "All":
    filtered = filtered[filtered["continent"] == continent]

countries = ["All"] + sorted([c for c in filtered["country"].dropna().unique()])
country = st.sidebar.selectbox("Country", countries)

if country != "All":
    filtered = filtered[filtered["country"] == country]

city_names = sorted(filtered["city_name"].dropna().unique())
city_name = st.sidebar.selectbox("City", city_names)

# Get station_id for selected city (take first match)
station_id = int(filtered[filtered["city_name"] == city_name]["station_id"].iloc[0])

freq = st.sidebar.selectbox("Frequency", ["daily", "monthly"], index=0)

start = st.sidebar.text_input("Start (YYYY-MM-DD)", value="")
end = st.sidebar.text_input("End (YYYY-MM-DD)", value="")

# ---- Fetch weather data ----
params = {"station_id": station_id}
if start.strip():
    params["start"] = start.strip()
if end.strip():
    params["end"] = end.strip()

endpoint = "/weather" if freq == "daily" else "/weather-monthly"

r = requests.get(f"{API_BASE}{endpoint}", params=params, timeout=60)
r.raise_for_status()
data = pd.DataFrame(r.json())

if data.empty:
    st.warning("No data returned for this selection.")
    st.stop()

# Normalize date column name
date_col = "date" if "date" in data.columns else "month"
data[date_col] = pd.to_datetime(data[date_col])

st.subheader(f"{city_name} — {country} ({continent})")

# Summary cards
col1, col2, col3 = st.columns(3)
col1.metric("Avg Temp (°C)", f"{data['tavg'].mean():.2f}")
col2.metric("Total Precip (mm)", f"{data['prcp'].sum():.2f}")
col3.metric("Records", f"{len(data):,}")

# Charts
left, right = st.columns(2)

with left:
    st.write("Temperature Trend")
    chart_df = data[[date_col, "tavg"]].sort_values(date_col).set_index(date_col)
    st.line_chart(chart_df)

with right:
    st.write("Precipitation Trend")
    chart_df = data[[date_col, "prcp"]].sort_values(date_col).set_index(date_col)
    st.line_chart(chart_df)

st.write("Raw Data Preview")
st.dataframe(data.head(50))