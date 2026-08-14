# InfoHub Architecture

## Components

- **API (`infohub-api`)**: Go service on an OCI VM. Owns enrollment, telemetry ingestion, module config, SQLite storage (latest + 7-day history), SSE dashboard stream, and the embedded/static PWA.
- **Agent (`infohub-agent`)**: Go binary for Linux and Windows. Collects host telemetry, discovers locally installed modules, pulls per-host toggles, executes enabled modules as child processes, and posts results to the API.
- **Modules**: Per-host collectors. For co-located apps they read local durable state (usually SQLite) and emit JSON; they do not need that app’s API keys. The agent pushes module payloads to InfoHub. Remote services without a local status store (AMP, playit.gg) still use their HTTP APIs.
- **Touchscreen PWA**: React app optimized for the Lenovo Tab One. Swipeable pages come from a server-provided page list; each module ID maps to a purpose-built React page in a compile-time registry.

## Data concepts

| Concept | Purpose |
|---------|---------|
| Metrics | Numeric time series (`cpu.usage_percent`, …) |
| State | Latest host document (hostname, disks, …) |
| Module inventory/config | What is installed vs enabled on each host |
| Heartbeats | Liveness / sequence |
| Module data | Versioned JSON payloads for custom module pages |

## Auth model

- One-use enrollment tokens mint long-lived device credentials.
- Kiosks can instead request a 6-digit pairing code; an admin approves that code and the tablet polls for its credential.
- Roles: `agent`, `kiosk`, `admin`.
- Credentials are stored hashed (SHA-256) server-side.
- Tailscale restricts network reachability; application auth still required.

## Module UI contract

Modules never ship frontend code. Each module manifest includes `ui_page_id`. The PWA resolves that ID through `web/src/module-pages/registry.tsx`. Unknown IDs render a safe unsupported page.
