# Speedtest InfoHub module

- `mode: auto` — use Ookla `speedtest` / `speedtest-cli` if present, else Cloudflare download estimate
- `mode: cli` — CLI only
- `mode: download` — HTTPS throughput only

Env: `SPEEDTEST_MODE`, `SPEEDTEST_DOWNLOAD_URL`, `SPEEDTEST_TIMEOUT`.

Run infrequently (default 1h) to avoid saturating the link.
