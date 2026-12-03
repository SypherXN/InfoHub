# Hermes Agent

Reports the Hermes Agent install on the host: version and update state, the
gateway process, webapp health, the full plugin inventory, skills, cron jobs,
MCP servers and configured platforms.

## Config

`config.json` in the module directory (never commit it):

```json
{ "hermes_home": "C:\\Users\\<you>\\AppData\\Local\\hermes" }
```

When `hermes_home` is unset the collector looks for
`%LOCALAPPDATA%\hermes` and `C:\Users\*\AppData\Local\hermes`.

Hermes resolves its home from `HERMES_HOME`; the collector always passes that
to the CLI, because the Windows agent runs as SYSTEM where `LOCALAPPDATA`
points at the system profile.

## What it reads

| Source | Data |
| --- | --- |
| `bin/hermes --version` | version, channel, revision, install method, Python, SDK, update state |
| `bin/hermes plugins list --json` | authoritative plugin status and versions |
| `hermes-agent/plugins/**/plugin.yaml` | kind, category, description |
| `plugins/.install-metadata.json` | community source, pin, revision |
| `skills/*/*/SKILL.md` | skill names, categories, descriptions |
| `cron/jobs.json` | schedules, state, last status, failures |
| `gateway_state.json` | pid, start time, active agents, connections, mux roster (`served_profiles`, `parked_profiles`), platform states |
| `profiles/*/` & `profiles/*/gateway_state.json` | named bot profile discovery and standalone runtime state (profile configs/secrets are never read) |
| `config.yaml` | webapp address, MCP servers, platforms, model name |
| `http://127.0.0.1:<port>/api/status` | webapp overall, components, auth, platform counts, gateway health |

`config.yaml` contains the dashboard password hash and secret. The module reads
only the whitelisted keys above and never emits credentials; plugin and skill
descriptions are truncated. Named profile configs, logs, and credentials are
never read. `data.bots` reports each discovered bot (`default` as `Hermes`,
named profiles title-cased) with validated `running` / `stopped` / `unknown`
status, `shared` / `standalone` transport (omitted when unverified), and
per-profile platform labels. Runtime JSON reads are regular-file, non-link,
containment-checked, and size-bounded; `fit_payload` measures escaped ASCII
bytes and drops per-bot platform details before truncating the bot list at
pathological sizes (recording a note).

## Quality

- `error` when the Hermes home cannot be found.
- `degraded` when the gateway is not running, the webapp is unreachable or not
  `ok`, or an enabled cron job is failing.
- `ok` otherwise. Disabled plugins are reported but are not a fault; the
  `hermes plugins list` call takes a few seconds, so the default interval is
  300s.
