#!/usr/bin/env python3
import os
import unittest

from run import fmt_minutes, merge_settings, osrm_summary


class CommuteHelpers(unittest.TestCase):
    def test_fmt_minutes(self):
        self.assertEqual(fmt_minutes(686.4), 11.4)
        self.assertIsNone(fmt_minutes(None))

    def test_osrm_summary_picks_longest_named_step(self):
        route = {
            "legs": [
                {
                    "steps": [
                        {"name": "Local", "distance": 200},
                        {"name": "Broadway", "distance": 6000},
                        {"name": "", "distance": 9000},
                    ]
                }
            ]
        }
        self.assertEqual(osrm_summary(route), "Broadway")

    def test_stdin_settings_override_env(self):
        os.environ["COMMUTE_ORIGIN_LAT"] = "1"
        os.environ["COMMUTE_ORIGIN_LON"] = "2"
        try:
            cfg = merge_settings(
                {
                    "settings": {
                        "origin_latitude": 40.7128,
                        "origin_longitude": -74.006,
                        "destination_latitude": 40.758,
                        "destination_longitude": -73.9855,
                    }
                }
            )
        finally:
            os.environ.pop("COMMUTE_ORIGIN_LAT", None)
            os.environ.pop("COMMUTE_ORIGIN_LON", None)
        self.assertEqual(cfg["origin_latitude"], 40.7128)
        self.assertEqual(cfg["destination_latitude"], 40.758)


if __name__ == "__main__":
    unittest.main()
