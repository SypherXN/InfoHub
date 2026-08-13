#!/usr/bin/env python3
"""InfoHub weather module using Open-Meteo (no API key)."""

from __future__ import annotations

import json
import os
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any

# WMO weather interpretation codes (subset)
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
                    "error": "latitude/longitude required (WEATHER_LATITUDE / WEATHER_LONGITUDE)",
                    "data": {"fetched_at": utc_now()},
                }
            )
        )
        return 0

    unit = str(cfg.get("temperature_unit") or "fahrenheit").lower()
    temp_unit = "fahrenheit" if unit.startswith("f") else "celsius"
    wind_unit = "mph" if temp_unit == "fahrenheit" else "kmh"
    params = {
        "latitude": lat,
        "longitude": lon,
        "current": "temperature_2m,relative_humidity_2m,apparent_temperature,weather_code,wind_speed_10m,precipitation",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum",
        "timezone": cfg.get("timezone") or "auto",
        "temperature_unit": temp_unit,
        "wind_speed_unit": wind_unit,
        "forecast_days": 5,
    }
    url = "https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode(params)
    data: dict[str, Any] = {
        "source": "open-meteo",
        "fetched_at": utc_now(),
        "label": cfg.get("label") or f"{lat:.2f},{lon:.2f}",
        "latitude": lat,
        "longitude": lon,
        "temperature_unit": temp_unit,
        "current": None,
        "daily": [],
    }

    try:
        req = urllib.request.Request(url, headers={"User-Agent": "InfoHub-weather/0.1"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except Exception as e:  # noqa: BLE001
        print(json.dumps({"quality": "error", "error": str(e), "data": data}))
        return 0

    cur = payload.get("current") if isinstance(payload, dict) else None
    if isinstance(cur, dict):
        code = cur.get("weather_code")
        data["current"] = {
            "temperature": cur.get("temperature_2m"),
            "feels_like": cur.get("apparent_temperature"),
            "humidity_percent": cur.get("relative_humidity_2m"),
            "wind_speed": cur.get("wind_speed_10m"),
            "precipitation": cur.get("precipitation"),
            "weather_code": code,
            "summary": WMO.get(int(code), "Weather") if code is not None else "Weather",
            "observed_at": cur.get("time"),
        }

    daily = payload.get("daily") if isinstance(payload, dict) else None
    if isinstance(daily, dict):
        dates = daily.get("time") or []
        for i, day in enumerate(dates[:5]):
            code = (daily.get("weather_code") or [None])[i] if i < len(daily.get("weather_code") or []) else None
            data["daily"].append(
                {
                    "date": day,
                    "high": (daily.get("temperature_2m_max") or [None])[i] if i < len(daily.get("temperature_2m_max") or []) else None,
                    "low": (daily.get("temperature_2m_min") or [None])[i] if i < len(daily.get("temperature_2m_min") or []) else None,
                    "precipitation": (daily.get("precipitation_sum") or [None])[i] if i < len(daily.get("precipitation_sum") or []) else None,
                    "weather_code": code,
                    "summary": WMO.get(int(code), "Weather") if code is not None else "Weather",
                }
            )

    quality = "ok" if data["current"] else "error"
    out: dict[str, Any] = {"quality": quality, "data": data}
    if quality != "ok":
        out["error"] = "no current weather in response"
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
