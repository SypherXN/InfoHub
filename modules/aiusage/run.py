#!/usr/bin/env python3
"""InfoHub module: AI provider usage, read from the OpenCode usage plugin's JSON file.

Reads only a local file (opencode-usage.json). No network, no credentials. Stdlib only.
The agent runs as SYSTEM, so the file is discovered under C:\\Users\\*\\.config\\opencode
unless `usage_file` is configured.
"""

from __future__ import annotations

import glob
import json
import os
import sys
import time
from datetime import datetime, timezone
from typing import Any

FILE_NAME = "opencode-usage.json"
DEFAULT_STALE_SECONDS = 3600
LABELS = {
    "go": "OpenCode Go",
    "zen": "OpenCode Zen",
    "codex": "Codex",
    "cursor": "Cursor",
    "claude-agent": "Claude",
    "antigravity": "Antigravity",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_local_config() -> dict[str, Any]:
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
    if not os.path.isfile(path):
        return {}
    with open(path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    return data if isinstance(data, dict) else {}


def merge_settings(stdin_obj: dict[str, Any]) -> dict[str, Any]:
    cfg: dict[str, Any] = {
        "usage_file": os.environ.get("INFOHUB_MODULE_USAGE_FILE") or "",
        "stale_seconds": DEFAULT_STALE_SECONDS,
    }
    cfg.update(load_local_config())
    settings = stdin_obj.get("settings") or {}
    if isinstance(settings, dict):
        cfg.update({k: v for k, v in settings.items() if v is not None and v != ""})
    cfg["usage_file"] = str(cfg.get("usage_file") or "").strip()
    try:
        cfg["stale_seconds"] = max(60, int(cfg.get("stale_seconds") or DEFAULT_STALE_SECONDS))
    except (TypeError, ValueError):
        cfg["stale_seconds"] = DEFAULT_STALE_SECONDS
    return cfg


def candidate_paths(configured: str) -> list[str]:
    if configured:
        return [configured]
    found: list[str] = []
    for var in ("USERPROFILE", "HOME"):
        base = os.environ.get(var)
        if base:
            found.append(os.path.join(base, ".config", "opencode", FILE_NAME))
    drive = os.environ.get("SystemDrive") or "C:"
    found.extend(glob.glob(os.path.join(drive + os.sep, "Users", "*", ".config", "opencode", FILE_NAME)))
    seen: set[str] = set()
    return [p for p in found if not (p in seen or seen.add(p))]


def find_file(configured: str) -> str | None:
    existing = [p for p in candidate_paths(configured) if os.path.isfile(p)]
    if not existing:
        return None
    return max(existing, key=lambda p: os.path.getmtime(p))


def number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return round(float(value), 2)


def normalize_window(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict) or not raw.get("name"):
        return None
    out: dict[str, Any] = {
        "name": str(raw["name"])[:40],
        "used_percent": number(raw.get("usedPercent")),
        "state": str(raw.get("state") or "ok")[:20],
        "resets_at": raw.get("resetsAt") if isinstance(raw.get("resetsAt"), str) else None,
    }
    balance = number(raw.get("balanceUSD"))
    if balance is not None:
        out["balance_usd"] = balance
    return out


def normalize_provider(pid: str, raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    windows = [w for w in (normalize_window(x) for x in raw.get("windows") or []) if w]
    error = raw.get("error")
    return {
        "id": pid,
        "label": LABELS.get(pid, pid),
        "authenticated": bool(raw.get("authenticated")),
        "availability": str(raw.get("availability") or "")[:20] or None,
        "plan": raw.get("plan") if isinstance(raw.get("plan"), str) else None,
        "stale": bool(raw.get("stale")),
        "error": str(error)[:120] if error else None,
        "checked_at": raw.get("checkedAt") if isinstance(raw.get("checkedAt"), str) else None,
        "windows": windows[:8],
    }


def collect(cfg: dict[str, Any]) -> dict[str, Any]:
    path = find_file(cfg["usage_file"])
    if not path:
        return {"quality": "error", "error": "opencode-usage.json not found", "data": {"fetched_at": utc_now()}}
    with open(path, "r", encoding="utf-8") as handle:
        payload = json.load(handle)
    sources = payload.get("sources") if isinstance(payload, dict) else None
    if not isinstance(sources, dict):
        return {"quality": "error", "error": "usage file has no sources", "data": {"fetched_at": utc_now()}}
    age = max(0, int(time.time() - os.path.getmtime(path)))
    providers = [p for p in (normalize_provider(k, v) for k, v in sources.items()) if p]
    problems: list[str] = []
    if age > cfg["stale_seconds"]:
        problems.append(f"usage file not updated for {age // 60} min (is OpenCode running?)")
    for p in providers:
        if p["error"]:
            problems.append(f"{p['label']}: {p['error']}")
        elif not p["authenticated"]:
            problems.append(f"{p['label']}: not signed in")
    result: dict[str, Any] = {
        "quality": "degraded" if problems else "ok",
        "data": {
            "fetched_at": utc_now(),
            "updated_at": payload.get("updatedAt") if isinstance(payload.get("updatedAt"), str) else None,
            "file_age_seconds": age,
            "providers": providers,
        },
    }
    if problems:
        result["error"] = "; ".join(problems[:4])
    return result


def main() -> int:
    raw = sys.stdin.read().strip() or "{}"
    try:
        stdin_obj = json.loads(raw)
    except json.JSONDecodeError:
        print(json.dumps({"quality": "error", "error": "invalid stdin json", "data": {}}))
        return 0
    try:
        cfg = merge_settings(stdin_obj if isinstance(stdin_obj, dict) else {})
        print(json.dumps(collect(cfg)))
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"quality": "error", "error": str(exc)[:300], "data": {"fetched_at": utc_now()}}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
