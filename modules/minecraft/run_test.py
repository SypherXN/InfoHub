import inspect
import json
import os
import socket
import tempfile
import threading
import unittest
from datetime import timezone

import run

HERE = os.path.dirname(os.path.abspath(__file__))

PAYLOAD = {
    "version": {"name": "Paper 26.2", "protocol": 767},
    "players": {"online": 2, "max": 20, "sample": [{"id": "a", "name": "Alice"}, {"name": "Bob"}]},
    "description": {"text": "Wong's ", "extra": [{"text": "Private Factions", "color": "gold"}]},
}

NOT_RUNNING = {"running": False, "pid": None, "uptime_seconds": None, "memory_mb": None}
RUNNING = {"running": True, "pid": 4321, "uptime_seconds": 3600, "memory_mb": 4096.5}


class FakeSlpServer:
    """Tiny loopback status server: reads handshake + request, writes a status response."""

    def __init__(self, payload):
        self.payload = payload
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(1)
        self.port = self.sock.getsockname()[1]
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _serve(self):
        try:
            conn, _ = self.sock.accept()
        except OSError:
            return
        with conn:
            conn.settimeout(3)
            for _ in range(2):
                length = run.read_varint_socket(conn)
                run.recv_exact(conn, length)
            raw = json.dumps(self.payload).encode("utf-8")
            body = run.encode_varint(0) + run.encode_varint(len(raw)) + raw
            conn.sendall(run.encode_varint(len(body)) + body)

    def close(self):
        self.sock.close()


class ProtocolTests(unittest.TestCase):
    def test_varint_roundtrip_and_bytes(self):
        self.assertEqual(run.encode_varint(0), b"\x00")
        self.assertEqual(run.encode_varint(127), b"\x7f")
        self.assertEqual(run.encode_varint(128), b"\x80\x01")
        self.assertEqual(run.encode_varint(255), b"\xff\x01")
        self.assertEqual(run.encode_varint(-1), b"\xff\xff\xff\xff\x0f")
        for value in (0, 1, 127, 128, 255, 25566, 2_000_000):
            encoded = run.encode_varint(value)
            self.assertEqual(run.decode_varint(encoded), (value, len(encoded)))
        self.assertEqual(run.decode_varint(b"\xff\x01", 0)[0], 255)
        with self.assertRaises(ValueError):
            run.decode_varint(b"\x80")

    def test_status_packet_handcrafted(self):
        raw = json.dumps(PAYLOAD, separators=(",", ":")).encode("utf-8")
        body = b"\x00" + run.encode_varint(len(raw)) + raw
        payload = run.parse_status_packet(body)
        self.assertEqual(payload["version"]["name"], "Paper 26.2")
        for bad in (b"\x01\x00", b"\x00\xff"):
            with self.assertRaises(ValueError):
                run.parse_status_packet(bad)

    def test_slp_query_against_local_server(self):
        server = FakeSlpServer(PAYLOAD)
        try:
            payload, latency = run.slp_query("127.0.0.1", server.port, 3.0)
        finally:
            server.close()
        self.assertIsInstance(latency, float)
        self.assertGreaterEqual(latency, 0.0)
        summary = run.status_summary(payload)
        self.assertEqual(summary["version"], "Paper 26.2")
        self.assertEqual(summary["protocol"], 767)
        self.assertEqual(summary["online"], 2)
        self.assertEqual(summary["max"], 20)
        self.assertEqual(summary["names"], ["Alice", "Bob"])
        self.assertEqual(summary["motd"], "Wong's Private Factions")

    def test_slp_query_refused(self):
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        with self.assertRaises(OSError):
            run.slp_query("127.0.0.1", port, 0.5)

    def test_status_summary_caps_names(self):
        payload = {"players": {"online": 25, "max": 20, "sample": [{"name": f"p{i}"} for i in range(25)]}}
        summary = run.status_summary(payload)
        self.assertEqual(len(summary["names"]), run.MAX_NAMES)
        self.assertIsNone(summary["motd"])
        self.assertIsNone(summary["version"])


