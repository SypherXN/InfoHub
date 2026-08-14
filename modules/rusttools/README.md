# RustTools InfoHub module

Reads the local [RustTools](https://github.com/SypherXN/RustTools) SQLite database and reports server/inventory status. **No RustTools API key.** The InfoHub agent pushes results to the InfoHub API.

## Install

1. Copy this directory to the agent modules path on the RustTools host.
2. Copy `config.example.json` → `config.json`:

```json
{
  "database_path": "/path/to/RustTools/data/rusttools.db"
}
```

Or set `RUSTTOOLS_DATABASE_PATH` / `DATABASE_URL` (`file:./data/rusttools.db`). Common paths are auto-detected when unset.

3. Ensure the agent user can read the DB (and volume mount path in Docker).
4. Enable **rusttools** for that host in InfoHub Settings.

## What it collects

Active server, FCM credentials (name, registered, 90-day expiry), recent smart alarm triggers, team join/leave/death log, persisted world-event last-seen times, and device counts.

Live Rust+ websocket state (connected team roster, in-game time, deep sea, currently-on-map cargo) is **not** stored in SQLite. Alarm `lastTriggeredAt` and team logs are durable and do show up here.

## Dry-run

```bash
echo '{"host_id":"dev","settings":{"database_path":"/path/to/rusttools.db"}}' | ./run.py
```
