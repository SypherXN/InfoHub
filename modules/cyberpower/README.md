# CyberPower UPS InfoHub module

This module is for a **USB (or serial) CyberPower UPS** attached to a Windows PC — for example a CP1500AVRLCD3. It does **not** use Ethernet.

That unit has USB HID plus a serial/DB9 port. The RJ45 jack on the back is **surge pass-through only**, not a management port and not PoE. There is no RMCARD to SNMP-poll.

Install the collector on the **PC that has the USB cable plugged into the UPS**. Keep **PowerPanel Personal** running. InfoHub:

1. Reads live status over **USB HID** (load %, watts, voltages, AC vs battery, Fully Charged).
2. Reads PowerPanel’s local `PPPE_Db.db` `DeviceLog` as a fallback / last-known log.

No SNMP, no cloud login, and no UPS Ethernet.

## Install on the Windows PC

1. Copy this directory to `C:\ProgramData\InfoHub\modules\cyberpower`.
2. `config.json`:

```json
{
  "source": "powerpanel",
  "stale_seconds": 90
}
```

PowerPanel’s database is found automatically at:

`C:\Program Files (x86)\CyberPower PowerPanel Personal\assets\PPPE_Db.db`

Override with `database_path` or `CYBERPOWER_DATABASE_PATH` if it lives elsewhere.

3. Enable **cyberpower** for that host in InfoHub Settings.

If the USB cable is unplugged, HID fails and `DeviceLog` stops updating — the module reports an error instead of a stale 100%.

## What it collects

Power source, output voltage, input/output condition, battery %, Fully Charged / charging / on battery, runtime, load %, watts, hardware status, battery pack voltage, rated VA/W, PowerPanel problem summary (outage / AVR), event log, and 24h sparklines for battery and output voltage.

## Dry-run

```bash
echo '{"settings":{"source":"powerpanel"}}' | python3 ./run.py
```

On Windows (PowerPanel + USB connected):

```powershell
echo '{"settings":{}}' | py -3 -u C:\ProgramData\InfoHub\modules\cyberpower\run.py
```

## Optional: RMCARD SNMP

Only if you later add a real Ethernet management card. Set `source` to `snmp` and `host` to the card’s IP. That is not how the USB/serial units work.
