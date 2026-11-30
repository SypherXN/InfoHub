import json
import os
import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone

from run import read_sessions
from status import (
    build_snapshot,
    chamber_facts,
    crd_status,
    model_matches,
    opencode_db_from_image,
    parse_listeners,
    parse_service_state,
    parse_tasklist,
    remote_clients,
    session_query,
    session_table,
    summarize_sessions,
)

NETSTAT = """
  TCP    127.0.0.1:54122        0.0.0.0:0              LISTENING       48540
  TCP    0.0.0.0:8080           0.0.0.0:0              LISTENING       99
  TCP    [::1]:57123            [::]:0                 LISTENING       29628
"""

TASKLIST = """
"opencode.exe","48540","Console","1","100,000 K"
"OpenChamber.exe","29628","Console","1","80,000 K"
"remoting_host.exe","6996","Services","0","12,000 K"
"""


class StatusTests(unittest.TestCase):
    def test_parsers(self):
        listeners = parse_listeners(NETSTAT)
        self.assertIn(("127.0.0.1", 54122, 48540), listeners)
        self.assertIn(("::1", 57123, 29628), listeners)
        procs = parse_tasklist(TASKLIST)
        self.assertEqual(procs["opencode.exe"], [48540])
        self.assertEqual(procs["openchamber.exe"], [29628])
        self.assertEqual(parse_service_state("STATE              : 4  RUNNING\n"), "running")
        self.assertEqual(parse_service_state("OpenService FAILED 1060:\nThe specified service does not exist"), "missing")

    def test_model_and_db_path(self):
        self.assertTrue(model_matches("Qwen3.8-27B", "qwen 3.8 27b"))
        self.assertFalse(model_matches("qwen3.6-27b", "qwen3.8-27b"))
        path = opencode_db_from_image(r"C:\Users\someone\.opencode\bin\opencode.exe")
        self.assertEqual(path, r"C:\Users\someone\.local\share\opencode\opencode.db")
        self.assertIsNone(opencode_db_from_image(r"C:\Tools\opencode.exe"))

    def test_session_query_omits_title(self):
        query = session_query(["id", "title", "parent_id", "directory", "model", "time_updated", "time_archived"], "session_v2")
        self.assertIsNotNone(query)
        assert query is not None
        self.assertNotIn("title", query)
        self.assertIn("FROM session_v2", query)
        self.assertIn("WHERE time_archived IS NULL", query)
        self.assertIsNone(session_query(["id", "title"]))
        self.assertIsNone(session_query(["time_updated"], "session_message"))
        self.assertEqual(session_table(["session", "session_v2", "message"]), "session_v2")
        self.assertEqual(session_table(["message", "session"]), "session")

    def test_sessions_skip_reviewer_and_archived(self):
        now = 1_700_000_000_000
        rows = [
            {
                "directory": r"C:\work\InfoHub",
                "parent_id": None,
                "model": '{"id":"qwen3.8-27b","providerID":"ninfer"}',
                "agent": "build",
                "time_updated": now - 1000,
                "time_archived": None,
                "time_idle": now - 5000,
            },
            {"directory": r"C:\work\opencode-reviewer", "parent_id": None, "time_updated": now, "time_archived": None},
            {"directory": r"C:\work\old", "parent_id": None, "time_updated": now, "time_archived": now},
            {"directory": r"C:\work\InfoHub", "parent_id": "parent", "time_updated": now, "time_archived": None},
        ]
        summary = summarize_sessions(rows, now)
        self.assertTrue(summary["known"])
        self.assertEqual(summary["open"], 1)
        self.assertEqual(summary["children"], 1)
        self.assertEqual(summary["busy"], 1)
        self.assertEqual(summary["active"]["project"], "InfoHub")
        self.assertEqual(summary["active"]["provider"], "ninfer")
        self.assertEqual(summary["active"]["model"], "qwen3.8-27b")


