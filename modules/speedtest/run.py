#!/usr/bin/env python3
"""InfoHub speedtest module.

Prefers Ookla `speedtest` / `speedtest-cli` JSON when installed; otherwise runs a
lightweight HTTPS download throughput estimate.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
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


def merge_settings(stdin_obj: dict[str, Any]) -> dict[str, Any]:
    cfg: dict[str, Any] = {
        "mode": os.environ.get("SPEEDTEST_MODE") or "auto",  # auto|cli|download
        "download_url": os.environ.get("SPEEDTEST_DOWNLOAD_URL")
        or "https://speed.cloudflare.com/__down?bytes=10000000",
        "download_bytes": int(os.environ.get("SPEEDTEST_DOWNLOAD_BYTES") or 10_000_000),
        "timeout_seconds": float(os.environ.get("SPEEDTEST_TIMEOUT") or 45),
    }
    cfg.update(load_local_config())
    settings = stdin_obj.get("settings") or {}
    if isinstance(settings, dict):
        cfg.update({k: v for k, v in settings.items() if v is not None and v != ""})
    try:
        cfg["download_bytes"] = int(cfg.get("download_bytes") or 10_000_000)
    except (TypeError, ValueError):
        cfg["download_bytes"] = 10_000_000
    try:
        cfg["timeout_seconds"] = float(cfg.get("timeout_seconds") or 45)
    except (TypeError, ValueError):
        cfg["timeout_seconds"] = 45.0
    return cfg


def run_cli(timeout: float) -> dict[str, Any] | None:
    for bin_name, args in (
        ("speedtest", ["--accept-license", "--accept-gdpr", "--format=json"]),
        ("speedtest", ["--json"]),
        ("speedtest-cli", ["--json"]),
    ):
        path = shutil.which(bin_name)
        if not path:
            continue
        try:
            proc = subprocess.run(
                [path, *args],
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            continue
        if proc.returncode != 0 or not proc.stdout.strip():
            continue
        try:
            payload = json.loads(proc.stdout)
        except json.JSONDecodeError:
            continue
        # Ookla new CLI
        if isinstance(payload.get("download"), dict):
            down_bps = float(payload["download"].get("bandwidth") or 0) * 8
            up_bps = float((payload.get("upload") or {}).get("bandwidth") or 0) * 8
            ping = (payload.get("ping") or {}).get("latency")
            server = (payload.get("server") or {}).get("name")
            return {
                "provider": "ookla",
                "download_mbps": round(down_bps / 1_000_000, 2),
                "upload_mbps": round(up_bps / 1_000_000, 2),
                "ping_ms": ping,
                "server": server,
                "raw_keys": sorted(payload.keys())[:12],
            }
        # speedtest-cli classic
        if "download" in payload:
            return {
                "provider": "speedtest-cli",
                "download_mbps": round(float(payload.get("download") or 0) / 1_000_000, 2),
                "upload_mbps": round(float(payload.get("upload") or 0) / 1_000_000, 2),
                "ping_ms": payload.get("ping"),
                "server": (payload.get("server") or {}).get("sponsor"),
            }
    return None


def run_download(url: str, nbytes: int, timeout: float) -> dict[str, Any]:
    # Cloudflare accepts bytes query; also support generic URLs.
    if "bytes=" not in url and "cloudflare.com" in url:
        sep = "&" if "?" in url else "?"
        url = f"{url}{sep}bytes={nbytes}"
    req = urllib.request.Request(url, headers={"User-Agent": "InfoHub-speedtest/0.1"})
    start = time.perf_counter()
    total = 0
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        while total < nbytes:
            chunk = resp.read(min(65536, nbytes - total))
            if not chunk:
                break
            total += len(chunk)
    elapsed = max(time.perf_counter() - start, 0.001)
    mbps = (total * 8) / elapsed / 1_000_000
    return {
        "provider": "download",
        "download_mbps": round(mbps, 2),
        "upload_mbps": None,
        "ping_ms": None,
        "bytes_downloaded": total,
        "elapsed_seconds": round(elapsed, 2),
        "url": url.split("?")[0],
    }


def main() -> int:
    raw = sys.stdin.read().strip() or "{}"
    try:
        stdin_obj = json.loads(raw)
    except json.JSONDecodeError:
        print(json.dumps({"quality": "error", "error": "invalid stdin json", "data": {}}))
        return 0

    cfg = merge_settings(stdin_obj if isinstance(stdin_obj, dict) else {})
    mode = str(cfg.get("mode") or "auto").lower()
    data: dict[str, Any] = {"source": "speedtest", "fetched_at": utc_now(), "mode": mode, "result": None}

    result = None
    err = None
    try:
        if mode in {"auto", "cli"}:
            result = run_cli(float(cfg["timeout_seconds"]))
        if result is None and mode in {"auto", "download"}:
            result = run_download(
                str(cfg["download_url"]),
                int(cfg["download_bytes"]),
                float(cfg["timeout_seconds"]),
            )
        if result is None and mode == "cli":
            err = "speedtest CLI not found"
    except Exception as e:  # noqa: BLE001
        err = str(e)

    data["result"] = result
    if result and result.get("download_mbps") is not None:
        quality = "ok"
        if result["download_mbps"] < 5:
            quality = "degraded"
            err = "slow download"
    else:
        quality = "error"
        err = err or "speedtest failed"

    out: dict[str, Any] = {"quality": quality, "data": data}
    if err:
        out["error"] = err
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
