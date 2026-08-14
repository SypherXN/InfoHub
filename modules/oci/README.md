# OCI Free Tier InfoHub module

Default mode is **local / approximate**: each OCI VM reads instance metadata (IMDS) plus on-box CPU/RAM/disk/network samples. Enable it on **every OCI host** (rusttools-a1 and homebot). The core **OCI** tab merges those snapshots.

This does **not** call Oracle APIs, so it cannot see month-to-date cost, volume backups, or instances that are not running an agent. The $1 OCI budget alert is still the spend guard. PAYG is still what turns reclaim off.

Optional later: `auth: instance_principal` or an API key (see below) for real Usage/Monitoring data.

## Install (local mode)

1. Copy this directory to the agent modules path, e.g. `/opt/infohub/modules/oci`.
2. `chmod 755 run run.py`. No SDK/venv required.
3. Optional `config.json`:

```json
{
  "auth": "local",
  "home_region": "us-sanjose-1",
  "payg": true
}
```

4. Restart the agent and enable **oci** for that host in Settings.
5. Redeploy the PWA.

Idle-reclaim uses a 7-day rolling p95 of local samples (`oci-state.json`). With less than 24h of samples, risk stays `unknown` (not enough data).

## Dry-run

```bash
echo '{"host_id":"dev","settings":{}}' | ./run
```

## Optional: real OCI APIs

Needs a dynamic group + read policy, or an API key. Then set `"auth": "instance_principal"` (or `api_key` fields) and `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`.
