# AI Usage module

Read-only. Shows usage windows (rolling/weekly/monthly/5h/7d) and credit balances for every
provider the OpenCode usage plugin tracks (OpenCode Go and Zen, Codex, Cursor, Claude, Antigravity).

It reads the plugin's local `opencode-usage.json`. It makes no network calls and holds no credentials.

- File: found under `C:\Users\*\.config\opencode\opencode-usage.json` (the agent runs as SYSTEM, so it
  scans rather than using a home directory). Override with `usage_file` in `config.json` (gitignored).
- Quality: `degraded` if the file has not been updated for `stale_seconds` (default 3600; the plugin
  only refreshes while OpenCode runs) or a provider reports an error or is signed out; `error` if the
  file is missing.
- Tests: `python -m unittest run_test.py`
- UI: `web/src/module-pages/AiUsagePage.tsx` (`ui_page_id: aiusage`)
