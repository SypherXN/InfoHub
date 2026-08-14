# Requires elevation. Copies the agent, enrolls via existing config.json, and installs sensors.
# Usage (from a built tree on the target PC):
#   powershell -ExecutionPolicy Bypass -File deploy\windows\install-agent.ps1

#Requires -RunAsAdministrator
$ErrorActionPreference = 'Stop'

$Root = 'C:\ProgramData\InfoHub'
$AgentExe = Join-Path $Root 'infohub-agent.exe'
$Config = Join-Path $Root 'config.json'
$TaskName = 'InfoHub Agent'
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path

New-Item -ItemType Directory -Force -Path $Root, (Join-Path $Root 'agent'), (Join-Path $Root 'modules') | Out-Null

$src = @(
    (Join-Path $Here '..\..\bin\infohub-agent.exe'),
    (Join-Path $Here '..\..\bin\release\infohub-agent-windows-amd64.exe'),
    (Join-Path $Root 'infohub-agent.exe.new')
) | Where-Object { Test-Path $_ } | Select-Object -First 1

if ($src) {
    if (Test-Path $AgentExe) {
        Get-Process -Name infohub-agent -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
        Start-Sleep -Seconds 1
        Copy-Item $src $AgentExe -Force
    } else {
        Copy-Item $src $AgentExe -Force
    }
}

if (-not (Test-Path $Config)) {
    throw "Missing $Config — write api_url / enrollment_token first (see deploy/windows/README.md)"
}

$tr = "`"$AgentExe`" -config `"$Config`""
schtasks.exe /Create /TN $TaskName /TR $tr /SC ONSTART /DELAY 0001:00 /RU SYSTEM /RL HIGHEST /F | Out-Null
schtasks.exe /Run /TN $TaskName | Out-Null

& (Join-Path $Here 'install-sensors.ps1')
