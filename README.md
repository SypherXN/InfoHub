# InfoHub

Home information hub: a central Go API, low-impact Linux/Windows agents with togglable modules, and a Lenovo Tab One touchscreen PWA.

## Quick start (dev)

```bash
export PATH="$HOME/.local/go/bin:$PATH"
export INFOHUB_ADMIN_TOKEN=dev-admin-token

# Terminal 1 – API
go run ./cmd/infohub-api

# Terminal 2 – create enrollment token
curl -s -X POST http://127.0.0.1:8080/api/v1/admin/enrollment-tokens \
  -H "Authorization: Bearer dev-admin-token" \
  -H "Content-Type: application/json" \
  -d '{"role":"agent","label":"dev"}'

# Terminal 3 – agent
INFOHUB_API_URL=http://127.0.0.1:8080/api/v1 \
INFOHUB_ENROLLMENT_TOKEN=enroll_... \
INFOHUB_MODULES_DIR=./modules \
go run ./cmd/infohub-agent

# Terminal 4 – web
cd web && npm install && npm run dev
```

Open the Vite URL, swipe to **Settings**, set role `admin` and token `dev-admin-token` (or enroll a kiosk token for read-only use).

## Repository layout

| Path | Purpose |
|------|---------|
| `cmd/infohub-api` | Control plane |
| `cmd/infohub-agent` | Host agent |
| `internal/` | Shared Go packages |
| `web/` | React PWA + module pages |
| `contracts/` | OpenAPI + module JSON schema |
| `modules/fixture` | Example executable module |
| `deploy/` | OCI, Linux, Windows, Android kiosk |

## Build

```bash
make build
make test
```

Cross-compile:

```bash
make release
```

## Bundled modules

| Module | Path | Notes |
|--------|------|-------|
| Fixture | `modules/fixture` | Demo/test module |
| RustTools | `modules/rusttools` | Reads local `rusttools.db` |
| HomeBot | `modules/homebot` | Reads local `homebot.db` |
| AMP | `modules/amp` | CubeCoders AMP panel (HTTP) |
| playit.gg | `modules/playit` | playit.gg tunnel/agent status (HTTP) |
| MTA Lab | `modules/mtalab` | Reads local `mta_lab.db` |
| CyberPower UPS | `modules/cyberpower` | USB HID + PowerPanel on the PC with the UPS cable |
| Weather | `modules/weather` | Open-Meteo forecast |
| Latency | `modules/latency` | TCP/HTTP probe times |
| Speedtest | `modules/speedtest` | Download/upload sample |

See [docs/MODULES.md](docs/MODULES.md) for authoring and enablement.
