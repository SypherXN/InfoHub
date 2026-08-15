# Commute InfoHub module

Drive time **Home → Work** (and the return). Enable on any host; the dashboard shows it on **Overview**.

Put real coordinates in the API host **site.json** (`home` and `work`, via Settings → Home & work). The values below are New York City examples only and must not be replaced with a real address in git.

Default routing is [OSRM](https://project-osrm.org/) (typical drive, no live traffic). Optional live traffic: set `COMMUTE_GOOGLE_KEY` or `GOOGLE_MAPS_API_KEY` (Distance Matrix, `departure_time=now`).

```json
{
  "home": {
    "label": "Home",
    "latitude": 40.7128,
    "longitude": -74.006
  },
  "work": {
    "label": "Work",
    "latitude": 40.758,
    "longitude": -73.9855
  }
}
```

Env: `COMMUTE_ORIGIN_LAT`, `COMMUTE_ORIGIN_LON`, `COMMUTE_DEST_LAT`, `COMMUTE_DEST_LON`, `COMMUTE_GOOGLE_KEY`.
