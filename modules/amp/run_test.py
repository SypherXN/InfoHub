#!/usr/bin/env python3
import json
import os
import tempfile
import unittest

from run import (
    apply_instance_status,
    apply_local_update_flags,
    attach_disk_console,
    attach_instances,
    collect_local_instances,
    console_from_lines,
    empty_data,
    fill_local_disk,
    flatten_instances,
    memory_mb_from_metrics,
    parse_console_entries,
    parse_du_sk,
    parse_player_list,
    parse_ports,
    parse_uptime,
    parse_user_list,
    summarize_instance,
    summarize_local_instance,
    tail_lines,
)


FIXTURE = [
    {
        "InstanceID": "ads",
        "InstanceName": "ADS01",
        "FriendlyName": "ADS01",
        "Module": "ADS",
        "Port": 8080,
        "Suspended": False,
        "DiskUsageMB": 12,
        "MetricsPublishingHMAC": "should-not-leak",
    },
    {
        "InstanceID": "pw",
        "InstanceName": "PalWorld01",
        "FriendlyName": "PalWorld",
        "Module": "GenericModule",
        "Port": 8085,
        "Suspended": False,
        "DiskUsageMB": 4096,
    },
    {
        "InstanceID": "mc",
        "InstanceName": "Meatballcraft01",
        "FriendlyName": "Meatballcraft",
        "Module": "Minecraft",
        "Port": 8084,
        "Suspended": False,
    },
]


class FlattenInstances(unittest.TestCase):
    def test_nested_available_instances(self):
        payload = [{"AvailableInstances": [{"InstanceName": "PalWorld01"}, {"InstanceName": "ADS01"}]}]
        names = [i["InstanceName"] for i in flatten_instances(payload)]
        self.assertEqual(names, ["PalWorld01", "ADS01"])


class LocalInventory(unittest.TestCase):
    def test_summarize_omits_hmac(self):
        summary = summarize_local_instance(FIXTURE[0], True)
        blob = json.dumps(summary)
        self.assertNotIn("should-not-leak", blob)
        self.assertNotIn("HMAC", blob)
        self.assertTrue(summary["running"])
        self.assertEqual(summary["state"], "Ready")
        self.assertEqual(summary["friendly_name"], "ADS01")

    def test_collect_uses_probe(self):
        with tempfile.NamedTemporaryFile("w", delete=False, encoding="utf-8") as f:
            json.dump(FIXTURE, f)
            path = f.name
        try:
            open_ports = {8080, 8085}
            instances = collect_local_instances(path, probe=lambda _host, port: port in open_ports)
        finally:
            os.unlink(path)
        by_name = {i["name"]: i for i in instances}
        self.assertNotIn("ADS01", by_name)
        self.assertTrue(by_name["PalWorld01"]["running"])
        self.assertFalse(by_name["Meatballcraft01"]["running"])
        self.assertEqual(by_name["Meatballcraft01"]["state"], "Stopped")
        data = empty_data("http://127.0.0.1:8080")
        attach_instances(data, instances)
        self.assertEqual(data["instance_count"], 2)
        self.assertEqual(data["running_count"], 1)
        self.assertEqual(data["ready_count"], 1)

    def test_skips_ads_controller(self):
        with tempfile.NamedTemporaryFile("w", delete=False, encoding="utf-8") as f:
            json.dump(FIXTURE, f)
            path = f.name
        try:
            instances = collect_local_instances(path, probe=lambda *_: True)
        finally:
            os.unlink(path)
        self.assertEqual([i["friendly_name"] for i in instances], ["PalWorld", "Meatballcraft"])


class LocalDisk(unittest.TestCase):
    def test_fills_zero_from_instance_dir(self):
        with tempfile.TemporaryDirectory() as td:
            inst = os.path.join(td, "instances", "Meatballcraft01")
            os.makedirs(inst)
            with open(os.path.join(inst, "world.dat"), "wb") as f:
                f.write(b"x" * (1024 * 1024))
            cfg = {"instances_json": os.path.join(td, "instances.json")}
            with open(cfg["instances_json"], "w", encoding="utf-8") as f:
                f.write("{}")
            rows = [{"name": "Meatballcraft01", "disk_usage_mb": 0}]
            fill_local_disk(rows, cfg)
            self.assertGreater(rows[0]["disk_usage_mb"], 0.5)
            self.assertEqual(rows[0]["disk_source"], "local_dir")

    def test_keeps_amp_reported_size(self):
        rows = [{"name": "PalWorld01", "disk_usage_mb": 4096}]
        fill_local_disk(rows, {"instances_json": "/nope/instances.json"})
        self.assertEqual(rows[0]["disk_usage_mb"], 4096)
        self.assertNotIn("disk_source", rows[0])

    def test_du_total_survives_permission_errors(self):
        out = (
            "du: cannot read directory '/var/lib/infohub-agent/ampdata/instances/PalWorld01/palworld/.sentry-native': Permission denied\n"
            "5382952\t/var/lib/infohub-agent/ampdata/instances/PalWorld01\n"
        )
        self.assertAlmostEqual(parse_du_sk(out), 5382952 / 1024.0)
        inst = {"name": "PalWorld01", "uptime_seconds": None}
        apply_instance_status(inst, {"Uptime": "0:00:09:59", "State": 20})
        self.assertEqual(inst["uptime_seconds"], 9 * 60 + 59)
        self.assertEqual(parse_uptime("0:00:09:59"), 599)


