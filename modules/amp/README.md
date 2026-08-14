# AMP InfoHub module

Collects status from [CubeCoders AMP](https://cubecoders.com/AMP) (Application Management Panel) for game server hosting.

## Install on the AMP host

1. Copy this directory to the agent modules path, e.g. `/opt/infohub/modules/amp`.
2. Prefer HTTP: in AMP, create a least-privilege **Monitoring** role (read/status only) and a user such as `monitor` **without 2FA**. Copy `config.example.json` → `config.json` with that password.
3. On the AMP host, if you have not created a monitor user yet, leave `password` empty and let the collector read local `instances.json` (bind-mount it into the agent namespace if `ProtectHome=true`). Running is inferred from a TCP probe of each instance’s AMP port. Player/CPU metrics still need the HTTP user.

```json
{
  "base_url": "http://127.0.0.1:8080",
  "username": "monitor",
  "password": "<password or empty for local>",
  "tls_insecure": false,
  "instances_json": "/home/amp/.ampdata/instances.json"
}
```

Or set env vars (passed through by the agent):

- `AMP_URL` / `AMP_BASE_URL`
- `AMP_USERNAME`
- `AMP_PASSWORD`
- `AMP_TLS_INSECURE=true` (only for trusted self-signed panels)
- `AMP_INSTANCES_JSON` — local inventory path when no password is set

4. Ensure `run.py` is executable and Python 3 is available.
5. Restart the InfoHub agent and enable **amp** for that host.
6. Redeploy the InfoHub PWA/API so the `amp` React page is present.

## What it collects

| Mode | Source | Cadence (default) |
|------|--------|-------------------|
| Auth | `POST /API/Core/Login` | each tick (sessions are short-lived) |
| Detect | `POST /API/Core/GetModuleInfo` | each tick |
| ADS controller | `POST /API/ADSModule/GetInstances` | 2 minutes |
| Standalone | `POST /API/Core/GetStatus` | 2 minutes |
| Local fallback | `instances.json` + TCP probe of AMP ports | 2 minutes |

HTTP mode summarizes instance state, CPU, memory, players, uptime, disk, listening game ports, and common module metrics such as TPS. `MustUpdate` from local `instances.json` becomes an **Update** badge (AMP instance update, not a game patch). For running instances it also logs into each game instance (ADS proxy) and records:

- **Who is online** — `Core/GetUserList` (Minecraft prefers `MinecraftModule/GetPlayerList` so ping is included)
- **Console** — `Core/GetUpdates` `ConsoleEntries` when **Read Console** is granted on **that game instance** (`Core.AppManagement.ReadConsole`). ADS-only grants do not apply to Palworld/Minecraft sessions. Leave **Send Console Input**, Start, Stop, and Update off.

If AMP returns no console lines, the collector tails local logs it can already read (`Minecraft/logs/latest.log`, then `AMP_Logs`). Local mode lists instances and whether the AMP port is open; it can still attach disk console lines. Read-only — never starts/stops servers or sends console commands.

Enable **Read Console** on the Monitoring role (instance AMPCore → App Management) so Palworld and other GenericModule games show the live AMP console. Player *names* depend on the game module; some only report a count until someone is online.

## Dry-run

```bash
echo '{"host_id":"dev","settings":{"base_url":"http://127.0.0.1:8080","username":"monitor","password":"..."}}' | ./run.py
```
