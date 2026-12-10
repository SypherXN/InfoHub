#!/usr/bin/env python3
"""InfoHub weather: current conditions plus a few-day forecast, AQI, UV, wind, and NWS alerts."""

from __future__ import annotations

import json
import math
import os
import sys
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any

UA = "InfoHub-weather/0.5 (https://github.com/SypherXN/InfoHub)"
AIRNOW_LAYER = (
    "https://services.arcgis.com/cJ9YHowT8TU7DUyn/arcgis/rest/services/"
    "Air%20Now%20Current%20Monitor%20Data%20Public/FeatureServer/0/query"
)
FORECAST_DAYS = 5

WMO = {
    0: "Clear",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Depositing rime fog",
    51: "Light drizzle",
    53: "Drizzle",
    55: "Heavy drizzle",
    61: "Light rain",
    63: "Rain",
    65: "Heavy rain",
    71: "Light snow",
    73: "Snow",
    75: "Heavy snow",
    80: "Rain showers",
    81: "Rain showers",
    82: "Violent rain showers",
    95: "Thunderstorm",
}

CARDINALS = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def load_local_config() -> dict[str, Any]:
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
    if not os.path.isfile(path):
        return {}
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data if isinstance(data, dict) else {}


def merge_settings(stdin_obj: dict[str, Any]) -> dict[str, Any]:
    cfg: dict[str, Any] = {
        "latitude": os.environ.get("WEATHER_LATITUDE") or os.environ.get("WEATHER_LAT") or "",
        "longitude": os.environ.get("WEATHER_LONGITUDE") or os.environ.get("WEATHER_LON") or "",
        "timezone": os.environ.get("WEATHER_TIMEZONE") or "auto",
        "temperature_unit": os.environ.get("WEATHER_TEMP_UNIT") or "fahrenheit",
        "label": os.environ.get("WEATHER_LABEL") or "",
    }
    cfg.update(load_local_config())
    settings = stdin_obj.get("settings") or {}
    if isinstance(settings, dict):
        cfg.update({k: v for k, v in settings.items() if v is not None and v != ""})
    return cfg


