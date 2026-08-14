#!/usr/bin/env python3
import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from backup_status import (
    apply_gdrive_success,
    inspect_backups,
    parse_backup_timestamp,
    parse_systemd_timestamp,
    resolve_backup_dir,
    skip_sidecar,
)


class BackupStatus(unittest.TestCase):
    def test_parse_known_filenames(self):
        self.assertEqual(
            parse_backup_timestamp("homebot.db.2026-08-09-0331"),
            datetime(2026, 8, 9, 3, 31, tzinfo=timezone.utc),
        )
        self.assertEqual(
            parse_backup_timestamp("mta_lab_20260813T030000Z.db"),
            datetime(2026, 8, 13, 3, 0, 0, tzinfo=timezone.utc),
        )
        self.assertEqual(
            parse_backup_timestamp("rusttools-20260809-0315.tar.gz"),
            datetime(2026, 8, 9, 3, 15, tzinfo=timezone.utc),
        )

    def test_skip_sqlite_sidecars(self):
        self.assertTrue(skip_sidecar("homebot.db.2026-08-09-0331-wal"))
        self.assertTrue(skip_sidecar("homebot.db.2026-08-09-0331-shm"))
        self.assertFalse(skip_sidecar("homebot.db.2026-08-09-0331"))

    def test_missing_and_empty(self):
        missing = inspect_backups("/no/such/backups", ["*.db"], 24)
        self.assertFalse(missing["found"])
        self.assertTrue(missing["stale"])
        self.assertEqual(missing["error"], "directory missing")

        with tempfile.TemporaryDirectory() as tmp:
            empty = inspect_backups(tmp, ["mta_lab_*.db"], 36)
            self.assertFalse(empty["found"])
            self.assertEqual(empty["error"], "no backups")

    def test_prefers_filename_timestamp_over_mtime(self):
        now = datetime(2026, 8, 13, 16, 0, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = root / "homebot.db.2026-08-09-0331"
            wal = root / "homebot.db.2026-08-09-0331-wal"
            db.write_bytes(b"db")
            wal.write_bytes(b"wal")
            old = datetime(2026, 7, 31, 8, 57, tzinfo=timezone.utc).timestamp()
            os.utime(db, (old, old))
            got = inspect_backups(tmp, ["homebot.db.*"], 192, now=now)
            self.assertTrue(got["found"])
            self.assertEqual(got["filename"], "homebot.db.2026-08-09-0331")
            self.assertEqual(got["newest_at"], "2026-08-09T03:31:00Z")
            self.assertFalse(got["stale"])
            self.assertGreater(got["age_hours"], 100)

    def test_stale_when_older_than_max_age(self):
        now = datetime(2026, 8, 13, 16, 0, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "mta_lab_20260801T030000Z.db"
            path.write_bytes(b"x")
            got = inspect_backups(tmp, ["mta_lab_*.db"], 36, now=now)
            self.assertTrue(got["found"])
            self.assertTrue(got["stale"])

    def test_resolve_explicit_wins(self):
        self.assertEqual(resolve_backup_dir("/opt/custom", ["/opt/homebot/backups"]), "/opt/custom")
        self.assertIsNone(resolve_backup_dir("", []))

    def test_parse_systemd_timestamp(self):
        self.assertEqual(
            parse_systemd_timestamp("Sun 2026-08-09 03:31:42 UTC"),
            datetime(2026, 8, 9, 3, 31, 42, tzinfo=timezone.utc),
        )
        self.assertIsNone(parse_systemd_timestamp("n/a"))

    def test_gdrive_success_counts_when_local_is_missing(self):
        now = datetime(2026, 8, 13, 16, 0, tzinfo=timezone.utc)
        local = inspect_backups("/no/such/backups", ["homebot.db.*"], 192, now=now)
        import backup_status

        original = backup_status.inspect_systemd_backup
        backup_status.inspect_systemd_backup = lambda unit: {
            "when": datetime(2026, 8, 9, 3, 31, 42, tzinfo=timezone.utc),
            "ok": True,
            "unit": unit,
        }
        try:
            got = apply_gdrive_success(local, "homebot-backup-with-gdrive.service", now=now)
        finally:
            backup_status.inspect_systemd_backup = original
        self.assertTrue(got["found"])
        self.assertFalse(got["stale"])
        self.assertTrue(got["gdrive"]["ok"])
        self.assertEqual(got["filename"], "google-drive")
        self.assertEqual(got["newest_at"], "2026-08-09T03:31:42Z")


if __name__ == "__main__":
    unittest.main()
