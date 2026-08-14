# Speedtest InfoHub module

- `mode: auto` — official Ookla CLI if present (including `speedtest` / `speedtest.exe` next to `run.py`), else a Cloudflare HTTPS sample. Debian's Python `speedtest-cli` is ignored.
- `mode: cli` — CLI only
- `mode: download` — Cloudflare (or configured URL) ping + download + modest upload

Default HTTPS sample: ~100 MB download across 4 streams, 5 MB upload, 5 HTTP ping probes.

Env: `SPEEDTEST_MODE`, `SPEEDTEST_DOWNLOAD_URL`, `SPEEDTEST_UPLOAD_URL`, `SPEEDTEST_UPLOAD_BYTES`, `SPEEDTEST_TIMEOUT`.

Run infrequently (default 1h) to avoid saturating the link.
