#!/usr/bin/env python3
"""Unit tests for the Kestrel collector. No live HTTP."""

import unittest

from run import (
    PROFILES,
    classify_listen,
    decide_quality,
    gpu_from_lhm,
    model_facts,
    parse_backend,
    parse_listening,
    profile_from_nctx,
    token_snapshot,
)


class ClassifyListen(unittest.TestCase):
    def test_loopback_v4(self):
        self.assertEqual(classify_listen("127.0.0.1:8080"), "loopback")

    def test_loopback_v6(self):
        self.assertEqual(classify_listen("[::1]:8080"), "loopback")

    def test_leak(self):
        self.assertEqual(classify_listen("0.0.0.0:8080"), "leak")
        self.assertEqual(classify_listen("192.168.1.50:8080"), "leak")

    def test_none(self):
        self.assertIsNone(classify_listen(None))
        self.assertIsNone(classify_listen(""))


class ProfileFromNctx(unittest.TestCase):
    def test_known_profiles(self):
        self.assertEqual(profile_from_nctx(65536), "64k")
        self.assertEqual(profile_from_nctx(150000), "150k")
        self.assertEqual(profile_from_nctx(262144), "262k")
        self.assertEqual(PROFILES[65536], "64k")

    def test_unknown_and_bad_values(self):
        self.assertEqual(profile_from_nctx(128000), "unknown")
        self.assertIsNone(profile_from_nctx(None))
        self.assertIsNone(profile_from_nctx("not-a-number"))


class ParseBackend(unittest.TestCase):
    def test_marker_wins_over_provider(self):
        text = 'model_provider = "openai"\n# >>> CODEX_BACKEND ninfer # local\n'
        self.assertEqual(parse_backend(text), "ninfer")

    def test_model_provider(self):
        text = '\n  model_provider = "shim"  \n'
        self.assertEqual(parse_backend(text), "shim")

    def test_missing_is_unknown(self):
        self.assertEqual(parse_backend(None), "unknown")
        self.assertEqual(parse_backend(""), "unknown")
        self.assertEqual(parse_backend('model = "qwen3"\n'), "unknown")

    def test_empty_marker_is_unknown(self):
        self.assertEqual(parse_backend('# >>> CODEX_BACKEND   \n'), "unknown")


class ModelFacts(unittest.TestCase):
    def test_ninfer_catalog(self):
        got = model_facts({"data": [{"id": "qwen3.8-27b", "max_model_len": 150000, "meta": {"n_ctx": 150000}}]})
        self.assertTrue(got["up"])
        self.assertEqual(got["model_id"], "qwen3.8-27b")
        self.assertEqual(got["n_ctx"], 150000)

    def test_shim_catalog(self):
        got = model_facts({"models": [{"slug": "qwen3.8-27b", "context_window": 65536}]})
        self.assertTrue(got["up"])
        self.assertEqual(got["model_id"], "qwen3.8-27b")
        self.assertEqual(got["n_ctx"], 65536)

    def test_empty_is_down(self):
        self.assertFalse(model_facts(None)["up"])


class ParseListening(unittest.TestCase):
    def test_listening_not_pid_column(self):
        line = "  TCP    127.0.0.1:8080         0.0.0.0:0              LISTENING       7092"
        self.assertEqual(parse_listening(line), ("127.0.0.1", 8080))

    def test_ignores_remote_port(self):
        line = "  TCP    100.64.55.66:52295     100.78.169.24:8080     ESTABLISHED     33804"
        self.assertIsNone(parse_listening(line))


class LhmGpu(unittest.TestCase):
    def test_nvidia_vram_and_package_power(self):
        payload = {
            "Text": "NVIDIA GeForce RTX 5090",
            "Children": [
                {
                    "Text": "GPU Package",
                    "Type": "Power",
                    "SensorId": "/gpu-nvidia/0/power/0",
                    "Value": "36.7 W",
                },
                {
                    "Text": "GPU Memory Used",
                    "Type": "SmallData",
                    "SensorId": "/gpu-nvidia/0/smalldata/1",
                    "Value": "31092.0 MB",
                },
                {
                    "Text": "GPU Core",
                    "Type": "Power",
                    "SensorId": "/gpu-amd/0/power/0",
                    "Value": "49.0 W",
                },
            ],
        }
        got = gpu_from_lhm(payload)
        self.assertIsNotNone(got)
        self.assertEqual(got["name"], "NVIDIA GeForce RTX 5090")
        self.assertEqual(got["power_w"], 36.7)
        self.assertAlmostEqual(got["mem_used_mib"], 31092.0 * 1_000_000 / (1024 * 1024), places=1)

    def test_ignores_tree_without_nvidia_gpu(self):
        self.assertIsNone(gpu_from_lhm({"Text": "CPU", "Children": []}))


