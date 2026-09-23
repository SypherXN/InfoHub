# EFT Tools InfoHub module

Reports whether the EFT Tools container and local HTTP/HTTPS frontend are up on the same host. **No Tarkov API keys.** Does not scrape json.tarkov.dev.

## Install

1. Copy this directory to the agent modules path on rusttools-a1.
2. Copy `config.example.json` → `config.json` and set `public_host` to the site hostname (leave blank to skip the HTTPS/TLS probe).
3. Enable **efttools** for that host in InfoHub Settings.

Env overrides: `EFTTOOLS_PROBE_URL`, `EFTTOOLS_PUBLIC_HOST`, `EFTTOOLS_CONTAINER`.

## What it collects

Local loopback GET (default `http://127.0.0.1:8088/`), `docker inspect` of `efttools-web`, and an optional HTTPS GET to loopback:443 with that hostname as SNI (Caddy on the host).

## Dry-run

```bash
echo '{"host_id":"dev","settings":{"public_host":"efttools.example.com"}}' | ./run.py
```
