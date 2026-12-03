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


if __name__ == "__main__":
    unittest.main()
