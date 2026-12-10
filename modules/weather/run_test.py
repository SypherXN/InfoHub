#!/usr/bin/env python3
import os
import unittest

from run import (
    aqi_category,
    build_day,
    hourly_at,
    hourly_day_minmax,
    hourly_minmax,
    merge_settings,
    parse_airnow,
    parse_nws_alerts,
    pollen_from_current,
    rain_chance,
    robust_median,
    uv_category,
    wind_cardinal,
    wmo_summary,
)


class WeatherHelpers(unittest.TestCase):
    def test_wind_cardinal(self):
        self.assertEqual(wind_cardinal(0), "N")
        self.assertEqual(wind_cardinal(90), "E")
        self.assertEqual(wind_cardinal(140), "SE")
        self.assertEqual(wind_cardinal(359), "N")
        self.assertIsNone(wind_cardinal(None))

    def test_aqi_category(self):
        self.assertEqual(aqi_category(12), "Good")
        self.assertEqual(aqi_category(54), "Moderate")
        self.assertEqual(aqi_category(120), "Sensitive")
        self.assertEqual(aqi_category(160), "Unhealthy")
        self.assertIsNone(aqi_category(None))

    def test_airnow_layer_url_has_no_raw_spaces(self):
        from run import AIRNOW_LAYER

        self.assertNotIn(" ", AIRNOW_LAYER)

    def test_robust_median_drops_outlier(self):
        self.assertEqual(robust_median([35, 37, 40, 42, 46, 204]), 40.0)
        self.assertIsNone(robust_median([]))

    def test_parse_airnow_drops_stuck_monitor(self):
        payload = {
            "features": [
                {"attributes": {"OZONEPM_AQI": 35, "Latitude": 29.77, "Longitude": -95.35}},
                {"attributes": {"OZONEPM_AQI": 40, "Latitude": 29.72, "Longitude": -95.40}},
                {"attributes": {"OZONEPM_AQI": 37, "Latitude": 29.76, "Longitude": -95.37}},
                {"attributes": {"OZONEPM_AQI": 42, "Latitude": 29.68, "Longitude": -95.28}},
                {"attributes": {"OZONEPM_AQI": 46, "Latitude": 29.80, "Longitude": -95.42}},
                {"attributes": {"OZONEPM_AQI": 204, "Latitude": 29.69, "Longitude": -95.50}},
            ]
        }
        parsed = parse_airnow(payload, 29.76, -95.36)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["source"], "airnow")
        self.assertEqual(parsed["us_aqi"], 40)
        self.assertEqual(parsed["category"], "Good")

    def test_parse_airnow_empty(self):
        self.assertIsNone(parse_airnow({"features": []}, 29.76, -95.36))

    def test_uv_category(self):
        self.assertEqual(uv_category(1.2), "Low")
        self.assertEqual(uv_category(7), "High")
        self.assertEqual(uv_category(11), "Extreme")

    def test_wmo(self):
        self.assertEqual(wmo_summary(2), "Partly cloudy")
        self.assertEqual(wmo_summary(None), "Weather")

    def test_rain_chance(self):
        self.assertEqual(rain_chance(40.4), 40)
        self.assertEqual(rain_chance(0), 0)
        self.assertIsNone(rain_chance(None))

    def test_hourly_at_matches_current_hour(self):
        hourly = {
            "time": ["2026-08-13T15:00", "2026-08-13T16:00", "2026-08-13T17:00"],
            "precipitation_probability": [10, 40, 70],
        }
        self.assertEqual(hourly_at(hourly, "precipitation_probability", "2026-08-13T16:45"), 40)

    def test_hourly_minmax(self):
        hourly = {"wind_speed_10m": [5, 12.4, 8], "precipitation_probability": [10, 40, 0]}
        self.assertEqual(hourly_minmax(hourly, "wind_speed_10m"), (5.0, 12.4))
        self.assertEqual(hourly_minmax(hourly, "precipitation_probability"), (0.0, 40.0))
        self.assertEqual(hourly_minmax({}, "wind_speed_10m"), (None, None))

    def test_hourly_day_minmax(self):
        hourly = {
            "time": ["2026-08-13T22:00", "2026-08-14T00:00", "2026-08-14T12:00", "2026-08-15T00:00"],
            "precipitation_probability": [10, 40, 70, 5],
        }
        self.assertEqual(hourly_day_minmax(hourly, "precipitation_probability", "2026-08-14"), (40.0, 70.0))
        self.assertEqual(hourly_day_minmax(hourly, "precipitation_probability", "2026-08-13"), (10.0, 10.0))

    def test_hourly_day_minmax_skips_hours_already_passed(self):
        hourly = {
            "time": ["2026-08-13T08:00", "2026-08-13T12:00", "2026-08-13T18:00", "2026-08-13T22:00"],
            "precipitation_probability": [90, 40, 10, 5],
            "wind_speed_10m": [20, 12, 8, 4],
        }
        self.assertEqual(
            hourly_day_minmax(hourly, "precipitation_probability", "2026-08-13", "2026-08-13T18:00"),
            (5.0, 10.0),
        )
        self.assertEqual(hourly_day_minmax(hourly, "wind_speed_10m", "2026-08-13", "2026-08-13T18:00"), (4.0, 8.0))

    def test_build_day_today_uses_remaining_hours(self):
        daily = {
            "time": ["2026-08-13"],
            "weather_code": [2],
            "temperature_2m_max": [92],
            "temperature_2m_min": [78],
            "uv_index_max": [9],
            "precipitation_probability_max": [90],
            "wind_speed_10m_max": [25],
            "wind_speed_10m_min": [2],
            "wind_gusts_10m_max": [35],
            "wind_direction_10m_dominant": [140],
        }
        hourly = {
            "time": ["2026-08-13T08:00", "2026-08-13T17:00", "2026-08-13T21:00"],
            "precipitation_probability": [90, 20, 5],
            "wind_speed_10m": [25, 10, 6],
            "wind_gusts_10m": [35, 16, 9],
            "uv_index": [3, 7, 0],
        }
        today = build_day(daily, hourly, 0, "2026-08-13T17:00")
        self.assertEqual(today["high"], 92)
        self.assertEqual(today["low"], 78)
        self.assertEqual(today["rain_chance_high_percent"], 20)
        self.assertEqual(today["rain_chance_low_percent"], 5)
        self.assertEqual(today["wind_speed_max"], 10)
        self.assertEqual(today["wind_speed_min"], 6)
        self.assertEqual(today["wind_gusts_max"], 16)
        self.assertEqual(today["uv_index_max"], 7)

    def test_build_day_uses_daily_wind_range(self):
        daily = {
            "time": ["2026-08-13", "2026-08-14"],
            "weather_code": [2, 3],
            "temperature_2m_max": [92, 95],
            "temperature_2m_min": [78, 80],
            "uv_index_max": [8, 7],
            "precipitation_probability_max": [40, 12],
            "wind_speed_10m_max": [18, 14],
            "wind_speed_10m_min": [5, 2],
            "wind_gusts_10m_max": [24, 20],
            "wind_direction_10m_dominant": [140, 180],
        }
        hourly = {
            "time": ["2026-08-13T12:00", "2026-08-14T12:00"],
            "precipitation_probability": [10, 8],
        }
        today = build_day(daily, hourly, 0)
        nxt = build_day(daily, hourly, 1)
        self.assertEqual(today["date"], "2026-08-13")
        self.assertEqual(today["high"], 92)
        self.assertEqual(today["wind_speed_max"], 18)
        self.assertEqual(today["wind_speed_min"], 5)
        self.assertEqual(today["rain_chance_high_percent"], 40)
        self.assertEqual(today["rain_chance_low_percent"], 10)
        self.assertEqual(today["wind_direction"], "SE")
        self.assertEqual(nxt["date"], "2026-08-14")
        self.assertEqual(nxt["summary"], "Overcast")

    def test_pollen_skips_all_null(self):
        self.assertIsNone(
            pollen_from_current(
                {
                    "grass_pollen": None,
                    "ragweed_pollen": None,
                    "birch_pollen": None,
                    "alder_pollen": None,
                    "mugwort_pollen": None,
                    "olive_pollen": None,
                }
            )
        )

    def test_pollen_picks_dominant(self):
        got = pollen_from_current({"grass_pollen": 12, "ragweed_pollen": 3, "birch_pollen": None})
        self.assertEqual(got["dominant"], "grass")
        self.assertEqual(got["grains"], 12)
        self.assertEqual(got["category"], "Moderate")

    def test_nws_filters_and_sorts(self):
        payload = {
            "features": [
                {
                    "properties": {
                        "event": "Heat Advisory",
                        "severity": "Moderate",
                        "status": "actual",
                        "headline": "Heat Advisory for Example County",
                    }
                },
                {
                    "properties": {
                        "event": "Tornado Warning",
                        "severity": "Extreme",
                        "status": "actual",
                        "messageType": "Alert",
                        "headline": "Tornado Warning",
                    }
                },
                {"properties": {"event": "Old", "status": "exercise"}},
                {"properties": {"event": "Cancel me", "messageType": "Cancel", "status": "actual"}},
            ]
        }
        alerts = parse_nws_alerts(payload)
        self.assertEqual([a["event"] for a in alerts], ["Tornado Warning", "Heat Advisory"])

    def test_stdin_settings_override_env(self):
        os.environ["WEATHER_LATITUDE"] = "1"
        os.environ["WEATHER_LONGITUDE"] = "2"
        try:
            cfg = merge_settings({"settings": {"latitude": 40.7128, "longitude": -74.006, "label": "Home"}})
        finally:
            os.environ.pop("WEATHER_LATITUDE", None)
            os.environ.pop("WEATHER_LONGITUDE", None)
        self.assertEqual(cfg["latitude"], 40.7128)
        self.assertEqual(cfg["label"], "Home")


class AirNowFailure(unittest.TestCase):
    def test_airnow_failure_degrades(self):
        import io
        import json
        from unittest import mock

        import run

        forecast = {"current": {"time": "2026-01-01T00:00", "temperature_2m": 50, "weather_code": 0}}
        out = io.StringIO()
        with mock.patch.object(run, "merge_settings", return_value={"latitude": 1, "longitude": 2}), \
                mock.patch.object(run, "fetch_forecast", return_value=forecast), \
                mock.patch.object(run, "fetch_air", return_value=None), \
                mock.patch.object(run, "fetch_nws", return_value=None), \
                mock.patch.object(run, "fetch_airnow", side_effect=OSError("airnow down")), \
                mock.patch.object(run.sys, "stdin", io.StringIO("{}")), \
                mock.patch.object(run.sys, "stdout", out):
            run.main()
        payload = json.loads(out.getvalue())
        self.assertEqual(payload["quality"], "degraded")
        self.assertIn("airnow: airnow down", payload["error"])


if __name__ == "__main__":
    unittest.main()