class MotdTests(unittest.TestCase):
    def test_section_codes(self):
        self.assertEqual(run.strip_motd("\u00a7a\u00a7lHello \u00a7rWorld"), "Hello World")
        self.assertEqual(run.strip_motd("\u00a7x\u00a7f\u00a7f\u00a7a\u00a7b\u00a7c\u00a7dRGB"), "RGB")

    def test_chat_components(self):
        component = {"text": "Wong's ", "extra": [{"text": "Private ", "color": "gold"}, {"text": "Factions"}]}
        self.assertEqual(run.strip_motd(component), "Wong's Private Factions")
        self.assertEqual(run.strip_motd('{"text":"JSON motd"}'), "JSON motd")
        self.assertEqual(run.strip_motd([{"text": "one "}, {"text": "two"}]), "one two")
        self.assertEqual(run.strip_motd({"extra": [{"text": "nested"}]}), "nested")

    def test_empty_and_truncation(self):
        self.assertIsNone(run.strip_motd(None))
        self.assertIsNone(run.strip_motd("   "))
        self.assertEqual(len(run.strip_motd("x" * 500) or ""), run.MAX_TEXT)


class PropertiesTests(unittest.TestCase):
    SAMPLE = """#Minecraft server properties
server-ip=100.71.3.94
server-port=25566
max-players=20
rcon.password=SUPER-SECRET
enable-rcon=true
motd=Wong's Private Factions
"""

    def test_only_requested_keys(self):
        props = run.parse_properties(self.SAMPLE)
        self.assertEqual(
            props,
            {"server-ip": "100.71.3.94", "server-port": "25566", "max-players": "20"},
        )
        self.assertNotIn("SUPER-SECRET", json.dumps(props))

    def test_no_secret_in_source_or_output(self):
        self.assertNotIn("rcon.password", inspect.getsource(run))
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "server.properties"), "w", encoding="utf-8") as handle:
                handle.write(self.SAMPLE)
            captured = {}

            def ping(host, port, timeout):
                captured["target"] = (host, port)
                return PAYLOAD, 4.2

            result = run.collect(
                {"server_dir": tmp, "host": "", "port": 0, "timeout_seconds": 3},
                ping=ping,
                process=lambda _dir: RUNNING,
                log_summary=lambda _path, _now: run.empty_logs(),
                crash_summary=lambda _dir: {"count": 0, "latest_at": None},
                now=lambda: 1_700_000_000.0,
            )
        self.assertEqual(captured["target"], ("100.71.3.94", 25566))
        self.assertNotIn("SUPER-SECRET", json.dumps(result))
        self.assertEqual(result["quality"], "ok")
        self.assertEqual(result["data"]["players"]["max"], 20)

    def test_resolve_target_defaults(self):
        self.assertEqual(run.resolve_target({"host": "", "port": 0}, {}), ("127.0.0.1", 25565))
        self.assertEqual(run.resolve_target({"host": "", "port": 0}, {"server-ip": "", "server-port": "25566"}), ("127.0.0.1", 25566))
        self.assertEqual(run.resolve_target({"host": "host.local", "port": 1234}, {"server-port": "9"}), ("host.local", 1234))


class LogTests(unittest.TestCase):
    def test_counts_and_last_error(self):
        text = "\n".join(
            [
                "[10:00:00] [Server thread/WARN]: Can't keep up! Is the server overloaded? Running 2000ms behind",
                "[10:00:01] [Server thread/ERROR]: Failed to load \u00a7cchunk",
                "[10:00:02] [Server thread/WARN]: something else",
                "[10:00:03] [Server thread/INFO]: Done (2.1s)!",
                "[10:00:04] [Server thread/ERROR]: " + "x" * 300,
            ]
        )
        logs = run.summarize_log(text, 12)
        self.assertEqual(logs["errors_recent"], 2)
        self.assertEqual(logs["warnings_recent"], 2)
        self.assertEqual(logs["cant_keep_up_recent"], 1)
        self.assertEqual(logs["age_seconds"], 12)
        self.assertEqual(len(logs["last_error"]), run.MAX_TEXT)
        self.assertTrue(logs["last_error"].endswith("x"))

    def test_last_error_strips_codes(self):
        logs = run.summarize_log("[10:00:01] [Server thread/ERROR]: bad \u00a7cchunk", 0)
        self.assertEqual(logs["last_error"], "[10:00:01] [Server thread/ERROR]: bad chunk")

    def test_missing_log_is_null(self):
        self.assertEqual(run.read_log_summary(os.path.join(HERE, "nope", "latest.log"), 1.0), run.empty_logs())

    def test_tail_reads_only_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "latest.log")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("[00:00:00] [Server thread/ERROR]: old failure\n")
                handle.write("[00:00:01] [Server thread/INFO]: padding\n" * 8000)
                handle.write("[00:00:02] [Server thread/ERROR]: recent failure\n")
            self.assertGreater(os.path.getsize(path), run.LOG_TAIL_BYTES)
            logs = run.read_log_summary(path, os.path.getmtime(path) + 5)
        self.assertEqual(logs["errors_recent"], 1)
        self.assertEqual(logs["last_error"], "[00:00:02] [Server thread/ERROR]: recent failure")
        self.assertEqual(logs["age_seconds"], 5)


