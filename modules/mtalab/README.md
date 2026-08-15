# MTA Lab InfoHub module

Reads the local [MTA-Lab](https://github.com/SypherXN/MTA-Lab) SQLite database and reports a tablet snapshot. **No MTA API key.** The InfoHub agent pushes results to the InfoHub API.

## Install

1. Copy this directory to the agent modules path on the MTA-Lab host.
2. Copy `config.example.json` → `config.json`:

```json
{
  "database_path": "/home/opc/MTA-Lab/api/data/mta_lab.db",
  "stale_source_hours": 24
}
```

Or set `MTALAB_DATABASE_PATH` / `MTA_DATABASE_PATH` (passed through by the agent). If unset, common paths are auto-detected.

3. Ensure the agent user can **read** the DB file (and `-wal`/`-shm` if present).
4. Enable **mtalab** for that host in InfoHub Settings.

## What it collects

All active simulation lanes (equity, options-research, and the 0DTE/1DTE experiments), marked equity (stocks + option lots), holdings, reserved CSP cash, total/daily return vs buy-and-hold SPY using the same first-snapshot → last-run window as MTA Lab's lane compare report, equity curves, run totals, open alerts, freshness, and a simple intervention heuristic — all via read-only SQLite. Starting cash can differ across lanes; compare Lane % and vs SPY, not dollar P&L.

## Dry-run

```bash
echo '{"host_id":"dev","settings":{"database_path":"/path/to/mta_lab.db"}}' | ./run.py
```
