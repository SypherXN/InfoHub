# playit.gg InfoHub module

Collects tunnel and agent status from the [playit.gg](https://playit.gg) API.

## Auth

playit uses an **agent secret key** (not a browser cookie):

```http
Authorization: agent-key <secret>
```

Get the key from:

- the agent’s `playit.toml` (`secret_key = "..."`), or
- the playit.gg account/agent settings after claiming an agent

## Install

1. Copy this directory to the agent modules path.
2. Copy `config.example.json` → `config.json`:

```json
{
  "base_url": "https://api.playit.gg",
  "secret_key": "<agent secret key>",
  "playit_toml": "",
  "auth_prefix": "agent-key"
}
```

Or use env vars (passed through by the InfoHub agent):

- `PLAYIT_SECRET_KEY` / `PLAYIT_AGENT_KEY`
- `PLAYIT_TOML` — optional path to `playit.toml` to read `secret_key`
- `PLAYIT_API_URL` — default `https://api.playit.gg`

3. Enable **playit** for that host in InfoHub Settings and redeploy the PWA.

## What it collects

| Call | Purpose |
|------|---------|
| `POST /v1/tunnels/list` | Tunnel list, enabled/offline reasons, connect addresses |
| `POST /v1/agents/rundata` | Agent account status, notices, pending tunnels |
| Fallback `POST /tunnels/list` | Older account tunnel shape if v1 fails |

Default interval: 3 minutes. Read-only.

## Dry-run

```bash
PLAYIT_SECRET_KEY=... echo '{"host_id":"dev","settings":{}}' | ./run.py
```
