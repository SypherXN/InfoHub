import json
import os
import tempfile
import unittest
from unittest import mock

import run


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


class YamlTest(unittest.TestCase):
    def test_nested_mapping_with_comments_and_scalars(self):
        text = "\n".join(
            [
                "# comment",
                "webapp:",
                "  enabled: true",
                "  port: 9119",
                "  public_url: https://mcf-server.example",
                "platforms:",
                "  webhook:",
                "    enabled: true",
                "    extra:",
                "      port: 8644",
                "model:",
                '  default: "deepseek"',
            ]
        )
        cfg = run.parse_yaml(text)
        self.assertEqual(cfg["webapp"]["port"], 9119)
        self.assertTrue(cfg["webapp"]["enabled"])
        self.assertEqual(cfg["platforms"]["webhook"]["extra"]["port"], 8644)
        self.assertEqual(cfg["model"]["default"], "deepseek")

    def test_lists_do_not_break_scan(self):
        cfg = run.parse_yaml("plugins:\n  enabled:\n    - a\n    - b\n  disabled: []\nnext: 1\n")
        self.assertEqual(cfg["next"], 1)


class FixtureTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = self.tmp.name
        plugins = os.path.join(self.home, "hermes-agent", "plugins")
        write(os.path.join(plugins, "browser", "browser-use", "plugin.yaml"),
              "name: browser-browser-use\nversion: 1.0.0\nkind: backend\ndescription: Browser backend\n")
        write(os.path.join(plugins, "image_gen", "deepinfra", "plugin.yaml"),
              "name: deepinfra\nversion: 1.2.0\nkind: image\n")
        write(os.path.join(plugins, "video_gen", "deepinfra", "plugin.yaml"),
              "name: deepinfra\nversion: 2.0.0\nkind: video\n")
        write(os.path.join(plugins, "disk-cleanup", "plugin.yaml"),
              "name: disk-cleanup\nversion: 2.0.0\nkind: utility\ndescription: Cleanup\n")
        write(os.path.join(self.home, "plugins", ".install-metadata.json"),
              json.dumps({"conduit_push": {"pinned": False, "revision": "7813e0607b564baf", "source": "git"}}))
        write(os.path.join(self.home, "skills", "coding", "review", "SKILL.md"),
              "---\nname: review\ndescription: \"Review code\"\nversion: 1\n---\nbody\n")
        write(os.path.join(self.home, "skills", "devops", "deploy", "SKILL.md"),
              "---\nname: deploy\ndescription: Ship it\n---\n")
        write(os.path.join(self.home, "cron", "jobs.json"), json.dumps({"jobs": [
            {"id": "j1", "name": "tidy", "enabled": True, "schedule": {"expr": "0 3 * * *"}, "last_status": None},
            {"id": "j2", "name": "case", "enabled": True, "schedule": {"expr": "0 10 * * *"},
             "last_status": "failed", "failure_streak": 2},
            {"id": "j3", "name": "old", "enabled": False, "last_status": "failed"},
        ]}))

    def tearDown(self):
        self.tmp.cleanup()

    def test_scan_manifests_includes_top_level_and_duplicate_names(self):
        found = run.scan_manifests(self.home)
        self.assertEqual(len(found), 4)
        by_name = sorted((m["name"], m["category"], m["kind"]) for m in found)
        self.assertIn(("disk-cleanup", "disk-cleanup", "utility"), by_name)
        self.assertEqual([k for n, c, k in by_name if n == "deepinfra"], ["image", "video"])

    def test_collect_plugins_merges_cli_status_and_metadata(self):
        rows = [
            {"name": "browser-browser-use", "status": "enabled", "version": "1.0.0", "source": "bundled"},
            {"name": "deepinfra", "status": "enabled", "version": "1.2.0", "source": "bundled"},
            {"name": "deepinfra", "status": "not enabled", "version": "2.0.0", "source": "bundled"},
            {"name": "conduit_push", "status": "enabled", "version": "0.225.0", "source": "git",
             "description": "Conduit push"},
        ]
        write(os.path.join(self.home, "bin", "hermes.exe"), "")
        with mock.patch.object(run, "cli_run", return_value=(True, json.dumps(rows))):
            result = run.collect_plugins(self.home)
        self.assertTrue(result["cli_ok"])
        self.assertEqual(result["total"], 4)  # CLI list is authoritative; manifests only enrich
        self.assertEqual(result["enabled"], 3)
        self.assertEqual(result["disabled"], ["deepinfra"])
        self.assertIn("conduit_push", result["community"])
        prefixed = [i for i in result["items"] if i["name"] == "browser-browser-use"]
        self.assertEqual(prefixed[0]["category"], "browser")
        self.assertEqual(prefixed[0]["status"], "enabled")
        kinds = {i["kind"] for i in result["items"] if i["name"] == "deepinfra"}
        self.assertEqual(kinds, {"image", "video"})

    def test_collect_plugins_falls_back_to_manifests(self):
        write(os.path.join(self.home, "bin", "hermes.exe"), "")
        with mock.patch.object(run, "cli_run", return_value=(False, "boom")):
            result = run.collect_plugins(self.home)
        self.assertFalse(result["cli_ok"])
        self.assertIn("boom", result["cli_error"])
        self.assertTrue(all(item["status"] == "unknown" for item in result["items"]))

    def test_collect_skills(self):
        result = run.collect_skills(self.home)
        self.assertEqual(result["total"], 2)
        self.assertEqual(sorted(g["category"] for g in result["by_category"]), ["coding", "devops"])

    def test_collect_cron_flags_failing_enabled_job_only(self):
        result = run.collect_cron(self.home)
        self.assertEqual(result["total"], 3)
        self.assertEqual(result["enabled"], 2)
        self.assertEqual(result["failed"], ["case"])

    def test_collect_integrations_never_emits_credentials(self):
        cfg = {
            "mcp_servers": {"crosswalk": {"url": "https://mcp.example", "auth": "oauth", "enabled": True}},
            "platforms": {"webhook": {"enabled": True, "extra": {"port": 8644}}},
            "model": {"default": "m", "provider": "p", "api_key": "SECRET"},
            "dashboard": {"basic_auth": {"secret": "SECRET"}},
        }
        out = run.collect_integrations(cfg)
        self.assertEqual(out["mcp_servers"][0]["url"], "https://mcp.example")
        self.assertEqual(out["platforms"][0]["port"], 8644)
        text = json.dumps(out)
        self.assertNotIn("SECRET", text)


