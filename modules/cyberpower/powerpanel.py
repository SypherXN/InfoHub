"""Read CyberPower PowerPanel Personal SQLite (USB HID UPS on the local PC)."""

from __future__ import annotations

import os
import sqlite3
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from hid_ups import (
    BATTERY_STATUS,
    HARDWARE_STATUS,
    INPUT_CONDITION,
    OUTPUT_CONDITION,
    POWER_SOURCE,
    label,
    read_live,
)

# EventEnum.number values from PowerPanel Personal.
EVENT_ON_BATTERY = {0, 6, 8, 56}
EVENT_AVR_BOOST = {2}
EVENT_AVR_BUCK = {3}
EVENT_COMM_LOST = {80, 82, 84, 85, 86}
PROBLEM_GROUPS = {
    "power_outage": {0},
    "under_voltage": {8},
    "over_voltage": {6},
    "invert": {0, 6, 8},
    "boost": {2},
    "buck": {3},
    "regulation": {2, 3},
}
PROBLEM_PERIOD_DAYS = 7
EVENT_LIMIT = 15
EVENT_SCAN_LIMIT = 80
SERIES_POINTS = 72
SERIES_HOURS = 24
# Observed on utility: PowSour is 0 for every DeviceLog row.
POWSOUR_UTILITY = 0

DEFAULT_DB_PATHS = [
    r"C:\Program Files (x86)\CyberPower PowerPanel Personal\assets\PPPE_Db.db",
    r"C:\Program Files\CyberPower PowerPanel Personal\assets\PPPE_Db.db",
]


def candidate_db_paths() -> list[str]:
    return list(DEFAULT_DB_PATHS)


def resolve_db_path(cfg: dict[str, Any]) -> str | None:
    explicit = (
        cfg.get("database_path")
        or os.environ.get("CYBERPOWER_DATABASE_PATH")
        or os.environ.get("POWERPANEL_DATABASE_PATH")
        or ""
    )
    explicit = str(explicit).strip()
    if explicit:
        return explicit
    for p in candidate_db_paths():
        if os.path.isfile(p):
            return p
    return None


def sqlite_ro_uri(path: str) -> str:
    return Path(path).resolve().as_uri() + "?mode=ro"


def open_ro(path: str, *, timeout: float = 5.0) -> sqlite3.Connection:
    last_err: Exception | None = None
    uri = sqlite_ro_uri(path)
    for _ in range(5):
        try:
            conn = sqlite3.connect(uri, uri=True, timeout=timeout)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA busy_timeout=5000")
            return conn
        except sqlite3.OperationalError as e:
            last_err = e
            time.sleep(0.2)
    raise last_err or sqlite3.OperationalError("could not open PowerPanel database")


def table_exists(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=? LIMIT 1", (name,)
    ).fetchone()
    return row is not None


def as_number(v: Any) -> float | None:
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    if isinstance(v, str):
        try:
            return float(v.strip())
        except ValueError:
            return None
    return None


def as_int(v: Any) -> int | None:
    n = as_number(v)
    if n is None:
        return None
    return int(n)


