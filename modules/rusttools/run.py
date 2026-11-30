#!/usr/bin/env python3
"""InfoHub module: read RustTools SQLite and emit a status snapshot.

No RustTools API key required. Live Rust+/team websocket state is not in the DB;
this reports durable config and inventory. The InfoHub agent pushes to InfoHub API.
"""

from __future__ import annotations

import json
import math
import os
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse, unquote

# Match RustTools packages/shared/src/admin.ts
FCM_CREDENTIAL_LIFETIME_DAYS = 90
FCM_WARNING_DAYS_BEFORE = 14
TEAM_EVENT_LIMIT = 12
ALARM_LIMIT = 8
WORLD_EVENT_LIMIT = 8

WORLD_EVENT_LABELS = (
    ("cargoLastSpawnAt", "Cargo spawned"),
    ("cargoLastDespawnAt", "Cargo left"),
    ("heliLastSpawnAt", "Heli spawned"),
    ("heliLastDespawnAt", "Heli left"),
    ("heliLastDownAt", "Heli down"),
    ("chinookLastSpawnAt", "Chinook spawned"),
    ("chinookLastDespawnAt", "Chinook left"),
    ("vendorLastSpawnAt", "Vendor spawned"),
    ("bradleyLastSpawnAt", "Bradley spawned"),
    ("convoyLastSpawnAt", "Convoy spawned"),
    ("oilSmallLastTriggeredAt", "Small oil rig"),
    ("oilLargeLastTriggeredAt", "Large oil rig"),
)


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def load_local_config() -> dict[str, Any]:
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
    if not os.path.isfile(path):
        return {}
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data if isinstance(data, dict) else {}


def parse_database_url(raw: str) -> str:
    value = (raw or "").strip()
    if not value:
        return ""
    if value.startswith("file:"):
        # file:./data/rusttools.db or file:/abs/path
        rest = value[5:]
        if rest.startswith("//"):
            parsed = urlparse(value)
            return unquote(parsed.path)
        return rest
    return value


def candidate_db_paths() -> list[str]:
    home = Path.home()
    return [
        str(home / "RustTools" / "data" / "rusttools.db"),
        str(home / "projects" / "RustTools" / "data" / "rusttools.db"),
        "/app/data/rusttools.db",
        "/opt/rusttools/data/rusttools.db",
        str(Path.cwd() / "data" / "rusttools.db"),
    ]


def resolve_db_path(cfg: dict[str, Any]) -> str | None:
    raw = (
        cfg.get("database_path")
        or os.environ.get("RUSTTOOLS_DATABASE_PATH")
        or os.environ.get("DATABASE_URL")
        or ""
    )
    explicit = parse_database_url(str(raw).strip()) if str(raw).strip().startswith("file:") else str(raw).strip()
    if explicit.startswith("file:"):
        explicit = parse_database_url(explicit)
    if explicit:
        return explicit
    for p in candidate_db_paths():
        if os.path.isfile(p):
            return p
    return None


def merge_settings(stdin_obj: dict[str, Any]) -> dict[str, Any]:
    cfg: dict[str, Any] = {"database_path": ""}
    cfg.update(load_local_config())
    settings = stdin_obj.get("settings") or {}
    if isinstance(settings, dict):
        cfg.update({k: v for k, v in settings.items() if v is not None and v != ""})
    return cfg


