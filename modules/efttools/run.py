#!/usr/bin/env python3
"""InfoHub module: local EFT Tools container + HTTP/HTTPS health.

No Tarkov API keys. Probes loopback only; optional HTTPS uses SNI on the host proxy.
"""

from __future__ import annotations

import json
import os
import socket
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any

TLS_WARN_DAYS = 21
TLS_ERROR_DAYS = 7
HTTP_TIMEOUT = 4.0
UA = "InfoHub-efttools/0.1"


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
        "probe_url": os.environ.get("EFTTOOLS_PROBE_URL") or "http://127.0.0.1:8088/",
        "public_host": os.environ.get("EFTTOOLS_PUBLIC_HOST") or "",
        "container_name": os.environ.get("EFTTOOLS_CONTAINER") or "efttools-web",
        "tls_probe_addr": os.environ.get("EFTTOOLS_TLS_ADDR") or "127.0.0.1",
        "tls_probe_port": os.environ.get("EFTTOOLS_TLS_PORT") or "443",
    }
    cfg.update(load_local_config())
    settings = stdin_obj.get("settings") or {}
    if isinstance(settings, dict):
        cfg.update({k: v for k, v in settings.items() if v is not None and v != ""})
    cfg["probe_url"] = str(cfg.get("probe_url") or "http://127.0.0.1:8088/").strip()
    cfg["public_host"] = str(cfg.get("public_host") or "").strip().rstrip(".")
    cfg["container_name"] = str(cfg.get("container_name") or "efttools-web").strip()
    cfg["tls_probe_addr"] = str(cfg.get("tls_probe_addr") or "127.0.0.1").strip() or "127.0.0.1"
    try:
        cfg["tls_probe_port"] = int(cfg.get("tls_probe_port") or 443)
    except (TypeError, ValueError):
        cfg["tls_probe_port"] = 443
    return cfg


def probe_http(url: str, timeout: float = HTTP_TIMEOUT) -> dict[str, Any]:
    req = urllib.request.Request(
        url,
        method="GET",
        headers={"User-Agent": UA, "Accept": "text/html,application/xhtml+xml"},
    )
    started = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read(4096)
            latency_ms = round((time.monotonic() - started) * 1000.0, 1)
            status = int(getattr(resp, "status", 0) or 0)
            text = body.decode("utf-8", errors="replace")
            return {
                "ok": 200 <= status < 400,
                "status_code": status,
                "latency_ms": latency_ms,
                "app_title": "EFT Tools" in text,
            }
    except urllib.error.HTTPError as e:
        latency_ms = round((time.monotonic() - started) * 1000.0, 1)
        return {
            "ok": False,
            "status_code": int(e.code),
            "latency_ms": latency_ms,
            "app_title": False,
            "error": f"HTTP {e.code}",
        }
    except Exception as e:  # noqa: BLE001
        latency_ms = round((time.monotonic() - started) * 1000.0, 1)
        return {
            "ok": False,
            "status_code": None,
            "latency_ms": latency_ms,
            "app_title": False,
            "error": str(e)[:160],
        }


def parse_tls_not_after(not_after: str | None) -> datetime | None:
    if not not_after:
        return None
    try:
        ts = ssl.cert_time_to_seconds(not_after)
        return datetime.fromtimestamp(ts, tz=timezone.utc)
    except (TypeError, ValueError, OverflowError):
        return None


