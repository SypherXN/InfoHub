#!/usr/bin/env python3
"""InfoHub speedtest module.

Prefers the official Ookla CLI when installed (including `speedtest` / `speedtest.exe`
next to this script). Debian's Python `speedtest-cli` is not used — it is a different
tool and reports junk latency. If Ookla is missing, auto mode falls back to a
Cloudflare HTTPS sample (ping + download + modest upload).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse, urlunparse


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
        or "https://speed.cloudflare.com/__down?bytes=25000000",
        "download_bytes": int(os.environ.get("SPEEDTEST_DOWNLOAD_BYTES") or 100_000_000),
        "download_streams": int(os.environ.get("SPEEDTEST_DOWNLOAD_STREAMS") or 4),
        "upload_url": os.environ.get("SPEEDTEST_UPLOAD_URL") or "",
        "upload_bytes": int(os.environ.get("SPEEDTEST_UPLOAD_BYTES") or 5_000_000),
        "ping_probes": int(os.environ.get("SPEEDTEST_PING_PROBES") or 5),
        "timeout_seconds": float(os.environ.get("SPEEDTEST_TIMEOUT") or 90),
    }
    cfg.update(load_local_config())
    settings = stdin_obj.get("settings") or {}
    if isinstance(settings, dict):
        cfg.update({k: v for k, v in settings.items() if v is not None and v != ""})
    try:
        cfg["download_bytes"] = int(cfg.get("download_bytes") or 100_000_000)
    except (TypeError, ValueError):
        cfg["download_bytes"] = 100_000_000
    try:
        cfg["download_streams"] = max(1, int(cfg.get("download_streams") or 4))
    except (TypeError, ValueError):
        cfg["download_streams"] = 4
    try:
        cfg["upload_bytes"] = max(0, int(cfg.get("upload_bytes") or 0))
    except (TypeError, ValueError):
        cfg["upload_bytes"] = 5_000_000
    try:
        cfg["ping_probes"] = max(1, int(cfg.get("ping_probes") or 5))
    except (TypeError, ValueError):
        cfg["ping_probes"] = 5
    try:
        cfg["timeout_seconds"] = float(cfg.get("timeout_seconds") or 90)
    except (TypeError, ValueError):
        cfg["timeout_seconds"] = 90.0
    return cfg


def looks_like_ookla(path: str) -> bool:
    """True for the official Ookla binary. False for Debian's Python speedtest-cli."""
    try:
        with open(path, "rb") as f:
            head = f.read(64)
    except OSError:
        return False
    if head.startswith(b"#!"):
        return False
    return head.startswith(b"MZ") or head.startswith(b"\x7fELF")


def cli_paths() -> list[str]:
    here = os.path.dirname(os.path.abspath(__file__))
    seen: set[str] = set()
    out: list[str] = []

    def add(path: str | None) -> None:
        if not path:
            return
        path = os.path.abspath(path)
        if path in seen or not os.path.isfile(path):
            return
        if not looks_like_ookla(path):
            return
        seen.add(path)
        out.append(path)

    add(os.path.join(here, "speedtest.exe"))
    add(os.path.join(here, "speedtest"))
    for name in ("speedtest", "speedtest.exe"):
        add(shutil.which(name))
    return out


def extract_cli_result(payload: Any) -> dict[str, Any] | None:
    if not isinstance(payload, dict):
        return None
    download = payload.get("download")
    if isinstance(download, dict):
        # Ookla CLI: bandwidth is bytes/sec.
        down_bps = float(download.get("bandwidth") or 0) * 8
        up_bps = float((payload.get("upload") or {}).get("bandwidth") or 0) * 8
        ping = (payload.get("ping") or {}).get("latency")
        server = (payload.get("server") or {}).get("name")
        if down_bps <= 0:
            return None
        return {
            "provider": "ookla",
            "download_mbps": round(down_bps / 1_000_000, 2),
            "upload_mbps": round(up_bps / 1_000_000, 2) if up_bps else None,
            "ping_ms": ping,
            "server": server,
        }
    if "download" in payload and not isinstance(download, dict):
        down = float(payload.get("download") or 0)
        if down <= 0:
            return None
        return {
            "provider": "speedtest-cli",
            "download_mbps": round(down / 1_000_000, 2),
            "upload_mbps": round(float(payload.get("upload") or 0) / 1_000_000, 2),
            "ping_ms": payload.get("ping"),
            "server": (payload.get("server") or {}).get("sponsor"),
        }
    return None


