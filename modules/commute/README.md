# Commute InfoHub module

Drive time **Home → Work** (and the return). Enable on any host; the dashboard shows it on **Overview**.

Put your own coordinates in local `config.json` (gitignored). The values below are New York City examples only.

Default routing is [OSRM](https://project-osrm.org/) (typical drive, no live traffic). Optional live traffic: set `COMMUTE_GOOGLE_KEY` or `GOOGLE_MAPS_API_KEY` (Distance Matrix, `departure_time=now`).

```json
{
  "origin_label": "Home",
  "destination_label": "Work",
  "origin_latitude": 40.7128,
  "origin_longitude": -74.006,
  "destination_latitude": 40.758,
  "destination_longitude": -73.9855
}
```

Env: `COMMUTE_ORIGIN_LAT`, `COMMUTE_ORIGIN_LON`, `COMMUTE_DEST_LAT`, `COMMUTE_DEST_LON`, `COMMUTE_GOOGLE_KEY`.
