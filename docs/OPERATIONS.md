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

The API writes a SQLite snapshot into `$INFOHUB_DATA_DIR/backups/infohub-YYYY-MM-DD.db` on startup and once a day, then deletes dated copies older than 7 days. If `$INFOHUB_DATA_DIR/site.json` exists, a copy is written as `site-YYYY-MM-DD.json` in the same folder. Status is on the dashboard (`backup`) and Settings. Attention warns if a copy is missing or older than 36 hours.

Manual snapshot if you need one outside that cycle:

```bash
sqlite3 "$INFOHUB_DATA_DIR/infohub.db" ".backup '$INFOHUB_DATA_DIR/backups/infohub-$(date -u +%F).db'"
```

Test restore on a scratch host periodically.

## Restore from backup

Daily backups are written to `/var/lib/infohub/backups` as `infohub-YYYY-MM-DD.db` (`VACUUM INTO`, 7 retained) and `site-YYYY-MM-DD.json` (data dir `/var/lib/infohub`, service unit `infohub-api.service`, service user `infohub:infohub`, env file `/etc/infohub.env`).

1. Stop the API service:

```bash
sudo systemctl stop infohub-api.service
```

2. Move the current database aside and remove any stale WAL/SHM files:

```bash
sudo mv /var/lib/infohub/infohub.db /var/lib/infohub/infohub.db.bak
sudo rm -f /var/lib/infohub/infohub.db-wal /var/lib/infohub/infohub.db-shm
```

3. Copy the chosen backup files into `/var/lib/infohub` (replace `YYYY-MM-DD` with the target date; skip `site.json` if no `site-YYYY-MM-DD.json` exists):

```bash
sudo cp /var/lib/infohub/backups/infohub-YYYY-MM-DD.db /var/lib/infohub/infohub.db
sudo cp /var/lib/infohub/backups/site-YYYY-MM-DD.json /var/lib/infohub/site.json
```

4. Check SQLite integrity (`sqlite3` CLI is not installed on the host):

```bash
sudo python3 -m sqlite3 /var/lib/infohub/infohub.db "PRAGMA integrity_check;"
```

5. Set ownership and permissions:

```bash
sudo chown infohub:infohub /var/lib/infohub/infohub.db /var/lib/infohub/site.json
sudo chmod 0600 /var/lib/infohub/infohub.db /var/lib/infohub/site.json
```

6. Start the API service and verify `/api/v1/readyz` and logs:

```bash
sudo systemctl start infohub-api.service
curl -fsS http://127.0.0.1:8080/api/v1/readyz
sudo journalctl -u infohub-api.service -n 50 --no-pager
```

Agents and kiosks enrolled before the backup date keep working without re-enrolling (their credential hashes live in `infohub.db`). Re-enroll any device enrolled or rotated after the backup date, and re-revoke any device revoked after it.

## Site personal data

Home/work coordinates and labels are **not** in git. They live in a JSON file on the API host (default `$INFOHUB_DATA_DIR/site.json`). The SQLite `app_settings.site_config_path` row stores that path (blank means the default). Edit the file from **Settings → Home & work**, or copy [`site.example.json`](../site.example.json) into place:

```bash
sudo install -m 600 -o infohub -g infohub site.example.json /var/lib/infohub/site.json
# then replace the example coordinates with yours
```

The API merges `home` / `work` into weather and commute module settings when agents pull config. Host-local `modules/*/config.json` remains an override for machine secrets (AMP password, local SQLite paths). The kiosk dashboard does not receive those coordinates.

## Retention

Default retention is 7 days of `metric_samples`. Latest values are kept indefinitely. Adjust via config / future flags.

## Stale hosts

Hosts not seen within `stale_after_seconds` (default 120) are marked stale in the dashboard.