def parse_cli_output(text: str) -> dict[str, Any] | None:
    text = (text or "").strip()
    if not text:
        return None
    try:
        parsed = extract_cli_result(json.loads(text))
        if parsed:
            return parsed
    except json.JSONDecodeError:
        pass
    for line in reversed(text.splitlines()):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            parsed = extract_cli_result(json.loads(line))
        except json.JSONDecodeError:
            continue
        if parsed:
            return parsed
    return None


def run_cli(timeout: float) -> dict[str, Any] | None:
    arg_sets = (
        ["--accept-license", "--accept-gdpr", "--progress=no", "--format=json"],
        ["--accept-license", "--accept-gdpr", "--format=json"],
    )
    deadline = time.monotonic() + timeout
    for path in cli_paths():
        for args in arg_sets:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return None
            try:
                proc = subprocess.run(
                    [path, *args],
                    capture_output=True,
                    text=True,
                    timeout=min(timeout, remaining),
                    check=False,
                    cwd=os.path.dirname(path) or None,
                    env=child_env(),
                )
            except (OSError, subprocess.TimeoutExpired):
                continue
            parsed = parse_cli_output(proc.stdout) or parse_cli_output(proc.stderr)
            if parsed:
                return parsed
    return None


def child_env() -> dict[str, str]:
    env = os.environ.copy()
    if os.name != "nt":
        # ProtectSystem=strict makes the module dir read-only; Ookla writes license state under HOME.
        data_dir = env.get("INFOHUB_AGENT_DATA_DIR") or ""
        if data_dir and os.path.isdir(data_dir):
            env["HOME"] = data_dir
            env["XDG_CONFIG_HOME"] = os.path.join(data_dir, ".config")
        return env
    windir = env.get("SystemRoot") or env.get("WINDIR") or r"C:\Windows"
    env["SystemRoot"] = windir
    env["WINDIR"] = windir
    env.setdefault("SystemDrive", "C:")
    extra = rf"{windir}\System32;{windir};C:\Python314;C:\Python314\Scripts"
    here = os.path.dirname(os.path.abspath(__file__))
    env["PATH"] = extra + ";" + here + ";" + env.get("PATH", "")
    env.setdefault("APPDATA", here)
    env.setdefault("LOCALAPPDATA", here)
    env.setdefault("USERPROFILE", here)
    env.setdefault("TEMP", here)
    env.setdefault("TMP", here)
    return env


def _host_root(url: str) -> str:
    p = urlparse(url)
    return urlunparse((p.scheme, p.netloc, "", "", "", "")).rstrip("/")


def _ping_url(download_url: str) -> str:
    root = _host_root(download_url)
    if "cloudflare.com" in download_url:
        return f"{root}/__down?bytes=0"
    return download_url.split("?")[0]


def _upload_url(download_url: str, override: str = "") -> str:
    if override:
        return str(override)
    return f"{_host_root(download_url)}/__up"


def _with_bytes(url: str, nbytes: int) -> str:
    if "bytes=" in url:
        return url
    if "cloudflare.com" in url:
        sep = "&" if "?" in url else "?"
        return f"{url}{sep}bytes={nbytes}"
    return url