class CrashTests(unittest.TestCase):
    def test_counts_and_newest(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("crash-2026-01-01.txt", "crash-2026-02-02.txt"):
                with open(os.path.join(tmp, name), "w", encoding="utf-8") as handle:
                    handle.write("boom")
            os.utime(os.path.join(tmp, "crash-2026-02-02.txt"), (1_800_000_000, 1_800_000_000))
            summary = run.read_crash_summary(tmp)
        self.assertEqual(summary["count"], 2)
        self.assertTrue(summary["latest_at"].endswith("Z"))

    def test_missing_dir(self):
        self.assertEqual(run.read_crash_summary(os.path.join(HERE, "nope")), {"count": 0, "latest_at": None})


class ProcessTests(unittest.TestCase):
    WINDOWS_JSON = json.dumps(
        {
            "ProcessId": 4321,
            "CommandLine": '"C:\\Program Files\\Java\\bin\\java.exe" -Xmx16G -jar paper.jar nogui',
            "WorkingSetSize": 4_294_967_296,
            "UptimeSeconds": 3600,
        }
    )

    def test_windows_parse(self):
        rows = run.parse_windows_processes(self.WINDOWS_JSON)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["pid"], 4321)
        self.assertEqual(rows[0]["memory_mb"], 4096.0)
        self.assertEqual(rows[0]["uptime_seconds"], 3600)
        self.assertEqual(run.parse_windows_processes("not json"), [])
        self.assertEqual(run.parse_windows_processes(""), [])

    def test_select_by_pid_then_cmdline(self):
        rows = [
            {"pid": 10, "cmdline": r"C:\java.exe -jar other.jar", "uptime_seconds": 1, "memory_mb": 1.0},
            {"pid": 20, "cmdline": r'java.exe -jar "C:\mcf-server\sakura\26.2\paper.jar"', "uptime_seconds": 2, "memory_mb": 2.0},
        ]
        self.assertEqual(run.select_process(rows, r"C:\mcf-server\sakura\26.2", "20")["pid"], 20)
        self.assertEqual(run.select_process(rows, r"C:\mcf-server\sakura\26.2", "")["pid"], 20)
        self.assertFalse(run.select_process(rows, r"C:\elsewhere", "99")["running"])
        self.assertFalse(run.select_process([], r"C:\mcf-server\sakura\26.2", "")["running"])

    def test_probe_injected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "pid.txt"), "w", encoding="utf-8") as handle:
                handle.write("4321\n")
            rows = run.parse_windows_processes(self.WINDOWS_JSON)
            result = run.probe_process(tmp, list_processes=lambda: rows, read_text=run.read_file_text)
        self.assertEqual(result["pid"], 4321)
        self.assertTrue(result["running"])

    def test_unix_parse(self):
        text = "  123  409600  3600 java -Xmx16G -jar paper.jar\n  9  1  1 nginx -g daemon off;\n"
        rows = run.parse_unix_processes(text)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["pid"], 123)
        self.assertEqual(rows[0]["memory_mb"], 400.0)


