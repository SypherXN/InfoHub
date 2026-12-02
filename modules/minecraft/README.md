# Minecraft InfoHub module

Status of the Minecraft server on **mcf-server** (Sakura/Paper, Windows). Read-only: it pings the
server, looks at the `java.exe` process, and reads logs. It does not start, stop, or send console
commands, and it does not use RCON.

## What it collects

- Server List Ping (modern handshake + status request, 1–3 s timeout): up, version, protocol, MOTD
  (colour codes and JSON chat components stripped to plain text), players online/max and up to 20
  sampled player names, latency.
- Server address: `host`/`port` settings if set, otherwise `server-ip` and `server-port` from
  `server.properties` in `server_dir`. A blank (or `0.0.0.0`) `server-ip` is pinged at `127.0.0.1`.
  Only those two keys plus `max-players` are ever parsed; other properties are never read.
- Process: PID from `pid.txt` when that PID is a running `java.exe`, else the `java.exe` whose command
  line mentions `server_dir`. Reports uptime and working set (MiB). Windows uses one
  `Get-CimInstance` PowerShell call with a timeout; other OSes use `ps`.
- Logs: the last 200 KiB of `<server_dir>\logs\latest.log` — counts of ERROR and WARN lines, count of
  `Can't keep up!` lines, the last error line (200 chars), and the log's age in seconds.
- Activity (`data.activity`): the last 30 player join/leave/chat events parsed from the same log tail,
  newest first, each `{at, type, player, text?}`. Chat text (max 120 chars) is shown on the dashboard.
  Log lines carry only a time of day, so the date is derived from the log file's mtime (`at` is null if
  unknown); a gap longer than a day inside the log can mislabel dates. Oldest events are dropped if the
  output would exceed the byte budget. History is limited to the current `latest.log`, i.e. since the last restart or rotation.
- Crashes: number of files in `<server_dir>\crash-reports` and the newest modification time.

## Quality

- `ok` — the server list ping succeeded. Recent crashes or `Can't keep up!` lines do not degrade it;
  they are just data.
- `degraded` — ping failed but the `java.exe` process is running.
- `error` — ping failed and the process is not running. The full data shape is still returned, with
  nulls where unknown.

## Install

1. Copy this directory to `C:\ProgramData\InfoHub\modules\minecraft` (or your agent's modules dir).
2. Optional `config.json` (gitignored; see `config.example.json`):
   - `server_dir` — the Paper server directory. The default example is
     `C:\mcf-server\sakura\26.2`.
   - `host` / `port` — override the ping target. Leave empty/`0` to use `server.properties`.
   - `timeout_seconds` — ping timeout, default `3` (clamped 0.5–10).
3. Enable **minecraft** for mcf-server in Settings. The API will not enable a module the agent has
   not reported.
4. Add/redeploy `web/src/module-pages/MinecraftPage.tsx` (`ui_page_id: minecraft`).

Environment overrides: `INFOHUB_MODULE_SERVER_DIR`, `INFOHUB_MODULE_HOST`, `INFOHUB_MODULE_PORT`,
`INFOHUB_MODULE_TIMEOUT_SECONDS`.

The server binds to its tailnet IP (for example `100.71.3.94:25566`), not loopback and not 25565,
so the collector must run on a host that can reach that address (mcf-server itself).

## Dry-run

```powershell
cd modules\minecraft
'{"host_id":"dev","settings":{"server_dir":"C:\\mcf-server\\sakura\\26.2"}}' | python -u run.py
```

## Tests

```powershell
cd modules\minecraft
python -m unittest run_test.py
```

Tests use a fake loopback socket server and injected process/log/clock functions, so they run on any
OS without a Minecraft server.
