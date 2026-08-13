# AMP InfoHub module

Collects status from [CubeCoders AMP](https://cubecoders.com/AMP) (Application Management Panel) for game server hosting.

## Install on the AMP host

1. Copy this directory to the agent modules path, e.g. `/opt/infohub/modules/amp`.
2. In AMP, create a least-privilege **Monitoring** role (read/status only) and a user such as `monitor` **without 2FA**.
3. Copy `config.example.json` → `config.json`:

```json
{
  "base_url": "http://127.0.0.1:8080",
  "username": "monitor",
  "password": "<password>",
  "tls_insecure": false
}
```

Or set env vars (passed through by the agent):

- `AMP_URL` / `AMP_BASE_URL`
- `AMP_USERNAME`
- `AMP_PASSWORD`
- `AMP_TLS_INSECURE=true` (only for trusted self-signed panels)

4. Ensure `run.py` is executable and Python 3 is available.
5. Restart the InfoHub agent and enable **amp** for that host.
6. Redeploy the InfoHub PWA/API so the `amp` React page is present.

## What it collects

| Mode | Calls | Cadence (default) |
|------|-------|-------------------|
| Auth | `POST /API/Core/Login` | each tick (sessions are short-lived) |
| Detect | `POST /API/Core/GetModuleInfo` | each tick |
| ADS controller | `POST /API/ADSModule/GetInstances` | 2 minutes |
| Standalone | `POST /API/Core/GetStatus` | 2 minutes |

Summarizes instance state, CPU, players, uptime, disk, and common module metrics such as TPS. Read-only — never starts/stops servers.

## Dry-run

```bash
echo '{"host_id":"dev","settings":{"base_url":"http://127.0.0.1:8080","username":"monitor","password":"..."}}' | ./run.py
```
