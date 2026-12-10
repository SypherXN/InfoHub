#!/usr/bin/env python3
import os
import tempfile
import unittest
from unittest import mock

from run import extract_cli_result, looks_like_ookla


class LooksLikeOokla(unittest.TestCase):
    def test_skips_python_script(self):
        with tempfile.NamedTemporaryFile(delete=False) as f:
            f.write(b"#!/usr/bin/python3\nprint('nope')\n")
            path = f.name
        try:
            self.assertFalse(looks_like_ookla(path))
        finally:
            os.unlink(path)

    def test_accepts_elf(self):
        with tempfile.NamedTemporaryFile(delete=False) as f:
            f.write(b"\x7fELF" + b"\x00" * 20)
            path = f.name
        try:
            self.assertTrue(looks_like_ookla(path))
        finally:
            os.unlink(path)

    def test_accepts_pe(self):
        with tempfile.NamedTemporaryFile(delete=False) as f:
            f.write(b"MZ" + b"\x00" * 20)
            path = f.name
        try:
            self.assertTrue(looks_like_ookla(path))
        finally:
            os.unlink(path)


class ExtractCliResult(unittest.TestCase):
    def test_ookla_json(self):
        parsed = extract_cli_result(
            {
                "download": {"bandwidth": 12_500_000},
                "upload": {"bandwidth": 6_250_000},
                "ping": {"latency": 12.5},
                "server": {"name": "Dallas, TX"},
            }
        )
        self.assertEqual(parsed["provider"], "ookla")
        self.assertEqual(parsed["download_mbps"], 100.0)
        self.assertEqual(parsed["upload_mbps"], 50.0)
        self.assertEqual(parsed["ping_ms"], 12.5)

    def test_python_cli_json_still_parses(self):
        parsed = extract_cli_result({"download": 25_000_000, "upload": 10_000_000, "ping": 9.1})
        self.assertEqual(parsed["provider"], "speedtest-cli")
        self.assertEqual(parsed["download_mbps"], 25.0)


class RunCliDeadline(unittest.TestCase):
    def test_single_deadline_caps_each_attempt(self):
        import run

        timeouts = []

        def fake_run(cmd, **kw):
            timeouts.append(kw["timeout"])
            raise run.subprocess.TimeoutExpired(cmd, kw["timeout"])

        with mock.patch.object(run, "cli_paths", return_value=["a", "b"]), \
                mock.patch.object(run.subprocess, "run", side_effect=fake_run):
            self.assertIsNone(run.run_cli(30))
        self.assertEqual(len(timeouts), 4)
        self.assertTrue(all(t <= 30 for t in timeouts))

    def test_expired_deadline_stops_attempts(self):
        import run

        calls = []
        with mock.patch.object(run, "cli_paths", return_value=["a", "b"]), \
                mock.patch.object(run.subprocess, "run", side_effect=lambda *a, **k: calls.append(1)):
            self.assertIsNone(run.run_cli(0))
        self.assertEqual(calls, [])


class UploadFailureDegrades(unittest.TestCase):
    def test_upload_error_reports_degraded(self):
        import io
        import json
        import run

        cfg = {"mode": "download", "timeout_seconds": 5}
        res = {"download_mbps": 100.0, "upload_mbps": None, "upload_error": "upload failed: boom"}
        out = io.StringIO()
        with mock.patch.object(run, "merge_settings", return_value=cfg), \
                mock.patch.object(run, "run_https_sample", return_value=res), \
                mock.patch.object(run.sys, "stdin", io.StringIO("{}")), \
                mock.patch.object(run.sys, "stdout", out):
            run.main()
        payload = json.loads(out.getvalue())
        self.assertEqual(payload["quality"], "degraded")
        self.assertIn("upload failed", payload["error"])

    def test_https_sample_records_upload_error(self):
        import run

        cfg = {"download_url": "https://speed.cloudflare.com/__down", "timeout_seconds": 5,
               "download_bytes": 1, "download_streams": 1, "ping_probes": 1, "upload_bytes": 1000}
        with mock.patch.object(run, "run_download", return_value={"download_mbps": 50.0}), \
                mock.patch.object(run, "measure_ping", return_value=1.0), \
                mock.patch.object(run, "run_upload", side_effect=OSError("nope")):
            r = run.run_https_sample(cfg)
        self.assertIn("nope", r["upload_error"])


if __name__ == "__main__":
    unittest.main()