class ActivityTests(unittest.TestCase):
    UTC = timezone.utc
    # 2023-11-14 22:13:20Z
    MTIME = 1_700_000_000.0

    def parse(self, lines, **kwargs):
        return run.parse_activity("\n".join(lines), kwargs.pop("mtime", self.MTIME), tz=self.UTC, **kwargs)

    def test_join_leave_chat_newest_first(self):
        events = self.parse(
            [
                "[22:00:01 INFO]: Alice joined the game",
                "[22:05:00 INFO]: <Alice> hello there",
                "[22:10:00 INFO]: Alice left the game",
            ]
        )
        self.assertEqual(
            events,
            [
                {"at": "2023-11-14T22:10:00Z", "type": "leave", "player": "Alice"},
                {"at": "2023-11-14T22:05:00Z", "type": "chat", "player": "Alice", "text": "hello there"},
                {"at": "2023-11-14T22:00:01Z", "type": "join", "player": "Alice"},
            ],
        )

    def test_not_secure_prefix(self):
        events = self.parse(["[22:05:00 INFO]: [Not Secure] <Bob> hi <3"])
        self.assertEqual(events[0]["type"], "chat")
        self.assertEqual(events[0]["player"], "Bob")
        self.assertEqual(events[0]["text"], "hi <3")

    def test_ignored_lines(self):
        events = self.parse(
            [
                "[22:00:00 INFO]: UUID of player Alice is 1-2-3",
                "[22:00:00 INFO]: Alice[/1.2.3.4:5] logged in with entity id 7 at ([w]1, 2, 3)",
                "[22:00:01 INFO]: Alice issued server command: /home",
                "[22:00:02 WARN]: Can't keep up!",
                "not a log line",
                "[22:00:03 INFO]: <Alice> ",
            ]
        )
        self.assertEqual(events, [])

    def test_date_rolls_back_past_midnight(self):
        events = self.parse(
            [
                "[23:59:50 INFO]: Alice joined the game",
                "[00:00:10 INFO]: Bob joined the game",
                "[22:00:00 INFO]: Carol joined the game",
            ]
        )
        self.assertEqual(
            [e["at"] for e in events],
            ["2023-11-14T22:00:00Z", "2023-11-14T00:00:10Z", "2023-11-13T23:59:50Z"],
        )

    def test_unknown_mtime_gives_null_at(self):
        events = run.parse_activity("[22:00:00 INFO]: Alice joined the game", None)
        self.assertEqual(events, [{"at": None, "type": "join", "player": "Alice"}])

    def test_cap_keeps_newest_and_clamps_chat(self):
        lines = [f"[22:00:{i:02d} INFO]: <P> msg{i}" for i in range(40)]
        lines.append("[22:01:00 INFO]: <P> " + "x" * 500)
        events = self.parse(lines)
        self.assertEqual(len(events), run.MAX_ACTIVITY)
        self.assertEqual(len(events[0]["text"]), run.MAX_CHAT)
        self.assertEqual(events[1]["text"], "msg39")
        self.assertEqual(self.parse(lines, limit=2)[1]["text"], "msg39")

    def test_read_log_activity_and_collect(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "logs"))
            path = os.path.join(tmp, "logs", "latest.log")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("[10:00:00 INFO]: Alice joined the game\n")
            events = run.read_log_activity(path)
            self.assertEqual(events[0]["type"], "join")
            self.assertEqual(run.read_log_activity(os.path.join(tmp, "missing.log")), [])
            result = run.collect(
                {"server_dir": tmp, "host": "127.0.0.1", "port": 1, "timeout_seconds": 1},
                ping=lambda h, p, t: (PAYLOAD, 1.0),
                process=lambda _d: RUNNING,
            )
            self.assertEqual(result["data"]["activity"][0]["player"], "Alice")

    def test_formerly_known_as(self):
        events = self.parse(
            [
                "[22:00:00 INFO]: NewName joined the game (formerly known as OldName)",
                "[22:01:00 INFO]: NewName left the game (formerly known as OldName)",
            ]
        )
        self.assertEqual([(e["type"], e["player"]) for e in events], [("leave", "NewName"), ("join", "NewName")])

    def test_non_bmp_output_is_trimmed_to_budget(self):
        lines = [f"[22:00:00 INFO]: <{chr(0x1F600) * 100}{i}> " + chr(0x1F600) * 500 for i in range(30)]
        events = self.parse(lines)
        self.assertEqual(len(events), 30)
        logs = dict(run.empty_logs(), errors_recent=2)
        result = run.collect(
            {"server_dir": "x", "host": "127.0.0.1", "port": 1, "timeout_seconds": 1},
            ping=lambda h, p, t: (PAYLOAD, 1.0),
            process=lambda _d: RUNNING,
            log_summary=lambda _p, _n: logs,
            crash_summary=lambda _d: {"count": 0, "latest_at": None},
            activity=lambda _p, _n: events,
        )
        out = run.build_output(result)
        size = len(json.dumps(out).encode())
        self.assertLess(size, 32768)
        self.assertLessEqual(size, run.OUTPUT_BUDGET)
        kept = out["data"]["activity"]
        self.assertGreater(len(kept), 0)
        self.assertLess(len(kept), 30)
        self.assertEqual(kept, events[: len(kept)])
        self.assertEqual(out["data"]["logs"]["errors_recent"], 2)
        self.assertTrue(out["data"]["process"]["running"])
        self.assertTrue(out["data"]["server"]["up"])

    def test_worst_case_output_fits_manifest_limit(self):
        lines = [f"[22:00:00 INFO]: <Player{i}> " + "é" * 500 for i in range(60)]
        result = run.collect(
            {"server_dir": "x", "host": "127.0.0.1", "port": 1, "timeout_seconds": 1},
            ping=lambda h, p, t: (PAYLOAD, 1.0),
            process=lambda _d: RUNNING,
            log_summary=lambda _p, _n: run.empty_logs(),
            crash_summary=lambda _d: {"count": 0, "latest_at": None},
            activity=lambda _p, _n: self.parse(lines),
        )
        self.assertLess(len(json.dumps(result["data"]).encode()), 32768)