def open_ro(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def table_exists(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=? LIMIT 1", (name,)
    ).fetchone()
    return row is not None


def unix_to_ms(value: Any) -> float | None:
    if value is None:
        return None
    try:
        n = float(value)
    except (TypeError, ValueError):
        return None
    if n <= 0:
        return None
    return n if n > 1e12 else n * 1000.0


def ts_iso(value: Any) -> str | None:
    ms = unix_to_ms(value)
    if ms is None:
        return str(value) if value not in (None, "") else None
    try:
        return datetime.fromtimestamp(ms / 1000.0, tz=timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    except (OverflowError, OSError, ValueError):
        return str(value)


def table_columns(conn: sqlite3.Connection, name: str) -> set[str]:
    if not table_exists(conn, name):
        return set()
    return {str(row[1]) for row in conn.execute(f"PRAGMA table_info({name})")}


def compute_fcm_status(
    registered_at: Any,
    *,
    now_ms: float,
    configured: bool = True,
) -> dict[str, Any]:
    """Same formula as RustTools computeFcmCredentialStatus (registered_at + 90d)."""
    registered_ms = unix_to_ms(registered_at)
    if registered_ms is None:
        return {
            "configured": configured,
            "listening": None,
            "registered_at": None,
            "expires_at": None,
            "days_remaining": None,
            "warning": True,
            "expired": False,
        }
    expires_ms = registered_ms + FCM_CREDENTIAL_LIFETIME_DAYS * 24 * 60 * 60 * 1000
    days_remaining = math.ceil((expires_ms - now_ms) / (24 * 60 * 60 * 1000))
    return {
        "configured": configured,
        "listening": None,
        "registered_at": ts_iso(registered_ms),
        "expires_at": ts_iso(expires_ms),
        "days_remaining": int(days_remaining),
        "warning": days_remaining <= FCM_WARNING_DAYS_BEFORE,
        "expired": days_remaining <= 0,
    }


def parse_settings(raw: Any) -> dict[str, Any]:
    if not raw:
        return {}
    if isinstance(raw, dict):
        return raw
    try:
        parsed = json.loads(str(raw))
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def summarize_world_events(raw: Any) -> list[dict[str, Any]]:
    if not raw:
        return []
    try:
        payload = json.loads(raw) if isinstance(raw, str) else raw
    except json.JSONDecodeError:
        return []
    if not isinstance(payload, dict):
        return []
    stats = payload.get("stats") if isinstance(payload.get("stats"), dict) else {}
    merged: dict[str, Any] = dict(stats)
    for key in ("oilSmallLastTriggeredAt", "oilLargeLastTriggeredAt"):
        if payload.get(key) is not None:
            merged[key] = payload[key]
    events: list[dict[str, Any]] = []
    for key, label in WORLD_EVENT_LABELS:
        at = ts_iso(merged.get(key))
        if not at:
            continue
        events.append({"label": label, "at": at})
    events.sort(key=lambda item: str(item.get("at") or ""), reverse=True)
    return events[:WORLD_EVENT_LIMIT]


def collect(conn: sqlite3.Connection, now_ms: float | None = None) -> dict[str, Any]:
    now_ms = float(now_ms if now_ms is not None else datetime.now(timezone.utc).timestamp() * 1000)
    server_cols = table_columns(conn, "rust_servers")
    servers: list[dict[str, Any]] = []
    active: dict[str, Any] | None = None
    if table_exists(conn, "rust_servers"):
        select_cols = ["id", "name", "ip", "port", "is_active", "updated_at"]
        for col in (
            "map_parse_status",
            "rust_map_size",
            "tracked_wipe_at",
            "world_event_state_json",
            "fcm_credential_id",
            "player_id",
        ):
            if col in server_cols:
                select_cols.append(col)
        for row in conn.execute(
            f"SELECT {', '.join(select_cols)} FROM rust_servers ORDER BY is_active DESC, updated_at DESC"
        ):
            item = {
                "id": row["id"],
                "name": row["name"],
                "endpoint": f"{row['ip']}:{row['port']}",
                "is_active": bool(row["is_active"]),
                "map_parse_status": row["map_parse_status"] if "map_parse_status" in row.keys() else None,
                "map_size": row["rust_map_size"] if "rust_map_size" in row.keys() else None,
                "tracked_wipe_at": ts_iso(row["tracked_wipe_at"] if "tracked_wipe_at" in row.keys() else None),
                "fcm_credential_id": row["fcm_credential_id"] if "fcm_credential_id" in row.keys() else None,
            }
            servers.append(item)
            if active is None and item["is_active"]:
                active = dict(row)
        if active is None and servers:
            active = dict(conn.execute(
                f"SELECT {', '.join(select_cols)} FROM rust_servers ORDER BY updated_at DESC LIMIT 1"
            ).fetchone() or {})

    fcm_rows: list[dict[str, Any]] = []
    fcm_active: dict[str, Any] | None = None
    if table_exists(conn, "fcm_credentials"):
        for row in conn.execute(
            """
            SELECT id, label, registered_at, is_active, created_at, updated_at
            FROM fcm_credentials
            ORDER BY is_active DESC, updated_at DESC
            """
        ):
            server_count = 0
            active_server_name = None
            if table_exists(conn, "rust_servers") and "fcm_credential_id" in server_cols:
                matches = [s for s in servers if s.get("fcm_credential_id") == row["id"]]
                server_count = len(matches)
                live = next((s for s in matches if s.get("is_active")), matches[0] if matches else None)
                active_server_name = live["name"] if live else None
            status = compute_fcm_status(row["registered_at"], now_ms=now_ms, configured=True)
            cred = {
                "id": row["id"],
                "label": row["label"],
                "is_active": bool(row["is_active"]),
                "server_count": server_count,
                "active_server_name": active_server_name,
                **status,
            }
            fcm_rows.append(cred)
            if fcm_active is None and cred["is_active"]:
                fcm_active = cred
        if fcm_active is None and fcm_rows:
            fcm_active = fcm_rows[0]

    fcm_health = (
        {
            "listening": None,
            "configured": True,
            "label": fcm_active.get("label"),
            "registered_at": fcm_active.get("registered_at"),
            "expires_at": fcm_active.get("expires_at"),
            "days_remaining": fcm_active.get("days_remaining"),
            "warning": bool(fcm_active.get("warning")),
            "expired": bool(fcm_active.get("expired")),
        }
        if fcm_active
        else {
            "listening": None,
            "configured": False,
            "label": None,
            "registered_at": None,
            "expires_at": None,
            "days_remaining": None,
            "warning": True,
            "expired": False,
        }
    )

    user_count = 0
    entity_count = 0
    automation_enabled = 0
    type_counts: dict[str, int] = {}
    if table_exists(conn, "users"):
        user_count = int(conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"])
    if table_exists(conn, "rust_entities"):
        entity_count = int(conn.execute("SELECT COUNT(*) AS c FROM rust_entities").fetchone()["c"])
        for row in conn.execute("SELECT entity_type, COUNT(*) AS c FROM rust_entities GROUP BY entity_type"):
            type_counts[str(row["entity_type"])] = int(row["c"])
    if table_exists(conn, "automation_rules"):
        automation_enabled = int(
            conn.execute("SELECT COUNT(*) AS c FROM automation_rules WHERE enabled = 1").fetchone()["c"]
        )

    server_id = active["id"] if active else None
    recent_alarms: list[dict[str, Any]] = []
    if table_exists(conn, "rust_entities"):
        params: list[Any] = ["smart_alarm"]
        where = "entity_type = ?"
        if server_id:
            where += " AND server_id = ?"
            params.append(server_id)
        for row in conn.execute(
            f"SELECT id, name, display_name, settings_json FROM rust_entities WHERE {where}",
            params,
        ):
            settings = parse_settings(row["settings_json"])
            alarm = settings.get("alarm") if isinstance(settings.get("alarm"), dict) else {}
            triggered = unix_to_ms(alarm.get("lastTriggeredAt"))
            recent_alarms.append(
                {
                    "id": row["id"],
                    "name": row["display_name"] or row["name"],
                    "last_triggered_at": ts_iso(triggered),
                    "last_triggered_ms": triggered,
                }
            )
        recent_alarms.sort(key=lambda item: item.get("last_triggered_ms") or 0, reverse=True)
        fired = [item for item in recent_alarms if item.get("last_triggered_at")]
        recent_alarms = (fired or recent_alarms)[:ALARM_LIMIT]
        for item in recent_alarms:
            item.pop("last_triggered_ms", None)

    recent_team: list[dict[str, Any]] = []
    if table_exists(conn, "team_connection_log"):
        params = []
        where = ""
        if server_id:
            where = " WHERE server_id = ?"
            params.append(server_id)
        for row in conn.execute(
            f"""
            SELECT name, event, occurred_at, created_at
            FROM team_connection_log
            {where}
            ORDER BY occurred_at DESC LIMIT ?
            """,
            (*params, TEAM_EVENT_LIMIT),
        ):
            event = str(row["event"] or "")
            kind = "joined" if event == "connected" else "left" if event == "disconnected" else event
            recent_team.append(
                {
                    "kind": kind,
                    "name": row["name"],
                    "event": event,
                    "at": ts_iso(row["occurred_at"] or row["created_at"]),
                    "grid": None,
                }
            )
    if table_exists(conn, "team_death_log"):
        params = []
        where = ""
        if server_id:
            where = " WHERE server_id = ?"
            params.append(server_id)
        for row in conn.execute(
            f"""
            SELECT name, death_time, grid
            FROM team_death_log
            {where}
            ORDER BY death_time DESC LIMIT ?
            """,
            (*params, TEAM_EVENT_LIMIT),
        ):
            recent_team.append(
                {
                    "kind": "died",
                    "name": row["name"],
                    "event": "death",
                    "at": ts_iso(row["death_time"]),
                    "grid": row["grid"],
                }
            )
    recent_team.sort(key=lambda item: str(item.get("at") or ""), reverse=True)
    recent_team = recent_team[:TEAM_EVENT_LIMIT]

    world_json = active["world_event_state_json"] if active and "world_event_state_json" in active.keys() else None
    world_events = summarize_world_events(world_json)

    return {
        "health": {
            "status": "ok",
            "database": "ok",
            "version": None,
            "uptime_seconds": None,
            "rustplus": {
                "connected": None,
                "reconnectPending": None,
                "activeServerId": active["id"] if active else None,
            },
            "fcm": fcm_health,
        },
        "server": (
            {
                "id": active["id"],
                "name": active["name"],
                "endpoint": f"{active['ip']}:{active['port']}",
                "map_parse_status": active["map_parse_status"] if "map_parse_status" in active.keys() else None,
                "map_size": active["rust_map_size"] if "rust_map_size" in active.keys() else None,
                "tracked_wipe_at": ts_iso(active["tracked_wipe_at"] if "tracked_wipe_at" in active.keys() else None),
            }
            if active
            else None
        ),
        "servers": [
            {k: v for k, v in s.items() if k != "fcm_credential_id"}
            for s in servers[:6]
        ],
        "fcm_credentials": fcm_rows,
        "inventory": {
            "user_count": user_count,
            "entity_count": entity_count,
            "automation_enabled_count": automation_enabled,
            "alarms_paired": type_counts.get("smart_alarm", 0),
            "switches_paired": type_counts.get("smart_switch", 0),
            "storage_monitors": type_counts.get("storage_monitor", 0),
        },
        "recent_alarms": recent_alarms,
        "recent_team_events": recent_team,
        "world_events": world_events,
        "team": None,
        "time": None,
        "deepsea": None,
    }


def main() -> int:
    raw = sys.stdin.read().strip() or "{}"
    try:
        stdin_obj = json.loads(raw)
    except json.JSONDecodeError:
        print(json.dumps({"quality": "error", "error": "invalid stdin json", "data": {}}))
        return 0

    cfg = merge_settings(stdin_obj if isinstance(stdin_obj, dict) else {})
    db_path = resolve_db_path(cfg)
    data: dict[str, Any] = {
        "source": "sqlite",
        "database_path": db_path,
        "fetched_at": utc_now(),
        "enrichment": "sqlite",
        "health": None,
        "server": None,
        "servers": None,
        "fcm_credentials": None,
        "inventory": None,
        "recent_alarms": None,
        "recent_team_events": None,
        "world_events": None,
        "team": None,
        "time": None,
        "deepsea": None,
    }

    if not db_path:
        print(
            json.dumps(
                {
                    "quality": "error",
                    "error": "database_path not set and no rusttools.db found",
                    "data": data,
                }
            )
        )
        return 0
    if not os.path.isfile(db_path):
        print(
            json.dumps(
                {
                    "quality": "error",
                    "error": f"database not found: {db_path}",
                    "data": data,
                }
            )
        )
        return 0

    try:
        conn = open_ro(db_path)
    except Exception as e:  # noqa: BLE001
        print(json.dumps({"quality": "error", "error": f"open db: {e}", "data": data}))
        return 0

    try:
        snapshot = collect(conn)
        data.update(snapshot)
        quality = "ok"
        errors: list[str] = []
        fcm = (data.get("health") or {}).get("fcm") or {}
        if not fcm.get("configured"):
            quality = "degraded"
            errors.append("fcm not configured")
        elif fcm.get("expired"):
            quality = "degraded"
            errors.append("fcm expired")
        elif fcm.get("warning"):
            quality = "degraded"
            errors.append("fcm expiring soon")
        if not data.get("server"):
            quality = "degraded"
            errors.append("no rust server configured")
        out: dict[str, Any] = {"quality": quality, "data": data}
        if errors:
            out["error"] = "; ".join(errors[:5])
        print(json.dumps(out))
    except Exception as e:  # noqa: BLE001
        print(json.dumps({"quality": "error", "error": str(e), "data": data}))
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
