#!/usr/bin/env python3
import sqlite3
import unittest
from datetime import datetime, timezone

from run import (
    collect,
    downsample,
    equity_for_lane,
    lane_book,
    lane_curve,
    lane_returns,
    option_display_symbol,
    option_quote_key,
    pct_change,
    quote_map,
    sort_lanes,
)


def memory_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE simulation_lanes (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            strategy_version TEXT NOT NULL,
            plan_version TEXT NOT NULL,
            lane_role TEXT NOT NULL,
            status TEXT NOT NULL,
            initial_cash_usd REAL NOT NULL
        );
        CREATE TABLE portfolio_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lane_id INTEGER NOT NULL,
            snapshot_at TEXT NOT NULL,
            cash_usd REAL NOT NULL,
            positions_value_usd REAL NOT NULL,
            total_equity_usd REAL NOT NULL,
            source TEXT NOT NULL DEFAULT 'test'
        );
        CREATE TABLE quote_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            symbol TEXT NOT NULL,
            observed_at TEXT NOT NULL,
            price_usd REAL NOT NULL,
            source TEXT NOT NULL DEFAULT 'test',
            UNIQUE(symbol, observed_at)
        );
        CREATE TABLE quote_cache (
            symbol TEXT PRIMARY KEY,
            price_usd REAL NOT NULL
        );
        CREATE TABLE simulated_cash (
            lane_id INTEGER PRIMARY KEY,
            cash_usd REAL NOT NULL
        );
        CREATE TABLE simulated_positions (
            lane_id INTEGER NOT NULL,
            symbol TEXT NOT NULL,
            quantity REAL NOT NULL,
            avg_cost REAL NOT NULL
        );
        CREATE TABLE simulated_option_positions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lane_id INTEGER NOT NULL,
            underlying TEXT NOT NULL,
            option_right TEXT NOT NULL,
            strike REAL NOT NULL,
            expiry TEXT NOT NULL,
            side TEXT NOT NULL,
            contracts REAL NOT NULL,
            avg_premium REAL NOT NULL,
            last_mark REAL
        );
        """
    )
    return conn


def snapshot(conn: sqlite3.Connection, lane_id: int, at: str, equity: float) -> None:
    conn.execute(
        """
        INSERT INTO portfolio_snapshots (
            lane_id, snapshot_at, cash_usd, positions_value_usd, total_equity_usd
        ) VALUES (?, ?, ?, 0, ?)
        """,
        (lane_id, at, equity, equity),
    )


def spy(conn: sqlite3.Connection, at: str, price: float) -> None:
    conn.execute(
        "INSERT INTO quote_history (symbol, observed_at, price_usd) VALUES ('SPY', ?, ?)",
        (at, price),
    )


class PctChange(unittest.TestCase):
    def test_matches_mta_lab(self):
        self.assertAlmostEqual(pct_change(1000.0, 1100.0) or 0, 10.0, places=3)
        self.assertIsNone(pct_change(0.0, 10.0))
        self.assertIsNone(pct_change(None, 10.0))


class EquityAndReturns(unittest.TestCase):
    def setUp(self):
        self.conn = memory_db()
        self.conn.execute(
            """
            INSERT INTO simulation_lanes
            (id, name, strategy_version, plan_version, lane_role, status, initial_cash_usd)
            VALUES
            (1, 'Primary', 's1', 'p1', 'live', 'active', 1000),
            (2, 'Challenger', 's2', 'p2', 'shadow', 'active', 1000)
            """
        )
        self.start = "2026-08-10T14:00:00+00:00"
        self.yesterday = "2026-08-12T20:00:00+00:00"
        self.now = datetime(2026, 8, 13, 18, 0, tzinfo=timezone.utc)

    def tearDown(self):
        self.conn.close()

    def test_marked_equity_uses_quotes(self):
        self.conn.execute("INSERT INTO simulated_cash (lane_id, cash_usd) VALUES (1, 400)")
        self.conn.execute(
            "INSERT INTO simulated_positions (lane_id, symbol, quantity, avg_cost) VALUES (1, 'AAPL', 2, 100)"
        )
        self.conn.execute("INSERT INTO quote_cache (symbol, price_usd) VALUES ('AAPL', 150)")
        snapshot(self.conn, 1, self.start, 500)
        self.assertEqual(equity_for_lane(self.conn, 1), 700.0)

    def test_lane_beats_spy_like_mta_compare(self):
        snapshot(self.conn, 1, self.start, 1000.0)
        snapshot(self.conn, 1, self.yesterday, 1100.0)
        spy(self.conn, self.start, 500.0)
        spy(self.conn, self.yesterday, 520.0)
        self.conn.execute("INSERT INTO simulated_cash (lane_id, cash_usd) VALUES (1, 1100)")
        returns = lane_returns(
            self.conn, 1, equity=9999.0, initial_cash=1000.0, now=self.now
        )
        self.assertAlmostEqual(returns["total_return_pct"] or 0, 10.0, places=3)
        self.assertAlmostEqual(returns["total_return_usd"] or 0, 100.0, places=2)
        self.assertAlmostEqual(returns["market_return_pct"] or 0, 4.0, places=3)
        self.assertAlmostEqual(returns["excess_return_pct"] or 0, 6.0, places=3)

    def test_daily_return_from_prior_close(self):
        today = "2026-08-13T17:00:00+00:00"
        snapshot(self.conn, 1, self.start, 1000.0)
        snapshot(self.conn, 1, self.yesterday, 1100.0)
        snapshot(self.conn, 1, today, 1111.0)
        spy(self.conn, self.start, 500.0)
        spy(self.conn, self.yesterday, 520.0)
        spy(self.conn, today, 530.4)
        returns = lane_returns(
            self.conn, 1, equity=1500.0, initial_cash=1000.0, now=self.now
        )
        self.assertAlmostEqual(returns["daily_return_usd"] or 0, 11.0, places=2)
        self.assertAlmostEqual(returns["daily_return_pct"] or 0, 1.0, places=3)
        self.assertAlmostEqual(returns["daily_market_return_pct"] or 0, 2.0, places=3)
        self.assertAlmostEqual(returns["daily_excess_return_pct"] or 0, -1.0, places=3)
        self.assertAlmostEqual(returns["total_return_pct"] or 0, 11.1, places=3)

    def test_returns_ignore_live_marks_after_last_run(self):
        snapshot(self.conn, 1, self.start, 1000.0)
        snapshot(self.conn, 1, self.yesterday, 1000.3)
        spy(self.conn, self.start, 777.99)
        spy(self.conn, self.yesterday, 778.48)
        spy(self.conn, "2026-08-13T17:00:00+00:00", 776.34)
        self.conn.execute("INSERT INTO simulated_cash (lane_id, cash_usd) VALUES (1, 500)")
        self.conn.execute(
            "INSERT INTO simulated_positions (lane_id, symbol, quantity, avg_cost) VALUES (1, 'AMD', 1, 500)"
        )
        self.conn.execute("INSERT INTO quote_cache (symbol, price_usd) VALUES ('AMD', 514.39)")
        returns = lane_returns(
            self.conn, 1, equity=1014.39, initial_cash=1000.0, now=self.now
        )
        self.assertAlmostEqual(returns["total_return_usd"] or 0, 0.3, places=2)
        self.assertAlmostEqual(returns["total_return_pct"] or 0, 0.03, places=2)

    def test_one_snapshot_matches_mta_empty_window(self):
        snapshot(self.conn, 1, self.start, 1000.0)
        spy(self.conn, self.start, 500.0)
        returns = lane_returns(
            self.conn, 1, equity=1100.0, initial_cash=1000.0, now=self.now
        )
        self.assertIsNone(returns["total_return_pct"])
        self.assertIsNone(returns["market_return_pct"])

    def test_collect_enriches_each_lane(self):
        snapshot(self.conn, 1, self.start, 1000.0)
        snapshot(self.conn, 1, self.yesterday, 1100.0)
        snapshot(self.conn, 2, self.start, 1000.0)
        snapshot(self.conn, 2, self.yesterday, 980.0)
        spy(self.conn, self.start, 500.0)
        spy(self.conn, self.yesterday, 520.0)
        self.conn.execute("INSERT INTO simulated_cash (lane_id, cash_usd) VALUES (1, 1100)")
        self.conn.execute("INSERT INTO simulated_cash (lane_id, cash_usd) VALUES (2, 980)")
        data = collect(self.conn, 24, now=self.now)
        self.assertEqual(data["market"]["benchmark_symbol"], "SPY")
        names = [lane["name"] for lane in data["lanes"]]
        self.assertEqual(names, ["Primary", "Challenger"])
        live = data["lanes"][0]
        shadow = data["lanes"][1]
        self.assertEqual(live["equity_usd"], 1100.0)
        self.assertAlmostEqual(live["excess_return_pct"] or 0, 6.0, places=3)
        self.assertAlmostEqual(shadow["total_return_pct"] or 0, -2.0, places=3)
        self.assertAlmostEqual(shadow["excess_return_pct"] or 0, -6.0, places=3)
        self.assertEqual(data["mobile"]["total_equity_usd"], 1100.0)
        self.assertAlmostEqual(data["mobile"]["excess_return_pct"] or 0, 6.0, places=3)

    def test_lane_holdings_and_curve(self):
        snapshot(self.conn, 1, self.start, 1000.0)
        snapshot(self.conn, 1, "2026-08-11T14:00:00+00:00", 1050.0)
        snapshot(self.conn, 1, self.yesterday, 1100.0)
        spy(self.conn, self.start, 500.0)
        spy(self.conn, self.yesterday, 520.0)
        self.conn.execute("INSERT INTO simulated_cash (lane_id, cash_usd) VALUES (1, 400)")
        self.conn.execute(
            "INSERT INTO simulated_positions (lane_id, symbol, quantity, avg_cost) VALUES (1, 'AAPL', 2, 100)"
        )
        self.conn.execute("INSERT INTO quote_cache (symbol, price_usd) VALUES ('AAPL', 150)")
        quotes = quote_map(self.conn)
        book = lane_book(self.conn, 1, quotes)
        self.assertEqual(book["cash_usd"], 400.0)
        self.assertEqual(book["positions"][0]["symbol"], "AAPL")
        self.assertAlmostEqual(book["positions"][0]["market_value"], 300.0)
        self.assertAlmostEqual(book["unrealized_pnl_usd"] or 0, 100.0)
        curve = lane_curve(self.conn, 1, "SPY")
        self.assertEqual(len(curve), 3)
        self.assertAlmostEqual(curve[0]["lane_return_pct"] or 0, 0.0, places=3)
        self.assertAlmostEqual(curve[-1]["lane_return_pct"] or 0, 10.0, places=3)
        self.assertAlmostEqual(curve[-1]["market_return_pct"] or 0, 4.0, places=3)
        self.assertEqual(downsample(list(range(10)), 4), [0, 3, 6, 9])

        data = collect(self.conn, 24, now=self.now)
        live = data["lanes"][0]
        self.assertEqual(live["positions"][0]["symbol"], "AAPL")
        self.assertEqual(len(live["curve"]), 3)

    def test_option_lots_mark_like_mta_lab(self):
        self.assertEqual(option_quote_key("nvda", "2026-08-21", 180.0, "call"), "OPT:NVDA:2026-08-21:180:C")
        self.assertEqual(option_display_symbol("nvda", "2026-08-21", 180.5, "put"), "NVDA 2026-08-21 180.5P")
        self.conn.execute("INSERT INTO simulated_cash (lane_id, cash_usd) VALUES (1, 4750)")
        self.conn.execute(
            """
            INSERT INTO simulated_option_positions
            (lane_id, underlying, option_right, strike, expiry, side, contracts, avg_premium)
            VALUES (1, 'AAPL', 'call', 180, '2026-09-18', 'long', 1, 2.5)
            """
        )
        self.conn.execute(
            """
            INSERT INTO simulated_option_positions
            (lane_id, underlying, option_right, strike, expiry, side, contracts, avg_premium)
            VALUES (1, 'MSFT', 'put', 400, '2026-09-18', 'short', 1, 3.0)
            """
        )
        self.conn.execute(
            "INSERT INTO quote_cache (symbol, price_usd) VALUES ('OPT:AAPL:2026-09-18:180:C', 3.0)"
        )
        self.conn.execute(
            "INSERT INTO quote_cache (symbol, price_usd) VALUES ('OPT:MSFT:2026-09-18:400:P', 2.0)"
        )
        quotes = quote_map(self.conn)
        book = lane_book(self.conn, 1, quotes, today=self.now.date())
        by_sym = {p["symbol"]: p for p in book["positions"]}
        call = by_sym["AAPL 2026-09-18 180C"]
        put = by_sym["MSFT 2026-09-18 400P"]
        self.assertEqual(call["asset_class"], "option")
        self.assertEqual(call["side"], "long")
        self.assertAlmostEqual(call["market_value"], 300.0)
        self.assertAlmostEqual(call["unrealized_pnl"] or 0, 50.0)
        self.assertEqual(put["side"], "short")
        self.assertAlmostEqual(put["market_value"], -200.0)
        self.assertAlmostEqual(put["unrealized_pnl"] or 0, 100.0)
        self.assertAlmostEqual(book["reserved_usd"], 40000.0)
        self.assertAlmostEqual(book["available_cash_usd"] or 0, 4750 - 40000)
        self.assertAlmostEqual(book["options_mv_usd"], 100.0)
        self.assertAlmostEqual(equity_for_lane(self.conn, 1), 4750 + 100)

        data = collect(self.conn, 24, now=self.now)
        live = data["lanes"][0]
        self.assertEqual(live["reserved_usd"], 40000.0)
        self.assertTrue(any(p.get("asset_class") == "option" for p in live["positions"]))

    def test_sort_live_first(self):
        lanes = [
            {"id": 2, "lane_role": "research"},
            {"id": 3, "lane_role": "live"},
            {"id": 1, "lane_role": "shadow"},
        ]
        self.assertEqual([lane["id"] for lane in sort_lanes(lanes)], [3, 1, 2])

    def test_collects_ten_active_lanes(self):
        self.conn.execute("DELETE FROM simulation_lanes")
        names = [
            "primary",
            "technical-trend",
            "news-event",
            "ticker-explorer",
            "reddit-research",
            "options-research",
            "odte-index",
            "odte-reddit",
            "1dte-news",
            "1dte-reddit-loose",
        ]
        for i, name in enumerate(names, start=1):
            cash = 5000 if i >= 6 else 1000
            self.conn.execute(
                """
                INSERT INTO simulation_lanes
                (id, name, strategy_version, plan_version, lane_role, status, initial_cash_usd)
                VALUES (?, ?, 's1', ?, 'research', 'active', ?)
                """,
                (i, name, f"v{i}", cash),
            )
            self.conn.execute(
                "INSERT INTO simulated_cash (lane_id, cash_usd) VALUES (?, ?)",
                (i, cash),
            )
        data = collect(self.conn, 24, now=self.now)
        self.assertEqual([lane["name"] for lane in data["lanes"]], names)
        self.assertEqual(data["lanes"][6]["initial_cash_usd"], 5000.0)
        self.assertEqual(data["lanes"][6]["plan_version"], "v7")


if __name__ == "__main__":
    unittest.main()
