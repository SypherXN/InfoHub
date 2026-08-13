#!/usr/bin/env python3
"""InfoHub latency module: TCP/HTTP probe timings to configured targets."""

from __future__ import annotations

import json
import os
import socket
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def load_local_config() -> dict[str, Any]:
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
    if not os.path.isfile(path):
        return {}
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data if isinstance(data, dict) else {}


DEFAULT_TARGETS = [
    {"name": "Cloudflare DNS", "type": "tcp", "host": "1.1.1.1", "port": 443},
    {"name": "Google DNS", "type": "tcp", "host": "8.8.8.8", "port": 53},
    {"name": "Cloudflare", "type": "http", "url": "https://www.cloudflare.com/cdn-cgi/trace"},
]


def merge_settings(stdin_obj: dict[str, Any]) -> dict[str, Any]:
    cfg: dict[str, Any] = {
        "targets": DEFAULT_TARGETS,
        "timeout_seconds": float(os.environ.get("LATENCY_TIMEOUT") or 3),
    }
    # LATENCY_TARGETS as JSON array string
    env_targets = os.environ.get("LATENCY_TARGETS")
    if env_targets:
        try:
            parsed = json.loads(env_targets)
            if isinstance(parsed, list):
                cfg["targets"] = parsed
        except json.JSONDecodeError:
            pass
    cfg.update(load_local_config())
    settings = stdin_obj.get("settings") or {}
    if isinstance(settings, dict):
        cfg.update({k: v for k, v in settings.items() if v is not None and v != ""})
    try:
        cfg["timeout_seconds"] = float(cfg.get("timeout_seconds") or 3)
    except (TypeError, ValueError):
        cfg["timeout_seconds"] = 3.0
    if not isinstance(cfg.get("targets"), list) or not cfg["targets"]:
        cfg["targets"] = DEFAULT_TARGETS
    return cfg


def probe_tcp(host: str, port: int, timeout: float) -> dict[str, Any]:
    start = time.perf_counter()
    try:
        with socket.create_connection((host, port), timeout=timeout):
            ms = (time.perf_counter() - start) * 1000
        return {"ok": True, "latency_ms": round(ms, 1)}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": str(e), "latency_ms": None}


def probe_http(url: str, timeout: float) -> dict[str, Any]:
    start = time.perf_counter()
    try:
        req = urllib.request.Request(url, method="GET", headers={"User-Agent": "InfoHub-latency/0.1"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            resp.read(256)
            ms = (time.perf_counter() - start) * 1000
            return {"ok": True, "latency_ms": round(ms, 1), "status_code": getattr(resp, "status", None)}
    except urllib.error.HTTPError as e:
        ms = (time.perf_counter() - start) * 1000
        return {"ok": True, "latency_ms": round(ms, 1), "status_code": e.code}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": str(e), "latency_ms": None}


def main() -> int:
    raw = sys.stdin.read().strip() or "{}"
    try:
        stdin_obj = json.loads(raw)
    except json.JSONDecodeError:
        print(json.dumps({"quality": "error", "error": "invalid stdin json", "data": {}}))
        return 0

    cfg = merge_settings(stdin_obj if isinstance(stdin_obj, dict) else {})
    timeout = float(cfg["timeout_seconds"])
    results: list[dict[str, Any]] = []
    for t in cfg["targets"][:12]:
        if not isinstance(t, dict):
            continue
        name = str(t.get("name") or t.get("host") or t.get("url") or "target")
        typ = str(t.get("type") or ("http" if t.get("url") else "tcp")).lower()
        entry: dict[str, Any] = {"name": name, "type": typ}
        if typ == "http":
            url = str(t.get("url") or "")
            entry["target"] = url
            entry.update(probe_http(url, timeout))
        else:
            host = str(t.get("host") or "")
            port = int(t.get("port") or 443)
            entry["target"] = f"{host}:{port}"
            entry.update(probe_tcp(host, port, timeout))
        results.append(entry)

    ok_count = sum(1 for r in results if r.get("ok"))
    latencies = [r["latency_ms"] for r in results if isinstance(r.get("latency_ms"), (int, float))]
    data = {
        "source": "probe",
        "fetched_at": utc_now(),
        "target_count": len(results),
        "ok_count": ok_count,
        "fail_count": len(results) - ok_count,
        "avg_latency_ms": round(sum(latencies) / len(latencies), 1) if latencies else None,
        "max_latency_ms": round(max(latencies), 1) if latencies else None,
        "targets": results,
    }
    quality = "ok" if ok_count == len(results) and results else ("degraded" if ok_count else "error")
    out: dict[str, Any] = {"quality": quality, "data": data}
    if quality != "ok":
        out["error"] = f"{data['fail_count']} target(s) failed" if results else "no targets"
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