class QualityTests(unittest.TestCase):
    CFG = {"server_dir": "does-not-exist", "host": "127.0.0.1", "port": 25566, "timeout_seconds": 3}

    def _collect(self, ping, process, log_summary=None, crash_summary=None):
        return run.collect(
            dict(self.CFG),
            ping=ping,
            process=process,
            log_summary=log_summary or (lambda _path, _now: run.empty_logs()),
            crash_summary=crash_summary or (lambda _dir: {"count": 0, "latest_at": None}),
            now=lambda: 1_700_000_000.0,
        )

    def test_ok(self):
        result = self._collect(lambda h, p, t: (PAYLOAD, 12.5), lambda _d: RUNNING)
        self.assertEqual(result["quality"], "ok")
        self.assertIsNone(result["error"])
        data = result["data"]
        self.assertTrue(data["server"]["up"])
        self.assertEqual(data["server"]["latency_ms"], 12.5)
        self.assertEqual(data["players"]["online"], 2)
        self.assertEqual(data["players"]["names"], ["Alice", "Bob"])
        self.assertEqual(data["process"]["memory_mb"], 4096.5)
        self.assertEqual(data["fetched_at"], "2023-11-14T22:13:20Z")

    def test_logs_and_crashes_do_not_degrade(self):
        logs = dict(run.empty_logs(), errors_recent=1, warnings_recent=4, cant_keep_up_recent=3, age_seconds=0)
        result = self._collect(
            lambda h, p, t: (PAYLOAD, 1.0),
            lambda _d: RUNNING,
            log_summary=lambda _path, _now: logs,
            crash_summary=lambda _dir: {"count": 4, "latest_at": "2026-01-01T00:00:00Z"},
        )
        self.assertEqual(result["quality"], "ok")
        self.assertEqual(result["data"]["logs"]["cant_keep_up_recent"], 3)
        self.assertEqual(result["data"]["crashes"]["count"], 4)

    def test_degraded_when_ping_fails_but_process_runs(self):
        def ping(host, port, timeout):
            raise OSError("connection refused")

        result = self._collect(ping, lambda _d: RUNNING)
        self.assertEqual(result["quality"], "degraded")
        self.assertIn("connection refused", result["error"])
        data = result["data"]
        self.assertFalse(data["server"]["up"])
        self.assertIsNotNone(data["server"]["error"])
        self.assertIsNone(data["players"]["online"])
        self.assertIsNone(data["players"]["max"])
        self.assertEqual(data["players"]["names"], [])
        self.assertTrue(data["process"]["running"])

    def test_error_when_ping_fails_and_process_down(self):
        def ping(host, port, timeout):
            raise TimeoutError("timed out")

        result = self._collect(ping, lambda _d: NOT_RUNNING)
        self.assertEqual(result["quality"], "error")
        self.assertIn("not running", result["error"])
        data = result["data"]
        self.assertEqual(
            set(data),
            {"source", "fetched_at", "server", "players", "process", "logs", "activity", "crashes"},
        )
        self.assertEqual(
            set(data["server"]),
            {"up", "host", "port", "version", "protocol", "motd", "latency_ms", "error"},
        )
        self.assertEqual(set(data["players"]), {"online", "max", "names"})
        self.assertEqual(set(data["process"]), {"running", "pid", "uptime_seconds", "memory_mb"})
        self.assertEqual(
            set(data["logs"]),
            {"errors_recent", "warnings_recent", "cant_keep_up_recent", "last_error", "age_seconds"},
        )
        self.assertEqual(set(data["crashes"]), {"count", "latest_at"})
        self.assertEqual(data["source"], "minecraft")


