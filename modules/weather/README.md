# Weather InfoHub module

Uses [Open-Meteo](https://open-meteo.com/) (no API key) for current conditions, a few-day forecast, UV, and pollen, plus [NWS](https://www.weather.gov/) alerts. US AQI prefers nearby [AirNow](https://www.airnow.gov/) monitor NowCast values (public ArcGIS layer, no API key); Open-Meteo CAMS is the fallback. Enable on any host; the dashboard shows it on **Overview**, not as a host tab. The Overview card pages days with arrows instead of stacking them.

Put real coordinates in the API host **site.json** (Settings → Home & work), not in git. Example values below are New York City only.

```json
{
  "home": {
    "label": "Home",
    "latitude": 34.05,
    "longitude": -118.25,
    "timezone": "America/Los_Angeles"
  }
}
```

The agent receives `latitude` / `longitude` / `label` from that file. Optional per-host override: module settings or local `config.json`. Env: `WEATHER_LATITUDE`, `WEATHER_LONGITUDE`, `WEATHER_TIMEZONE`, `WEATHER_TEMP_UNIT`, `WEATHER_LABEL`.
