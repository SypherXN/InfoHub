#!/usr/bin/env python3
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from run import decide_quality, parse_docker_inspect, tls_status


class DockerInspect(unittest.TestCase):
    def test_running_container(self):
        payload = [
            {
                "State": {
                    "Running": True,
                    "Status": "running",
                    "StartedAt": "2026-08-23T04:25:26.106387602Z",
                    "Health": {},
                },
                "Config": {"Image": "efttools-web"},
            }
        ]
        got = parse_docker_inspect(payload)
        self.assertTrue(got["found"])
        self.assertTrue(got["running"])
        self.assertEqual(got["status"], "running")
        self.assertEqual(got["image"], "efttools-web")

    def test_unhealthy_is_not_running(self):
        payload = {
            "State": {"Running": True, "Status": "running", "Health": {"Status": "unhealthy"}},
            "Config": {"Image": "efttools-web"},
        }
        got = parse_docker_inspect(payload)
        self.assertFalse(got["running"])

    def test_exited(self):
        got = parse_docker_inspect({"State": {"Running": False, "Status": "exited"}, "Config": {}})
        self.assertTrue(got["found"])
        self.assertFalse(got["running"])


class TlsStatus(unittest.TestCase):
    def test_warning_window(self):
        now = datetime(2026, 8, 23, tzinfo=timezone.utc)
        soon = datetime(2026, 9, 1, tzinfo=timezone.utc)
        got = tls_status(soon, now)
        self.assertTrue(got["warning"])
        self.assertFalse(got["expired"])
        self.assertEqual(got["days_left"], 9)

    def test_expired(self):
        now = datetime(2026, 8, 23, tzinfo=timezone.utc)
        got = tls_status(datetime(2026, 8, 1, tzinfo=timezone.utc), now)
        self.assertTrue(got["expired"])
        self.assertFalse(got["ok"])


class Quality(unittest.TestCase):
    def test_ok_when_http_and_container_run(self):
        q, problems = decide_quality(
            {"ok": True},
            {"ok": True},
            {"available": True, "found": True, "running": True},
            {"warning": False, "expired": False},
        )
        self.assertEqual(q, "ok")
        self.assertEqual(problems, [])

    def test_error_when_local_http_down(self):
        q, problems = decide_quality(
            {"ok": False},
            None,
            {"available": True, "found": True, "running": True},
            None,
        )
        self.assertEqual(q, "error")
        self.assertIn("local http down", problems)

    def test_degraded_when_https_down(self):
        q, problems = decide_quality(
            {"ok": True},
            {"ok": False},
            {"available": True, "found": True, "running": True},
            {"warning": False, "expired": False},
        )
        self.assertEqual(q, "degraded")
        self.assertIn("https down", problems)

    def test_skips_docker_when_cli_missing(self):
        q, problems = decide_quality(
            {"ok": True},
            None,
            {"available": False, "found": False, "running": False},
            None,
        )
        self.assertEqual(q, "ok")
        self.assertEqual(problems, [])


class CollectSmoke(unittest.TestCase):
    def test_collect_uses_http_and_docker_hooks(self):
        from run import collect

        http = {"ok": True, "status_code": 200, "latency_ms": 1.2, "app_title": True}
        docker = {
            "available": True,
            "found": True,
            "running": True,
            "status": "running",
            "name": "efttools-web",
        }
        with patch("run.probe_http", return_value=http), patch("run.inspect_docker", return_value=docker):
            result = collect(
                {
                    "probe_url": "http://127.0.0.1:8088/",
                    "public_host": "",
                    "container_name": "efttools-web",
                    "tls_probe_addr": "127.0.0.1",
                    "tls_probe_port": 443,
                }
            )
        self.assertEqual(result["quality"], "ok")
        self.assertTrue(result["data"]["http"]["ok"])
        self.assertTrue(result["data"]["docker"]["running"])
        self.assertIsNone(result["data"]["https"])


class MergeSettings(unittest.TestCase):
    def test_stdin_overrides_defaults(self):
        from run import merge_settings

        cfg = merge_settings({"settings": {"public_host": "efttools.example.com", "tls_probe_port": "8443"}})
        self.assertEqual(cfg["public_host"], "efttools.example.com")
        self.assertEqual(cfg["tls_probe_port"], 8443)
        self.assertEqual(cfg["container_name"], "efttools-web")


if __name__ == "__main__":
    unittest.main()