def parse_local_time(raw: Any) -> datetime | None:
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    text = text.replace("T", " ", 1)
    for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(str(raw).replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def firmware_label(raw: Any) -> str | None:
    text = str(raw or "").strip()
    if not text:
        return None
    if text.lower() in {"none", "unknown", "n/a"}:
        return None
    return text


def format_duration(seconds: float | None) -> str:
    if seconds is None:
        return "None"
    total = int(round(float(seconds)))
    if total <= 0:
        return "None"
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    parts: list[str] = []
    if hours:
        parts.append(f"{hours}h")
    if minutes:
        parts.append(f"{minutes}m")
    if secs and not hours:
        parts.append(f"{secs}s")
    return " ".join(parts) if parts else "None"


def problem_bucket(count: int, seconds: float) -> dict[str, Any]:
    return {
        "count": count,
        "seconds": int(seconds) if count else 0,
        "times": "Never" if count == 0 else str(count),
        "duration": "None" if count == 0 else format_duration(seconds),
    }


def power_rating_label(rated_va: float | None, rated_watts: float | None) -> str | None:
    parts: list[str] = []
    if rated_va is not None:
        parts.append(f"{int(rated_va)} VA")
    if rated_watts is not None:
        parts.append(f"{int(rated_watts)} Watts")
    return " / ".join(parts) if parts else None


def collect_problems(conn: sqlite3.Connection, *, now: datetime, days: int = PROBLEM_PERIOD_DAYS) -> dict[str, Any]:
    empty = {
        "period_days": days,
        "power_outage": problem_bucket(0, 0),
        "under_voltage": problem_bucket(0, 0),
        "over_voltage": problem_bucket(0, 0),
        "invert": problem_bucket(0, 0),
        "boost": problem_bucket(0, 0),
        "buck": problem_bucket(0, 0),
        "regulation": problem_bucket(0, 0),
    }
    if not table_exists(conn, "EventLog"):
        return empty
    cutoff = (now - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
    rows = conn.execute(
        "SELECT EventId, COALESCE(Duration, 0) FROM EventLog WHERE CreateTime >= ?",
        (cutoff,),
    ).fetchall()
    counts = {key: 0 for key in PROBLEM_GROUPS}
    seconds = {key: 0.0 for key in PROBLEM_GROUPS}
    for row in rows:
        eid = as_int(row[0])
        dur = as_number(row[1]) or 0.0
        if eid is None:
            continue
        for key, ids in PROBLEM_GROUPS.items():
            if eid in ids:
                counts[key] += 1
                seconds[key] += dur
    out = {"period_days": days}
    for key in PROBLEM_GROUPS:
        out[key] = problem_bucket(counts[key], seconds[key])
    return out


def is_noisy_ups_event(event_id: int | None, text: str) -> bool:
    if event_id is not None and event_id in EVENT_COMM_LOST:
        return True
    return "communication with the ups" in (text or "").lower()


def collect_events(conn: sqlite3.Connection, *, limit: int = EVENT_LIMIT) -> list[dict[str, Any]]:
    if not table_exists(conn, "EventLog"):
        return []
    event_cols = {r[1] for r in conn.execute("PRAGMA table_info(EventLog)")}
    duration_expr = "COALESCE(e.Duration, 0)" if "Duration" in event_cols else "0"
    enum_cols: set[str] = set()
    if table_exists(conn, "EventEnum"):
        enum_cols = {r[1] for r in conn.execute("PRAGMA table_info(EventEnum)")}
    desc_sel = "n.description" if "description" in enum_cols else "NULL"
    status_sel = "n.status" if "status" in enum_cols else "NULL"
    join = "LEFT JOIN EventEnum n ON n.number = e.EventId" if enum_cols else ""
    order_sql = "e.CreateTime DESC"
    if "id" in event_cols:
        order_sql += ", e.id DESC"
    sql = f"""
        SELECT e.EventId, e.CreateTime, {duration_expr}, {desc_sel}, {status_sel}
        FROM EventLog e
        {join}
        ORDER BY {order_sql}
        LIMIT ?
    """
    rows = conn.execute(sql, (max(limit, EVENT_SCAN_LIMIT),)).fetchall()
    events: list[dict[str, Any]] = []
    for row in rows:
        eid = as_int(row[0])
        desc = str(row[3] or "").strip()
        status_code = as_int(row[4])
        if not desc:
            desc = f"Event {eid}" if eid is not None else "UPS event"
        if is_noisy_ups_event(eid, desc):
            continue
        tone = "info"
        if status_code is not None and status_code >= 2:
            tone = "error"
        elif status_code == 1:
            tone = "warn"
        events.append(
            {
                "id": eid,
                "at": str(row[1] or "")[:19],
                "duration_seconds": as_int(row[2]) or 0,
                "text": desc,
                "tone": tone,
            }
        )
        if len(events) >= limit:
            break
    return events


def collect_series(conn: sqlite3.Connection, *, now: datetime, hours: int = SERIES_HOURS, points: int = SERIES_POINTS) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {
        "battery_percent": [],
        "output_voltage": [],
        "runtime_minutes": [],
    }
    if not table_exists(conn, "DeviceLog"):
        return out
    cutoff = (now - timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M:%S")
    mapping = {
        "battery_percent": "BatCap",
        "output_voltage": "OutVolt",
        "runtime_minutes": "BatRun",
    }
    for key, col in mapping.items():
        rows = conn.execute(
            f"SELECT LocalTime, {col} FROM DeviceLog WHERE LocalTime >= ? AND {col} IS NOT NULL ORDER BY id",
            (cutoff,),
        ).fetchall()
        if not rows:
            continue
        step = max(1, len(rows) // points)
        series: list[dict[str, Any]] = []
        for i, row in enumerate(rows):
            if i % step != 0 and i != len(rows) - 1:
                continue
            stamp = parse_local_time(row[0])
            stamp_label = stamp.strftime("%m-%d %H:%M") if stamp else str(row[0])[:16]
            point: dict[str, Any] = {"t": stamp_label, "v": round(float(row[1]), 2)}
            if stamp is not None:
                point["ts"] = int(stamp.timestamp() * 1000)
            series.append(point)
        out[key] = series[-points:]
    return out


def event_description(conn: sqlite3.Connection, event_id: int | None) -> str | None:
    if event_id is None or not table_exists(conn, "EventEnum"):
        return None
    row = conn.execute(
        "SELECT description FROM EventEnum WHERE number=? LIMIT 1", (event_id,)
    ).fetchone()
    if not row:
        return None
    text = str(row[0] or "").strip()
    return text or None


def battery_replace_flag(conn: sqlite3.Connection) -> bool | None:
    if not table_exists(conn, "Configuration"):
        return None
    cols = {r[1] for r in conn.execute("PRAGMA table_info(Configuration)")}
    if "isBattNeedReplaced" not in cols:
        return None
    row = conn.execute("SELECT isBattNeedReplaced FROM Configuration LIMIT 1").fetchone()
    if not row:
        return None
    n = as_int(row[0])
    if n is None:
        return None
    return n == 1


def collect(conn: sqlite3.Connection, *, now: datetime | None = None, stale_seconds: float = 90) -> dict[str, Any]:
    now = now or datetime.now()
    data: dict[str, Any] = {
        "source": "powerpanel",
        "host": "USB / PowerPanel",
        "ident": None,
        "status": None,
        "battery": None,
        "input": None,
        "output": None,
    }

    if not table_exists(conn, "DeviceLog"):
        return {"quality": "error", "error": "PowerPanel DeviceLog table missing", "data": data}

    row = conn.execute("SELECT * FROM DeviceLog ORDER BY id DESC LIMIT 1").fetchone()
    if not row:
        return {"quality": "error", "error": "PowerPanel DeviceLog is empty", "data": data}

    keys = set(row.keys())
    local_time = parse_local_time(row["LocalTime"] if "LocalTime" in keys else None)
    age_seconds: float | None = None
    if local_time is not None:
        age_seconds = max(0.0, (now - local_time).total_seconds())
        data["logged_at"] = local_time.replace(microsecond=0).isoformat(sep=" ")
        data["log_age_seconds"] = int(age_seconds)

    model = str(row["Model"] if "Model" in keys and row["Model"] else "").strip() or None
    firmware = firmware_label(row["FV"] if "FV" in keys else None) or firmware_label(
        row["rFV"] if "rFV" in keys else None
    )
    rated_va = as_number(row["RatPow"] if "RatPow" in keys else None)
    rated_watts = as_number(row["LP"] if "LP" in keys else None)
    if rated_watts is not None and rated_watts > 2000:
        rated_watts = None
    data["ident"] = {
        "model": model,
        "firmware": firmware,
        "rated_va": rated_va,
        "rated_watts": rated_watts,
        "power_rating": power_rating_label(rated_va, rated_watts),
    }

    event_id = as_int(row["Event"] if "Event" in keys else None)
    pow_sour = as_int(row["PowSour"] if "PowSour" in keys else None)
    ups_state = as_int(row["upsState"] if "upsState" in keys else None)
    bat_sta = as_int(row["BatSta"] if "BatSta" in keys else None)

    on_battery = False
    if pow_sour is not None and pow_sour != POWSOUR_UTILITY:
        on_battery = True
    if event_id in EVENT_ON_BATTERY:
        on_battery = True
    on_line = not on_battery

    output_label = "on_line"
    if on_battery:
        output_label = "on_battery"
    elif event_id in EVENT_AVR_BOOST:
        output_label = "on_boost"
    elif event_id in EVENT_AVR_BUCK:
        output_label = "on_buck"

    event_text = event_description(conn, event_id)
    input_label = "normal"
    if on_battery:
        input_label = "blackout"
    battery_label = "normal"
    if bat_sta == 3:
        battery_label = "low"
    capacity = as_number(row["BatCap"] if "BatCap" in keys else None)
    if capacity is not None and capacity <= 20:
        battery_label = "low"

    data["status"] = {
        "output": output_label,
        "battery": battery_label,
        "input": input_label,
        "on_line": on_line,
        "on_battery": on_battery,
        "power_source": pow_sour,
        "power_source_label": "AC Utility Power" if on_line else "Battery Power",
        "input_condition": "Normal" if on_line else "Blackout",
        "output_condition": "Normal",
        "battery_detail": "Low" if battery_label == "low" else ("Fully Charged" if (capacity or 0) >= 100 and on_line else "Normal"),
        "hardware": "Normal",
        "ups_state": ups_state,
        "event_id": event_id,
        "event": event_text,
    }

    runtime_min = as_number(row["BatRun"] if "BatRun" in keys else None)
    runtime_secs = int(round(runtime_min * 60)) if runtime_min is not None else None
    data["battery"] = {
        "capacity_percent": capacity,
        "voltage": as_number(row["BatVolt"] if "BatVolt" in keys else None),
        "temperature_c": as_number(row["SysTemp"] if "SysTemp" in keys else None)
        or as_number(row["EnvTemp"] if "EnvTemp" in keys else None),
        "runtime_seconds": runtime_secs,
        "runtime_minutes": round(runtime_min, 1) if runtime_min is not None else None,
        "replace_recommended": battery_replace_flag(conn),
    }
    data["input"] = {
        "voltage": as_number(row["InVolt"] if "InVolt" in keys else None),
        "frequency_hz": as_number(row["InFreq"] if "InFreq" in keys else None),
        "status": input_label,
    }
    load = as_number(row["DevLoad"] if "DevLoad" in keys else None)
    data["output"] = {
        "voltage": as_number(row["OutVolt"] if "OutVolt" in keys else None),
        "frequency_hz": as_number(row["OutFreq"] if "OutFreq" in keys else None),
        "load_percent": load,
        "current_amps": as_number(row["OutCur"] if "OutCur" in keys else None),
        "watts": None,
        "status": output_label,
        "rated_va": rated_va,
        "rated_watts": rated_watts,
    }
    data["problems"] = collect_problems(conn, now=now)
    data["events"] = collect_events(conn)
    data["series"] = collect_series(conn, now=now)

    stale = local_time is None or age_seconds is None or age_seconds > float(stale_seconds)
    err_msgs: list[str] = []
    quality = "ok"
    if stale:
        quality = "error"
        age = f"{int(age_seconds)}s ago" if age_seconds is not None else "unknown age"
        err_msgs.append(f"PowerPanel not updating ({age}; USB unplugged?)")
    if on_battery:
        if quality == "ok":
            quality = "degraded"
        err_msgs.append("on battery")
    if capacity is not None and capacity <= 20:
        if quality == "ok":
            quality = "degraded"
        err_msgs.append("low battery capacity")
    if data["battery"].get("replace_recommended"):
        if quality == "ok":
            quality = "degraded"
        err_msgs.append("battery replacement recommended")

    out: dict[str, Any] = {"quality": quality, "data": data}
    if err_msgs:
        out["error"] = "; ".join(err_msgs[:6])
    return out


def apply_hid(result: dict[str, Any], hid: dict[str, Any] | None) -> dict[str, Any]:
    data = result.setdefault("data", {})
    data["hid"] = bool(hid)
    if not hid:
        return result

    ident = data.setdefault("ident", {})
    status = data.setdefault("status", {})
    battery = data.setdefault("battery", {})
    inp = data.setdefault("input", {})
    output = data.setdefault("output", {})

    if hid.get("rated_va") is not None:
        ident["rated_va"] = hid["rated_va"]
        output["rated_va"] = hid["rated_va"]
    if hid.get("rated_watts") is not None:
        ident["rated_watts"] = hid["rated_watts"]
        output["rated_watts"] = hid["rated_watts"]
    ident["power_rating"] = power_rating_label(ident.get("rated_va"), ident.get("rated_watts"))
    if hid.get("capacity_percent") is not None:
        battery["capacity_percent"] = hid["capacity_percent"]
    if hid.get("runtime_seconds") is not None:
        battery["runtime_seconds"] = hid["runtime_seconds"]
        battery["runtime_minutes"] = hid.get("runtime_minutes")
        if battery["runtime_minutes"] is None:
            battery["runtime_minutes"] = round(hid["runtime_seconds"] / 60.0, 1)
    if hid.get("battery_voltage") is not None:
        battery["voltage"] = hid["battery_voltage"]
    if hid.get("need_replacement"):
        battery["replace_recommended"] = True
    if hid.get("load_percent") is not None:
        output["load_percent"] = hid["load_percent"]
    if hid.get("watts") is not None:
        output["watts"] = hid["watts"]
    if hid.get("apparent_power") is not None:
        output["apparent_va"] = hid["apparent_power"]
    if hid.get("output_voltage") is not None:
        output["voltage"] = hid["output_voltage"]
    if hid.get("input_voltage") is not None:
        inp["voltage"] = hid["input_voltage"]

    on_battery = bool(hid.get("discharging")) or hid.get("ac_present") is False
    if hid.get("power_source_code") == 2:
        on_battery = True
    on_line = not on_battery
    status["on_battery"] = on_battery
    status["on_line"] = on_line
    status["output"] = "on_battery" if on_battery else "on_line"
    status["input"] = "blackout" if on_battery else "normal"
    status["power_source_label"] = label(
        POWER_SOURCE,
        hid.get("power_source_code"),
        "Battery Power" if on_battery else "AC Utility Power",
    )
    status["input_condition"] = label(
        INPUT_CONDITION,
        hid.get("input_condition_code"),
        "Blackout" if on_battery else "Normal",
    )
    status["output_condition"] = label(OUTPUT_CONDITION, hid.get("output_condition_code"), "Normal")
    if hid.get("fully_charged") or (on_line and (battery.get("capacity_percent") or 0) >= 100):
        battery_detail = "Fully Charged"
    elif hid.get("charging"):
        battery_detail = "Charging"
    elif on_battery:
        battery_detail = "Discharging"
    else:
        battery_detail = label(BATTERY_STATUS, hid.get("battery_status_code"), "Normal")
    status["battery_detail"] = battery_detail
    status["battery"] = "low" if (battery.get("capacity_percent") or 100) <= 20 else "normal"
    status["hardware"] = label(HARDWARE_STATUS, hid.get("hardware_status_code"), "Normal")
    inp["status"] = status["input_condition"]
    output["status"] = status["output_condition"]

    err_msgs: list[str] = []
    quality = "ok"
    if on_battery:
        quality = "degraded"
        err_msgs.append("on battery")
    cap = battery.get("capacity_percent")
    if cap is not None and cap <= 20:
        quality = "degraded"
        err_msgs.append("low battery capacity")
    if battery.get("replace_recommended"):
        quality = "degraded"
        err_msgs.append("battery replacement recommended")
    result["quality"] = quality
    if err_msgs:
        result["error"] = "; ".join(err_msgs[:6])
    elif "USB unplugged" in str(result.get("error") or ""):
        result.pop("error", None)
    return result


def read_snapshot(cfg: dict[str, Any], *, now: datetime | None = None) -> dict[str, Any]:
    path = resolve_db_path(cfg)
    data: dict[str, Any] = {
        "source": "powerpanel",
        "host": "USB / PowerPanel",
        "ident": None,
        "status": None,
        "battery": None,
        "input": None,
        "output": None,
    }
    if not path:
        return {
            "quality": "error",
            "error": "PowerPanel database not found (install PowerPanel Personal on the PC with the USB cable)",
            "data": data,
        }
    if not os.path.isfile(path):
        return {
            "quality": "error",
            "error": "PowerPanel database path does not exist",
            "data": {**data, "database_path": os.path.basename(path)},
        }
    try:
        stale_seconds = float(cfg.get("stale_seconds") or 90)
    except (TypeError, ValueError):
        stale_seconds = 90.0
    try:
        conn = open_ro(path)
    except Exception as e:  # noqa: BLE001
        return {"quality": "error", "error": f"PowerPanel database unreadable: {e}", "data": data}
    try:
        out = collect(conn, now=now, stale_seconds=stale_seconds)
        out.setdefault("data", data)["database"] = "PPPE_Db.db"
        hid_enabled = str(cfg.get("read_hid") if cfg.get("read_hid") is not None else "true").lower() not in {
            "0",
            "false",
            "no",
        }
        hid = read_live() if hid_enabled else None
        return apply_hid(out, hid)
    finally:
        conn.close()