def _request(url: str, data: bytes | None = None, timeout: float = 10) -> bytes:
    headers = {"User-Agent": "InfoHub-speedtest/0.1"}
    if data is not None:
        headers["Content-Type"] = "application/octet-stream"
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _download_once(url: str, nbytes: int, timeout: float) -> tuple[int, float]:
    req = urllib.request.Request(url, headers={"User-Agent": "InfoHub-speedtest/0.1"})
    start = time.perf_counter()
    total = 0
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        while total < nbytes:
            chunk = resp.read(min(262144, nbytes - total))
            if not chunk:
                break
            total += len(chunk)
    return total, max(time.perf_counter() - start, 0.001)


def measure_ping(download_url: str, timeout: float, probes: int = 5) -> float | None:
    url = _ping_url(download_url)
    times: list[float] = []
    for i in range(probes + 1):
        start = time.perf_counter()
        try:
            _request(url, timeout=min(timeout, 8.0))
        except (OSError, TimeoutError):
            continue
        elapsed_ms = (time.perf_counter() - start) * 1000
        if i == 0:
            continue
        times.append(elapsed_ms)
    if not times:
        return None
    times.sort()
    return round(times[len(times) // 2], 2)


def run_upload(url: str, nbytes: int, timeout: float) -> dict[str, Any]:
    nbytes = max(nbytes, 256_000)
    body = b"0" * nbytes
    start = time.perf_counter()
    _request(url, data=body, timeout=timeout)
    wall = max(time.perf_counter() - start, 0.001)
    return {
        "upload_mbps": round((nbytes * 8) / wall / 1_000_000, 2),
        "bytes_uploaded": nbytes,
        "upload_elapsed_seconds": round(wall, 2),
    }


def run_download(url: str, nbytes: int, timeout: float, streams: int = 4) -> dict[str, Any]:
    streams = max(1, streams)
    per = max(nbytes // streams, 2_000_000)
    targets = [_with_bytes(url, per) for _ in range(streams)]
    total = 0
    wall = 0.001
    started = time.perf_counter()
    if streams == 1:
        total, wall = _download_once(targets[0], per, timeout)
    else:
        with ThreadPoolExecutor(max_workers=streams) as pool:
            futs = [pool.submit(_download_once, target, per, timeout) for target in targets]
            for fut in as_completed(futs):
                got, _elapsed = fut.result()
                total += got
        wall = max(time.perf_counter() - started, 0.001)
    mbps = (total * 8) / wall / 1_000_000
    host = _host_root(url).replace("https://", "").replace("http://", "")
    return {
        "provider": "download",
        "download_mbps": round(mbps, 2),
        "bytes_downloaded": total,
        "elapsed_seconds": round(wall, 2),
        "streams": streams,
        "url": url.split("?")[0],
        "server": host,
    }


def run_https_sample(cfg: dict[str, Any]) -> dict[str, Any]:
    url = str(cfg["download_url"])
    timeout = float(cfg["timeout_seconds"])
    result = run_download(url, int(cfg["download_bytes"]), timeout, int(cfg["download_streams"]))
    result["upload_mbps"] = None
    result["ping_ms"] = measure_ping(url, timeout, int(cfg["ping_probes"]))
    upload_bytes = int(cfg.get("upload_bytes") or 0)
    override = str(cfg.get("upload_url") or "")
    if upload_bytes > 0 and (override or "cloudflare.com" in url):
        try:
            result.update(run_upload(_upload_url(url, override), upload_bytes, timeout))
        except (OSError, TimeoutError) as e:
            result["upload_error"] = f"upload failed: {e}".strip()
    return result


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
            result = run_https_sample(cfg)
        if result is None and mode == "cli":
            err = "speedtest CLI not found"
    except Exception as e:  # noqa: BLE001
        err = str(e)

    data["result"] = result
    if result and result.get("download_mbps") is not None:
        quality = "ok"
        if result.get("upload_error"):
            quality = "degraded"
            err = str(result["upload_error"])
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
