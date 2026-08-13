# InfoHub API (OCI)

## systemd unit

Copy `infohub-api.service` to `/etc/systemd/system/infohub-api.service`.

```bash
sudo useradd --system --home /var/lib/infohub --shell /usr/sbin/nologin infohub || true
sudo mkdir -p /opt/infohub /var/lib/infohub
sudo cp bin/infohub-api /opt/infohub/
sudo cp -r web/dist /opt/infohub/web
sudo cp deploy/oci/env.example /etc/infohub.env
sudo chmod 600 /etc/infohub.env
# edit INFOHUB_ADMIN_TOKEN
sudo systemctl daemon-reload
sudo systemctl enable --now infohub-api
```

## Tailscale

1. Install Tailscale on the OCI VM: `curl -fsSL https://tailscale.com/install.sh | sh`
2. `sudo tailscale up --ssh`
3. Prefer serving only on the tailnet. Bind the API to the Tailscale IP or localhost behind Caddy/ts.net.
4. Suggested ACL tags: `tag:infohub-api`, `tag:infohub-agent`, `tag:infohub-kiosk`, `tag:infohub-admin`.

Example ACL snippet:

```json
{
  "tagOwners": {
    "tag:infohub-api": ["autogroup:admin"],
    "tag:infohub-agent": ["autogroup:admin"],
    "tag:infohub-kiosk": ["autogroup:admin"],
    "tag:infohub-admin": ["autogroup:admin"]
  },
  "acls": [
    {"action": "accept", "src": ["tag:infohub-agent"], "dst": ["tag:infohub-api:8080"]},
    {"action": "accept", "src": ["tag:infohub-kiosk", "tag:infohub-admin"], "dst": ["tag:infohub-api:8080"]}
  ]
}
```

## OCI security list / NSG

Do not expose port 8080 to the public internet for the MVP. Allow only Tailscale or a private VCN path. Keep SSH behind Tailscale or OCI Bastion.

## SQLite backup

```bash
sqlite3 /var/lib/infohub/infohub.db ".backup '/var/lib/infohub/backups/infohub-$(date +%F).db'"
```

Never copy the live DB file while the service is writing without using `.backup` or `VACUUM INTO`.
