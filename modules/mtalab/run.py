#!/usr/bin/env python3
"""InfoHub module: read MTA-Lab SQLite and emit a tablet snapshot.

No MTA API key required. The InfoHub agent pushes this payload to the InfoHub API.
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def load_local_config() -> dict[str, Any]:
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
    if not os.path.isfile(path):
        return {}
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data if isinstance(data, dict) else {}


def candidate_db_paths() -> list[str]:
    home = Path.home()
    return [
        str(home / "MTA-Lab" / "api" / "data" / "mta_lab.db"),
        str(home / "projects" / "MTA-Lab" / "api" / "data" / "mta_lab.db"),
        "/home/opc/MTA-Lab/api/data/mta_lab.db",
        "/opt/mta-lab/api/data/mta_lab.db",
        str(Path.cwd() / "data" / "mta_lab.db"),
    ]


def resolve_db_path(cfg: dict[str, Any]) -> str | None:
    explicit = (
        cfg.get("database_path")
        or os.environ.get("MTALAB_DATABASE_PATH")
        or os.environ.get("MTA_DATABASE_PATH")
        or ""
    )
    explicit = str(explicit).strip()
    if explicit:
        return explicit
    for p in candidate_db_paths():
        if os.path.isfile(p):
            return p
    return None


def merge_settings(stdin_obj: dict[str, Any]) -> dict[str, Any]:
    cfg: dict[str, Any] = {
        "database_path": "",
        "stale_source_hours": 24,
    }
    cfg.update(load_local_config())
    settings = stdin_obj.get("settings") or {}
    if isinstance(settings, dict):
        cfg.update({k: v for k, v in settings.items() if v is not None and v != ""})
    try:
        cfg["stale_source_hours"] = float(cfg.get("stale_source_hours") or 24)
    except (TypeError, ValueError):
        cfg["stale_source_hours"] = 24.0
    return cfg


def open_ro(path: str) -> sqlite3.Connection:
    uri = f"file:{path}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=5.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def table_exists(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=? LIMIT 1", (name,)
    ).fetchone()
    return row is not None


def as_bool(v: Any) -> bool:
    if isinstance(v, bool):
        return v
    try:
        return int(v) != 0
    except (TypeError, ValueError):
        return bool(v)


def equity_for_lane(conn: sqlite3.Connection, lane_id: int) -> float | None:
    snap = conn.execute(
        """
        SELECT total_equity_usd FROM portfolio_snapshots
        WHERE lane_id = ?
        ORDER BY id DESC LIMIT 1
        """,
        (lane_id,),
    ).fetchone()
    if snap and snap["total_equity_usd"] is not None:
        return float(snap["total_equity_usd"])

    cash_row = conn.execute(
        "SELECT cash_usd FROM simulated_cash WHERE lane_id = ?", (lane_id,)
    ).fetchone()
    cash = float(cash_row["cash_usd"]) if cash_row else 0.0
    quotes = {
        r["symbol"]: float(r["price_usd"])
        for r in conn.execute("SELECT symbol, price_usd FROM quote_cache")
        if r["price_usd"] is not None
    }
    position_value = 0.0
    for r in conn.execute(
        "SELECT symbol, quantity, avg_cost FROM simulated_positions WHERE lane_id = ?",
        (lane_id,),
    ):
        qty = float(r["quantity"] or 0)
        avg = float(r["avg_cost"] or 0)
        price = quotes.get(r["symbol"], avg)
        position_value += qty * price
    return cash + position_value


def collect(conn: sqlite3.Connection, stale_hours: float) -> dict[str, Any]:
    strategy = None
    if table_exists(conn, "strategies"):
        strategy = conn.execute(
            """
            SELECT mode, trading_enabled, kill_switch
            FROM strategies WHERE is_active = 1
            ORDER BY id DESC LIMIT 1
            """
        ).fetchone()

    lanes: list[dict[str, Any]] = []
    live_lane = None
    if table_exists(conn, "simulation_lanes"):
        for row in conn.execute(
            """
            SELECT id, name, strategy_version, plan_version, lane_role, status, initial_cash_usd
            FROM simulation_lanes
            WHERE status != 'archived'
            ORDER BY id
            LIMIT 12
            """
        ):
            lane = {
                "id": row["id"],
                "name": row["name"],
                "lane_role": row["lane_role"],
                "status": row["status"],
                "strategy_version": row["strategy_version"],
                "initial_cash_usd": row["initial_cash_usd"],
            }
            lanes.append(lane)
            if (
                live_lane is None
                and row["lane_role"] == "live"
                and row["status"] == "active"
            ):
                live_lane = lane

    equity_lane = int(live_lane["id"]) if live_lane else (lanes[0]["id"] if lanes else 1)
    equity = equity_for_lane(conn, int(equity_lane)) if table_exists(conn, "simulated_cash") or table_exists(conn, "portfolio_snapshots") else None

    last_run = None
    if table_exists(conn, "automation_runs"):
        last_run = conn.execute(
            "SELECT run_at, status, budget_exceeded FROM automation_runs ORDER BY id DESC LIMIT 1"
        ).fetchone()

    open_alerts = 0
    alert_titles: list[str] = []
    if table_exists(conn, "alerts"):
        open_alerts = int(
            conn.execute("SELECT COUNT(*) AS c FROM alerts WHERE status = 'open'").fetchone()["c"]
        )
        for row in conn.execute(
            """
            SELECT severity, title FROM alerts
            WHERE status = 'open'
            ORDER BY id DESC LIMIT 8
            """
        ):
            title = row["title"] or "alert"
            sev = row["severity"]
            alert_titles.append(f"{sev}: {title}" if sev else str(title))

    stale_sources: list[str] = []
    missing_sources: list[str] = []
    freshness_ready = None
    if table_exists(conn, "data_source_freshness"):
        cutoff = datetime.now(timezone.utc) - timedelta(hours=stale_hours)
        rows = list(conn.execute("SELECT source_key, last_updated_at FROM data_source_freshness"))
        if not rows:
            missing_sources = ["no_sources_recorded"]
            freshness_ready = False
        else:
            for row in rows:
                key = str(row["source_key"])
                raw = row["last_updated_at"]
                try:
                    ts = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
                    if ts.tzinfo is None:
                        ts = ts.replace(tzinfo=timezone.utc)
                    if ts < cutoff:
                        stale_sources.append(key)
                except (TypeError, ValueError):
                    stale_sources.append(key)
            freshness_ready = len(stale_sources) == 0

    kill = as_bool(strategy["kill_switch"]) if strategy else False
    trading = as_bool(strategy["trading_enabled"]) if strategy else False
    budget_ok = True
    if last_run and last_run["budget_exceeded"] is not None:
        budget_ok = not as_bool(last_run["budget_exceeded"])

    intervention_required = kill or open_alerts > 0 or not budget_ok
    triggers: list[str] = []
    if kill:
        triggers.append("kill_switch")
    if open_alerts:
        triggers.append(f"open_alerts:{open_alerts}")
    if not budget_ok:
        triggers.append("budget_exceeded")

    stats = {
        "total_runs": 0,
        "completed_runs": 0,
        "failed_runs": 0,
        "total_decisions": 0,
        "simulated_trades": 0,
        "live_trades": 0,
        "holds_and_skips": 0,
        "total_cursor_cost_usd": 0.0,
        "strategy_mode": strategy["mode"] if strategy else "unknown",
        "trading_enabled": trading,
    }
    if table_exists(conn, "automation_runs"):
        stats["total_runs"] = int(conn.execute("SELECT COUNT(*) AS c FROM automation_runs").fetchone()["c"])
        stats["completed_runs"] = int(
            conn.execute(
                "SELECT COUNT(*) AS c FROM automation_runs WHERE lower(status) = 'completed'"
            ).fetchone()["c"]
        )
        stats["failed_runs"] = int(
            conn.execute(
                "SELECT COUNT(*) AS c FROM automation_runs WHERE lower(status) = 'failed'"
            ).fetchone()["c"]
        )
    if table_exists(conn, "decisions"):
        stats["total_decisions"] = int(conn.execute("SELECT COUNT(*) AS c FROM decisions").fetchone()["c"])
        stats["simulated_trades"] = int(
            conn.execute(
                """
                SELECT COUNT(*) AS c FROM decisions
                WHERE lower(action) IN ('simulated_buy','simulated_sell','paper_buy','paper_sell')
                """
            ).fetchone()["c"]
        )
        stats["live_trades"] = int(
            conn.execute(
                """
                SELECT COUNT(*) AS c FROM decisions
                WHERE lower(action) IN ('buy','sell','place_buy','place_sell')
                """
            ).fetchone()["c"]
        )
        stats["holds_and_skips"] = int(
            conn.execute(
                """
                SELECT COUNT(*) AS c FROM decisions
                WHERE lower(action) IN ('hold','skip','no_action')
                """
            ).fetchone()["c"]
        )
    if table_exists(conn, "cursor_usage"):
        stats["total_cursor_cost_usd"] = float(
            conn.execute("SELECT COALESCE(SUM(cost_usd), 0) AS t FROM cursor_usage").fetchone()["t"]
        )

    return {
        "health": {"status": "ok", "service": "mta-lab-api", "database": "ok"},
        "mobile": {
            "strategy_mode": strategy["mode"] if strategy else "unknown",
            "trading_enabled": trading,
            "kill_switch": kill,
            "total_equity_usd": equity,
            "open_alerts": open_alerts,
            "last_run_at": last_run["run_at"] if last_run else None,
            "last_run_status": last_run["status"] if last_run else None,
            "preflight_ready": (not kill) and freshness_ready is not False,
            "budget_ok": budget_ok,
            "live_lane_id": live_lane["id"] if live_lane else None,
            "live_lane_name": live_lane["name"] if live_lane else None,
        },
        "stats": stats,
        "lanes": lanes,
        "freshness": {
            "ready_for_analysis": freshness_ready,
            "stale_sources": stale_sources[:8],
            "missing_sources": missing_sources[:8],
            "warnings": [],
        },
        "alerts": {"count": open_alerts, "titles": alert_titles},
        "intervention": {
            "intervention_required": intervention_required,
            "recommended_action": "review_alerts" if intervention_required else "none",
            "triggers": triggers,
        },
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
        "mobile": None,
        "stats": None,
        "lanes": None,
        "freshness": None,
        "alerts": None,
        "intervention": None,
    }

    if not db_path:
        print(
            json.dumps(
                {
                    "quality": "error",
                    "error": "database_path not set and no mta_lab.db found",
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
        snapshot = collect(conn, float(cfg["stale_source_hours"]))
        data.update(snapshot)
        quality = "ok"
        errors: list[str] = []
        mobile = data.get("mobile") or {}
        if mobile.get("kill_switch"):
            quality = "degraded"
            errors.append("kill_switch armed")
        if (mobile.get("open_alerts") or 0) > 0:
            quality = "degraded"
            errors.append("open alerts")
        out: dict[str, Any] = {"quality": quality, "data": data}
        if errors:
            out["error"] = "; ".join(errors[:6])
        print(json.dumps(out))
    except Exception as e:  # noqa: BLE001
        print(json.dumps({"quality": "error", "error": str(e), "data": data}))
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
