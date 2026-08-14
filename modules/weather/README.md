# Weather InfoHub module

Uses [Open-Meteo](https://open-meteo.com/) (no API key) for current conditions, a few-day forecast, UV, and US AQI, plus [NWS](https://www.weather.gov/) alerts. Enable on any host; the dashboard shows it on **Overview**, not as a host tab. The Overview card pages days with arrows instead of stacking them.

```json
{
  "latitude": 34.05,
  "longitude": -118.25,
  "timezone": "America/Los_Angeles",
  "temperature_unit": "fahrenheit",
  "label": "Home"
}
```

Env: `WEATHER_LATITUDE`, `WEATHER_LONGITUDE`, `WEATHER_TIMEZONE`, `WEATHER_TEMP_UNIT`, `WEATHER_LABEL`.
