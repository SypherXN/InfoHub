#!/usr/bin/env python3
"""InfoHub commute: Home ↔ Work drive times."""

from __future__ import annotations

import json
import os
import sys
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any

UA = "InfoHub-commute/0.1 (https://github.com/SypherXN/InfoHub)"

# NASA Work (Clear Lake / Broadway).
JSC_LAT = 40.758
JSC_LON = -73.9855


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
        "origin_label": os.environ.get("COMMUTE_ORIGIN_LABEL") or "Home",
        "destination_label": os.environ.get("COMMUTE_DESTINATION_LABEL") or "Work",
        "origin_latitude": os.environ.get("COMMUTE_ORIGIN_LAT") or os.environ.get("WEATHER_LATITUDE") or "",
        "origin_longitude": os.environ.get("COMMUTE_ORIGIN_LON") or os.environ.get("WEATHER_LONGITUDE") or "",
        "destination_latitude": os.environ.get("COMMUTE_DEST_LAT") or str(JSC_LAT),
        "destination_longitude": os.environ.get("COMMUTE_DEST_LON") or str(JSC_LON),
        "google_key": os.environ.get("COMMUTE_GOOGLE_KEY") or os.environ.get("GOOGLE_MAPS_API_KEY") or "",
        "provider": os.environ.get("COMMUTE_PROVIDER") or "auto",
    }
    cfg.update(load_local_config())
    settings = stdin_obj.get("settings") or {}
    if isinstance(settings, dict):
        cfg.update({k: v for k, v in settings.items() if v is not None and v != ""})
    return cfg


def as_float(v: Any) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def fetch_json(url: str, timeout: float = 8) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fmt_minutes(seconds: Any) -> float | None:
    n = as_float(seconds)
    if n is None:
        return None
    return round(n / 60.0, 1)


def osrm_leg(origin: tuple[float, float], dest: tuple[float, float]) -> dict[str, Any]:
    o = f"{origin[1]},{origin[0]}"
    d = f"{dest[1]},{dest[0]}"
    url = (
        "https://router.project-osrm.org/route/v1/driving/"
        + urllib.parse.quote(f"{o};{d}", safe=";,")
        + "?overview=false&alternatives=false&steps=true"
    )
    payload = fetch_json(url)
    if not isinstance(payload, dict) or payload.get("code") != "Ok":
        raise RuntimeError(str((payload or {}).get("code") or "osrm error"))
    route = (payload.get("routes") or [None])[0] or {}
    duration = as_float(route.get("duration"))
    distance = as_float(route.get("distance"))
    return {
        "duration_s": duration,
        "duration_min": fmt_minutes(duration),
        "distance_m": distance,
        "distance_mi": round((distance or 0) * 0.000621371, 1) if distance else None,
        "summary": osrm_summary(route),
        "traffic": False,
    }


def osrm_summary(route: dict[str, Any]) -> str | None:
    names: dict[str, float] = {}
    for leg in route.get("legs") or []:
        if not isinstance(leg, dict):
            continue
        for step in leg.get("steps") or []:
            if not isinstance(step, dict):
                continue
            name = str(step.get("name") or "").strip()
            if not name:
                continue
            names[name] = names.get(name, 0) + float(step.get("distance") or 0)
    if not names:
        return None
    return max(names.items(), key=lambda kv: kv[1])[0]


