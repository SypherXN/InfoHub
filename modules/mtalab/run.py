#!/usr/bin/env python3
"""InfoHub module: read MTA-Lab SQLite and emit a tablet snapshot.

No MTA API key required. The InfoHub agent pushes this payload to the InfoHub API.
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
from datetime import date, datetime, timezone, timedelta
from pathlib import Path
from typing import Any

from backup_status import degrade_for_backup, inspect_backups, resolve_backup_dir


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
        "backup_dir": "",
        "backup_max_age_hours": 36,
    }
    cfg.update(load_local_config())
    settings = stdin_obj.get("settings") or {}
    if isinstance(settings, dict):
        cfg.update({k: v for k, v in settings.items() if v is not None and v != ""})
    try:
        cfg["stale_source_hours"] = float(cfg.get("stale_source_hours") or 24)
    except (TypeError, ValueError):
        cfg["stale_source_hours"] = 24.0
    try:
        cfg["backup_max_age_hours"] = float(cfg.get("backup_max_age_hours") or 36)
    except (TypeError, ValueError):
        cfg["backup_max_age_hours"] = 36.0
    return cfg


def collect_backup(cfg: dict[str, Any]) -> dict[str, Any]:
    directory = resolve_backup_dir(
        str(cfg.get("backup_dir") or os.environ.get("MTA_BACKUP_DIR") or os.environ.get("MTALAB_BACKUP_DIR") or ""),
        ["/opt/infohub/mtalab-data/backups", "/home/ubuntu/MTA-Lab/api/data/backups"],
    )
    return inspect_backups(directory, ["mta_lab_*.db"], float(cfg["backup_max_age_hours"]))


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


DEFAULT_BENCHMARK = "SPY"
BENCHMARK_NAMES = {
    "SPY": "S&P 500 (SPY)",
    "QQQ": "Nasdaq-100 (QQQ)",
    "DIA": "Dow Jones (DIA)",
}
LANE_ROLE_ORDER = {"live": 0, "shadow": 1, "research": 2}
LANE_LIMIT = 24
CURVE_POINTS = 24
EQUITY_LIMIT = 16
OPTION_LIMIT = 16
OPTION_MULTIPLIER = 100
OPTION_QUOTE_PREFIX = "OPT:"


def pct_change(start: float | None, end: float | None) -> float | None:
    if start is None or end is None or start == 0:
        return None
    return round((end / start - 1.0) * 100.0, 4)


def usd_change(start: float | None, end: float | None) -> float | None:
    if start is None or end is None:
        return None
    return round(end - start, 2)


def snapshot_equity(conn: sqlite3.Connection, lane_id: int, *, newest: bool) -> tuple[str, float] | None:
    if not table_exists(conn, "portfolio_snapshots"):
        return None
    order = "DESC" if newest else "ASC"
    row = conn.execute(
        f"""
        SELECT snapshot_at, total_equity_usd FROM portfolio_snapshots
        WHERE lane_id = ?
        ORDER BY snapshot_at {order}, id {order}
        LIMIT 1
        """,
        (lane_id,),
    ).fetchone()
    if row is None or row["total_equity_usd"] is None:
        return None
    return str(row["snapshot_at"]), float(row["total_equity_usd"])


def snapshot_before(conn: sqlite3.Connection, lane_id: int, at: str) -> tuple[str, float] | None:
    if not table_exists(conn, "portfolio_snapshots"):
        return None
    row = conn.execute(
        """
        SELECT snapshot_at, total_equity_usd FROM portfolio_snapshots
        WHERE lane_id = ? AND datetime(snapshot_at) < datetime(?)
        ORDER BY snapshot_at DESC, id DESC
        LIMIT 1
        """,
        (lane_id, at),
    ).fetchone()
    if row is None or row["total_equity_usd"] is None:
        return None
    return str(row["snapshot_at"]), float(row["total_equity_usd"])


def price_as_of(conn: sqlite3.Connection, symbol: str, at: str | None) -> float | None:
    """Latest quote_history price at or before `at`, matching MTA-Lab get_price_as_of."""
    symbol = symbol.upper().strip()
    if table_exists(conn, "quote_history") and at:
        row = conn.execute(
            """
            SELECT price_usd FROM quote_history
            WHERE symbol = ? AND datetime(observed_at) <= datetime(?)
            ORDER BY datetime(observed_at) DESC
            LIMIT 1
            """,
            (symbol, at),
        ).fetchone()
        if row is not None:
            return float(row["price_usd"])
        fallback = conn.execute(
            """
            SELECT price_usd FROM quote_history
            WHERE symbol = ?
            ORDER BY datetime(observed_at) ASC
            LIMIT 1
            """,
            (symbol,),
        ).fetchone()
        if fallback is not None:
            return float(fallback["price_usd"])
    if table_exists(conn, "quote_cache"):
        cache = conn.execute(
            "SELECT price_usd FROM quote_cache WHERE symbol = ?", (symbol,)
        ).fetchone()
        if cache is not None:
            return float(cache["price_usd"])
    return None


def window_vs_market(
    conn: sqlite3.Connection,
    *,
    start_equity: float | None,
    end_equity: float | None,
    start_at: str | None,
    end_at: str | None,
    benchmark: str,
) -> dict[str, float | None]:
    lane_pct = pct_change(start_equity, end_equity)
    market_pct = None
    if start_at and end_at:
        market_pct = pct_change(
            price_as_of(conn, benchmark, start_at),
            price_as_of(conn, benchmark, end_at),
        )
    excess = None
    if lane_pct is not None and market_pct is not None:
        excess = round(lane_pct - market_pct, 4)
    return {
        "usd": usd_change(start_equity, end_equity),
        "pct": lane_pct,
        "market_pct": market_pct,
        "excess_pct": excess,
    }


def quote_map(conn: sqlite3.Connection) -> dict[str, float]:
    if not table_exists(conn, "quote_cache"):
        return {}
    return {
        str(r["symbol"]).upper(): float(r["price_usd"])
        for r in conn.execute("SELECT symbol, price_usd FROM quote_cache")
        if r["price_usd"] is not None
    }


def mark_position(
    symbol: str, quantity: float, avg_cost: float, quotes: dict[str, float]
) -> tuple[float, float | None, float, float | None]:
    """Match MTA-Lab mark_position_with_quotes."""
    cost_basis = quantity * avg_cost
    last_price = quotes.get(symbol.upper())
    if last_price is not None and last_price > 0:
        market_value = quantity * last_price
        return market_value, last_price, cost_basis, round(market_value - cost_basis, 4)
    return cost_basis, None, cost_basis, None


def format_strike(strike: float) -> str:
    text = f"{float(strike):.8f}".rstrip("0").rstrip(".")
    return text or "0"


def option_quote_key(underlying: str, expiry: str, strike: float, right: str) -> str:
    letter = "C" if str(right).lower() == "call" else "P"
    return f"{OPTION_QUOTE_PREFIX}{underlying.upper()}:{expiry}:{format_strike(strike)}:{letter}"


def option_display_symbol(underlying: str, expiry: str, strike: float, right: str) -> str:
    letter = "C" if str(right).lower() == "call" else "P"
    return f"{underlying.upper()} {expiry} {format_strike(strike)}{letter}"


def option_collateral_usd(strike: float, contracts: float) -> float:
    return float(strike) * OPTION_MULTIPLIER * float(contracts)


def intrinsic_premium(right: str, strike: float, spot: float | None) -> float | None:
    if spot is None or spot <= 0:
        return None
    if str(right).lower() == "call":
        return max(0.0, spot - strike)
    return max(0.0, strike - spot)


def mark_option_premium(
    row: sqlite3.Row,
    quotes: dict[str, float],
    today: date,
) -> float:
    """Match MTA-Lab _mark_premium: OPT: quote, then intrinsic if expired, then last_mark."""
    underlying = str(row["underlying"])
    right = str(row["option_right"])
    strike = float(row["strike"])
    expiry = str(row["expiry"])
    key = option_quote_key(underlying, expiry, strike, right)
    display = option_display_symbol(underlying, expiry, strike, right)
    for candidate in (key, display.upper(), display):
        price = quotes.get(candidate.upper())
        if price is not None and price >= 0:
            return float(price)
    try:
        exp = date.fromisoformat(expiry)
    except ValueError:
        exp = None
    if exp is not None and exp < today:
        intrinsic = intrinsic_premium(right, strike, quotes.get(underlying.upper()))
        if intrinsic is not None:
            return intrinsic
    last_mark = row["last_mark"] if row["last_mark"] is not None else None
    if last_mark is not None and last_mark >= 0:
        return float(last_mark)
    return float(row["avg_premium"] or 0)


def reserved_cash_usd(conn: sqlite3.Connection, lane_id: int) -> float:
    if not table_exists(conn, "simulated_option_positions"):
        return 0.0
    row = conn.execute(
        """
        SELECT COALESCE(SUM(strike * ? * contracts), 0) AS reserved
        FROM simulated_option_positions
        WHERE lane_id = ? AND side = 'short' AND option_right = 'put'
        """,
        (OPTION_MULTIPLIER, lane_id),
    ).fetchone()
    return float(row["reserved"] if row else 0.0)


def downsample(items: list, max_points: int) -> list:
    n = len(items)
    if n <= max_points or max_points < 2:
        return items
    indexes = sorted({round(i * (n - 1) / (max_points - 1)) for i in range(max_points)})
    return [items[i] for i in indexes]


def lane_book(
    conn: sqlite3.Connection,
    lane_id: int,
    quotes: dict[str, float],
    today: date | None = None,
) -> dict[str, Any]:
    today = today or datetime.now(timezone.utc).date()
    cash = None
    if table_exists(conn, "simulated_cash"):
        row = conn.execute(
            "SELECT cash_usd FROM simulated_cash WHERE lane_id = ?", (lane_id,)
        ).fetchone()
        cash = float(row["cash_usd"]) if row else 0.0
    positions: list[dict[str, Any]] = []
    unrealized = 0.0
    has_mark = False
    if table_exists(conn, "simulated_positions"):
        for row in conn.execute(
            """
            SELECT symbol, quantity, avg_cost FROM simulated_positions
            WHERE lane_id = ?
            ORDER BY symbol
            LIMIT ?
            """,
            (lane_id, EQUITY_LIMIT),
        ):
            qty = float(row["quantity"] or 0)
            avg = float(row["avg_cost"] or 0)
            symbol = str(row["symbol"])
            market_value, last_price, cost_basis, pnl = mark_position(symbol, qty, avg, quotes)
            if pnl is not None:
                has_mark = True
                unrealized += pnl
            positions.append(
                {
                    "symbol": symbol,
                    "quantity": round(qty, 4),
                    "avg_cost": round(avg, 4),
                    "last_price": round(last_price, 4) if last_price is not None else None,
                    "market_value": round(market_value, 2),
                    "cost_basis": round(cost_basis, 2),
                    "unrealized_pnl": round(pnl, 2) if pnl is not None else None,
                    "asset_class": "equity",
                    "underlying": symbol,
                }
            )
    if table_exists(conn, "simulated_option_positions"):
        for row in conn.execute(
            """
            SELECT underlying, option_right, strike, expiry, side, contracts, avg_premium, last_mark
            FROM simulated_option_positions
            WHERE lane_id = ?
            ORDER BY underlying, expiry, strike, option_right, side
            LIMIT ?
            """,
            (lane_id, OPTION_LIMIT),
        ):
            underlying = str(row["underlying"])
            right = str(row["option_right"])
            strike = float(row["strike"])
            expiry = str(row["expiry"])
            side = str(row["side"])
            contracts = float(row["contracts"] or 0)
            avg = float(row["avg_premium"] or 0)
            mark = mark_option_premium(row, quotes, today)
            signed = contracts if side == "long" else -contracts
            market_value = mark * OPTION_MULTIPLIER * signed
            cost_basis = avg * OPTION_MULTIPLIER * signed
            pnl = market_value - cost_basis
            has_mark = True
            unrealized += pnl
            reserved = (
                option_collateral_usd(strike, contracts)
                if side == "short" and right == "put"
                else None
            )
            positions.append(
                {
                    "symbol": option_display_symbol(underlying, expiry, strike, right),
                    "quantity": round(signed, 4),
                    "avg_cost": round(avg, 4),
                    "last_price": round(mark, 4),
                    "market_value": round(market_value, 2),
                    "cost_basis": round(cost_basis, 2),
                    "unrealized_pnl": round(pnl, 2),
                    "asset_class": "option",
                    "option_right": right,
                    "strike": round(strike, 4),
                    "expiry": expiry,
                    "side": side,
                    "contracts": round(contracts, 4),
                    "multiplier": OPTION_MULTIPLIER,
                    "reserved_usd": round(reserved, 2) if reserved is not None else None,
                    "underlying": underlying,
                }
            )
    positions.sort(key=lambda p: float(p.get("market_value") or 0), reverse=True)
    reserved = reserved_cash_usd(conn, lane_id)
    equity_mv = sum(
        float(p.get("market_value") or 0) for p in positions if p.get("asset_class") != "option"
    )
    options_mv = sum(
        float(p.get("market_value") or 0) for p in positions if p.get("asset_class") == "option"
    )
    available = None if cash is None else round(cash - reserved, 2)
    return {
        "cash_usd": cash,
        "reserved_usd": round(reserved, 2),
        "available_cash_usd": available,
        "equity_mv_usd": round(equity_mv, 2),
        "options_mv_usd": round(options_mv, 2),
        "unrealized_pnl_usd": round(unrealized, 2) if has_mark else None,
        "positions": positions,
    }


def lane_curve(
    conn: sqlite3.Connection,
    lane_id: int,
    benchmark: str,
    max_points: int = CURVE_POINTS,
) -> list[dict[str, Any]]:
    """Downsampled equity vs buy-and-hold SPY, same window math as MTA-Lab vs-market."""
    if not table_exists(conn, "portfolio_snapshots"):
        return []
    rows = list(
        conn.execute(
            """
            SELECT snapshot_at, total_equity_usd FROM portfolio_snapshots
            WHERE lane_id = ?
            ORDER BY snapshot_at ASC, id ASC
            LIMIT 400
            """,
            (lane_id,),
        )
    )
    sampled = downsample(rows, max_points)
    if not sampled:
        return []
    first_eq = float(sampled[0]["total_equity_usd"])
    first_at = sampled[0]["snapshot_at"]
    first_mkt = price_as_of(conn, benchmark, first_at)
    points: list[dict[str, Any]] = []
    for row in sampled:
        equity = float(row["total_equity_usd"])
        at = str(row["snapshot_at"])
        points.append(
            {
                "at": at,
                "equity_usd": round(equity, 2),
                "lane_return_pct": pct_change(first_eq, equity),
                "market_return_pct": pct_change(first_mkt, price_as_of(conn, benchmark, at)),
            }
        )
    return points


def marked_equity(conn: sqlite3.Connection, lane_id: int) -> float | None:
    """Cash + equity + option lots marked to quote_cache — MTA-Lab get_simulated_portfolio."""
    has_cash = table_exists(conn, "simulated_cash")
    has_equity = table_exists(conn, "simulated_positions")
    has_options = table_exists(conn, "simulated_option_positions")
    if not has_cash and not has_equity and not has_options:
        return None
    book = lane_book(conn, lane_id, quote_map(conn))
    if book["cash_usd"] is None and not book["positions"]:
        return None
    cash = float(book["cash_usd"] or 0)
    return cash + sum(float(p["market_value"] or 0) for p in book["positions"])


def equity_for_lane(conn: sqlite3.Connection, lane_id: int) -> float | None:
    marked = marked_equity(conn, lane_id)
    if marked is not None:
        return marked
    snap = snapshot_equity(conn, lane_id, newest=True)
    return snap[1] if snap else None


def snapshot_count(conn: sqlite3.Connection, lane_id: int) -> int:
    if not table_exists(conn, "portfolio_snapshots"):
        return 0
    row = conn.execute(
        "SELECT COUNT(*) AS c FROM portfolio_snapshots WHERE lane_id = ?",
        (lane_id,),
    ).fetchone()
    return int(row["c"] if row else 0)


def utc_day_start(now: datetime) -> str:
    return now.astimezone(timezone.utc).date().isoformat() + "T00:00:00Z"


def lane_returns(
    conn: sqlite3.Connection,
    lane_id: int,
    *,
    equity: float | None,
    initial_cash: float | None,
    now: datetime,
    benchmark: str = DEFAULT_BENCHMARK,
) -> dict[str, float | None]:
    """Match MTA-Lab lane_market_window: first snapshot → last snapshot.

    Live quote marks update current book (equity_usd / holdings) but not these
    percentages. Daily is last snapshot before UTC midnight → last snapshot.
    MTA compare needs two snapshots; until then returns are empty.
    """
    del equity, initial_cash  # current book / start cash are not the report window
    first = snapshot_equity(conn, lane_id, newest=False)
    last = snapshot_equity(conn, lane_id, newest=True)
    empty = {
        "total_return_usd": None,
        "total_return_pct": None,
        "market_return_pct": None,
        "excess_return_pct": None,
        "daily_return_usd": None,
        "daily_return_pct": None,
        "daily_market_return_pct": None,
        "daily_excess_return_pct": None,
    }
    if snapshot_count(conn, lane_id) < 2 or first is None or last is None:
        return empty

    start_eq, start_at = first[1], first[0]
    end_eq, end_at = last[1], last[0]
    total = window_vs_market(
        conn,
        start_equity=start_eq,
        end_equity=end_eq,
        start_at=start_at,
        end_at=end_at,
        benchmark=benchmark,
    )

    day_start = utc_day_start(now)
    prior = snapshot_before(conn, lane_id, day_start)
    if prior:
        daily_start_eq, daily_start_at = prior[1], prior[0]
    else:
        daily_start_eq, daily_start_at = start_eq, start_at
    daily = window_vs_market(
        conn,
        start_equity=daily_start_eq,
        end_equity=end_eq,
        start_at=daily_start_at,
        end_at=end_at,
        benchmark=benchmark,
    )

    return {
        "total_return_usd": total["usd"],
        "total_return_pct": total["pct"],
        "market_return_pct": total["market_pct"],
        "excess_return_pct": total["excess_pct"],
        "daily_return_usd": daily["usd"],
        "daily_return_pct": daily["pct"],
        "daily_market_return_pct": daily["market_pct"],
        "daily_excess_return_pct": daily["excess_pct"],
    }


def sort_lanes(lanes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(
        lanes,
        key=lambda lane: (
            LANE_ROLE_ORDER.get(str(lane.get("lane_role") or ""), 9),
            int(lane.get("id") or 0),
        ),
    )


def collect(
    conn: sqlite3.Connection,
    stale_hours: float,
    now: datetime | None = None,
    benchmark: str = DEFAULT_BENCHMARK,
) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    benchmark = (benchmark or DEFAULT_BENCHMARK).upper().strip()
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
    quotes = quote_map(conn)
    if table_exists(conn, "simulation_lanes"):
        for row in conn.execute(
            """
            SELECT id, name, strategy_version, plan_version, lane_role, status, initial_cash_usd
            FROM simulation_lanes
            WHERE status != 'archived'
            ORDER BY id
            LIMIT ?
            """,
            (LANE_LIMIT,),
        ):
            initial_cash = float(row["initial_cash_usd"]) if row["initial_cash_usd"] is not None else None
            book = lane_book(conn, int(row["id"]), quotes, today=now.date())
            if book["cash_usd"] is not None or book["positions"]:
                equity = float(book["cash_usd"] or 0) + sum(
                    float(p.get("market_value") or 0) for p in book["positions"]
                )
            else:
                equity = equity_for_lane(conn, int(row["id"]))
            lane = {
                "id": row["id"],
                "name": row["name"],
                "lane_role": row["lane_role"],
                "status": row["status"],
                "strategy_version": row["strategy_version"],
                "plan_version": row["plan_version"],
                "initial_cash_usd": initial_cash,
                "equity_usd": equity,
                "cash_usd": book["cash_usd"],
                "reserved_usd": book["reserved_usd"],
                "available_cash_usd": book["available_cash_usd"],
                "equity_mv_usd": book["equity_mv_usd"],
                "options_mv_usd": book["options_mv_usd"],
                "unrealized_pnl_usd": book["unrealized_pnl_usd"],
                "positions": book["positions"],
                "curve": lane_curve(conn, int(row["id"]), benchmark),
            }
            lane.update(
                lane_returns(
                    conn,
                    int(row["id"]),
                    equity=equity,
                    initial_cash=initial_cash,
                    now=now,
                    benchmark=benchmark,
                )
            )
            lanes.append(lane)
            if (
                live_lane is None
                and row["lane_role"] == "live"
                and row["status"] == "active"
            ):
                live_lane = lane

    lanes = sort_lanes(lanes)
    live_lane = next((lane for lane in lanes if lane.get("lane_role") == "live" and lane.get("status") == "active"), live_lane)
    equity_lane = int(live_lane["id"]) if live_lane else (lanes[0]["id"] if lanes else 1)
    equity = (
        float(live_lane["equity_usd"])
        if live_lane and live_lane.get("equity_usd") is not None
        else equity_for_lane(conn, int(equity_lane))
        if table_exists(conn, "simulated_cash") or table_exists(conn, "portfolio_snapshots")
        else None
    )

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
            "total_return_pct": live_lane.get("total_return_pct") if live_lane else None,
            "daily_return_pct": live_lane.get("daily_return_pct") if live_lane else None,
            "excess_return_pct": live_lane.get("excess_return_pct") if live_lane else None,
        },
        "market": {
            "benchmark_symbol": benchmark,
            "benchmark_name": BENCHMARK_NAMES.get(benchmark, benchmark),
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
        "market": None,
        "stats": None,
        "lanes": None,
        "freshness": None,
        "alerts": None,
        "intervention": None,
        "backup": collect_backup(cfg),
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
        quality = degrade_for_backup(quality, errors, data.get("backup") or {})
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
