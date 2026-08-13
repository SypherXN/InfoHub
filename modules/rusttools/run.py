#!/usr/bin/env python3
"""InfoHub module: read RustTools SQLite and emit a status snapshot.

No RustTools API key required. Live Rust+/team websocket state is not in the DB;
this reports durable config and inventory. The InfoHub agent pushes to InfoHub API.
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse, unquote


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


def ts_iso(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        # drizzle often stores unix seconds
        try:
            return datetime.fromtimestamp(float(value), tz=timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
        except (OverflowError, OSError, ValueError):
            return str(value)
    return str(value)


def collect(conn: sqlite3.Connection) -> dict[str, Any]:
    active = None
    if table_exists(conn, "rust_servers"):
        active = conn.execute(
            """
            SELECT id, name, ip, port, is_active, map_parse_status, rust_map_size,
                   tracked_wipe_at, world_event_state_json
            FROM rust_servers
            WHERE is_active = 1
            ORDER BY updated_at DESC
            LIMIT 1
            """
        ).fetchone()
        if active is None:
            active = conn.execute(
                """
                SELECT id, name, ip, port, is_active, map_parse_status, rust_map_size,
                       tracked_wipe_at, world_event_state_json
                FROM rust_servers
                ORDER BY updated_at DESC
                LIMIT 1
                """
            ).fetchone()

    fcm_configured = False
    fcm_active_label = None
    if table_exists(conn, "fcm_credentials"):
        row = conn.execute(
            """
            SELECT label FROM fcm_credentials
            WHERE is_active = 1
            ORDER BY updated_at DESC LIMIT 1
            """
        ).fetchone()
        fcm_configured = row is not None or (
            conn.execute("SELECT COUNT(*) AS c FROM fcm_credentials").fetchone()["c"] > 0
        )
        if row:
            fcm_active_label = row["label"]

    user_count = 0
    entity_count = 0
    automation_enabled = 0
    if table_exists(conn, "users"):
        user_count = int(conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"])
    if table_exists(conn, "rust_entities"):
        entity_count = int(conn.execute("SELECT COUNT(*) AS c FROM rust_entities").fetchone()["c"])
    if table_exists(conn, "automation_rules"):
        automation_enabled = int(
            conn.execute("SELECT COUNT(*) AS c FROM automation_rules WHERE enabled = 1").fetchone()["c"]
        )

    recent_team: list[dict[str, Any]] = []
    if table_exists(conn, "team_connection_log"):
        for row in conn.execute(
            """
            SELECT name, event, occurred_at, created_at
            FROM team_connection_log
            ORDER BY occurred_at DESC LIMIT 8
            """
        ):
            recent_team.append(
                {
                    "name": row["name"],
                    "event": row["event"],
                    "at": ts_iso(row["occurred_at"] or row["created_at"]),
                }
            )

    world_events = None
    if active and active["world_event_state_json"]:
        try:
            world_events = json.loads(active["world_event_state_json"])
        except json.JSONDecodeError:
            world_events = None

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
            "fcm": {
                "listening": None,
                "configured": fcm_configured,
                "label": fcm_active_label,
                "daysRemaining": None,
                "warning": False,
                "expired": False,
            },
        },
        "server": (
            {
                "id": active["id"],
                "name": active["name"],
                "endpoint": f"{active['ip']}:{active['port']}",
                "map_parse_status": active["map_parse_status"],
                "map_size": active["rust_map_size"],
                "tracked_wipe_at": ts_iso(active["tracked_wipe_at"]),
            }
            if active
            else None
        ),
        "inventory": {
            "user_count": user_count,
            "entity_count": entity_count,
            "automation_enabled_count": automation_enabled,
        },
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
        "inventory": None,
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
        if not (data.get("health") or {}).get("fcm", {}).get("configured"):
            quality = "degraded"
            errors.append("fcm not configured")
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