def as_float(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def wind_cardinal(deg: Any) -> str | None:
    d = as_float(deg)
    if d is None:
        return None
    d = d % 360
    return CARDINALS[int((d + 11.25) / 22.5) % 16]


def aqi_category(v: Any) -> str | None:
    n = as_float(v)
    if n is None:
        return None
    if n <= 50:
        return "Good"
    if n <= 100:
        return "Moderate"
    if n <= 150:
        return "Sensitive"
    if n <= 200:
        return "Unhealthy"
    if n <= 300:
        return "Very unhealthy"
    return "Hazardous"


def uv_category(v: Any) -> str | None:
    n = as_float(v)
    if n is None:
        return None
    if n < 3:
        return "Low"
    if n < 6:
        return "Moderate"
    if n < 8:
        return "High"
    if n < 11:
        return "Very high"
    return "Extreme"


def wmo_summary(code: Any) -> str:
    try:
        return WMO.get(int(code), "Weather")
    except (TypeError, ValueError):
        return "Weather"


def daily_at(daily: dict[str, Any], key: str, i: int = 0) -> Any:
    arr = daily.get(key) or []
    if not isinstance(arr, list) or i >= len(arr):
        return None
    return arr[i]


def hourly_at(hourly: dict[str, Any], key: str, when: str | None) -> Any:
    times = hourly.get("time") or []
    vals = hourly.get(key) or []
    if not isinstance(times, list) or not isinstance(vals, list) or not vals:
        return None
    if when:
        prefix = str(when)[:13]
        for i, t in enumerate(times):
            if str(t).startswith(prefix) and i < len(vals):
                return vals[i]
    return vals[0]


def rain_chance(v: Any) -> int | None:
    n = as_float(v)
    if n is None:
        return None
    return int(round(max(0.0, min(100.0, n))))


def hourly_minmax(hourly: dict[str, Any], key: str) -> tuple[float | None, float | None]:
    raw = hourly.get(key) or []
    if not isinstance(raw, list):
        return None, None
    vals: list[float] = []
    for v in raw:
        n = as_float(v)
        if n is not None:
            vals.append(n)
    if not vals:
        return None, None
    return min(vals), max(vals)


def hourly_day_minmax(
    hourly: dict[str, Any], key: str, date: Any, from_time: Any = None
) -> tuple[float | None, float | None]:
    if not date:
        return None, None
    prefix = str(date)[:10]
    start = str(from_time)[:13] if from_time else ""
    times = hourly.get("time") or []
    vals = hourly.get(key) or []
    if not isinstance(times, list) or not isinstance(vals, list):
        return None, None
    picked: list[float] = []
    for t, v in zip(times, vals):
        ts = str(t)
        if not ts.startswith(prefix):
            continue
        if start and ts[:13] < start:
            continue
        n = as_float(v)
        if n is not None:
            picked.append(n)
    if not picked:
        return None, None
    return min(picked), max(picked)


def build_day(
    daily: dict[str, Any], hourly: dict[str, Any], i: int, from_time: Any = None
) -> dict[str, Any] | None:
    date = daily_at(daily, "time", i)
    if date is None:
        return None
    remaining = from_time if i == 0 else None
    rain_low, rain_high = hourly_day_minmax(hourly, "precipitation_probability", date, remaining)
    if remaining:
        wind_low, wind_high = hourly_day_minmax(hourly, "wind_speed_10m", date, remaining)
        _, gust_high = hourly_day_minmax(hourly, "wind_gusts_10m", date, remaining)
        _, uv_left = hourly_day_minmax(hourly, "uv_index", date, remaining)
        rain_high_pct = rain_chance(rain_high)
        if rain_high_pct is None:
            rain_high_pct = rain_chance(daily_at(daily, "precipitation_probability_max", i))
        uv = uv_left if uv_left is not None else daily_at(daily, "uv_index_max", i)
        wind_gusts_max = gust_high if gust_high is not None else daily_at(daily, "wind_gusts_10m_max", i)
        if wind_low is None:
            wind_low = as_float(daily_at(daily, "wind_speed_10m_min", i))
        if wind_high is None:
            wind_high = as_float(daily_at(daily, "wind_speed_10m_max", i))
    else:
        wind_low = as_float(daily_at(daily, "wind_speed_10m_min", i))
        wind_high = as_float(daily_at(daily, "wind_speed_10m_max", i))
        if wind_low is None or wind_high is None:
            h_low, h_high = hourly_day_minmax(hourly, "wind_speed_10m", date)
            if wind_low is None:
                wind_low = h_low
            if wind_high is None:
                wind_high = h_high
        rain_high_pct = rain_chance(daily_at(daily, "precipitation_probability_max", i))
        if rain_high_pct is None:
            rain_high_pct = rain_chance(rain_high)
        uv = daily_at(daily, "uv_index_max", i)
        wind_gusts_max = daily_at(daily, "wind_gusts_10m_max", i)
    code = daily_at(daily, "weather_code", i)
    deg = daily_at(daily, "wind_direction_10m_dominant", i)
    return {
        "date": date,
        "high": daily_at(daily, "temperature_2m_max", i),
        "low": daily_at(daily, "temperature_2m_min", i),
        "uv_index_max": uv,
        "uv_category": uv_category(uv),
        "precipitation": daily_at(daily, "precipitation_sum", i),
        "rain_chance_percent": rain_high_pct,
        "rain_chance_high_percent": rain_high_pct,
        "rain_chance_low_percent": rain_chance(rain_low),
        "wind_speed_min": wind_low,
        "wind_speed_max": wind_high,
        "wind_gusts_max": wind_gusts_max,
        "wind_direction_deg": deg,
        "wind_direction": wind_cardinal(deg),
        "weather_code": code,
        "summary": wmo_summary(code),
    }


POLLEN_KEYS = (
    ("grass", "grass_pollen"),
    ("ragweed", "ragweed_pollen"),
    ("birch", "birch_pollen"),
    ("alder", "alder_pollen"),
    ("mugwort", "mugwort_pollen"),
    ("olive", "olive_pollen"),
)


def pollen_category(grains: float) -> str:
    if grains < 1:
        return "None"
    if grains < 10:
        return "Low"
    if grains < 50:
        return "Moderate"
    if grains < 100:
        return "High"
    return "Very high"


def pollen_from_current(ac: dict[str, Any]) -> dict[str, Any] | None:
    types: list[dict[str, Any]] = []
    for name, key in POLLEN_KEYS:
        n = as_float(ac.get(key))
        if n is None:
            continue
        types.append({"type": name, "grains": n, "category": pollen_category(n)})
    if not types:
        return None
    types.sort(key=lambda row: float(row["grains"]), reverse=True)
    top = types[0]
    return {
        "dominant": top["type"],
        "grains": top["grains"],
        "category": top["category"],
        "types": types,
    }


def fetch_json(url: str, timeout: float = 8) -> Any:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": UA, "Accept": "application/geo+json, application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def parse_nws_alerts(payload: Any) -> list[dict[str, Any]]:
    if not isinstance(payload, dict):
        return []
    alerts: list[dict[str, Any]] = []
    for feat in payload.get("features") or []:
        if not isinstance(feat, dict):
            continue
        props = feat.get("properties") or {}
        if not isinstance(props, dict):
            continue
        status = str(props.get("status") or "actual").lower()
        if status not in ("actual", ""):
            continue
        if str(props.get("messageType") or "").lower() == "cancel":
            continue
        event = str(props.get("event") or "").strip() or "Alert"
        headline = str(props.get("headline") or "").strip()
        alerts.append(
            {
                "event": event,
                "severity": str(props.get("severity") or "").strip(),
                "urgency": str(props.get("urgency") or "").strip(),
                "headline": headline[:180],
                "ends": props.get("ends") or props.get("expires"),
            }
        )
    rank = {"extreme": 0, "severe": 1, "moderate": 2, "minor": 3, "unknown": 4}
    alerts.sort(key=lambda a: rank.get(str(a.get("severity") or "").lower(), 5))
    return alerts[:5]


def fetch_forecast(lat: float, lon: float, tz: str, temp_unit: str, wind_unit: str) -> dict[str, Any]:
    params = {
        "latitude": lat,
        "longitude": lon,
        "current": "temperature_2m,relative_humidity_2m,apparent_temperature,weather_code,wind_speed_10m,wind_direction_10m,wind_gusts_10m,precipitation",
        "hourly": "precipitation_probability,wind_speed_10m,wind_gusts_10m,uv_index",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,uv_index_max,precipitation_sum,precipitation_probability_max,wind_speed_10m_max,wind_speed_10m_min,wind_gusts_10m_max,wind_direction_10m_dominant",
        "timezone": tz,
        "temperature_unit": temp_unit,
        "wind_speed_unit": wind_unit,
        "forecast_days": FORECAST_DAYS,
    }
    url = "https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode(params)
    return fetch_json(url)


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlamb = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlamb / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def robust_median(values: list[float], spread: float = 80.0) -> float | None:
    nums = sorted(v for v in values if v is not None)
    if not nums:
        return None
    mid = nums[len(nums) // 2]
    kept = [v for v in nums if abs(v - mid) <= spread]
    if not kept:
        kept = nums
    kept.sort()
    return kept[len(kept) // 2]


def fetch_airnow(lat: float, lon: float) -> dict[str, Any]:
    delta = 0.35
    params = {
        "where": "1=1",
        "geometry": f"{lon - delta},{lat - delta},{lon + delta},{lat + delta}",
        "geometryType": "esriGeometryEnvelope",
        "inSR": "4326",
        "spatialRel": "esriSpatialRelIntersects",
        "outFields": "OZONEPM_AQI,OZONE_AQI,PM25_AQI,Latitude,Longitude",
        "returnGeometry": "false",
        "resultRecordCount": 40,
        "f": "json",
    }
    url = AIRNOW_LAYER + "?" + urllib.parse.urlencode(params)
    return fetch_json(url, timeout=10)


def parse_airnow(payload: Any, lat: float, lon: float) -> dict[str, Any] | None:
    if not isinstance(payload, dict):
        return None
    rows: list[tuple[float, float]] = []
    for feat in payload.get("features") or []:
        if not isinstance(feat, dict):
            continue
        attrs = feat.get("attributes") or {}
        if not isinstance(attrs, dict):
            continue
        aqi = as_float(attrs.get("OZONEPM_AQI"))
        if aqi is None or aqi < 0:
            continue
        slat = as_float(attrs.get("Latitude"))
        slon = as_float(attrs.get("Longitude"))
        dist = haversine_km(lat, lon, slat, slon) if slat is not None and slon is not None else 9_999.0
        rows.append((dist, aqi))
    if not rows:
        return None
    rows.sort(key=lambda row: row[0])
    value = robust_median([aqi for _, aqi in rows[:8]])
    if value is None:
        return None
    return {
        "us_aqi": int(round(value)),
        "category": aqi_category(value),
        "source": "airnow",
    }


def fetch_air(lat: float, lon: float, tz: str) -> dict[str, Any]:
    params = {
        "latitude": lat,
        "longitude": lon,
        "current": "us_aqi,uv_index,pm2_5,us_aqi_pm2_5,us_aqi_ozone,alder_pollen,birch_pollen,grass_pollen,mugwort_pollen,olive_pollen,ragweed_pollen",
        "timezone": tz,
    }
    url = "https://air-quality-api.open-meteo.com/v1/air-quality?" + urllib.parse.urlencode(params)
    return fetch_json(url)


def fetch_nws(lat: float, lon: float) -> dict[str, Any]:
    url = f"https://api.weather.gov/alerts/active?point={lat:.4f},{lon:.4f}"
    return fetch_json(url)


def main() -> int:
    raw = sys.stdin.read().strip() or "{}"
    try:
        stdin_obj = json.loads(raw)
    except json.JSONDecodeError:
        print(json.dumps({"quality": "error", "error": "invalid stdin json", "data": {}}))
        return 0

    cfg = merge_settings(stdin_obj if isinstance(stdin_obj, dict) else {})
    try:
        lat = float(cfg.get("latitude"))
        lon = float(cfg.get("longitude"))
    except (TypeError, ValueError):
        print(
            json.dumps(
                {
                    "quality": "error",
                    "error": "latitude/longitude required (site.json home, module settings, or WEATHER_LATITUDE / WEATHER_LONGITUDE)",
                    "data": {"fetched_at": utc_now()},
                }
            )
        )
        return 0

    unit = str(cfg.get("temperature_unit") or "fahrenheit").lower()
    temp_unit = "fahrenheit" if unit.startswith("f") else "celsius"
    wind_unit = "mph" if temp_unit == "fahrenheit" else "kmh"
    tz = str(cfg.get("timezone") or "auto")

    data: dict[str, Any] = {
        "source": "open-meteo",
        "fetched_at": utc_now(),
        "label": cfg.get("label") or "Home",
        "temperature_unit": temp_unit,
        "wind_speed_unit": wind_unit,
        "current": None,
        "today": None,
        "days": [],
        "aqi": None,
        "alerts": [],
    }
    issues: list[str] = []

    forecast: Any = None
    air: Any = None
    nws: Any = None
    airnow: Any = None
    with ThreadPoolExecutor(max_workers=4) as pool:
        f_fut = pool.submit(fetch_forecast, lat, lon, tz, temp_unit, wind_unit)
        a_fut = pool.submit(fetch_air, lat, lon, tz)
        n_fut = pool.submit(fetch_nws, lat, lon)
        an_fut = pool.submit(fetch_airnow, lat, lon)
        try:
            forecast = f_fut.result()
        except Exception as e:  # noqa: BLE001
            issues.append(f"forecast: {e}")
        try:
            air = a_fut.result()
        except Exception as e:  # noqa: BLE001
            issues.append(f"air quality: {e}")
        try:
            nws = n_fut.result()
        except Exception as e:  # noqa: BLE001
            issues.append(f"nws: {e}")
        try:
            airnow = an_fut.result()
        except Exception as e:  # noqa: BLE001
            airnow = None
            issues.append(f"airnow: {e}")

    if isinstance(forecast, dict):
        cur = forecast.get("current")
        hourly = forecast.get("hourly") if isinstance(forecast.get("hourly"), dict) else {}
        current_time = cur.get("time") if isinstance(cur, dict) else None
        hour_pop = rain_chance(hourly_at(hourly, "precipitation_probability", current_time)) if hourly else None
        if isinstance(cur, dict):
            deg = cur.get("wind_direction_10m")
            data["current"] = {
                "temperature": cur.get("temperature_2m"),
                "feels_like": cur.get("apparent_temperature"),
                "humidity_percent": cur.get("relative_humidity_2m"),
                "wind_speed": cur.get("wind_speed_10m"),
                "wind_gusts": cur.get("wind_gusts_10m"),
                "wind_direction_deg": deg,
                "wind_direction": wind_cardinal(deg),
                "precipitation": cur.get("precipitation"),
                "rain_chance_percent": hour_pop,
                "weather_code": cur.get("weather_code"),
                "summary": wmo_summary(cur.get("weather_code")),
                "observed_at": cur.get("time"),
            }
        daily = forecast.get("daily")
        if isinstance(daily, dict):
            days: list[dict[str, Any]] = []
            for i in range(FORECAST_DAYS):
                day = build_day(daily, hourly or {}, i, current_time)
                if day is None:
                    break
                days.append(day)
            data["days"] = days
            if days:
                data["today"] = days[0]

    if isinstance(air, dict):
        ac = air.get("current")
        if isinstance(ac, dict):
            us_aqi = ac.get("us_aqi")
            uv = ac.get("uv_index")
            data["aqi"] = {
                "us_aqi": us_aqi,
                "category": aqi_category(us_aqi),
                "pm25": ac.get("pm2_5"),
                "us_aqi_pm25": ac.get("us_aqi_pm2_5"),
                "us_aqi_ozone": ac.get("us_aqi_ozone"),
                "source": "open-meteo",
            }
            if data["current"] is not None and uv is not None:
                data["current"]["uv_index"] = uv
                data["current"]["uv_category"] = uv_category(uv)
            pollen = pollen_from_current(ac)
            if pollen is not None:
                data["pollen"] = pollen

    observed = parse_airnow(airnow, lat, lon)
    if observed:
        data["aqi"] = observed

    if data["current"] is not None and data["current"].get("uv_index") is None:
        today = data.get("today") or {}
        if today.get("uv_index_max") is not None:
            data["current"]["uv_index"] = today.get("uv_index_max")
            data["current"]["uv_category"] = uv_category(today.get("uv_index_max"))

    data["alerts"] = parse_nws_alerts(nws)

    if data["current"]:
        quality = "degraded" if issues else "ok"
        out: dict[str, Any] = {"quality": quality, "data": data}
        if issues:
            out["error"] = "; ".join(issues)
        print(json.dumps(out))
        return 0

    out = {"quality": "error", "data": data, "error": issues[0] if issues else "no current weather in response"}
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
