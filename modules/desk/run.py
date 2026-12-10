#!/usr/bin/env python3
"""InfoHub module: read-only status of OpenCode, OpenChamber, Chrome Remote Desktop, and local NInfer.

Loopback HTTP and local process checks only. Does not start or stop anything. Stdlib only.
Session titles and message text are not read.
"""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
from typing import Any

from status import (
    build_snapshot,
    classify_listen,
    opencode_db_from_image,
    parse_listeners,
    parse_tasklist,
    session_query,
    session_table,
    utc_now,
)

HTTP_TIMEOUT = 2.0
UA = "InfoHub-desk/0.1"
CREATE_NO_WINDOW = 0x08000000


def load_local_config() -> dict[str, Any]:
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
    if not os.path.isfile(path):
        return {}
    with open(path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    return data if isinstance(data, dict) else {}


def merge_settings(stdin_obj: dict[str, Any]) -> dict[str, Any]:
    cfg: dict[str, Any] = {
        "models_url": os.environ.get("INFOHUB_MODULE_MODELS_URL") or "http://127.0.0.1:8080/v1/models",
        "expected_model": os.environ.get("INFOHUB_MODULE_EXPECTED_MODEL") or "qwen3.8-27b",
        "ninfer_port": os.environ.get("INFOHUB_MODULE_NINFER_PORT") or 8080,
        "opencode_db": os.environ.get("INFOHUB_MODULE_OPENCODE_DB") or "",
        "service_name": os.environ.get("INFOHUB_MODULE_CRD_SERVICE") or "chromoting",
    }
    cfg.update(load_local_config())
    settings = stdin_obj.get("settings") or {}
    if isinstance(settings, dict):
        cfg.update({key: value for key, value in settings.items() if key != "allow_openchamber_network_access" and value is not None and value != ""})
    cfg["models_url"] = str(cfg.get("models_url") or "http://127.0.0.1:8080/v1/models").strip()
    cfg["expected_model"] = str(cfg.get("expected_model") or "qwen3.8-27b").strip()
    cfg["opencode_db"] = str(cfg.get("opencode_db") or "").strip()
    cfg["service_name"] = str(cfg.get("service_name") or "chromoting").strip() or "chromoting"
    try:
        cfg["ninfer_port"] = int(cfg.get("ninfer_port") or 8080)
    except (TypeError, ValueError):
        cfg["ninfer_port"] = 8080
    return cfg


def run_cmd(args: list[str]) -> str | None:
    """Stdout of the command, or None when it could not run or failed without output.

    A non-zero exit with output (for example `sc query` on a missing service) still returns the text.
    """
    kwargs: dict[str, Any] = {
        "args": args,
        "capture_output": True,
        "text": True,
        "timeout": 10,
        "check": False,
    }
    if os.name == "nt":
        kwargs["creationflags"] = CREATE_NO_WINDOW
    try:
        proc = subprocess.run(**kwargs)
    except (OSError, subprocess.TimeoutExpired):
        return None
    out = proc.stdout or ""
    if proc.returncode != 0 and not out.strip():
        return None
    return out


def http_json(url: str, timeout: float = HTTP_TIMEOUT) -> Any | None:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(url, method="GET", headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        with opener.open(req, timeout=timeout) as resp:
            return json.loads(resp.read(200_000).decode("utf-8", errors="replace"))
    except (OSError, urllib.error.URLError, json.JSONDecodeError, TimeoutError, ValueError):
        return None


def image_path(pid: int) -> str | None:
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    kernel.QueryFullProcessImageNameW.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.OpenProcess(0x1000, False, pid)
    if not handle:
        return None
    try:
        size = wintypes.DWORD(32768)
        buf = ctypes.create_unicode_buffer(size.value)
        if not kernel.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return None
        return buf.value or None
    finally:
        kernel.CloseHandle(handle)


def read_sessions(path: str) -> list[dict[str, Any]] | None:
    if not path or not os.path.isfile(path):
        return None
    try:
        # query_only still follows the WAL. mode=ro can miss rows that are not checkpointed.
        con = sqlite3.connect(path, timeout=3)
        con.execute("PRAGMA query_only=ON")
    except sqlite3.Error:
        return None
    try:
        tables = [row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        table = session_table(tables)
        if not table:
            return None
        cols = [row[1] for row in con.execute(f"PRAGMA table_info({table})")]
        query = session_query(cols, table)
        if not query:
            return None
        names = [
            name
            for name in ("parent_id", "directory", "agent", "model", "time_updated", "time_archived", "time_idle")
            if name in set(cols)
        ]
        return [dict(zip(names, row)) for row in con.execute(query)]
    except sqlite3.Error:
        return None
    finally:
        con.close()


def binary_hint(payload: Any) -> str | None:
    if not isinstance(payload, dict):
        return None
    diag = payload.get("lastOpenCodeLaunchDiagnostics")
    if not isinstance(diag, dict):
        return None
    binary = diag.get("sourceBinary") or diag.get("binary")
    return binary if isinstance(binary, str) and binary.strip() else None


def probe_chamber(endpoints: list[tuple[str, int]]) -> Any | None:
    seen: set[tuple[str, int]] = set()
    for host, port in endpoints:
        target = host if classify_listen(host) == "loopback" else "127.0.0.1"
        key = (target, port)
        if key in seen:
            continue
        seen.add(key)
        if len(seen) > 4:
            break
        bracket = f"[{target}]" if ":" in target else target
        payload = http_json(f"http://{bracket}:{port}/health")
        if isinstance(payload, dict) and "status" in payload:
            return payload
    return None


def discover_db(cfg: dict[str, Any], pids: set[int], chamber_payload: Any) -> str:
    configured = str(cfg.get("opencode_db") or "").strip()
    if configured:
        return configured
    for pid in list(pids)[:4]:
        found = opencode_db_from_image(image_path(pid))
        if found:
            return found
    return opencode_db_from_image(binary_hint(chamber_payload)) or ""


def collect(cfg: dict[str, Any]) -> dict[str, Any]:
    probe_errors: list[str] = []
    netstat_text = run_cmd(["netstat", "-ano"])
    tasklist_text = run_cmd(["tasklist", "/fo", "csv", "/nh"])
    service_text = run_cmd(["sc", "query", str(cfg.get("service_name") or "chromoting")])
    for label, text in (("netstat", netstat_text), ("tasklist", tasklist_text), ("sc query", service_text)):
        if text is None:
            probe_errors.append(f"{label} probe failed")
    listeners = parse_listeners(netstat_text)
    processes = parse_tasklist(tasklist_text)
    service_text = service_text or ""
    oc_pids = {int(pid) for pid in processes.get("opencode.exe", [])}
    chamber_pids = {int(pid) for pid in processes.get("openchamber.exe", [])}
    ch_endpoints = [(host, port) for host, port, pid in listeners if pid in chamber_pids]
    chamber_payload = probe_chamber(ch_endpoints)
    db_path = discover_db(cfg, oc_pids, chamber_payload)
    sessions: list[dict[str, Any]] | None = None
    sessions_error = False
    if db_path and os.path.isfile(db_path):
        sessions = read_sessions(db_path)
        sessions_error = sessions is None and bool(oc_pids)
    elif oc_pids:
        sessions_error = True
    models_payload = http_json(str(cfg["models_url"]))
    facts = {
        "fetched_at": utc_now(),
        "now_ms": int(time.time() * 1000),
        "listeners": listeners,
        "processes": processes,
        "service_text": service_text,
        "models_http": models_payload is not None,
        "models_payload": models_payload,
        "chamber_probed": bool(ch_endpoints),
        "chamber_payload": chamber_payload,
        "sessions": sessions,
        "sessions_error": sessions_error,
        "probe_errors": probe_errors,
    }
    return build_snapshot(cfg, facts)


def main() -> int:
    raw = sys.stdin.read().strip() or "{}"
    try:
        stdin_obj = json.loads(raw)
    except json.JSONDecodeError:
        print(json.dumps({"quality": "error", "error": "invalid stdin json", "data": {}}))
        return 0
    cfg = merge_settings(stdin_obj if isinstance(stdin_obj, dict) else {})
    try:
        result = collect(cfg)
        out: dict[str, Any] = {"quality": result["quality"], "data": result["data"]}
        if result["problems"]:
            out["error"] = "; ".join(result["problems"][:5])
        print(json.dumps(out))
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"quality": "error", "error": str(exc)[:300], "data": {"fetched_at": utc_now()}}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