def tls_status(not_after: datetime | None, now: datetime | None = None) -> dict[str, Any]:
    if not_after is None:
        return {"ok": False, "days_left": None, "expires_at": None, "warning": False, "expired": False}
    now = now or datetime.now(timezone.utc)
    days = int((not_after - now).total_seconds() // 86400)
    expired = days <= 0
    warning = days <= TLS_WARN_DAYS
    return {
        "ok": not expired,
        "days_left": days,
        "expires_at": not_after.replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "warning": warning or expired,
        "expired": expired,
    }


def probe_https_sni(
    sni: str,
    addr: str,
    port: int,
    timeout: float = HTTP_TIMEOUT,
) -> tuple[dict[str, Any], dict[str, Any]]:
    empty_http = {"ok": False, "status_code": None, "latency_ms": None, "error": "not probed"}
    empty_tls = tls_status(None)
    if not sni:
        return empty_http, empty_tls
    ctx = ssl.create_default_context()
    started = time.monotonic()
    try:
        with socket.create_connection((addr, port), timeout=timeout) as sock:
            with ctx.wrap_socket(sock, server_hostname=sni) as ssock:
                cert = ssock.getpeercert() or {}
                not_after = parse_tls_not_after(cert.get("notAfter") if isinstance(cert, dict) else None)
                tls = tls_status(not_after)
                req = (
                    f"GET / HTTP/1.1\r\nHost: {sni}\r\nConnection: close\r\n"
                    f"User-Agent: {UA}\r\nAccept: text/html\r\n\r\n"
                ).encode("ascii")
                ssock.sendall(req)
                raw = b""
                while len(raw) < 512:
                    chunk = ssock.recv(512)
                    if not chunk:
                        break
                    raw += chunk
                    if b"\r\n" in raw:
                        break
        latency_ms = round((time.monotonic() - started) * 1000.0, 1)
        status = None
        first = raw.split(b"\r\n", 1)[0].decode("ascii", errors="replace")
        parts = first.split()
        if len(parts) >= 2 and parts[1].isdigit():
            status = int(parts[1])
        http = {
            "ok": status is not None and 200 <= status < 400,
            "status_code": status,
            "latency_ms": latency_ms,
        }
        if status is None:
            http["error"] = "no http status"
        return http, tls
    except ssl.SSLCertVerificationError as e:
        return {**empty_http, "error": f"tls verify: {e}"[:160]}, empty_tls
    except Exception as e:  # noqa: BLE001
        return {**empty_http, "error": str(e)[:160]}, empty_tls


def parse_docker_inspect(payload: Any) -> dict[str, Any]:
    info = payload[0] if isinstance(payload, list) and payload else payload
    if not isinstance(info, dict):
        return {"available": True, "found": False, "running": False}
    state = info.get("State") if isinstance(info.get("State"), dict) else {}
    cfg = info.get("Config") if isinstance(info.get("Config"), dict) else {}
    health = state.get("Health") if isinstance(state.get("Health"), dict) else {}
    running = bool(state.get("Running"))
    status = str(state.get("Status") or "")
    health_status = str(health.get("Status") or "")
    unhealthy = "unhealthy" in health_status.lower()
    image = str(cfg.get("Image") or "")
    return {
        "available": True,
        "found": True,
        "running": running and not unhealthy,
        "status": status,
        "health": health_status or None,
        "started_at": str(state.get("StartedAt") or "") or None,
        "image": image or None,
    }


def inspect_docker(name: str) -> dict[str, Any]:
    if not name:
        return {"available": False, "found": False, "running": False}
    try:
        raw = subprocess.check_output(
            ["docker", "inspect", name],
            stderr=subprocess.DEVNULL,
            timeout=4,
            text=True,
        )
    except FileNotFoundError:
        return {"available": False, "found": False, "running": False, "error": "docker not installed"}
    except subprocess.CalledProcessError:
        return {"available": True, "found": False, "running": False, "error": "container not found"}
    except Exception as e:  # noqa: BLE001
        return {"available": True, "found": False, "running": False, "error": str(e)[:160]}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {"available": True, "found": False, "running": False, "error": "inspect json"}
    out = parse_docker_inspect(parsed)
    out["name"] = name
    return out


def decide_quality(
    http: dict[str, Any],
    https: dict[str, Any] | None,
    docker: dict[str, Any],
    tls: dict[str, Any] | None,
) -> tuple[str, list[str]]:
    errors: list[str] = []
    degraded: list[str] = []
    if not http.get("ok"):
        errors.append("local http down")
    if docker.get("available") and docker.get("found") and not docker.get("running"):
        errors.append("container not running")
    if docker.get("available") and not docker.get("found"):
        degraded.append("container not found")
    if https is not None and http.get("ok") and not https.get("ok"):
        degraded.append("https down")
    if tls and tls.get("expired"):
        degraded.append("tls expired")
    elif tls and tls.get("warning"):
        degraded.append("tls expiring")
    if errors:
        return "error", errors + degraded
    if degraded:
        return "degraded", degraded
    return "ok", []


def collect(cfg: dict[str, Any]) -> dict[str, Any]:
    http = probe_http(str(cfg["probe_url"]))
    docker = inspect_docker(str(cfg["container_name"]))
    https = None
    tls = None
    public_host = str(cfg.get("public_host") or "")
    if public_host:
        https, tls = probe_https_sni(
            public_host,
            str(cfg["tls_probe_addr"]),
            int(cfg["tls_probe_port"]),
        )
    quality, problems = decide_quality(http, https, docker, tls)
    health_ok = quality == "ok"
    data: dict[str, Any] = {
        "source": "local",
        "fetched_at": utc_now(),
        "public_host": public_host or None,
        "probe_url": cfg["probe_url"],
        "health": {
            "status": "ok" if health_ok else quality,
            "ok": health_ok,
        },
        "http": http,
        "https": https,
        "tls": tls,
        "docker": docker,
    }
    return {"quality": quality, "problems": problems, "data": data}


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
    except Exception as e:  # noqa: BLE001
        print(json.dumps({"quality": "error", "error": str(e), "data": {"fetched_at": utc_now()}}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
