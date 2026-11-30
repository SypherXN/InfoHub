#!/usr/bin/env python3
"""InfoHub module: CyberPower UPS status over USB.

USB/serial units (CP1500AVRLCD3 and similar): run on the PC with the USB cable.
Reads live HID plus PowerPanel Personal SQLite. The UPS RJ45 jack is surge
pass-through, not a management port.

Optional: SNMP if a separate RMCARD is present (source=snmp + host).
Agent pushes results to the InfoHub API.
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from typing import Any

from powerpanel import read_snapshot, resolve_db_path
from snmp_client import snmp_get_many


# CPS-MIB under enterprises.3808
OIDS = {
    "model": "1.3.6.1.4.1.3808.1.1.1.1.1.1.0",
    "firmware": "1.3.6.1.4.1.3808.1.1.1.1.2.3.0",
    "serial": "1.3.6.1.4.1.3808.1.1.1.1.2.6.0",
    "battery_status": "1.3.6.1.4.1.3808.1.1.1.2.1.1.0",
    "battery_capacity": "1.3.6.1.4.1.3808.1.1.1.2.2.1.0",
    "battery_voltage_raw": "1.3.6.1.4.1.3808.1.1.1.2.2.2.0",
    "battery_temperature": "1.3.6.1.4.1.3808.1.1.1.2.2.3.0",
    "battery_runtime_ticks": "1.3.6.1.4.1.3808.1.1.1.2.2.4.0",
    "input_voltage_raw": "1.3.6.1.4.1.3808.1.1.1.3.2.1.0",
    "input_frequency_raw": "1.3.6.1.4.1.3808.1.1.1.3.2.4.0",
    "input_status": "1.3.6.1.4.1.3808.1.1.1.3.2.6.0",
    "output_status": "1.3.6.1.4.1.3808.1.1.1.4.1.1.0",
    "output_voltage_raw": "1.3.6.1.4.1.3808.1.1.1.4.2.1.0",
    "output_frequency_raw": "1.3.6.1.4.1.3808.1.1.1.4.2.2.0",
    "output_load": "1.3.6.1.4.1.3808.1.1.1.4.2.3.0",
    "output_current_raw": "1.3.6.1.4.1.3808.1.1.1.4.2.4.0",
    "output_watts": "1.3.6.1.4.1.3808.1.1.1.4.2.5.0",
}

OUTPUT_STATUS = {
    1: "unknown",
    2: "on_line",
    3: "on_battery",
    4: "on_boost",
    5: "sleeping",
    6: "on_bypass",
    7: "rebooting",
    8: "standby",
    9: "on_buck",
}

BATTERY_STATUS = {
    1: "unknown",
    2: "normal",
    3: "low",
    4: "not_present",
}

INPUT_STATUS = {
    1: "normal",
    2: "over_voltage",
    3: "under_voltage",
    4: "frequency_fail",
    5: "blackout",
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
        "host": os.environ.get("CYBERPOWER_HOST")
        or os.environ.get("UPS_HOST")
        or "",
        "port": int(os.environ.get("CYBERPOWER_PORT") or os.environ.get("UPS_PORT") or 161),
        "community": os.environ.get("CYBERPOWER_COMMUNITY")
        or os.environ.get("UPS_COMMUNITY")
        or "public",
        "snmp_version": os.environ.get("CYBERPOWER_SNMP_VERSION")
        or os.environ.get("UPS_SNMP_VERSION")
        or "2c",
        "timeout_seconds": float(os.environ.get("CYBERPOWER_TIMEOUT") or 3),
        "voltage_scale": float(os.environ.get("CYBERPOWER_VOLTAGE_SCALE") or 0.1),
        "source": os.environ.get("CYBERPOWER_SOURCE") or "powerpanel",
        "database_path": os.environ.get("CYBERPOWER_DATABASE_PATH")
        or os.environ.get("POWERPANEL_DATABASE_PATH")
        or "",
        "stale_seconds": float(os.environ.get("CYBERPOWER_STALE_SECONDS") or 90),
    }
    cfg.update(load_local_config())
    settings = stdin_obj.get("settings") or {}
    if isinstance(settings, dict):
        cfg.update({k: v for k, v in settings.items() if v is not None and v != ""})
    try:
        cfg["port"] = int(cfg.get("port") or 161)
    except (TypeError, ValueError):
        cfg["port"] = 161
    try:
        cfg["timeout_seconds"] = float(cfg.get("timeout_seconds") or 3)
    except (TypeError, ValueError):
        cfg["timeout_seconds"] = 3.0
    try:
        cfg["voltage_scale"] = float(cfg.get("voltage_scale") or 0.1)
    except (TypeError, ValueError):
        cfg["voltage_scale"] = 0.1
    try:
        cfg["stale_seconds"] = float(cfg.get("stale_seconds") or 90)
    except (TypeError, ValueError):
        cfg["stale_seconds"] = 90.0
    ver = str(cfg.get("snmp_version") or "2c").lower().replace("v", "")
    cfg["snmp_version"] = "1" if ver in {"1", "v1"} else "2c"
    src = str(cfg.get("source") or "powerpanel").strip().lower()
    if src in {"sqlite", "usb", "hid", "local"}:
        src = "powerpanel"
    if src in {"rmcard", "ethernet"}:
        src = "snmp"
    if src not in {"auto", "snmp", "powerpanel"}:
        src = "powerpanel"
    cfg["source"] = src
    return cfg


def resolve_source(cfg: dict[str, Any]) -> str:
    source = str(cfg.get("source") or "powerpanel").strip().lower()
    if source in {"snmp", "powerpanel"}:
        return source
    host = str(cfg.get("host") or "").strip()
    if host:
        return "snmp"
    path = resolve_db_path(cfg)
    if path and os.path.isfile(path):
        return "powerpanel"
    return ""


def as_number(v: Any) -> float | None:
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        try:
            return float(v.strip())
        except ValueError:
            return None
    return None


def scale_voltage(raw: Any, scale: float) -> float | None:
    n = as_number(raw)
    if n is None:
        return None
    # Some firmwares already return volts; values like 120 stay as-is, 1205 -> 120.5
    if scale and n >= 200:
        return round(n * scale, 1)
    if scale and 0 < n < 50 and scale == 0.1:
        # battery voltage in tenths (e.g. 136 -> 13.6)
        return round(n * scale, 1)
    if scale and n > 200:
        return round(n * scale, 1)
    # Heuristic: battery voltages often 100-200 raw tenths; line voltages 1000-1400 tenths
    if n > 500:
        return round(n * 0.1, 1)
    if 80 <= n <= 300:
        return round(n, 1)
    if 50 < n < 200:
        return round(n * 0.1, 1)
    return round(n * scale, 1) if scale else round(n, 1)


def runtime_seconds(ticks: Any) -> int | None:
    n = as_number(ticks)
    if n is None:
        return None
    # TimeTicks are usually hundredths of a second.
    secs = int(n / 100)
    # Some devices appear to report minutes already (small integers).
    if 0 < n <= 600 and n == int(n):
        # Ambiguous; prefer TimeTicks interpretation unless absurdly short for a UPS
        # Keep TimeTicks path as default.
        pass
    return secs


def main() -> int:
    raw = sys.stdin.read().strip() or "{}"
    try:
        stdin_obj = json.loads(raw)
    except json.JSONDecodeError:
        print(json.dumps({"quality": "error", "error": "invalid stdin json", "data": {}}))
        return 0

    cfg = merge_settings(stdin_obj if isinstance(stdin_obj, dict) else {})
    source = resolve_source(cfg)
    if source == "powerpanel":
        out = read_snapshot(cfg)
        out.setdefault("data", {})["fetched_at"] = utc_now()
        print(json.dumps(out))
        return 0

    host = str(cfg.get("host") or "").strip()
    data: dict[str, Any] = {
        "source": "snmp",
        "fetched_at": utc_now(),
        "host": host or None,
        "port": cfg["port"],
        "snmp_version": cfg["snmp_version"],
        "ident": None,
        "status": None,
        "battery": None,
        "input": None,
        "output": None,
    }

    if source != "snmp" or not host:
        print(
            json.dumps(
                {
                    "quality": "error",
                    "error": (
                        "set source=powerpanel on the PC with the UPS USB cable "
                        "(PowerPanel Personal + USB HID); SNMP host is only for an RMCARD"
                    ),
                    "data": data,
                }
            )
        )
        return 0

    version = 0 if cfg["snmp_version"] == "1" else 1
    try:
        values, errors = snmp_get_many(
            host,
            str(cfg.get("community") or "public"),
            OIDS,
            port=int(cfg["port"]),
            timeout=float(cfg["timeout_seconds"]),
            version=version,
        )
    except Exception as e:  # noqa: BLE001
        print(json.dumps({"quality": "error", "error": str(e), "data": data}))
        return 0

    if not values:
        print(
            json.dumps(
                {
                    "quality": "error",
                    "error": "no SNMP values returned; enable SNMPv1/v2c on the RMCARD and allow this host",
                    "data": {**data, "snmp_errors": errors},
                }
            )
        )
        return 0

    capacity = as_number(values.get("battery_capacity"))
    load = as_number(values.get("output_load"))
    watts = as_number(values.get("output_watts"))
    runtime_secs = runtime_seconds(values.get("battery_runtime_ticks"))
    out_status_code = int(as_number(values.get("output_status")) or 0)
    bat_status_code = int(as_number(values.get("battery_status")) or 0)
    in_status_code = int(as_number(values.get("input_status")) or 0)

    on_battery = out_status_code == 3 or in_status_code == 5
    on_line = out_status_code == 2

    data["ident"] = {
        "model": values.get("model"),
        "firmware": values.get("firmware"),
        "rated_va": None,
        "rated_watts": None,
        "power_rating": None,
    }
    data["status"] = {
        "output_code": out_status_code or None,
        "output": OUTPUT_STATUS.get(out_status_code, "unknown"),
        "battery_code": bat_status_code or None,
        "battery": BATTERY_STATUS.get(bat_status_code, "unknown"),
        "input_code": in_status_code or None,
        "input": INPUT_STATUS.get(in_status_code, "unknown"),
        "on_line": on_line,
        "on_battery": on_battery,
    }
    data["battery"] = {
        "capacity_percent": capacity,
        "voltage": scale_voltage(values.get("battery_voltage_raw"), 0.1),
        "temperature_c": as_number(values.get("battery_temperature")),
        "runtime_seconds": runtime_secs,
        "runtime_minutes": round(runtime_secs / 60, 1) if runtime_secs is not None else None,
    }
    data["input"] = {
        "voltage": scale_voltage(values.get("input_voltage_raw"), float(cfg["voltage_scale"])),
        "frequency_hz": None,
        "status": INPUT_STATUS.get(in_status_code, "unknown"),
    }
    freq_raw = as_number(values.get("input_frequency_raw"))
    if freq_raw is not None:
        data["input"]["frequency_hz"] = round(freq_raw * 0.1, 1) if freq_raw > 100 else freq_raw

    out_freq_raw = as_number(values.get("output_frequency_raw"))
    out_current_raw = as_number(values.get("output_current_raw"))
    data["output"] = {
        "voltage": scale_voltage(values.get("output_voltage_raw"), float(cfg["voltage_scale"])),
        "frequency_hz": (
            round(out_freq_raw * 0.1, 1) if out_freq_raw is not None and out_freq_raw > 100 else out_freq_raw
        ),
        "load_percent": load,
        "current_amps": round(out_current_raw * 0.1, 2) if out_current_raw is not None else None,
        "watts": watts,
        "status": OUTPUT_STATUS.get(out_status_code, "unknown"),
    }

    quality = "ok"
    err_msgs: list[str] = []
    if on_battery:
        quality = "degraded"
        err_msgs.append("on battery")
    if capacity is not None and capacity <= 20:
        quality = "degraded"
        err_msgs.append("low battery capacity")
    if bat_status_code == 3:
        quality = "degraded"
        err_msgs.append("battery low")
    # Missing core fields -> degraded
    core_missing = [k for k in ("battery_capacity", "output_status", "output_load") if k in errors]
    if core_missing:
        quality = "degraded" if values else "error"
        err_msgs.append("missing: " + ", ".join(core_missing))

    out: dict[str, Any] = {"quality": quality, "data": data}
    if err_msgs:
        out["error"] = "; ".join(err_msgs[:6])
    if errors and len(errors) > 3:
        data["snmp_error_count"] = len(errors)
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    # Allow running from module directory.
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    raise SystemExit(main())
