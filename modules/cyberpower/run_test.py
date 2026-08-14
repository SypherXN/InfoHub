#!/usr/bin/env python3
import json
import sqlite3
import unittest
from datetime import datetime
from io import StringIO
from unittest.mock import patch

from powerpanel import apply_hid, collect
from run import merge_settings, resolve_source


def memory_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE DeviceLog (
            id INTEGER PRIMARY KEY,
            LocalTime TEXT,
            InSta INTEGER,
            InVolt REAL,
            OutSta INTEGER,
            OutVolt REAL,
            BatSta INTEGER,
            BatCap REAL,
            BatRun REAL,
            BatVolt REAL,
            SysTemp REAL,
            SN TEXT,
            Model TEXT,
            FV TEXT,
            RatPow REAL,
            upsState INTEGER,
            Event TEXT,
            PowSour INTEGER,
            DevLoad REAL
        );
        CREATE TABLE EventEnum (
            number INTEGER,
            description TEXT
        );
        CREATE TABLE Configuration (
            id INTEGER PRIMARY KEY,
            isBattNeedReplaced INTEGER
        );
        INSERT INTO EventEnum(number, description) VALUES
            (0, 'Utility power failed, transfer to backup mode'),
            (80, 'Communication with the UPS has been lost');
        INSERT INTO Configuration(id, isBattNeedReplaced) VALUES (1, 0);
        """
    )
    return conn


def add_log(conn: sqlite3.Connection, **over: object) -> None:
    row = {
        "LocalTime": "2026-08-14 12:51:55.000000",
        "InSta": 4,
        "InVolt": None,
        "OutSta": 9,
        "OutVolt": 121.0,
        "BatSta": 0,
        "BatCap": 100.0,
        "BatRun": 25.0,
        "BatVolt": None,
        "SysTemp": None,
        "SN": "BHPPYSECRET",
        "Model": "CP1500AVRLCD3",
        "FV": "BF0200AC8213",
        "RatPow": 1500,
        "upsState": 0,
        "Event": None,
        "PowSour": 0,
        "DevLoad": None,
    }
    row.update(over)
    conn.execute(
        """
        INSERT INTO DeviceLog(
            LocalTime, InSta, InVolt, OutSta, OutVolt, BatSta, BatCap, BatRun, BatVolt,
            SysTemp, SN, Model, FV, RatPow, upsState, Event, PowSour, DevLoad
        ) VALUES (
            :LocalTime, :InSta, :InVolt, :OutSta, :OutVolt, :BatSta, :BatCap, :BatRun, :BatVolt,
            :SysTemp, :SN, :Model, :FV, :RatPow, :upsState, :Event, :PowSour, :DevLoad
        )
        """,
        row,
    )


class PowerPanelCollect(unittest.TestCase):
    def test_online_snapshot_maps_battery_runtime_and_hides_serial(self):
        conn = memory_db()
        add_log(conn)
        now = datetime(2026, 8, 14, 12, 52, 10)
        out = collect(conn, now=now, stale_seconds=90)
        self.assertEqual(out["quality"], "ok")
        data = out["data"]
        self.assertEqual(data["source"], "powerpanel")
        self.assertEqual(data["ident"]["model"], "CP1500AVRLCD3")
        self.assertIsNone(data["ident"]["firmware"])
        self.assertEqual(data["ident"]["rated_va"], 1500)
        self.assertTrue(data["status"]["on_line"])
        self.assertFalse(data["status"]["on_battery"])
        self.assertEqual(data["battery"]["capacity_percent"], 100.0)
        self.assertEqual(data["battery"]["runtime_minutes"], 25.0)
        self.assertEqual(data["battery"]["runtime_seconds"], 1500)
        self.assertEqual(data["output"]["voltage"], 121.0)
        blob = json.dumps(out)
        self.assertNotIn("BHPPYSECRET", blob)
        self.assertNotIn("SN", blob)

    def test_stale_log_is_error(self):
        conn = memory_db()
        add_log(conn, LocalTime="2026-07-31 03:12:59.000000")
        now = datetime(2026, 8, 14, 12, 52, 10)
        out = collect(conn, now=now, stale_seconds=90)
        self.assertEqual(out["quality"], "error")
        self.assertIn("USB unplugged", out["error"])

    def test_power_source_nonzero_is_on_battery(self):
        conn = memory_db()
        add_log(conn, PowSour=1, BatCap=87.0, BatRun=12.0)
        now = datetime(2026, 8, 14, 12, 52, 10)
        out = collect(conn, now=now, stale_seconds=90)
        self.assertEqual(out["quality"], "degraded")
        self.assertTrue(out["data"]["status"]["on_battery"])
        self.assertEqual(out["data"]["status"]["output"], "on_battery")
        self.assertIn("on battery", out["error"])

    def test_utility_failure_event_is_on_battery(self):
        conn = memory_db()
        add_log(conn, Event="0")
        now = datetime(2026, 8, 14, 12, 52, 10)
        out = collect(conn, now=now, stale_seconds=90)
        self.assertTrue(out["data"]["status"]["on_battery"])
        self.assertIn("Utility power failed", out["data"]["status"]["event"] or "")

    def test_low_capacity_is_degraded(self):
        conn = memory_db()
        add_log(conn, BatCap=15.0, BatRun=2.0)
        now = datetime(2026, 8, 14, 12, 52, 10)
        out = collect(conn, now=now, stale_seconds=90)
        self.assertEqual(out["quality"], "degraded")
        self.assertEqual(out["data"]["status"]["battery"], "low")

    def test_hid_overlays_load_watts_and_powerpanel_labels(self):
        conn = memory_db()
        add_log(conn)
        now = datetime(2026, 8, 14, 12, 52, 10)
        out = collect(conn, now=now, stale_seconds=90)
        out = apply_hid(
            out,
            {
                "ac_present": True,
                "charging": False,
                "discharging": False,
                "fully_charged": True,
                "need_replacement": False,
                "capacity_percent": 100,
                "runtime_seconds": 1440,
                "runtime_minutes": 24.0,
                "load_percent": 37,
                "watts": 334,
                "apparent_power": 340,
                "output_voltage": 122,
                "input_voltage": 122,
                "battery_voltage": 27.8,
                "rated_watts": 900,
                "rated_va": 1500,
                "power_source_code": 1,
                "input_condition_code": 4,
                "output_condition_code": 3,
                "battery_status_code": 1,
                "hardware_status_code": 3,
            },
        )
        self.assertEqual(out["quality"], "ok")
        data = out["data"]
        self.assertTrue(data["hid"])
        self.assertEqual(data["output"]["load_percent"], 37)
        self.assertEqual(data["output"]["watts"], 334)
        self.assertEqual(data["output"]["voltage"], 122)
        self.assertEqual(data["battery"]["voltage"], 27.8)
        self.assertEqual(data["battery"]["runtime_minutes"], 24.0)
        self.assertEqual(data["status"]["power_source_label"], "AC Utility Power")
        self.assertEqual(data["status"]["input_condition"], "Normal")
        self.assertEqual(data["status"]["output_condition"], "Normal")
        self.assertEqual(data["status"]["battery_detail"], "Fully Charged")
        self.assertEqual(data["status"]["hardware"], "Normal")
        self.assertFalse(data["status"]["on_battery"])

    def test_hid_live_clears_stale_sqlite_and_flags_on_battery(self):
        conn = memory_db()
        add_log(conn, LocalTime="2026-07-31 03:12:59.000000")
        now = datetime(2026, 8, 14, 12, 52, 10)
        out = collect(conn, now=now, stale_seconds=90)
        self.assertEqual(out["quality"], "error")
        out = apply_hid(
            out,
            {
                "ac_present": False,
                "discharging": True,
                "charging": False,
                "fully_charged": False,
                "capacity_percent": 80,
                "runtime_seconds": 600,
                "runtime_minutes": 10.0,
                "load_percent": 40,
                "watts": 360,
                "output_voltage": 120,
                "power_source_code": 2,
            },
        )
        self.assertEqual(out["quality"], "degraded")
        self.assertTrue(out["data"]["status"]["on_battery"])
        self.assertEqual(out["data"]["status"]["power_source_label"], "Battery Power")
        self.assertEqual(out["data"]["status"]["battery_detail"], "Discharging")
        self.assertIn("on battery", out["error"])


class SourceDispatch(unittest.TestCase):
    def test_explicit_powerpanel_wins_without_host(self):
        cfg = merge_settings({"settings": {"source": "powerpanel"}})
        self.assertEqual(resolve_source(cfg), "powerpanel")

    def test_default_source_is_usb_powerpanel(self):
        cfg = merge_settings({})
        self.assertEqual(cfg["source"], "powerpanel")
        self.assertEqual(resolve_source(cfg), "powerpanel")

    def test_host_selects_snmp_in_auto(self):
        cfg = merge_settings({"settings": {"source": "auto", "host": "192.168.1.50"}})
        self.assertEqual(resolve_source(cfg), "snmp")

    def test_main_powerpanel_reads_temp_db(self):
        import os
        import tempfile

        src = memory_db()
        add_log(src)
        fd, path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        os.unlink(path)
        disk = sqlite3.connect(path)
        disk.executescript("\n".join(src.iterdump()))
        disk.close()
        src.close()
        try:
            stdin = json.dumps(
                {"settings": {"source": "powerpanel", "database_path": path, "stale_seconds": 8640000}}
            )
            from run import main as run_main

            buf = StringIO()
            with patch("sys.stdin", StringIO(stdin)), patch("sys.stdout", buf):
                rc = run_main()
            self.assertEqual(rc, 0)
            out = json.loads(buf.getvalue())
            self.assertEqual(out["quality"], "ok")
            self.assertEqual(out["data"]["ident"]["model"], "CP1500AVRLCD3")
            self.assertEqual(out["data"]["source"], "powerpanel")
        finally:
            os.unlink(path)


if __name__ == "__main__":
    unittest.main()
