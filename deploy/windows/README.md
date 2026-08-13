# Windows agent install

1. Build: `GOOS=windows GOARCH=amd64 go build -o bin/infohub-agent.exe ./cmd/infohub-agent`
2. Copy `infohub-agent.exe` to `C:\Program Files\InfoHub\`
3. Create `C:\ProgramData\InfoHub\config.json`:

```json
{
  "api_url": "http://infohub:8080/api/v1",
  "data_dir": "C:\\\\ProgramData\\\\InfoHub\\\\agent",
  "modules_dir": "C:\\\\ProgramData\\\\InfoHub\\\\modules",
  "interval_seconds": 30,
  "enrollment_token": "enroll_..."
}
```

4. From an elevated PowerShell:

```powershell
& "C:\Program Files\InfoHub\infohub-agent.exe" -config "C:\ProgramData\InfoHub\config.json" -install-service
```

5. Or manually:

```powershell
sc.exe create infohub-agent binPath= "\"C:\Program Files\InfoHub\infohub-agent.exe\" -config \"C:\ProgramData\InfoHub\config.json\"" start= auto
sc.exe start infohub-agent
```

Uninstall: `infohub-agent.exe -uninstall-service`