class TokenSnapshot(unittest.TestCase):
    def test_session_is_active_profile_and_lifetime_includes_archives(self):
        import os
        import tempfile

        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, "logs"))
            with open(os.path.join(root, "logs", "token-lifetime.json"), "w", encoding="utf-8") as fh:
                fh.write(
                    '{"files":{'
                    '"ninfer-150k.err.log":{"requests":2,"prompt":100,"output":20,"cache":5,"live_tps":40},'
                    '"ninfer-262k.err.log":{"requests":9,"prompt":900,"output":90,"cache":1,"live_tps":9},'
                    '"shim-usage.jsonl":{"requests":1,"prompt":10,"output":4,"cache":0}'
                    "}}"
                )
            got = token_snapshot(root, "150k")
        self.assertEqual(got["decode_tps"], 40.0)
        self.assertEqual(got["session"]["requests"], 3)
        self.assertEqual(got["session"]["total"], 134)
        self.assertEqual(got["lifetime"]["requests"], 12)
        self.assertEqual(got["lifetime"]["total"], 1124)


class DecideQuality(unittest.TestCase):
    def test_ok_when_all_quiet(self):
        quality, problems = decide_quality("loopback", True, True)
        self.assertEqual(quality, "ok")
        self.assertEqual(problems, [])

    def test_ok_when_both_down(self):
        quality, problems = decide_quality(None, False, False)
        self.assertEqual(quality, "ok")
        self.assertEqual(problems, [])

    def test_degraded_on_leak(self):
        quality, problems = decide_quality("leak", False, False)
        self.assertEqual(quality, "degraded")
        self.assertIn("ninfer listening off loopback", problems)

    def test_degraded_when_shim_down_while_ninfer_up(self):
        quality, problems = decide_quality("loopback", True, False)
        self.assertEqual(quality, "degraded")
        self.assertIn("shim down while ninfer up", problems)

    def test_both_problems(self):
        quality, problems = decide_quality("leak", True, False)
        self.assertEqual(quality, "degraded")
        self.assertEqual(len(problems), 2)

    def test_probe_errors_degrade(self):
        quality, problems = decide_quality(None, False, False, ["netstat probe failed"])
        self.assertEqual(quality, "degraded")
        self.assertEqual(problems, ["netstat probe failed"])


class ProbeFailures(unittest.TestCase):
    def test_listeners_reports_netstat_failure(self):
        import run
        from unittest import mock

        errors = []
        with mock.patch.object(run, "run_hidden", return_value=None):
            found = run.listeners({8080}, errors)
        self.assertEqual(found, {8080: []})
        self.assertEqual(errors, ["netstat probe failed"])

    def test_listeners_empty_output_is_not_error(self):
        import run
        from unittest import mock

        errors = []
        with mock.patch.object(run, "run_hidden", return_value=""):
            run.listeners({8080}, errors)
        self.assertEqual(errors, [])

    def test_client_apps_reports_tasklist_failure(self):
        import run
        from unittest import mock

        errors = []
        with mock.patch.object(run.platform, "system", return_value="Windows"), \
                mock.patch.object(run, "run_hidden", return_value=None):
            apps = run.client_apps(errors)
        self.assertEqual(apps, {"opencode": False, "openchamber": False})
        self.assertEqual(errors, ["tasklist probe failed"])

    def test_collect_degraded_when_probes_fail(self):
        import run
        from unittest import mock

        cfg = {"models_url": "u", "shim_url": "s", "ninfer_root": "/nonexistent"}
        down = {"up": False}
        with mock.patch.object(run, "probe_models", return_value=down), \
                mock.patch.object(run, "run_hidden", return_value=None), \
                mock.patch.object(run.platform, "system", return_value="Windows"), \
                mock.patch.object(run, "gpu_status", return_value=None):
            result = run.collect(cfg)
        self.assertEqual(result["quality"], "degraded")
        self.assertIn("netstat probe failed", result["problems"])
        self.assertIn("tasklist probe failed", result["problems"])


if __name__ == "__main__":
    unittest.main()