class ManifestTests(unittest.TestCase):
    def test_module_json_matches_schema(self):
        with open(os.path.join(HERE, "module.json"), "r", encoding="utf-8") as handle:
            manifest = json.load(handle)
        allowed = {
            "id", "version", "name", "description", "ui_page_id", "schema_version",
            "executable", "default_interval_seconds", "timeout_seconds", "max_output_bytes", "capabilities",
        }
        self.assertLessEqual(set(manifest), allowed)
        for key in ("id", "version", "name", "ui_page_id", "schema_version", "executable"):
            self.assertIn(key, manifest)
        self.assertEqual(manifest["id"], "minecraft")
        self.assertEqual(manifest["ui_page_id"], "minecraft")
        self.assertEqual(manifest["executable"], "run.py")
        self.assertEqual(manifest["default_interval_seconds"], 30)
        self.assertEqual(manifest["timeout_seconds"], 15)
        self.assertEqual(manifest["max_output_bytes"], 32768)
        self.assertIsInstance(manifest["capabilities"], list)

    def test_config_example_has_no_secret(self):
        with open(os.path.join(HERE, "config.example.json"), "r", encoding="utf-8") as handle:
            cfg = json.load(handle)
        self.assertEqual(set(cfg), {"server_dir", "host", "port", "timeout_seconds"})
        self.assertNotIn("password", json.dumps(cfg).lower())
        self.assertNotIn("rcon", json.dumps(cfg).lower())


class MainTests(unittest.TestCase):
    def test_bad_server_dir_returns_error_json(self):
        """The brief's smoke: missing server_dir -> valid JSON, quality error, no traceback."""
        import io
        from unittest import mock

        stdin = io.StringIO('{"host_id":"x","settings":{"server_dir":"does-not-exist"}}')
        stdout = io.StringIO()

        def refused(host, port, timeout):
            raise OSError("connection refused")

        with (
            mock.patch.object(run.sys, "stdin", stdin),
            mock.patch.object(run.sys, "stdout", stdout),
            mock.patch.object(run, "slp_query", refused),
            mock.patch.object(run, "default_java_processes", lambda: []),
        ):
            code = run.main()
        self.assertEqual(code, 0)
        out = json.loads(stdout.getvalue())
        self.assertEqual(out["quality"], "error")
        self.assertEqual(out["data"]["source"], "minecraft")
        self.assertFalse(out["data"]["server"]["up"])
        self.assertFalse(out["data"]["process"]["running"])
        self.assertIn("error", out)

    def test_invalid_stdin_json(self):
        import io
        from unittest import mock

        stdout = io.StringIO()
        with (
            mock.patch.object(run.sys, "stdin", io.StringIO("not json")),
            mock.patch.object(run.sys, "stdout", stdout),
        ):
            code = run.main()
        self.assertEqual(code, 0)
        out = json.loads(stdout.getvalue())
        self.assertEqual(out["quality"], "error")
        self.assertEqual(out["data"], {})


if __name__ == "__main__":
    unittest.main()
