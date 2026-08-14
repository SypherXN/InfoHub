#!/usr/bin/env python3
import json
import os
import unittest
from io import StringIO
from unittest.mock import patch

from run import (
    DEFAULT_CAPS,
    auth_ready,
    build_report,
    evaluate_caps,
    is_local_auth,
    mql_query,
    network_percent,
    parse_imds,
    percentile,
    reclaim_risk,
    worst_reclaim,
)


def inst(**over):
    base = {
        "name": "box",
        "ocid": "ocid1.instance.oc1..x",
        "state": "RUNNING",
        "shape": "VM.Standard.A1.Flex",
        "ocpus": 2,
        "memory_gb": 12,
        "region": "us-ashburn-1",
        "cpu_p95": 45.0,
        "memory_p95": 40.0,
        "net_in_bps": 1_000_000,
        "net_out_bps": 500_000,
    }
    base.update(over)
    return base


class Reclaim(unittest.TestCase):
    def test_busy_cpu_is_low_risk(self):
        self.assertEqual(reclaim_risk("RUNNING", 45, 5, 1, True), "low")

    def test_busy_memory_on_a1_is_low_risk(self):
        self.assertEqual(reclaim_risk("RUNNING", 5, 40, 1, True), "low")

    def test_e2_ignores_memory(self):
        self.assertEqual(reclaim_risk("RUNNING", 5, None, 1, False), "likely")

    def test_all_idle_is_likely(self):
        self.assertEqual(reclaim_risk("RUNNING", 5, 4, 2, True), "likely")

    def test_idle_cpu_missing_network_is_possible(self):
        self.assertEqual(reclaim_risk("RUNNING", 5, 4, None, True), "possible")

    def test_stopped(self):
        self.assertEqual(reclaim_risk("STOPPED", 50, 50, 50, True), "stopped")

    def test_missing_cpu_unknown(self):
        self.assertEqual(reclaim_risk("RUNNING", None, 4, 1, True), "unknown")

    def test_worst_prefers_stopped_then_likely(self):
        self.assertEqual(worst_reclaim(["low", "likely", "possible"]), "likely")
        self.assertEqual(worst_reclaim(["low", "stopped"]), "stopped")


class CapsAndNetwork(unittest.TestCase):
    def test_caps_ok(self):
        rows = evaluate_caps(
            {"a1_ocpu": 2, "a1_gb": 12, "e2_micro": 1, "block_gb": 97, "volume_backups": 2},
            DEFAULT_CAPS,
        )
        self.assertTrue(rows["ok"])
        self.assertEqual(rows["breaches"], [])

    def test_ampere_over_published_cap(self):
        rows = evaluate_caps(
            {"a1_ocpu": 4, "a1_gb": 24, "e2_micro": 1, "block_gb": 97, "volume_backups": 0},
            DEFAULT_CAPS,
        )
        self.assertFalse(rows["ok"])
        ids = [b["id"] for b in rows["breaches"]]
        self.assertIn("a1_ocpu", ids)
        self.assertIn("a1_gb", ids)

    def test_network_percent_quiet_a1(self):
        # 50 KB/s on 2 Gbps is well under 20%.
        pct = network_percent(25_000, 25_000, 2_000_000_000)
        self.assertIsNotNone(pct)
        self.assertLess(pct, 1)

    def test_mql_inserts_resource_filter(self):
        q = mql_query("CpuUtilization[7d].percentile(0.95)", "ocid1.instance.oc1..abc")
        self.assertEqual(
            q,
            'CpuUtilization[7d]{resourceId = "ocid1.instance.oc1..abc"}.percentile(0.95)',
        )

    def test_percentile(self):
        self.assertEqual(percentile([10], 0.95), 10)
        self.assertAlmostEqual(percentile([0, 10, 20, 30, 40], 0.95), 38)

    def test_parse_imds(self):
        got = parse_imds(
            {
                "id": "ocid1.instance.oc1..x",
                "hostname": "rusttools-a1",
                "displayName": "A1-Bots",
                "state": "Running",
                "shape": "VM.Standard.A1.Flex",
                "canonicalRegionName": "us-sanjose-1",
                "shapeConfig": {"ocpus": 2, "memoryInGBs": 12, "networkingBandwidthInGbps": 2},
            }
        )
        self.assertEqual(got["name"], "rusttools-a1")
        self.assertEqual(got["state"], "RUNNING")
        self.assertEqual(got["ocpus"], 2)
        self.assertEqual(got["bandwidth_bps"], 2_000_000_000.0)


