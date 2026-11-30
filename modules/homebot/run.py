#!/usr/bin/env python3
"""InfoHub module: read HomeBot SQLite and emit a full household snapshot.

No HomeBot API token required. The InfoHub agent pushes this payload to the InfoHub API.
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from backup_status import apply_gdrive_success, degrade_for_backup, inspect_backups, resolve_backup_dir


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def load_local_config() -> dict[str, Any]:
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
    if not os.path.isfile(path):
        return {}
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data if isinstance(data, dict) else {}


def parse_database_path(raw: str) -> str:
    value = (raw or "").strip()
    if not value:
        return ""
    if value.lower().startswith("data source="):
        for part in value.split(";"):
            if part.strip().lower().startswith("data source="):
                return part.split("=", 1)[1].strip()
        return ""
    return value


def candidate_db_paths() -> list[str]:
    home = Path.home()
    return [
        str(home / "HomeBot" / "homebot.db"),
        str(home / "projects" / "HomeBot" / "homebot.db"),
        "/opt/homebot/app/homebot.db",
        "/var/lib/homebot/homebot.db",
        str(Path.cwd() / "homebot.db"),
    ]


def resolve_db_path(cfg: dict[str, Any]) -> str | None:
    explicit = parse_database_path(
        str(cfg.get("database_path") or os.environ.get("HOMEBOT_DATABASE_PATH") or "")
    )
    if explicit:
        return explicit
    for p in candidate_db_paths():
        if os.path.isfile(p):
            return p
    return None


def merge_settings(stdin_obj: dict[str, Any]) -> dict[str, Any]:
    cfg: dict[str, Any] = {
        "database_path": "",
        "stale_buy_days": 14,
        "backup_dir": "",
        "backup_max_age_hours": 192,
        "gdrive_backup_unit": "homebot-backup-with-gdrive.service",
    }
    cfg.update(load_local_config())
    settings = stdin_obj.get("settings") or {}
    if isinstance(settings, dict):
        cfg.update({k: v for k, v in settings.items() if v is not None and v != ""})
    try:
        cfg["stale_buy_days"] = int(cfg.get("stale_buy_days") or 14)
    except (TypeError, ValueError):
        cfg["stale_buy_days"] = 14
    try:
        cfg["backup_max_age_hours"] = float(cfg.get("backup_max_age_hours") or 192)
    except (TypeError, ValueError):
        cfg["backup_max_age_hours"] = 192.0
    return cfg


def collect_backup(cfg: dict[str, Any]) -> dict[str, Any]:
    directory = resolve_backup_dir(
        str(cfg.get("backup_dir") or os.environ.get("HOMEBOT_BACKUP_DIR") or ""),
        ["/opt/homebot/backups"],
    )
    local = inspect_backups(directory, ["homebot.db.*"], float(cfg["backup_max_age_hours"]))
    unit = str(cfg.get("gdrive_backup_unit") or os.environ.get("HOMEBOT_GDRIVE_BACKUP_UNIT") or "homebot-backup-with-gdrive.service")
    return apply_gdrive_success(local, unit)


def open_ro(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def table_exists(conn: sqlite3.Connection, name: str) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=? LIMIT 1", (name,)
        ).fetchone()
        is not None
    )


def columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}


def count(conn: sqlite3.Connection, sql: str, params: tuple[Any, ...] = ()) -> int:
    return int(conn.execute(sql, params).fetchone()[0])


def trunc(s: Any, n: int = 48) -> str:
    text = str(s or "").strip()
    return text if len(text) <= n else text[: n - 1] + "…"


def setting(conn: sqlite3.Connection, key: str, default: str = "") -> str:
    if not table_exists(conn, "Settings"):
        return default
    row = conn.execute("SELECT Value FROM Settings WHERE Key = ?", (key,)).fetchone()
    if not row or row["Value"] is None or str(row["Value"]).strip() == "":
        return default
    return str(row["Value"])


def collect(conn: sqlite3.Connection, stale_days: int) -> dict[str, Any]:
    today = date.today()
    today_s = today.isoformat()
    month = today_s[:7]
    upcoming_end = (today + timedelta(days=14)).isoformat()
    stale_before = (today - timedelta(days=stale_days)).isoformat()
    week_end = (today + timedelta(days=7)).isoformat()

    tz = setting(conn, "timezone", "UTC")
    attention: list[str] = []

    # --- Calendar ---
    calendar_today_items: list[dict[str, Any]] = []
    calendar_upcoming_items: list[dict[str, Any]] = []
    calendar_today_count = 0
    calendar_upcoming_count = 0
    tasks_titles: list[str] = []
    tasks_count = 0
    if table_exists(conn, "CalendarItems"):
        calendar_today_count = count(
            conn,
            """
            SELECT COUNT(*) FROM CalendarItems
            WHERE Status = 'active' AND date(StartDateTime) = date(?)
            """,
            (today_s,),
        )
        for row in conn.execute(
            """
            SELECT Title, Type, StartDateTime, AllDay FROM CalendarItems
            WHERE Status = 'active' AND date(StartDateTime) = date(?)
            ORDER BY StartDateTime LIMIT 6
            """,
            (today_s,),
        ):
            calendar_today_items.append(
                {
                    "title": trunc(row["Title"]),
                    "type": row["Type"],
                    "start": row["StartDateTime"],
                    "all_day": bool(row["AllDay"]),
                }
            )
        calendar_upcoming_count = count(
            conn,
            """
            SELECT COUNT(*) FROM CalendarItems
            WHERE Status = 'active'
              AND date(StartDateTime) > date(?)
              AND date(StartDateTime) <= date(?)
            """,
            (today_s, upcoming_end),
        )
        for row in conn.execute(
            """
            SELECT Title, Type, StartDateTime FROM CalendarItems
            WHERE Status = 'active'
              AND date(StartDateTime) > date(?)
              AND date(StartDateTime) <= date(?)
            ORDER BY StartDateTime LIMIT 6
            """,
            (today_s, upcoming_end),
        ):
            calendar_upcoming_items.append(
                {"title": trunc(row["Title"]), "type": row["Type"], "start": row["StartDateTime"]}
            )
        tasks_count = count(
            conn,
            """
            SELECT COUNT(*) FROM CalendarItems
            WHERE Status = 'active' AND lower(COALESCE(Type,'')) = 'task'
            """,
        )
        for row in conn.execute(
            """
            SELECT Title FROM CalendarItems
            WHERE Status = 'active' AND lower(COALESCE(Type,'')) = 'task'
            ORDER BY StartDateTime LIMIT 5
            """
        ):
            if row["Title"]:
                tasks_titles.append(trunc(row["Title"]))

    # --- Buy ---
    buy_active_items: list[dict[str, Any]] = []
    buy_stale_titles: list[str] = []
    active_buy = 0
    buy_stale_count = 0
    buy_recurring_titles: list[str] = []
    buy_recurring_due = 0
    if table_exists(conn, "BuyItems"):
        active_buy = count(conn, "SELECT COUNT(*) FROM BuyItems WHERE Status = 'active'")
        buy_stale_count = count(
            conn,
            """
            SELECT COUNT(*) FROM BuyItems
            WHERE Status = 'active' AND date(CreatedAt) <= date(?)
            """,
            (stale_before,),
        )
        for row in conn.execute(
            """
            SELECT Name, Store, CreatedAt FROM BuyItems
            WHERE Status = 'active'
            ORDER BY CreatedAt DESC LIMIT 8
            """
        ):
            age = None
            try:
                created = date.fromisoformat(str(row["CreatedAt"])[:10])
                age = (today - created).days
            except ValueError:
                pass
            buy_active_items.append(
                {"name": trunc(row["Name"]), "store": trunc(row["Store"] or "", 24), "age_days": age}
            )
        for row in conn.execute(
            """
            SELECT Name FROM BuyItems
            WHERE Status = 'active' AND date(CreatedAt) <= date(?)
            ORDER BY CreatedAt LIMIT 5
            """,
            (stale_before,),
        ):
            if row["Name"]:
                buy_stale_titles.append(trunc(row["Name"]))
        if buy_stale_count:
            attention.append(f"{buy_stale_count} stale buy items")
    if table_exists(conn, "BuyRecurringItems"):
        buy_recurring_due = count(
            conn,
            """
            SELECT COUNT(*) FROM BuyRecurringItems
            WHERE IsActive = 1 AND date(NextDueDate) <= date(?)
            """,
            (today_s,),
        )
        for row in conn.execute(
            """
            SELECT Name FROM BuyRecurringItems
            WHERE IsActive = 1 AND date(NextDueDate) <= date(?)
            ORDER BY NextDueDate LIMIT 5
            """,
            (today_s,),
        ):
            if row["Name"]:
                buy_recurring_titles.append(trunc(row["Name"]))
        if buy_recurring_due:
            attention.append(f"{buy_recurring_due} recurring buy due")

    # --- Wishlist ---
    wishlist_titles: list[str] = []
    wishlist_count = 0
    if table_exists(conn, "WishlistItems"):
        wishlist_count = count(conn, "SELECT COUNT(*) FROM WishlistItems WHERE Status = 'active'")
        for row in conn.execute(
            """
            SELECT Name, Priority FROM WishlistItems
            WHERE Status = 'active'
            ORDER BY CASE lower(COALESCE(Priority,''))
              WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END, CreatedAt DESC
            LIMIT 6
            """
        ):
            if row["Name"]:
                wishlist_titles.append(trunc(row["Name"]))

    # --- Meals ---
    meal_titles: list[str] = []
    meal_count = 0
    dinner = None
    week_ahead = 0
    if table_exists(conn, "MealPlanEntries"):
        meal_count = count(conn, "SELECT COUNT(*) FROM MealPlanEntries WHERE PlanDate = ?", (today_s,))
        has_recipes = table_exists(conn, "MealRecipes")
        sql = (
            """
            SELECT e.MealSlot, e.CustomLabel, r.Name AS RecipeName
            FROM MealPlanEntries e
            LEFT JOIN MealRecipes r ON r.Id = e.RecipeId
            WHERE e.PlanDate = ?
            ORDER BY e.MealSlot LIMIT 6
            """
            if has_recipes
            else """
            SELECT MealSlot, CustomLabel, NULL AS RecipeName
            FROM MealPlanEntries WHERE PlanDate = ?
            ORDER BY MealSlot LIMIT 6
            """
        )
        for row in conn.execute(sql, (today_s,)):
            title = row["RecipeName"] or row["CustomLabel"] or "meal"
            slot = str(row["MealSlot"] or "")
            meal_titles.append(f"{slot}: {trunc(title)}" if slot else trunc(title))
            if "dinner" in slot.lower() or slot.lower() in {"supper", "evening"}:
                dinner = trunc(title)
        week_ahead = count(
            conn,
            """
            SELECT COUNT(*) FROM MealPlanEntries
            WHERE PlanDate > ? AND PlanDate <= ?
            """,
            (today_s, week_end),
        )
        if meal_count == 0:
            attention.append("no meals planned today")

    # --- Budget ---
    income = 0.0
    expenses = 0.0
    top_categories: list[dict[str, Any]] = []
    envelope_warnings: list[dict[str, Any]] = []
    bills_due: list[dict[str, Any]] = []
    goals: list[dict[str, Any]] = []
    planned_income = None
    if table_exists(conn, "BudgetTransactions"):
        income = float(
            conn.execute(
                """
                SELECT COALESCE(SUM(Amount * ExchangeRateToHome), 0) FROM BudgetTransactions
                WHERE Type = 'income' AND substr(TransactionDate, 1, 7) = ?
                """,
                (month,),
            ).fetchone()[0]
            or 0
        )
        expenses = float(
            conn.execute(
                """
                SELECT COALESCE(SUM(Amount * ExchangeRateToHome), 0) FROM BudgetTransactions
                WHERE Type = 'expense' AND substr(TransactionDate, 1, 7) = ?
                """,
                (month,),
            ).fetchone()[0]
            or 0
        )
        if table_exists(conn, "BudgetCategories"):
            for row in conn.execute(
                """
                SELECT c.Name AS label, COALESCE(SUM(t.Amount * t.ExchangeRateToHome), 0) AS total
                FROM BudgetTransactions t
                JOIN BudgetCategories c ON c.Id = t.CategoryId
                WHERE t.Type = 'expense' AND substr(t.TransactionDate, 1, 7) = ?
                GROUP BY c.Id
                ORDER BY total DESC
                LIMIT 5
                """,
                (month,),
            ):
                top_categories.append({"label": trunc(row["label"], 28), "total": round(float(row["total"]), 2)})
    if table_exists(conn, "BudgetIncomePlan"):
        row = conn.execute(
            "SELECT PlannedAmount FROM BudgetIncomePlan WHERE Month = ?", (month,)
        ).fetchone()
        if row:
            planned_income = float(row["PlannedAmount"] or 0)
    if table_exists(conn, "BudgetEnvelopes") and table_exists(conn, "BudgetCategories"):
        for row in conn.execute(
            """
            SELECT c.Name AS label, e.TargetAmount,
                   COALESCE((
                     SELECT SUM(t.Amount * t.ExchangeRateToHome) FROM BudgetTransactions t
                     WHERE t.CategoryId = e.CategoryId AND t.Type = 'expense'
                       AND substr(t.TransactionDate, 1, 7) = e.Month
                   ), 0) AS spent
            FROM BudgetEnvelopes e
            JOIN BudgetCategories c ON c.Id = e.CategoryId
            WHERE e.Month = ?
            """,
            (month,),
        ):
            target = float(row["TargetAmount"] or 0)
            spent = float(row["spent"] or 0)
            if target > 0 and spent / target >= 0.9:
                pct = round(100 * spent / target)
                envelope_warnings.append({"label": trunc(row["label"], 28), "pct": pct})
        if envelope_warnings:
            attention.append(f"{len(envelope_warnings)} envelope warnings")
    if table_exists(conn, "BudgetBills"):
        day = today.day
        for row in conn.execute(
            """
            SELECT Name, AmountEstimate, DueDay FROM BudgetBills
            WHERE IsActive = 1 AND DueDay IS NOT NULL
            ORDER BY DueDay LIMIT 8
            """
        ):
            due = int(row["DueDay"] or 0)
            if due and 0 <= (due - day) % 31 <= 7:
                bills_due.append(
                    {
                        "name": trunc(row["Name"]),
                        "due_day": due,
                        "estimate": float(row["AmountEstimate"] or 0),
                    }
                )
    if table_exists(conn, "BudgetGoals"):
        for row in conn.execute(
            """
            SELECT Name, TargetAmount, CurrentAmount FROM BudgetGoals
            ORDER BY Id DESC LIMIT 4
            """
        ):
            goals.append(
                {
                    "name": trunc(row["Name"]),
                    "current": float(row["CurrentAmount"] or 0),
                    "target": float(row["TargetAmount"] or 0),
                }
            )

    alert_pending = len(envelope_warnings) + len(bills_due)
    log_keys = 0
    if table_exists(conn, "BudgetNotificationLog"):
        cols = columns(conn, "BudgetNotificationLog")
        ts_col = "LastSentAt" if "LastSentAt" in cols else ("CreatedAt" if "CreatedAt" in cols else None)
        if ts_col:
            log_keys = count(
                conn,
                f"SELECT COUNT(*) FROM BudgetNotificationLog WHERE substr({ts_col}, 1, 7) = ?",
                (month,),
            )

    # --- Money balances ---
    money_highlights: list[dict[str, Any]] = []
    open_balance_count = 0
    if table_exists(conn, "Transactions"):
        balances: dict[tuple[int, int], float] = defaultdict(float)
        for row in conn.execute(
            """
            SELECT PaidBy, OwedBy, Amount, Type FROM Transactions
            WHERE PaidBy IS NOT NULL AND OwedBy IS NOT NULL AND PaidBy != OwedBy
            """
        ):
            a, b = int(row["PaidBy"]), int(row["OwedBy"])
            amt = float(row["Amount"] or 0)
            # expense: OwedBy owes PaidBy; payment reduces
            if str(row["Type"] or "").lower() == "payment":
                balances[(min(a, b), max(a, b))] += -amt if a < b else amt
            else:
                # PaidBy paid for OwedBy => OwedBy owes PaidBy
                key = (min(a, b), max(a, b))
                signed = amt if a < b else -amt
                # if a < b: a paid => b owes a => positive means higher id owes lower? keep simple pair label
                balances[key] += signed if a == key[0] else -signed
        for (u1, u2), bal in sorted(balances.items(), key=lambda kv: -abs(kv[1])):
            if abs(bal) < 0.01:
                continue
            open_balance_count += 1
            if len(money_highlights) < 3:
                money_highlights.append({"label": f"user {u1} ↔ {u2}", "balance": round(bal, 2)})

    # --- Google ---
    google = {"connected": False, "last_sync_at": None, "last_error": None}
    if table_exists(conn, "GoogleCalendarConnections"):
        row = conn.execute(
            """
            SELECT IsActive, LastSyncAt, LastSyncError FROM GoogleCalendarConnections
            WHERE IsActive = 1
            ORDER BY LastSyncAt DESC LIMIT 1
            """
        ).fetchone()
        if row:
            google = {
                "connected": True,
                "last_sync_at": row["LastSyncAt"],
                "last_error": trunc(row["LastSyncError"], 80) if row["LastSyncError"] else None,
            }
            if row["LastSyncError"]:
                attention.append("Google Calendar sync error")

    table_counts: dict[str, int | None] = {}
    for name in (
        "BuyItems",
        "WishlistItems",
        "CalendarItems",
        "BudgetTransactions",
        "MealPlanEntries",
        "Transactions",
    ):
        table_counts[name] = count(conn, f"SELECT COUNT(*) FROM {name}") if table_exists(conn, name) else None

    return {
        "health": {"status": "ok", "service": "homebot", "timestamp": utc_now()},
        "settings": {"timezone": tz},
        "attention": attention[:8],
        "calendar_today": {
            "total_count": calendar_today_count,
            "titles": [i["title"] for i in calendar_today_items],
            "items": calendar_today_items,
        },
        "calendar_upcoming": {
            "total_count": calendar_upcoming_count,
            "titles": [i["title"] for i in calendar_upcoming_items],
            "items": calendar_upcoming_items,
        },
        "tasks_open": {"count": tasks_count, "titles": tasks_titles},
        "buy_active": {"count": active_buy, "items": buy_active_items},
        "buy_stale": {"days": stale_days, "count": buy_stale_count, "titles": buy_stale_titles},
        "buy_recurring_due": {"count": buy_recurring_due, "titles": buy_recurring_titles},
        "wishlist": {"active_count": wishlist_count, "titles": wishlist_titles},
        "meals": {
            "count": meal_count,
            "titles": meal_titles,
            "dinner": dinner,
            "week_ahead_count": week_ahead,
        },
        "money": {"open_balance_count": open_balance_count, "highlights": money_highlights},
        "budget": {
            "month": month,
            "income": round(income, 2),
            "expenses": round(expenses, 2),
            "net": round(income - expenses, 2),
            "planned_income": planned_income,
            "top_categories": top_categories,
            "envelope_warnings": envelope_warnings[:5],
            "bills_due_soon": bills_due[:5],
            "goals": goals,
        },
        "budget_alerts": {"pending_count": alert_pending, "log_keys_this_month": log_keys},
        "household_report": {
            "month": month,
            "month_label": month,
            "active_buy_items": active_buy,
            "upcoming_calendar_events": calendar_upcoming_count,
            "budget": {"income": round(income, 2), "expenses": round(expenses, 2), "net": round(income - expenses, 2)},
        },
        "google_calendar": google,
        "ops": {
            "database_bytes": None,
            "table_counts": table_counts,
            "workers": {"google_calendar_connected": google["connected"]},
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
        "backup": collect_backup(cfg),
    }

    if not db_path or not os.path.isfile(db_path):
        print(
            json.dumps(
                {
                    "quality": "error",
                    "error": "database_path not set and no homebot.db found"
                    if not db_path
                    else f"database not found: {db_path}",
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
        snapshot = collect(conn, int(cfg["stale_buy_days"]))
        try:
            snapshot["ops"]["database_bytes"] = os.path.getsize(db_path)
        except OSError:
            pass
        data.update(snapshot)
        quality = "ok"
        errors: list[str] = []
        if snapshot.get("attention"):
            quality = "degraded"
            errors.extend(snapshot["attention"][:4])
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
