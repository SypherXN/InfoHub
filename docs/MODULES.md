# Writing InfoHub modules

## Layout

```
modules/
  my_module/
    module.json
    run            # or run.sh / run.py / run.exe
```

## `module.json`

Must validate against [`contracts/module.schema.json`](../contracts/module.schema.json).

Required fields:

- `id` – stable snake/lowercase id
- `ui_page_id` – must match a React page registered in the PWA
- `schema_version` – version of the JSON `data` object
- `executable` – relative path inside the module directory

## Execution contract

The agent runs the executable with:

- Working directory = module directory
- JSON on stdin: `{ "host_id": "...", "settings": {..} }`
- JSON on stdout: `{ "quality": "ok|degraded|error", "data": {..}, "error": "..." }`
- Hard timeout and max output size from the manifest
- Restricted environment (`PATH`, `HOME`, `INFOHUB_MODULE_ID`) plus passthrough of project env prefixes (`RUSTTOOLS_*`, `EFTTOOLS_*`, `HOMEBOT_*`, `MTA_*`, `MTALAB_*`, `AMP_*`, `PLAYIT_*`, `WEATHER_*`, `COMMUTE_*`, `OCI_*`, `CYBERPOWER_*`, `UPS_*`, `DATABASE_URL`, `INFOHUB_MODULE_*`)

**Preferred pattern for co-located apps:** read local durable state (usually SQLite) on that VM — **do not** call the app’s HTTP API or require its API keys. The InfoHub agent is what authenticates and pushes the snapshot to the central InfoHub API.

Remote-only services (AMP panel, playit.gg cloud) still use their HTTP APIs because there is no useful local status DB.

## Enabling a module

1. Install the module directory on the host under `INFOHUB_MODULES_DIR`.
2. Restart/reload the agent so inventory is reported.
3. As admin, toggle the module on for that host only (cannot enable modules that are not installed).
4. Add or update the matching React page under `web/src/module-pages/` and register it.
5. Rebuild/redeploy the PWA/API.

## Bundled modules

### Fixture

`modules/fixture` — test/demo module used by CI and local smokes.

### RustTools

`modules/rusttools` — reads local `rusttools.db` (FCM expiry, smart alarms, team events, world-event last seen). Live Rust+ websocket fields are not in SQLite.

- UI: `web/src/module-pages/RustToolsPage.tsx` (`ui_page_id: rusttools`)
- Setup: see [`modules/rusttools/README.md`](../modules/rusttools/README.md)

### EFT Tools

`modules/efttools` — local health of the EFT Tools Docker frontend on rusttools-a1 (loopback HTTP, container inspect, optional HTTPS/TLS via Caddy SNI). No Tarkov API keys.

- UI: `web/src/module-pages/EftToolsPage.tsx` (`ui_page_id: efttools`)
- Setup: see [`modules/efttools/README.md`](../modules/efttools/README.md)

### HomeBot

`modules/homebot` — reads local `homebot.db` (calendar, buy list, meals, budget totals).

- Optional enrichment with household features from SQLite: calendar, buy list, wishlist, meals, budget envelopes/bills/goals, money balances, Google Calendar sync status
- UI: `web/src/module-pages/HomeBotPage.tsx` (`ui_page_id: homebot`)
- Setup: see [`modules/homebot/README.md`](../modules/homebot/README.md)

### AMP

