#!/usr/bin/env python3
import unittest

from run import fmt_minutes, osrm_summary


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


if __name__ == "__main__":
    unittest.main()
