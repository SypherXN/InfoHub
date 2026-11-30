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

Open the Vite URL. On the tablet, tap **Request enrollment** and approve the 6-digit code from Settings with `dev-admin-token`. You can still paste a kiosk enrollment token in Settings if needed.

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
| EFT Tools | `modules/efttools` | Local container + HTTP/HTTPS health |
| HomeBot | `modules/homebot` | Reads local `homebot.db` |
| AMP | `modules/amp` | CubeCoders AMP panel (HTTP) |
| playit.gg | `modules/playit` | playit.gg tunnel/agent status (HTTP) |
| MTA Lab | `modules/mtalab` | Reads local `mta_lab.db` |
| CyberPower UPS | `modules/cyberpower` | USB HID + PowerPanel on the PC with the UPS cable |
| Desk | `modules/desk` | OpenCode, OpenChamber, Chrome Remote Desktop, and local NInfer status on the PC |
| Kestrel | `modules/kestrel` | Local NInfer + ChatGPT Desktop status on the PC |
| Weather | `modules/weather` | Today's conditions, AirNow AQI, UV, NWS alerts (Overview). Location is `site.json` on the API host. |
| Commute | `modules/commute` | Home ↔ Work drive time (Overview). Origin/destination are `site.json` on the API host. |
| OCI Free Tier | `modules/oci` | Local IMDS caps + idle-reclaim approx (OCI tab) |
| Speedtest | `modules/speedtest` | Download/upload sample |

See [docs/MODULES.md](docs/MODULES.md) for authoring and enablement.