`modules/amp` — collector for [CubeCoders AMP](https://cubecoders.com/AMP) game server hosting.

- Preferred: `POST /API/Core/Login` with a dedicated monitoring user (no API keys in AMP), then ADS `GetInstances` or standalone `GetStatus`
- On the AMP host without a monitor user: local `instances.json` plus a TCP probe of each instance management port (no player/CPU metrics)
- UI: `web/src/module-pages/AmpPage.tsx` (`ui_page_id: amp`)
- Setup: see [`modules/amp/README.md`](../modules/amp/README.md)

### playit.gg

`modules/playit` — collector for [playit.gg](https://playit.gg) tunnels/agents (remote API; local `playit.toml` is credentials only).

- Auth: `Authorization: agent-key <secret>` against `https://api.playit.gg`
- Reads tunnels via `/v1/tunnels/list` (fallback `/tunnels/list`) and agent rundata via `/v1/agents/rundata`
- Secret from `PLAYIT_SECRET_KEY` or local `playit.toml`
- UI: `web/src/module-pages/PlayitPage.tsx` (`ui_page_id: playit`)
- Setup: see [`modules/playit/README.md`](../modules/playit/README.md)

### MTA Lab

`modules/mtalab` — reads local `mta_lab.db` (strategy, per-lane equity/holdings including paper options, total/daily return vs SPY, equity curves, alerts, freshness).

- UI: `web/src/module-pages/MtaLabPage.tsx` (`ui_page_id: mtalab`)
- Setup: see [`modules/mtalab/README.md`](../modules/mtalab/README.md)

### CyberPower UPS

`modules/cyberpower` — USB HID + PowerPanel on the Windows PC that has the UPS USB cable. Not Ethernet; the RJ45 on these units is surge pass-through only.

- Live USB HID: load %, watts, voltages, AC vs battery, Fully Charged
- PowerPanel Personal `PPPE_Db.db` `DeviceLog` as the local log, plus `EventLog` problem summary and events
- UI charts for battery %, output voltage, load, watts, and runtime
- Optional SNMP only if a separate RMCARD exists (`source: snmp`)
- UI: `web/src/module-pages/CyberPowerPage.tsx` (`ui_page_id: cyberpower`)
- Setup: see [`modules/cyberpower/README.md`](../modules/cyberpower/README.md)

### Desk

`modules/desk` — read-only status of OpenCode, OpenChamber, Chrome Remote Desktop, and local NInfer (`qwen3.8-27b` by default) on the Windows PC. Does not start or stop anything. Session titles are not collected.

- UI: `web/src/module-pages/DeskPage.tsx` (`ui_page_id: desk`)
- Setup: see [`modules/desk/README.md`](../modules/desk/README.md)

### AI Usage

`modules/aiusage` — read-only usage windows and credit balances for every provider the OpenCode usage plugin tracks, read from its local `opencode-usage.json`. No network calls, no credentials.

- UI: `web/src/module-pages/AiUsagePage.tsx` (`ui_page_id: aiusage`)
- Setup: see [`modules/aiusage/README.md`](../modules/aiusage/README.md)

### Kestrel

`modules/kestrel` — read-only status of local NInfer (loopback `:8080`), the Codex shim (`:18080`), and ChatGPT Desktop on the Windows PC. Does not start/stop the model.

- UI: `web/src/module-pages/KestrelPage.tsx` (`ui_page_id: kestrel`)
- Setup: see [`modules/kestrel/README.md`](../modules/kestrel/README.md)

### Minecraft

`modules/minecraft` — status of the Sakura/Paper Minecraft server on mcf-server: server list ping (version, MOTD, players, latency), `java.exe` process (pid, uptime, working set), `latest.log` ERROR/WARN/"Can't keep up!" counts and last error, recent player join/leave/chat activity (`data.activity`, newest first, parsed from `latest.log`, so history covers only the current log; chat is shown on the dashboard), and crash-report count/mtime. Reads only `server-ip`, `server-port`, and `max-players` from `server.properties`; no RCON.

- UI: `web/src/module-pages/MinecraftPage.tsx` (`ui_page_id: minecraft`)
- Setup: see [`modules/minecraft/README.md`](../modules/minecraft/README.md)

### Weather

`modules/weather` — Open-Meteo current conditions (high/low, wind, UV) plus NWS alerts. AQI prefers AirNow monitors over Open-Meteo CAMS. Home coordinates come from API `site.json`.

- UI: Overview (`web/src/module-pages/OverviewPage.tsx`); the collector can run on any agent
- Setup: see [`modules/weather/README.md`](../modules/weather/README.md)

### Commute

`modules/commute` — drive time Home ↔ Work. OSRM typical routing by default; optional Google Distance Matrix for live traffic.

- UI: Overview (`web/src/module-pages/CommutePage.tsx`)
- Setup: see [`modules/commute/README.md`](../modules/commute/README.md)

### OCI Free Tier

`modules/oci` — local IMDS snapshot per OCI VM (shape, OCPU/RAM, disk, idle-reclaim approximation). Enable on each OCI host; the core **OCI** tab merges them. Does not call Oracle billing APIs.

- UI: core tab (`web/src/module-pages/OciPage.tsx`)
- Setup: see [`modules/oci/README.md`](../modules/oci/README.md)

### Latency

WAN TCP/HTTP probes are collected by the **agent** and shown on **System → Network**. Defaults: `1.1.1.1:443`, `8.8.8.8:53`, Cloudflare HTTP.

### Speedtest

`modules/speedtest` — official Ookla CLI if present (Debian's Python `speedtest-cli` is ignored), else Cloudflare ping + download + modest upload (default hourly).

- UI: System tab (`web/src/module-pages/SystemPage.tsx`) — latest sample + 7-day charts; no separate inner tab
- Setup: see [`modules/speedtest/README.md`](../modules/speedtest/README.md)

### Hermes Agent

`modules/hermes` - reports a local Hermes Agent install: version/update state, gateway process, webapp health, the full plugin inventory (bundled plus community catalog/git installs), installed skills, cron jobs, MCP servers and configured platforms. Reads `config.yaml` for whitelisted keys only; never emits credentials.

- UI: `web/src/module-pages/HermesPage.tsx` (`ui_page_id: hermes`)
- Setup: see [`modules/hermes/README.md`](../modules/hermes/README.md)

### AMP + playit correlation

When both **amp** and **playit** modules are enabled on any hosts, the dashboard adds a core **Game Access** page (`ui_page_id: amp-playit`) that matches AMP instances to playit tunnels by name (no extra collector).

Do not embed project frontend code into the agent. Keep home/work coordinates in the API host `site.json` (path stored in the InfoHub database). Keep machine secrets in host-local `config.json` or env vars, not in the public repo.