class Report(unittest.TestCase):
    def test_healthy_payg_staying_free(self):
        result = build_report(
            instances=[
                inst(),
                inst(
                    name="homebot",
                    shape="VM.Standard.E2.1.Micro",
                    ocpus=0.125,
                    memory_gb=1,
                    cpu_p95=30,
                    memory_p95=None,
                ),
            ],
            block_gb=97,
            backups=2,
            cost_usd=0.0,
            cost_error=None,
            caps=DEFAULT_CAPS,
            payg=True,
            home_region="us-ashburn-1",
            cost_warn_usd=0.01,
            fetched_at="2026-08-13T00:00:00Z",
            auth="api_key",
        )
        self.assertEqual(result["quality"], "ok")
        self.assertTrue(result["data"]["staying_free"])
        self.assertFalse(result["data"]["cost"]["billed"])
        self.assertEqual(result["data"]["reclaim"]["worst"], "low")
        self.assertEqual(result["error"], "")

    def test_ampere_over_cap_even_at_zero_cost(self):
        result = build_report(
            instances=[inst(ocpus=4, memory_gb=24)],
            block_gb=50,
            backups=0,
            cost_usd=0.0,
            cost_error=None,
            caps=DEFAULT_CAPS,
            payg=True,
            home_region="us-ashburn-1",
            cost_warn_usd=0.01,
            fetched_at="2026-08-13T00:00:00Z",
            auth="api_key",
        )
        self.assertFalse(result["data"]["staying_free"])
        self.assertEqual(result["quality"], "degraded")
        self.assertIn("Ampere", result["error"])

    def test_billed_is_error(self):
        result = build_report(
            instances=[inst()],
            block_gb=50,
            backups=0,
            cost_usd=1.25,
            cost_error=None,
            caps=DEFAULT_CAPS,
            payg=True,
            home_region="us-ashburn-1",
            cost_warn_usd=0.01,
            fetched_at="2026-08-13T00:00:00Z",
            auth="api_key",
        )
        self.assertTrue(result["data"]["cost"]["billed"])
        self.assertEqual(result["quality"], "error")
        self.assertIn("billed", result["error"])

    def test_stopped_and_reclaim_shaped(self):
        result = build_report(
            instances=[
                inst(name="rusttools-a1", state="STOPPED"),
                inst(
                    name="homebot",
                    shape="VM.Standard.E2.1.Micro",
                    ocpus=0.125,
                    memory_gb=1,
                    cpu_p95=3,
                    memory_p95=None,
                    net_in_bps=100,
                    net_out_bps=100,
                ),
            ],
            block_gb=50,
            backups=0,
            cost_usd=0.0,
            cost_error=None,
            caps=DEFAULT_CAPS,
            payg=True,
            home_region="us-ashburn-1",
            cost_warn_usd=0.01,
            fetched_at="2026-08-13T00:00:00Z",
            auth="api_key",
        )
        self.assertEqual(result["quality"], "error")
        self.assertEqual(result["data"]["instances"][0]["reclaim"]["risk"], "stopped")
        self.assertEqual(result["data"]["instances"][1]["reclaim"]["risk"], "likely")
        self.assertTrue(result["data"]["instances"][1]["reclaim"]["payg_exempt"])

    def test_paid_shape(self):
        result = build_report(
            instances=[inst(name="big", shape="VM.Standard.E4.Flex", ocpus=2, memory_gb=16)],
            block_gb=50,
            backups=0,
            cost_usd=0.0,
            cost_error=None,
            caps=DEFAULT_CAPS,
            payg=True,
            home_region="us-ashburn-1",
            cost_warn_usd=0.01,
            fetched_at="2026-08-13T00:00:00Z",
            auth="api_key",
        )
        self.assertEqual(result["quality"], "error")
        self.assertIn("big", result["data"]["paid_shapes"])

    def test_region_alias_is_home(self):
        result = build_report(
            instances=[inst(region="IAD")],
            block_gb=50,
            backups=0,
            cost_usd=0.0,
            cost_error=None,
            caps=DEFAULT_CAPS,
            payg=True,
            home_region="us-ashburn-1",
            cost_warn_usd=0.01,
            fetched_at="2026-08-13T00:00:00Z",
            auth="api_key",
        )
        self.assertEqual(result["data"]["outside_home_region"], [])
        self.assertTrue(result["data"]["staying_free"])

    def test_approximate_staying_free_without_cost(self):
        result = build_report(
            instances=[inst()],
            block_gb=50,
            backups=0,
            cost_usd=None,
            cost_error=None,
            caps=DEFAULT_CAPS,
            payg=True,
            home_region="us-ashburn-1",
            cost_warn_usd=0.01,
            fetched_at="2026-08-13T00:00:00Z",
            auth="local",
            approximate=True,
        )
        self.assertTrue(result["data"]["staying_free"])
        self.assertTrue(result["data"]["approximate"])
        self.assertTrue(result["data"]["cost"]["skipped"])
        self.assertEqual(result["quality"], "ok")

    def test_short_history_idle_is_unknown(self):
        result = build_report(
            instances=[
                inst(
                    cpu_p95=3,
                    memory_p95=4,
                    net_in_bps=100,
                    net_out_bps=100,
                    sample_span_hours=2,
                )
            ],
            block_gb=50,
            backups=0,
            cost_usd=None,
            cost_error=None,
            caps=DEFAULT_CAPS,
            payg=True,
            home_region="us-ashburn-1",
            cost_warn_usd=0.01,
            fetched_at="2026-08-13T00:00:00Z",
            auth="local",
            approximate=True,
        )
        self.assertEqual(result["data"]["instances"][0]["reclaim"]["risk"], "unknown")

    def test_auth_ready_local_needs_nothing(self):
        self.assertTrue(is_local_auth("local"))
        self.assertIsNone(auth_ready({"auth": "local"}))
        self.assertIsNone(auth_ready({"auth": "instance_principal"}))
        err = auth_ready(
            {
                "auth": "api_key",
                "user": "",
                "fingerprint": "",
                "tenancy": "",
                "key_file": "",
                "oci_config": "/no/such/config",
            }
        )
        self.assertIsNotNone(err)


class Main(unittest.TestCase):
    def test_main_local_without_imds_errors_cleanly(self):
        stdin = StringIO('{"host_id":"dev","settings":{"auth":"local"}}')
        stdout = StringIO()
        with patch("run.load_local_config", return_value={}), patch("run.fetch_imds", return_value=None), patch(
            "sys.stdin", stdin
        ), patch("sys.stdout", stdout), patch.dict(os.environ, {}, clear=True):
            from run import main

            self.assertEqual(main(), 0)
        payload = json.loads(stdout.getvalue())
        self.assertEqual(payload["quality"], "error")
        self.assertIn("IMDS", payload["error"])


if __name__ == "__main__":
    unittest.main()
