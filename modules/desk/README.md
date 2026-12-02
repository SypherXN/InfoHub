# Desk InfoHub module

Read-only status of OpenCode, OpenChamber, Chrome Remote Desktop, and local NInfer on the Windows PC. It does not start or stop any of them.

## What it collects

- OpenCode: `opencode.exe` and its listening ports (`loopback` or `leak`). If the local session database can be opened, counts open root sessions from `session_v2` (or legacy `session`) and the newest active project, provider, and model. Session titles and message text are not read. Reviewer directories are skipped.
- OpenChamber: `OpenChamber.exe`, listen class, and loopback `GET /health` (version, runtime, whether its OpenCode server is ready).
- Chrome Remote Desktop: the `chromoting` service plus `remoting_host.exe`.
- NInfer: `GET models_url` (default `http://127.0.0.1:8080/v1/models`) and whether the catalog contains `expected_model` (default `qwen3.8-27b`). Context length maps to `64k`, `150k`, `262k`, or `unknown`.

Quality is `degraded` for an off-box listener, NInfer answering without the expected model, OpenChamber running with a failed health check, or an unreadable OpenCode database while OpenCode is running. A service simply being stopped is normal and stays `ok`.

To accept an OpenChamber listener off loopback, set `"allow_openchamber_network_access": true` in the host's local `config.json`. Only the literal boolean `true` opts in; the default is false, and remote module settings cannot override it. This suppresses only that collector warning, retains the actual listener classification, and does not change network access or permissions.

## Install

1. Copy this directory to `C:\ProgramData\InfoHub\modules\desk`. The agent picks up new module directories within about a minute.
2. Optional `config.json` (gitignored; see `config.example.json`). Leave `opencode_db` empty to derive it from the running `opencode.exe` path. The agent environment does not include the user profile.
3. Enable **desk** for MT-Desktop in Settings. The API will not enable a module the agent has not reported.
4. Redeploy the PWA. The page is a host inner tab named Desk.

## Dry-run

```powershell
echo '{"host_id":"dev","settings":{}}' | python -u modules\desk\run.py
```
