# Linux agent install

```bash
sudo mkdir -p /opt/infohub /var/lib/infohub-agent /opt/infohub/modules
sudo cp bin/infohub-agent /opt/infohub/
sudo cp -r modules/fixture /opt/infohub/modules/   # optional demo module
sudo cp deploy/linux/agent.env.example /etc/infohub-agent.env
# set INFOHUB_API_URL and INFOHUB_ENROLLMENT_TOKEN
sudo cp deploy/linux/infohub-agent.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now infohub-agent
```

The unit runs as an unprivileged `infohub` user with CPU/memory limits.

For a per-user install without root:

```bash
./bin/infohub-agent -config ./agent-config.json -install-service
```
