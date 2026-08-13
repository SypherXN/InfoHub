# CyberPower UPS InfoHub module

Polls a CyberPower UPS **Ethernet / RMCARD** over SNMP from a LAN host (e.g. your home server). The InfoHub agent pushes the snapshot to the InfoHub API.

USB/PowerPanel is **not** required for this module.

## Prerequisites on the UPS card

1. Plug the UPS Ethernet into your LAN and give it a DHCP reservation or static IP.
2. Open the card web UI (`http://<ups-ip>/`) — defaults are often `cyber` / `cyber`.
3. Enable **SNMPv1 or SNMPv2c**, set a read community (e.g. `public` or a private string), and allow your home server IP.

## Install on the home server

1. Copy this directory to the agent modules path.
2. Copy `config.example.json` → `config.json`:

```json
{
  "host": "192.168.1.50",
  "port": 161,
  "community": "public",
  "snmp_version": "2c"
}
```

Or env vars (passed through by the agent):

- `CYBERPOWER_HOST` / `UPS_HOST`
- `CYBERPOWER_COMMUNITY` / `UPS_COMMUNITY`
- `CYBERPOWER_PORT`, `CYBERPOWER_SNMP_VERSION`

3. Enable **cyberpower** for that host in InfoHub Settings and redeploy the PWA.

## What it collects

Battery %, runtime, on-line / on-battery, load %, watts, input/output voltage, temperature (if present), model/serial.

Uses CPS-MIB enterprise OIDs (`1.3.6.1.4.1.3808…`) via a stdlib SNMPv1/v2c client.

## Dry-run

```bash
echo '{"host_id":"homeserver","settings":{"host":"192.168.1.50","community":"public"}}' | ./run.py
```