class SnapshotTests(unittest.TestCase):
    def test_snapshot_flags_leak_and_wrong_model(self):
        facts = {
            "fetched_at": "2026-10-04T00:00:00Z",
            "now_ms": 1_700_000_000_000,
            "listeners": parse_listeners(NETSTAT),
            "processes": parse_tasklist(TASKLIST),
            "service_text": "STATE              : 4  RUNNING\n",
            "models_http": True,
            "models_payload": {"data": [{"id": "other-model", "n_ctx": 65536}]},
            "chamber_probed": True,
            "chamber_payload": {
                "status": "ok",
                "openchamberVersion": "2.1.0",
                "runtime": "desktop",
                "openCodeRunning": True,
                "isOpenCodeReady": True,
                "openCodePort": 54122,
            },
            "sessions": [],
            "sessions_error": False,
        }
        snap = build_snapshot({"expected_model": "qwen3.8-27b", "ninfer_port": 8080}, facts)
        self.assertEqual(snap["quality"], "degraded")
        self.assertIn("ninfer listening off loopback", snap["problems"])
        self.assertIn("ninfer up without qwen3.8-27b", snap["problems"])
        self.assertEqual(snap["data"]["opencode"]["listen"], "loopback")
        self.assertEqual(snap["data"]["openchamber"]["listen"], "loopback")
        self.assertEqual(snap["data"]["openchamber"]["health"]["version"], "2.1.0")
        self.assertEqual(snap["data"]["chrome_remote_desktop"]["state"], "online")
        self.assertFalse(snap["data"]["ninfer"]["loaded"])
        self.assertEqual(snap["data"]["ninfer"]["addr"], "0.0.0.0:8080")

    def test_snapshot_ok_when_expected_model_is_loaded(self):
        facts = {
            "fetched_at": "2026-10-04T00:00:00Z",
            "now_ms": 0,
            "listeners": [("127.0.0.1", 8080, 5)],
            "processes": {},
            "service_text": "The specified service does not exist as an installed service. FAILED 1060",
            "models_http": True,
            "models_payload": {"data": [{"id": "Qwen3.8-27B", "meta": {"n_ctx": 150000}}]},
            "chamber_probed": False,
            "sessions": None,
            "sessions_error": False,
        }
        snap = build_snapshot({}, facts)
        self.assertEqual(snap["quality"], "ok")
        self.assertTrue(snap["data"]["ninfer"]["loaded"])
        self.assertEqual(snap["data"]["ninfer"]["profile"], "150k")
        self.assertEqual(snap["data"]["chrome_remote_desktop"]["state"], "missing")
        self.assertFalse(snap["data"]["opencode"]["up"])

    def test_unreadable_sessions_degrade(self):
        snap = build_snapshot({}, {"sessions_error": True, "processes": {"opencode.exe": [1]}})
        self.assertEqual(snap["quality"], "degraded")
        self.assertEqual(snap["data"]["opencode"]["sessions"]["known"], False)

    def test_chamber_and_crd_and_clients(self):
        self.assertFalse(chamber_facts(None)["ok"])
        self.assertEqual(crd_status("stopped", False, False)["state"], "stopped")
        now = datetime(2026, 10, 4, tzinfo=timezone.utc)
        clients = remote_clients(
            {"clients": [{"label": "Phone", "devicePlatform": "ios", "lastUsedAt": "2026-10-04T00:05:00Z"}]},
            now,
        )
        self.assertEqual(clients["paired"], 1)
        self.assertTrue(clients["recent"])


class ReadSessionsTests(unittest.TestCase):
    def test_reads_status_columns_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "sample.db")
            con = sqlite3.connect(path)
            con.execute(
                "CREATE TABLE session (parent_id TEXT, directory TEXT, agent TEXT, model TEXT, time_updated INTEGER, time_archived INTEGER, title TEXT)"
            )
            con.execute(
                "CREATE TABLE session_v2 (parent_id TEXT, directory TEXT, agent TEXT, model TEXT, time_updated INTEGER, time_archived INTEGER, title TEXT)"
            )
            con.execute(
                "INSERT INTO session VALUES (NULL, ?, 'build', ?, 10, NULL, 'legacy title')",
                (r"C:\work\Old", '{"id":"old"}'),
            )
            con.execute(
                "INSERT INTO session_v2 VALUES (NULL, ?, 'build', ?, 10, NULL, 'secret title')",
                (r"C:\work\InfoHub", '{"id":"qwen3.8-27b","providerID":"ninfer"}'),
            )
            con.commit()
            con.close()
            rows = read_sessions(path)
        self.assertIsNotNone(rows)
        assert rows is not None
        self.assertEqual(len(rows), 1)
        self.assertNotIn("title", rows[0])
        self.assertNotIn("secret", json.dumps(rows))
        self.assertEqual(rows[0]["directory"], r"C:\work\InfoHub")


if __name__ == "__main__":
    unittest.main()