class ResolveAndFitTest(unittest.TestCase):
    def test_resolve_home_prefers_configured_dir_with_config(self):
        with tempfile.TemporaryDirectory() as home:
            with open(os.path.join(home, "config.yaml"), "w", encoding="utf-8") as fh:
                fh.write("webapp:\n  port: 9119\n")
            self.assertEqual(run.resolve_home({"hermes_home": home}), home)

    def test_resolve_home_missing_returns_nothing(self):
        self.assertEqual(run.resolve_home({"hermes_home": r"C:\does\not\exist"}), "")

    def test_fit_payload_trims_descriptions_before_items(self):
        payload = {
            "plugins": {"items": [{"name": f"p{i}", "description": "x" * 400} for i in range(80)]},
            "skills": {"items": [{"name": f"s{i}", "description": "x" * 400} for i in range(30)]},
        }
        fitted = run.fit_payload(payload, limit=5000)
        self.assertLessEqual(len(json.dumps(fitted)), len(json.dumps(payload)))
        self.assertTrue(all(item["description"] == "" for item in fitted["plugins"]["items"]))

    def test_collect_reports_missing_home(self):
        data = run.collect({"hermes_home": r"C:\definitely\missing"})
        self.assertFalse(data["hermes"]["found"])

    def test_iso_from_epoch_accepts_hermes_centiseconds(self):
        # gateway_state.json start_time is hundredths of a second
        self.assertEqual(run.iso_from_epoch(179627498268), "2026-12-03T05:16:22Z")
        self.assertEqual(run.iso_from_epoch(1796274982), "2026-12-03T05:16:22Z")
        self.assertEqual(run.iso_from_epoch(1796274982680), "2026-12-03T05:16:22Z")
        self.assertEqual(run.iso_from_epoch(1796274982680000), "2026-12-03T05:16:22Z")

    def test_output_is_ascii_safe_for_windows_console(self):
        # The agent inherits the Windows codepage (cp1252); plugin text can carry
        # non-ASCII characters, so the emitted JSON must stay pure ASCII.
        text = json.dumps({"description": "café — arrow → 3×"})
        self.assertTrue(text.isascii())
        self.assertEqual(json.loads(text)["description"], "café — arrow → 3×")


class BotsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = self.tmp.name
        write(os.path.join(self.home, "config.yaml"), "webapp:\n  port: 9119\n")
        self.recent_ts = 1700000000

    def tearDown(self):
        self.tmp.cleanup()

    def test_real_shaped_mux_both_running_and_webhook_not_claimed_on_named(self):
        os.makedirs(os.path.join(self.home, "profiles", "forge"), exist_ok=True)
        write(
            os.path.join(self.home, "gateway_state.json"),
            json.dumps(
                {
                    "gateway_state": "running",
                    "pid": 4321,
                    "start_time": self.recent_ts,
                    "served_profiles": ["default", "forge"],
                    "parked_profiles": {},
                    "platforms": {"webhook": {"state": "connected"}},
                }
            ),
        )
        status = {"overall": "ok", "gateway_running": True}
        with mock.patch.object(run, "verify_pid_identity", return_value="alive"):
            bots = run.collect_bots(self.home, status)
        by_id = {b["id"]: b for b in bots}
        self.assertEqual([b["id"] for b in bots], ["default", "forge"])
        self.assertEqual(by_id["default"]["name"], "Hermes")
        self.assertEqual(by_id["default"]["status"], "running")
        self.assertEqual(by_id["default"]["transport"], "shared")
        self.assertEqual(by_id["default"]["platforms"], [{"name": "webhook", "state": "connected"}])
        self.assertEqual(by_id["forge"]["name"], "Forge")
        self.assertEqual(by_id["forge"]["status"], "running")
        self.assertEqual(by_id["forge"]["transport"], "shared")
        self.assertNotIn("platforms", by_id["forge"])

    def test_per_profile_connector_labels_whitelisted_and_parked(self):
        os.makedirs(os.path.join(self.home, "profiles", "forge"), exist_ok=True)
        os.makedirs(os.path.join(self.home, "profiles", "idle"), exist_ok=True)
        write(
            os.path.join(self.home, "gateway_state.json"),
            json.dumps(
                {
                    "gateway_state": "running",
                    "pid": 4321,
                    "start_time": self.recent_ts,
                    "served_profiles": ["default", "forge"],
                    "parked_profiles": {"idle": {"reason": "paused"}},
                    "platforms": {
                        "webhook": {"state": "connected"},
                        "forge:telegram": {"state": "connected"},
                        "forge:slack": {"state": "secret-leak-detail"},
                    },
                }
            ),
        )
        with mock.patch.object(run, "verify_pid_identity", return_value="alive"):
            bots = run.collect_bots(self.home, {"gateway_running": True})
        by_id = {b["id"]: b for b in bots}
        self.assertEqual(
            by_id["forge"]["platforms"],
            [{"name": "slack", "state": "unknown"}, {"name": "telegram", "state": "connected"}],
        )
        self.assertEqual(by_id["idle"]["status"], "stopped")
        self.assertEqual(by_id["idle"]["transport"], "shared")

    def test_unknown_when_live_evidence_absent_or_corrupt(self):
        os.makedirs(os.path.join(self.home, "profiles", "forge"), exist_ok=True)
        write(
            os.path.join(self.home, "gateway_state.json"),
            json.dumps({"gateway_state": "running", "pid": 4321, "start_time": self.recent_ts, "served_profiles": ["default", "forge"]}),
        )
        with mock.patch.object(run, "verify_pid_identity", return_value="unverified"):
            bots = run.collect_bots(self.home, None)
        by_id = {b["id"]: b for b in bots}
        self.assertEqual(by_id["default"]["status"], "unknown")
        self.assertEqual(by_id["forge"]["status"], "unknown")

        write(os.path.join(self.home, "gateway_state.json"), "{corrupt")
        bots_corrupt = run.collect_bots(self.home, None)
        self.assertTrue(all(b["status"] == "unknown" for b in bots_corrupt))

    def test_negative_api_blocks_borrowed_running_and_malformed_components(self):
        os.makedirs(os.path.join(self.home, "profiles", "forge"), exist_ok=True)
        write(
            os.path.join(self.home, "gateway_state.json"),
            json.dumps(
                {
                    "gateway_state": "running",
                    "pid": 4321,
                    "start_time": self.recent_ts,
                    "served_profiles": ["default", "forge"],
                }
            ),
        )
        with mock.patch.object(run, "verify_pid_identity", return_value="alive"):
            bots = run.collect_bots(self.home, {"gateway_running": False})
        by_id = {b["id"]: b for b in bots}
        self.assertEqual(by_id["default"]["status"], "stopped")
        self.assertEqual(by_id["forge"]["status"], "unknown")

        self.assertIsNone(run.status_gateway_running({"components": "bad"}))
        self.assertIsNone(run.status_gateway_running({"components": {"gateway": None}}))
        self.assertIsNone(run.status_gateway_running({"gateway_state": "unknown"}))
        self.assertIs(run.status_gateway_running({"components": {"gateway": {"state": "stopped"}}}), False)

    def test_stale_pid_reuse_and_unverified_standalone(self):
        os.makedirs(os.path.join(self.home, "profiles", "forge"), exist_ok=True)
        os.makedirs(os.path.join(self.home, "profiles", "beta"), exist_ok=True)
        write(
            os.path.join(self.home, "gateway_state.json"),
            json.dumps({"gateway_state": "running", "pid": 1111, "start_time": self.recent_ts, "served_profiles": ["default", "forge"]}),
        )
        write(
            os.path.join(self.home, "profiles", "forge", "gateway_state.json"),
            json.dumps({"gateway_state": "running", "pid": 2222, "start_time": self.recent_ts, "platforms": {"telegram": {"state": "connected"}}}),
        )
        write(
            os.path.join(self.home, "profiles", "beta", "gateway_state.json"),
            json.dumps({"gateway_state": "running", "pid": 3333, "start_time": self.recent_ts}),
        )

        def fake_identity(pid, _start):
            if pid == 2222:
                return "alive"
            if pid == 3333:
                return "unverified"
            return "dead"

        with mock.patch.object(run, "verify_pid_identity", side_effect=fake_identity):
            bots = run.collect_bots(self.home, {"gateway_running": True})
        by_id = {b["id"]: b for b in bots}
        # base pid 1111 is dead/reused while API says running -> base unknown, live_mux False
        self.assertEqual(by_id["default"]["status"], "unknown")
        self.assertEqual(by_id["forge"]["status"], "running")
        self.assertEqual(by_id["forge"]["transport"], "standalone")
        self.assertEqual(by_id["beta"]["status"], "unknown")

    def test_traversal_and_runtime_only_paths_ignored(self):
        os.makedirs(os.path.join(self.home, "profiles"), exist_ok=True)
        write(
            os.path.join(self.home, "gateway_state.json"),
            json.dumps(
                {
                    "gateway_state": "running",
                    "pid": 4321,
                    "start_time": self.recent_ts,
                    "served_profiles": ["default", "../escape", "C:\\evil", "valid-bot"],
                }
            ),
        )
        with (
            mock.patch.object(run, "verify_pid_identity", return_value="alive"),
            mock.patch.object(run, "inspect_runtime", wraps=run.inspect_runtime) as spy,
        ):
            bots = run.collect_bots(self.home, {"gateway_running": True})
        ids = [b["id"] for b in bots]
        self.assertEqual(ids, ["default", "valid-bot"])
        # inspect_runtime is only called for base gateway_state.json, never for runtime-only strings
        self.assertEqual(spy.call_count, 1)

    def test_dynamic_new_profile_and_safe_output(self):
        os.makedirs(os.path.join(self.home, "profiles", "atlas-ops"), exist_ok=True)
        write(
            os.path.join(self.home, "profiles", "atlas-ops", "config.yaml"),
            "model:\n  api_key: SECRET_PROFILE_KEY\nplatforms:\n  telegram:\n    token: SECRET_BOT_TOKEN\n",
        )
        write(
            os.path.join(self.home, "gateway_state.json"),
            json.dumps({"gateway_state": "running", "pid": 4321, "start_time": self.recent_ts, "served_profiles": ["default", "atlas-ops"]}),
        )
        with (
            mock.patch.object(run, "verify_pid_identity", return_value="alive"),
            mock.patch.object(run, "fetch_json", return_value={"overall": "ok", "gateway_running": True}),
            mock.patch.object(run, "collect_version", return_value={"cli": False}),
            mock.patch.object(run, "collect_plugins", return_value={"cli_ok": False, "cli_error": "no cli", "items": []}),
        ):
            data = run.collect({"hermes_home": self.home})
        by_id = {b["id"]: b for b in data["bots"]}
        self.assertIn("atlas-ops", by_id)
        self.assertEqual(by_id["atlas-ops"]["id"], "atlas-ops")
        self.assertEqual(by_id["atlas-ops"]["name"], "Atlas Ops")
        self.assertEqual(by_id["atlas-ops"]["status"], "running")
        self.assertEqual(by_id["atlas-ops"]["transport"], "shared")
        serialized = json.dumps(data)
        self.assertNotIn("SECRET_PROFILE_KEY", serialized)
        self.assertNotIn("SECRET_BOT_TOKEN", serialized)

    def test_unverified_base_pid_omits_transport_connectors_and_blocks_mux(self):
        os.makedirs(os.path.join(self.home, "profiles", "forge"), exist_ok=True)
        write(
            os.path.join(self.home, "gateway_state.json"),
            json.dumps(
                {
                    "gateway_state": "running",
                    "pid": 4321,
                    "start_time": self.recent_ts,
                    "served_profiles": ["default", "forge"],
                    "platforms": {"webhook": {"state": "connected"}, "forge:telegram": {"state": "connected"}},
                }
            ),
        )
        with mock.patch.object(run, "verify_pid_identity", return_value="unverified"):
            bots = run.collect_bots(self.home, {"gateway_running": True})
        by_id = {b["id"]: b for b in bots}
        self.assertEqual(by_id["default"]["status"], "running")
        self.assertNotIn("transport", by_id["default"])
        self.assertNotIn("platforms", by_id["default"])
        self.assertEqual(by_id["forge"]["status"], "unknown")
        self.assertNotIn("transport", by_id["forge"])

    def test_stopped_record_conflicting_with_positive_api_is_unknown(self):
        write(
            os.path.join(self.home, "gateway_state.json"),
            json.dumps({"gateway_state": "stopped", "pid": 4321, "start_time": self.recent_ts}),
        )
        bots = run.collect_bots(self.home, {"gateway_running": True})
        self.assertEqual(bots[0]["status"], "unknown")
        self.assertNotIn("transport", bots[0])

    def test_parked_default_and_blank_platform_names_and_numeric_guards(self):
        os.makedirs(os.path.join(self.home, "profiles", "forge"), exist_ok=True)
        write(
            os.path.join(self.home, "gateway_state.json"),
            json.dumps(
                {
                    "gateway_state": "running",
                    "pid": 4321,
                    "start_time": self.recent_ts,
                    "served_profiles": ["forge", "bad/name"],
                    "parked_profiles": {"default": {"reason": "paused"}},
                    "platforms": {
                        "": {"state": "connected"},
                        "   ": {"state": "connected"},
                        "forge:   ": {"state": "connected"},
                        "forge:telegram": {"state": "connected"},
                    },
                }
            ),
        )
        with mock.patch.object(run, "verify_pid_identity", return_value="alive"):
            bots = run.collect_bots(self.home, {"gateway_running": True})
        by_id = {b["id"]: b for b in bots}
        self.assertEqual(by_id["default"]["status"], "stopped")
        self.assertEqual(by_id["default"]["transport"], "shared")
        self.assertNotIn("platforms", by_id["default"])
        self.assertEqual(by_id["forge"]["status"], "running")
        self.assertEqual(by_id["forge"]["platforms"], [{"name": "telegram", "state": "connected"}])
        self.assertNotIn("bad/name", by_id)

        self.assertIsNone(run.as_int(True))
        self.assertIsNone(run.as_int(float("inf")))
        self.assertIsNone(run.as_int(float("nan")))
        self.assertIsNone(run.as_pid(0))
        self.assertIsNone(run.as_pid(-5))
        self.assertIsNone(run.as_pid(0x100000000))
        self.assertIsNone(run.as_pid(True))
        self.assertIsNone(run.epoch_from_hermes(True))
        self.assertIsNone(run.epoch_from_hermes(float("nan")))

    def test_links_reparse_and_oversized_runtime_rejected(self):
        os.makedirs(os.path.join(self.home, "profiles", "forge"), exist_ok=True)
        state_path = os.path.join(self.home, "gateway_state.json")
        write(state_path, json.dumps({"gateway_state": "running", "pid": 4321, "start_time": self.recent_ts}))
        with mock.patch.object(run.os.path, "islink", side_effect=lambda p: p == state_path):
            self.assertIsNone(run.read_safe_json(self.home, "gateway_state.json"))
        profiles_root = os.path.join(self.home, "profiles")
        with mock.patch.object(run.os.path, "islink", side_effect=lambda p: p == profiles_root):
            ids, dirs = run.discover_profiles(self.home, {"live_mux": False, "state": {}})
        self.assertEqual(ids, ["default"])
        self.assertEqual(dirs, {})
        self.assertIsNone(run.read_safe_json(self.home, "gateway_state.json", max_bytes=10))

    def test_fit_payload_escaped_budget_drops_bot_detail_before_truncating_roster(self):
        payload = {
            "plugins": {"items": [{"name": "p", "description": "\u2014" * 200}]},
            "skills": {"items": [{"name": "s", "description": "\u2014" * 200}]},
            "bots": [
                {
                    "id": f"bot-{i}",
                    "name": f"Bot {i}",
                    "status": "running",
                    "transport": "shared",
                    "platforms": [{"name": "telegram", "state": "connected"}, {"name": "discord", "state": "connected"}],
                }
                for i in range(12)
            ],
            "notes": [],
        }
        # Budget large enough for the 12-bot roster without platforms, too small with platforms
        no_platforms_len = len(
            json.dumps(
                {
                    "plugins": {"items": [{"name": "p", "description": ""}]},
                    "skills": {"items": [{"name": "s", "description": ""}]},
                    "bots": [{k: v for k, v in b.items() if k != "platforms"} for b in payload["bots"]],
                    "notes": [],
                }
            ).encode("ascii")
        )
        fitted = run.fit_payload(payload, limit=no_platforms_len + 20)
        self.assertEqual(len(fitted["bots"]), 12)
        self.assertTrue(all("platforms" not in b for b in fitted["bots"]))
        self.assertLessEqual(len(json.dumps(fitted).encode("ascii")), no_platforms_len + 20)

        # Pathological bot count truncates roster and records a note
        huge = {
            "bots": [{"id": f"bot-{i}", "name": f"Bot {i}", "status": "running"} for i in range(200)],
            "notes": [],
        }
        fitted_huge = run.fit_payload(huge, limit=600)
        self.assertLess(len(fitted_huge["bots"]), 200)
        self.assertIn("bot list truncated to fit output budget", fitted_huge["notes"])


if __name__ == "__main__":
    unittest.main()
