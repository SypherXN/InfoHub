# Requires elevation. Installs PawnIO + LibreHardwareMonitor for InfoHub CPU temps,
# starts it hidden, and registers a boot scheduled task.
# Usage: powershell -ExecutionPolicy Bypass -File deploy\windows\install-sensors.ps1

#Requires -RunAsAdministrator
$ErrorActionPreference = 'Stop'

$Root = 'C:\ProgramData\InfoHub'
$LhmDir = Join-Path $Root 'LibreHardwareMonitor'
$Port = 18085
$TaskName = 'InfoHub Sensors'
$HwinfoTaskName = 'InfoHub HWiNFO Sensors'
$StartScript = Join-Path $Root 'start-sensors.ps1'
$Log = Join-Path $Root 'install-sensors.log'

$LhmUrl = 'https://github.com/LibreHardwareMonitor/LibreHardwareMonitor/releases/download/v0.9.6/LibreHardwareMonitor.zip'
$LhmSha = '086d9f1b5a99e643edc2cfaaac16051685b551e4c5ac0b32a57c58c0e529c001'
$PawnUrl = 'https://github.com/namazso/PawnIO.Setup/releases/download/2.2.0/PawnIO_setup.exe'
$PawnSha = '1f519a22e47187f70a1379a48ca604981c4fcf694f4e65b734aaa74a9fba3032'

function Log([string]$m) {
    $line = '{0} {1}' -f (Get-Date -Format o), $m
    Add-Content -Path $Log -Value $line -Encoding utf8
    Write-Host $line
}

function Download-Verified([string]$Url, [string]$Dest, [string]$ExpectedSha) {
    Log "download $Url"
    Invoke-WebRequest -Uri $Url -OutFile $Dest -UseBasicParsing -UserAgent 'InfoHub-sensor-install'
    $hash = (Get-FileHash -Path $Dest -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($hash -ne $ExpectedSha.ToLowerInvariant()) {
        throw "checksum mismatch for $Dest (got $hash)"
    }
}

New-Item -ItemType Directory -Force -Path $Root, $LhmDir | Out-Null
if (-not (Test-Path $Log)) { New-Item -ItemType File -Path $Log | Out-Null }
Log 'begin sensor install'

$tmp = Join-Path $env:TEMP 'infohub-sensors'
New-Item -ItemType Directory -Force -Path $tmp | Out-Null

$pawnInstalled = (Test-Path 'C:\Program Files\PawnIO') -or (Get-Service -Name 'PawnIO' -ErrorAction SilentlyContinue)
if (-not $pawnInstalled) {
    $pawnExe = Join-Path $tmp 'PawnIO_setup.exe'
    Download-Verified $PawnUrl $pawnExe $PawnSha
    Log 'install PawnIO silently'
    $p = Start-Process -FilePath $pawnExe -ArgumentList '-install', '-silent' -Wait -PassThru
    Log "PawnIO exit=$($p.ExitCode)"
    if ($p.ExitCode -ne 0 -and $p.ExitCode -ne 3010) {
        throw "PawnIO installer failed with $($p.ExitCode)"
    }
    if ($p.ExitCode -eq 3010) {
        Log 'PawnIO requested a reboot; continuing, CPU temps may need a restart'
    }
} else {
    Log 'PawnIO already installed'
}

$lhmExe = Join-Path $LhmDir 'LibreHardwareMonitor.exe'
if (-not (Test-Path $lhmExe)) {
    $zip = Join-Path $tmp 'LibreHardwareMonitor.zip'
    Download-Verified $LhmUrl $zip $LhmSha
    Log 'extract LibreHardwareMonitor'
    Expand-Archive -Path $zip -DestinationPath $LhmDir -Force
    if (-not (Test-Path $lhmExe)) {
        $found = Get-ChildItem -Path $LhmDir -Filter 'LibreHardwareMonitor.exe' -Recurse | Select-Object -First 1
        if ($found) { $lhmExe = $found.FullName }
    }
}
if (-not (Test-Path $lhmExe)) { throw 'LibreHardwareMonitor.exe missing after extract' }
$LhmDir = Split-Path -Parent $lhmExe
Log "lhm exe=$lhmExe"

$config = Join-Path $LhmDir 'LibreHardwareMonitor.config'
@"
<?xml version="1.0" encoding="utf-8"?>
<configuration>
  <appSettings>
    <add key="startMinMenuItem" value="true" />
    <add key="minTrayMenuItem" value="true" />
    <add key="minCloseMenuItem" value="true" />
    <add key="runWebServerMenuItem" value="true" />
    <add key="listenerIp" value="127.0.0.1" />
    <add key="listenerPort" value="18085" />
    <add key="authenticationEnabled" value="false" />
  </appSettings>
</configuration>
"@ | Set-Content -Path $config -Encoding UTF8
Log "wrote $config"

$lhmExeEsc = $lhmExe.Replace("'", "''")
@"
`$ErrorActionPreference = 'Stop'
`$exe = '$lhmExeEsc'
`$dir = Split-Path -Parent `$exe
if (Get-Process -Name LibreHardwareMonitor -ErrorAction SilentlyContinue) { exit 0 }
Start-Process -FilePath `$exe -WorkingDirectory `$dir -WindowStyle Hidden
"@ | Set-Content -Path $StartScript -Encoding UTF8
Log "wrote $StartScript"

try {
    netsh http add urlacl url="http://127.0.0.1:$Port/" user="NT AUTHORITY\SYSTEM" | Out-Null
} catch {}
try {
    netsh http add urlacl url="http://+:$Port/" user="NT AUTHORITY\SYSTEM" | Out-Null
} catch {}

Get-NetFirewallRule -DisplayName 'InfoHub LHM sensors' -ErrorAction SilentlyContinue | Remove-NetFirewallRule
New-NetFirewallRule -DisplayName 'InfoHub LHM sensors' -Direction Inbound -Action Block -Protocol TCP -LocalPort $Port -Profile Any | Out-Null
Log "blocked inbound TCP $Port (loopback still works)"

Get-Process -Name LibreHardwareMonitor -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Seconds 1

schtasks.exe /Delete /TN $HwinfoTaskName /F 2>$null | Out-Null

$tr = "powershell.exe -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$StartScript`""
schtasks.exe /Create /TN $TaskName /TR $tr /SC ONSTART /DELAY 0000:30 /RU SYSTEM /RL HIGHEST /F | Out-Null
Log "scheduled task $TaskName (ONSTART +30s, SYSTEM)"

schtasks.exe /Run /TN $TaskName | Out-Null
$ok = $false
for ($i = 0; $i -lt 20; $i++) {
    Start-Sleep -Seconds 1
    try {
        $r = Invoke-WebRequest -Uri "http://127.0.0.1:$Port/data.json" -UseBasicParsing -TimeoutSec 2
        if ($r.StatusCode -eq 200 -and $r.Content -match 'Temperature') {
            $ok = $true
            break
        }
    } catch {}
}
if ($ok) {
    Log 'LibreHardwareMonitor HTTP sensors are up'
} else {
    Log 'warning: data.json not ready yet; a reboot may be required after PawnIO install'
}

Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
Log 'done'
