# Kestrel InfoHub module

Read-only status of the local **NInfer + ChatGPT Desktop** stack on MT-Desktop. Loopback HTTP probes only (`/v1/models` on NInfer and the OpenAI-compatible shim). It does **not** start/stop the model, does **not** read ChatGPT session tokens, and does **not** copy `C:\Tools\ninfer\stack-tray.py`. Stdlib only.

## What it collects

- `ninfer_up` / `shim_up`: GET `models_url` / `shim_url` (2s timeout each); up when the JSON body has an `id` or `data` key.
- `model_id` + `profile`: first model id and `n_ctx` / `meta.n_ctx` / `max_model_len`, mapped to `64k` / `150k` / `262k` / `unknown`.
- `listen_addr` / `listen_class`: Windows `netstat -ano` (no window) — port 8080 listen classified as `loopback` (127.0.0.1 / ::1) or `leak`.
- `chatgpt_running`: Windows `tasklist` for `ChatGPT.exe` (false off-Windows).
- Profile/vision fallback from `ninfer_root\logs\ninfer-profile.json` and `ninfer-vision.json` when HTTP is down.
- `backend`: Codex backend from `codex_config` (`model_provider = "..."` or `# >>> CODEX_BACKEND ...` marker). Never logs file contents.
- Optional `gpu`: one `nvidia-smi` query (name, memory used/total/free, utilization, power, temperature); skipped if `nvidia-smi` is missing.

Quality: `degraded` if `listen_class == leak` or NInfer is up while the shim is down. `error` only if the collector itself fails. Model idle/down is normal.

## Install

1. Copy this directory to the agent modules path, e.g. `C:\ProgramData\InfoHub\modules\kestrel`.
2. Optional `config.json` (see `config.example.json`):

```json
{
  "ninfer_root": "C:\\Tools\\ninfer",
  "codex_config": "",
  "models_url": "http://127.0.0.1:8080/v1/models",
  "shim_url": "http://127.0.0.1:18080/v1/models"
}
```

Leave `codex_config` empty to default to `%USERPROFILE%\.codex\config.toml` (may be absent in a stripped agent environment). Env overrides: `INFOHUB_MODULE_NINFER_ROOT`, `INFOHUB_MODULE_CODEX_CONFIG`, `INFOHUB_MODULE_MODELS_URL`, `INFOHUB_MODULE_SHIM_URL`.

3. Restart the agent and enable **kestrel** for that host in Settings.
4. Redeploy the PWA.

## Dry-run

```powershell
echo '{"host_id":"dev","settings":{}}' | py -3 -u C:\ProgramData\InfoHub\modules\kestrel\run.py
```

## Tests

```bash
python3 run_test.py
```

No live HTTP in tests.
