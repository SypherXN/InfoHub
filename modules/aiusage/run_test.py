import json
import os
import tempfile
import unittest

import run

SAMPLE = {
    "schemaVersion": 1,
    "updatedAt": "2026-12-02T08:36:00.556Z",
    "sources": {
        "go": {
            "authenticated": True,
            "stale": False,
            "error": None,
            "availability": "available",
            "windows": [{"name": "rolling", "usedPercent": 4, "state": "ok", "resetsAt": "2026-12-02T12:04:04.000Z"}],
        },
        "zen": {
            "authenticated": True,
            "windows": [{"name": "credits_balance", "balanceUSD": 11.34011908, "usedPercent": None, "state": "ok"}],
        },
    },
}


def write(data, directory):
    path = os.path.join(directory, "opencode-usage.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    return path


class AiUsageTest(unittest.TestCase):
    def cfg(self, path):
        return {"usage_file": path, "stale_seconds": 3600}

    def test_normalizes_providers_and_balance(self):
        with tempfile.TemporaryDirectory() as d:
            out = run.collect(self.cfg(write(SAMPLE, d)))
        self.assertEqual(out["quality"], "ok")
        providers = {p["id"]: p for p in out["data"]["providers"]}
        self.assertEqual(providers["go"]["label"], "OpenCode Go")
        self.assertEqual(providers["go"]["windows"][0]["used_percent"], 4.0)
        self.assertEqual(providers["zen"]["windows"][0]["balance_usd"], 11.34)
        self.assertIsNone(providers["zen"]["windows"][0]["used_percent"])

    def test_provider_error_degrades(self):
        data = json.loads(json.dumps(SAMPLE))
        data["sources"]["go"]["error"] = "auth expired"
        with tempfile.TemporaryDirectory() as d:
            out = run.collect(self.cfg(write(data, d)))
        self.assertEqual(out["quality"], "degraded")
        self.assertIn("OpenCode Go: auth expired", out["error"])

    def test_old_file_degrades(self):
        with tempfile.TemporaryDirectory() as d:
            path = write(SAMPLE, d)
            old = os.path.getmtime(path) - 7200
            os.utime(path, (old, old))
            out = run.collect(self.cfg(path))
        self.assertEqual(out["quality"], "degraded")
        self.assertIn("not updated", out["error"])

    def test_missing_file_errors(self):
        with tempfile.TemporaryDirectory() as d:
            out = run.collect(self.cfg(os.path.join(d, "nope.json")))
        self.assertEqual(out["quality"], "error")


if __name__ == "__main__":
    unittest.main()