def google_leg(origin: tuple[float, float], dest: tuple[float, float], key: str) -> dict[str, Any]:
    params = {
        "origins": f"{origin[0]},{origin[1]}",
        "destinations": f"{dest[0]},{dest[1]}",
        "departure_time": "now",
        "units": "imperial",
        "key": key,
    }
    url = "https://maps.googleapis.com/maps/api/distancematrix/json?" + urllib.parse.urlencode(params)
    payload = fetch_json(url)
    if not isinstance(payload, dict) or payload.get("status") != "OK":
        raise RuntimeError(str((payload or {}).get("status") or "google error"))
    el = (((payload.get("rows") or [{}])[0] or {}).get("elements") or [{}])[0] or {}
    if el.get("status") != "OK":
        raise RuntimeError(str(el.get("status") or "google element error"))
    typical = as_float((el.get("duration") or {}).get("value"))
    live = as_float((el.get("duration_in_traffic") or {}).get("value")) or typical
    distance = as_float((el.get("distance") or {}).get("value"))
    delay = None
    if typical is not None and live is not None:
        delay = max(0.0, round((live - typical) / 60.0, 1))
    return {
        "duration_s": live,
        "duration_min": fmt_minutes(live),
        "duration_typical_s": typical,
        "duration_typical_min": fmt_minutes(typical),
        "delay_min": delay,
        "distance_m": distance,
        "distance_mi": round((distance or 0) * 0.000621371, 1) if distance else None,
        "summary": None,
        "traffic": live is not None and typical is not None,
    }


def main() -> int:
    raw = sys.stdin.read().strip() or "{}"
    try:
        stdin_obj = json.loads(raw)
    except json.JSONDecodeError:
        print(json.dumps({"quality": "error", "error": "invalid stdin json", "data": {}}))
        return 0

    cfg = merge_settings(stdin_obj if isinstance(stdin_obj, dict) else {})
    olat = as_float(cfg.get("origin_latitude"))
    olon = as_float(cfg.get("origin_longitude"))
    dlat = as_float(cfg.get("destination_latitude"))
    dlon = as_float(cfg.get("destination_longitude"))
    if olat is None or olon is None or dlat is None or dlon is None:
        print(
            json.dumps(
                {
                    "quality": "error",
                    "error": "origin/destination lat/lon required",
                    "data": {"fetched_at": utc_now()},
                }
            )
        )
        return 0

    origin = (olat, olon)
    dest = (dlat, dlon)
    key = str(cfg.get("google_key") or "").strip()
    provider = str(cfg.get("provider") or "auto").lower()
    use_google = provider in ("auto", "google") and bool(key)
    if provider == "google" and not key:
        print(json.dumps({"quality": "error", "error": "COMMUTE_GOOGLE_KEY / GOOGLE_MAPS_API_KEY required", "data": {"fetched_at": utc_now()}}))
        return 0

    def one(a: tuple[float, float], b: tuple[float, float]) -> dict[str, Any]:
        if use_google:
            return google_leg(a, b, key)
        return osrm_leg(a, b)

    issues: list[str] = []
    outbound = None
    inbound = None
    with ThreadPoolExecutor(max_workers=2) as pool:
        out_f = pool.submit(one, origin, dest)
        in_f = pool.submit(one, dest, origin)
        try:
            outbound = out_f.result()
        except Exception as e:  # noqa: BLE001
            issues.append(f"to JSC: {e}")
        try:
            inbound = in_f.result()
        except Exception as e:  # noqa: BLE001
            issues.append(f"to Home: {e}")

    data = {
        "source": "google" if use_google else "osrm",
        "traffic": bool(use_google),
        "fetched_at": utc_now(),
        "origin_label": cfg.get("origin_label") or "Home",
        "destination_label": cfg.get("destination_label") or "Work",
        "origin": {"latitude": olat, "longitude": olon},
        "destination": {"latitude": dlat, "longitude": dlon},
        "outbound": outbound,
        "inbound": inbound,
    }
    if outbound and inbound:
        quality = "degraded" if issues else "ok"
        out: dict[str, Any] = {"quality": quality, "data": data}
        if issues:
            out["error"] = "; ".join(issues)
        print(json.dumps(out))
        return 0
    if outbound or inbound:
        print(json.dumps({"quality": "degraded", "error": "; ".join(issues) or "partial route", "data": data}))
        return 0
    print(json.dumps({"quality": "error", "error": "; ".join(issues) or "routing failed", "data": data}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
