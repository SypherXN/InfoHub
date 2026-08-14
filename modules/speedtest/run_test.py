#!/usr/bin/env python3
import os
import tempfile
import unittest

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


if __name__ == "__main__":
    unittest.main()
