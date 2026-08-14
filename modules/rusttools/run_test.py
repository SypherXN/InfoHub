#!/usr/bin/env python3
import json
import sqlite3
import unittest
from datetime import datetime, timezone

from run import collect, compute_fcm_status, summarize_world_events, ts_iso, unix_to_ms


def memory_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE rust_servers (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            ip TEXT NOT NULL,
            port INTEGER NOT NULL,
            is_active INTEGER NOT NULL,
            map_parse_status TEXT,
            rust_map_size INTEGER,
            tracked_wipe_at INTEGER,
            world_event_state_json TEXT,
            fcm_credential_id TEXT,
            player_id TEXT,
            updated_at INTEGER NOT NULL
        );
        CREATE TABLE fcm_credentials (
            id TEXT PRIMARY KEY,
            label TEXT NOT NULL,
            config_encrypted TEXT NOT NULL,
            registered_at INTEGER NOT NULL,
            is_active INTEGER NOT NULL,
            created_at INTEGER NOT NULL,
            updated_at INTEGER NOT NULL
        );
        CREATE TABLE rust_entities (
            id TEXT PRIMARY KEY,
            server_id TEXT NOT NULL,
            entity_id INTEGER NOT NULL,
            entity_type TEXT NOT NULL,
            name TEXT NOT NULL,
            display_name TEXT,
            settings_json TEXT
        );
        CREATE TABLE team_connection_log (
            id TEXT PRIMARY KEY,
            server_id TEXT NOT NULL,
            steam_id TEXT NOT NULL,
            name TEXT NOT NULL,
            event TEXT NOT NULL,
            occurred_at INTEGER NOT NULL,
            created_at INTEGER NOT NULL
        );
        CREATE TABLE team_death_log (
            id TEXT PRIMARY KEY,
            server_id TEXT NOT NULL,
            steam_id TEXT NOT NULL,
            name TEXT NOT NULL,
            death_time INTEGER NOT NULL,
            grid TEXT,
            created_at INTEGER NOT NULL
        );
        CREATE TABLE users (id TEXT PRIMARY KEY);
        CREATE TABLE automation_rules (
            id TEXT PRIMARY KEY,
            enabled INTEGER NOT NULL
        );
        """
    )
    return conn


class FcmStatus(unittest.TestCase):
    def test_matches_rusttools_90_day_window(self):
        registered = datetime(2026, 7, 1, 22, 53, 34, tzinfo=timezone.utc)
        now = datetime(2026, 8, 14, 4, 46, 54, tzinfo=timezone.utc)
        status = compute_fcm_status(
            int(registered.timestamp()),
            now_ms=now.timestamp() * 1000,
        )
        self.assertTrue(status["configured"])
        self.assertFalse(status["expired"])
        self.assertFalse(status["warning"])
        self.assertEqual(status["days_remaining"], 47)
        self.assertTrue(str(status["expires_at"]).startswith("2026-09-29"))

    def test_warning_inside_14_days(self):
        now_ms = datetime(2026, 8, 14, tzinfo=timezone.utc).timestamp() * 1000
        registered_ms = now_ms - (90 - 10) * 86400000
        status = compute_fcm_status(registered_ms, now_ms=now_ms)
        self.assertEqual(status["days_remaining"], 10)
        self.assertTrue(status["warning"])
        self.assertFalse(status["expired"])

    def test_unix_ms_vs_seconds(self):
        self.assertEqual(unix_to_ms(1782946414), 1782946414000.0)
        self.assertEqual(unix_to_ms(1782946414000), 1782946414000.0)
        self.assertIsNone(unix_to_ms(0))
        self.assertTrue(ts_iso(1782946414).startswith("2026-07-01"))


class CollectSnapshot(unittest.TestCase):
    def setUp(self):
        self.conn = memory_db()
        self.now = datetime(2026, 8, 14, 12, 0, tzinfo=timezone.utc)
        self.now_ms = self.now.timestamp() * 1000
        self.now_sec = int(self.now.timestamp())
        self.conn.execute(
            """
            INSERT INTO fcm_credentials
            (id, label, config_encrypted, registered_at, is_active, created_at, updated_at)
            VALUES ('fcm-active', 'Chow FCM', 'secret-should-not-leak', ?, 1, ?, ?)
            """,
            (self.now_sec - 40 * 86400, self.now_sec, self.now_sec),
        )
        self.conn.execute(
            """
            INSERT INTO rust_servers
            (id, name, ip, port, is_active, rust_map_size, tracked_wipe_at,
             world_event_state_json, fcm_credential_id, player_id, updated_at)
            VALUES (
                'srv', 'RustLands', '1.2.3.4', 28019, 1, 5000, ?,
                ?, 'fcm-active', '7656119', ?
            )
            """,
            (
                self.now_sec - 86400,
                json.dumps(
                    {
                        "stats": {
                            "cargoLastSpawnAt": self.now_sec - 3600,
                            "heliLastDownAt": self.now_sec - 7200,
                        },
                        "oilSmallLastTriggeredAt": self.now_sec - 1800,
                    }
                ),
                self.now_sec,
            ),
        )
        self.conn.execute(
            """
            INSERT INTO rust_entities
            (id, server_id, entity_id, entity_type, name, display_name, settings_json)
            VALUES
            ('a1', 'srv', 1, 'smart_alarm', 'base-alarm', 'Base Alarm', ?),
            ('s1', 'srv', 2, 'smart_switch', 'gate', 'Gate', NULL)
            """,
            (json.dumps({"alarm": {"lastTriggeredAt": int(self.now_ms) - 5 * 60_000}}),),
        )
        self.conn.execute(
            """
            INSERT INTO team_connection_log
            (id, server_id, steam_id, name, event, occurred_at, created_at)
            VALUES ('c1', 'srv', '1', 'Damnshawty', 'connected', ?, ?)
            """,
            (self.now_sec - 120, self.now_sec - 120),
        )
        self.conn.execute(
            """
            INSERT INTO team_death_log
            (id, server_id, steam_id, name, death_time, grid, created_at)
            VALUES ('d1', 'srv', '2', 'ExhaustedDad', ?, 'L25', ?)
            """,
            (self.now_sec - 30, self.now_sec - 30),
        )
        self.conn.execute("INSERT INTO users (id) VALUES ('u1'), ('u2')")

    def tearDown(self):
        self.conn.close()

    def test_collect_alarms_team_fcm_world(self):
        data = collect(self.conn, now_ms=self.now_ms)
        blob = json.dumps(data)
        self.assertNotIn("secret-should-not-leak", blob)
        self.assertNotIn("config_encrypted", blob)

        fcm = data["health"]["fcm"]
        self.assertEqual(fcm["label"], "Chow FCM")
        self.assertTrue(fcm["configured"])
        self.assertEqual(fcm["days_remaining"], 50)
        self.assertFalse(fcm["warning"])

        creds = data["fcm_credentials"]
        self.assertEqual(creds[0]["label"], "Chow FCM")
        self.assertEqual(creds[0]["server_count"], 1)

        alarms = data["recent_alarms"]
        self.assertEqual(alarms[0]["name"], "Base Alarm")
        self.assertIsNotNone(alarms[0]["last_triggered_at"])

        kinds = [e["kind"] for e in data["recent_team_events"]]
        self.assertEqual(kinds[0], "died")
        self.assertEqual(data["recent_team_events"][0]["name"], "ExhaustedDad")
        self.assertEqual(data["recent_team_events"][0]["grid"], "L25")
        self.assertIn("joined", kinds)

        labels = [e["label"] for e in data["world_events"]]
        self.assertEqual(labels[0], "Small oil rig")
        self.assertIn("Cargo spawned", labels)
        self.assertEqual(data["inventory"]["alarms_paired"], 1)
        self.assertEqual(data["inventory"]["switches_paired"], 1)
        self.assertEqual(data["inventory"]["user_count"], 2)

    def test_world_event_summary_omits_trails(self):
        events = summarize_world_events(
            json.dumps({"stats": {"cargoLastSpawnAt": 1783100000, "trail": [{"x": 1}]}})
        )
        self.assertEqual(events[0]["label"], "Cargo spawned")
        self.assertTrue(all("trail" not in e for e in events))


if __name__ == "__main__":
    unittest.main()
