# Windows agent install

Build from the repo (Linux or Windows):

```bash
GOOS=windows GOARCH=amd64 go build -o bin/infohub-agent.exe ./cmd/infohub-agent
```

Copy `bin/infohub-agent.exe` and `deploy/windows/` onto the PC. Create `C:\ProgramData\InfoHub\config.json`:

```json
{
  "api_url": "http://infohub.example:8080/api/v1",
  "data_dir": "C:\\ProgramData\\InfoHub\\agent",
  "modules_dir": "C:\\ProgramData\\InfoHub\\modules",
  "interval_seconds": 30,
  "hostname_override": "My-PC",
  "enrollment_token": "enroll_..."
}
```

From an **elevated** PowerShell in the copied `deploy/windows` folder:

```powershell
powershell -ExecutionPolicy Bypass -File .\install-agent.ps1
```

That does three things:

1. Installs the agent as scheduled task **InfoHub Agent** (SYSTEM, 1 minute after boot).
2. Silently installs **PawnIO** (kernel helper LibreHardwareMonitor needs for CPU die temp).
3. Installs **LibreHardwareMonitor** under `C:\ProgramData\InfoHub\LibreHardwareMonitor`, starts it **hidden**, HTTP sensors on `127.0.0.1:18085` only, and registers **InfoHub Sensors** to start 30 seconds after boot.

No HWiNFO window. The agent reads `http://127.0.0.1:18085/data.json` for CPU temperature.

Sensors-only (agent already installed):

```powershell
powershell -ExecutionPolicy Bypass -File .\install-sensors.ps1
```

If PawnIO’s installer returns 3010, reboot once so the driver loads.

Uninstall agent: `infohub-agent.exe -uninstall-service` (or `schtasks /Delete /TN "InfoHub Agent" /F`).  
Uninstall sensors: `schtasks /Delete /TN "InfoHub Sensors" /F`, then stop `LibreHardwareMonitor`.