class PortsUpdatesAndMemory(unittest.TestCase):
    def test_parse_ports_skips_sftp_and_unknown(self):
        rows = parse_ports(
            [
                {"DisplayName": "Application Address", "Endpoint": "0.0.0.0:57454"},
                {"DisplayName": "SFTP Server", "Endpoint": "0.0.0.0:2228"},
                {"DisplayName": "Unknown Endpoint", "Endpoint": "0.0.0.0:57454"},
                {"Name": "Game Port", "Port": 57454, "Protocol": 1, "Listening": True},
                {"Name": "REST API Port", "Port": 8212, "Protocol": 0, "Listening": False},
            ]
        )
        names = [r["name"] for r in rows]
        self.assertEqual(names, ["Application Address", "Game Port", "REST API Port"])
        game = next(r for r in rows if r["name"] == "Game Port")
        self.assertEqual(game["protocol"], "udp")
        self.assertTrue(game["listening"])
        rest = next(r for r in rows if r["name"] == "REST API Port")
        self.assertEqual(rest["protocol"], "tcp")
        self.assertFalse(rest["listening"])

    def test_status_copies_ports_and_memory(self):
        inst: dict = {}
        apply_instance_status(
            inst,
            {
                "Uptime": "0:01:00:00",
                "Ports": [{"Name": "Game Port", "Port": 57454, "Protocol": 1, "Listening": True}],
                "Metrics": {
                    "Memory Usage": {"RawValue": 1217, "MaxValue": 15865, "Units": "MB"},
                    "TPS": {"RawValue": 19.8, "MaxValue": 20},
                },
            },
        )
        self.assertEqual(inst["uptime_seconds"], 3600)
        self.assertEqual(inst["ports"][0]["port"], 57454)
        self.assertEqual(inst["memory_used"], 1217)
        self.assertEqual(inst["tps"], 19.8)

    def test_memory_units_bytes(self):
        used, mx = memory_mb_from_metrics(
            {"Memory Usage": {"RawValue": 1024 * 1024 * 512, "MaxValue": 1024 * 1024 * 1024, "Units": "B"}}
        )
        self.assertAlmostEqual(used or 0, 512, places=1)
        self.assertAlmostEqual(mx or 0, 1024, places=1)

    def test_local_must_update_flag(self):
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "instances.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(
                    [
                        {"InstanceID": "ab", "InstanceName": "AbioticFactor01", "MustUpdate": True},
                        {"InstanceID": "pw", "InstanceName": "PalWorld01", "MustUpdate": False},
                    ],
                    f,
                )
            rows = [{"id": "ab", "name": "AbioticFactor01", "update_available": False}]
            apply_local_update_flags(rows, {"instances_json": path})
            self.assertTrue(rows[0]["update_available"])

    def test_summarize_must_update(self):
        summary = summarize_instance(
            {
                "InstanceID": "ab",
                "InstanceName": "AbioticFactor01",
                "FriendlyName": "AbioticFactor",
                "Module": "GenericModule",
                "MustUpdate": True,
                "Running": False,
                "AppState": -1,
            }
        )
        self.assertTrue(summary["update_available"])


class ConsoleAndPlayers(unittest.TestCase):
    def test_parse_console_entries(self):
        rows = parse_console_entries(
            [
                {"Timestamp": "12:01", "Source": "Console", "Type": "Console", "Contents": "Server started"},
                {"contents": "  player joined  ", "type": "Chat"},
                {"Contents": ""},
                "bare line",
            ]
        )
        self.assertEqual([r["text"] for r in rows], ["Server started", "player joined", "bare line"])
        self.assertEqual(rows[1]["type"], "Chat")

    def test_parse_user_list_uuid_to_name(self):
        rows = parse_user_list(
            {
                "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee": "Steve",
                "ffffffffffffffffffffffffffffffff": "Alex",
            }
        )
        names = sorted(r["name"] for r in rows)
        self.assertEqual(names, ["Alex", "Steve"])
        steve = next(r for r in rows if r["name"] == "Steve")
        self.assertEqual(steve["id"], "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee")

    def test_parse_player_list_minecraft(self):
        rows = parse_player_list(
            [{"Name": "Steve", "UID": "u1", "Ping": 42}, {"name": "Alex"}]
        )
        self.assertEqual(rows[0], {"name": "Steve", "id": "u1", "ping": 42})
        self.assertEqual(rows[1], {"name": "Alex"})

    def test_ignores_amp_error_objects(self):
        self.assertEqual(parse_user_list({"Title": "Missing Method", "Message": "nope", "StackTrace": "x"}), [])
        self.assertEqual(parse_player_list({"Title": "Unauthorized Access", "Message": "nope"}), [])

    def test_tail_and_disk_console(self):
        with tempfile.TemporaryDirectory() as td:
            inst = os.path.join(td, "instances", "Meatballcraft01", "Minecraft", "logs")
            os.makedirs(inst)
            path = os.path.join(inst, "latest.log")
            with open(path, "w", encoding="utf-8") as f:
                f.write("ignored\n")
                f.write("player Steve joined the game\n")
            cfg = {"instances_json": os.path.join(td, "instances.json")}
            with open(cfg["instances_json"], "w", encoding="utf-8") as f:
                f.write("{}")
            self.assertIn("Steve", "\n".join(tail_lines(path)))
            rows = [{"name": "Meatballcraft01", "console": []}]
            attach_disk_console(rows, cfg)
            self.assertEqual(rows[0]["console_source"], "game_log")
            self.assertTrue(any("Steve" in line["text"] for line in rows[0]["console"]))

    def test_disk_console_skips_when_amp_console_present(self):
        rows = [{"name": "PalWorld01", "console": console_from_lines(["already"], "amp")}]
        attach_disk_console(rows, {"instances_json": "/nope/instances.json"})
        self.assertEqual(rows[0]["console"][0]["text"], "already")


if __name__ == "__main__":
    unittest.main()
