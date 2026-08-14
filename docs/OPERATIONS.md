# Operations

## Health

- `GET /api/v1/healthz` – process up
- `GET /api/v1/readyz` – SQLite reachable

## Credential rotation

1. Create a new enrollment token (`POST /api/v1/admin/enrollment-tokens`), or approve a kiosk pairing code (`POST /api/v1/admin/enroll-requests/approve`).
2. Enroll the replacement device/agent.
3. Revoke the old device: `POST /api/v1/admin/devices/{deviceId}/revoke`.
4. Rotate `INFOHUB_ADMIN_TOKEN` by updating the environment file and restarting the API (bootstrap hash is updated on start).

## Backups

The API writes a SQLite snapshot into `$INFOHUB_DATA_DIR/backups/infohub-YYYY-MM-DD.db` on startup and once a day, then deletes dated copies older than 7 days. Status is on the dashboard (`backup`) and Settings. Attention warns if a copy is missing or older than 36 hours.

Manual snapshot if you need one outside that cycle:

```bash
sqlite3 "$INFOHUB_DATA_DIR/infohub.db" ".backup '$INFOHUB_DATA_DIR/backups/infohub-$(date -u +%F).db'"
```

Test restore on a scratch host periodically.

## Retention

Default retention is 7 days of `metric_samples`. Latest values are kept indefinitely. Adjust via config / future flags.

## Stale hosts

Hosts not seen within `stale_after_seconds` (default 120) are marked stale in the dashboard.
