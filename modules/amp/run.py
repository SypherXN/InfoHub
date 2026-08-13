#!/usr/bin/env python3
"""InfoHub module: CubeCoders AMP panel status for the amp React page.

Authenticates via Core/Login (AMP has no API keys), then reads:
- ADS controller: ADSModule/GetInstances
- Standalone instance: Core/GetStatus

Prefer a least-privilege monitoring user without 2FA.
"""

from __future__ import annotations

import json
import os
import ssl
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any


STATE_NAMES = {
    -1: "Undefined",
    0: "Stopped",
    5: "PreStart",
    7: "Configuring",
    10: "Starting",
    20: "Ready",
    30: "Restarting",
    40: "Stopping",
    45: "PreparingForSleep",
    50: "Sleeping",
    60: "Waiting",
    70: "Installing",
    75: "Updating",
    80: "AwaitingUserInput",
    100: "Failed",
    200: "Suspended",
    250: "Maintenance",
    999: "Indeterminate",
}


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
        "base_url": os.environ.get("AMP_URL")
        or os.environ.get("AMP_BASE_URL")
        or "http://127.0.0.1:8080",
        "username": os.environ.get("AMP_USERNAME", "monitor"),
        "password": os.environ.get("AMP_PASSWORD", ""),
        "tls_insecure": os.environ.get("AMP_TLS_INSECURE", "").lower() in {"1", "true", "yes"},
    }
    cfg.update(load_local_config())
    settings = stdin_obj.get("settings") or {}
    if isinstance(settings, dict):
        cfg.update({k: v for k, v in settings.items() if v is not None and v != ""})
    cfg["base_url"] = str(cfg.get("base_url") or "http://127.0.0.1:8080").rstrip("/")
    cfg["tls_insecure"] = bool(cfg.get("tls_insecure", False))
    return cfg


def ssl_context(insecure: bool) -> ssl.SSLContext | None:
    if not insecure:
        return None
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def http_post(
    url: str,
    payload: dict[str, Any],
    *,
    session_id: str | None = None,
    insecure: bool = False,
    timeout: float = 12.0,
) -> Any:
    body = dict(payload)
    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
    }
    if session_id:
        body.setdefault("SESSIONID", session_id)
        headers["Authorization"] = f"Bearer {session_id}"
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ssl_context(insecure)) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        try:
            payload_err = json.loads(raw) if raw else {"error": e.reason}
        except json.JSONDecodeError:
            payload_err = {"error": raw or e.reason}
        raise RuntimeError(f"{url}: HTTP {e.code}: {payload_err}") from e
    except Exception as e:  # noqa: BLE001
        raise RuntimeError(f"{url}: {e}") from e


def parse_uptime(raw: Any) -> float | None:
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        return float(raw)
    text = str(raw).strip()
    if not text:
        return None
    parts = text.split(":")
    if len(parts) < 3 or len(parts) > 4:
        return None
    try:
        days = 0.0
        if len(parts) == 4:
            days = float(parts.pop(0))
        first = parts[0]
        if "." in first and len(parts) == 3:
            d, h = first.split(".", 1)
            days = float(d)
            hours = float(h)
        else:
            hours = float(first)
        minutes = float(parts[1])
        seconds = float(parts[2])
        return days * 86400 + hours * 3600 + minutes * 60 + seconds
    except ValueError:
        return None


def state_label(value: Any) -> str:
    if isinstance(value, bool):
        return "Unknown"
    if isinstance(value, (int, float)):
        return STATE_NAMES.get(int(value), str(int(value)))
    if isinstance(value, str) and value:
        return value
    return "Unknown"


def metric_raw(metrics: Any, *names: str) -> float | None:
    if not isinstance(metrics, dict):
        return None
    for name in names:
        entry = metrics.get(name)
        if isinstance(entry, dict) and entry.get("RawValue") is not None:
            try:
                return float(entry["RawValue"])
            except (TypeError, ValueError):
                continue
        # Some payloads nest differently / lowercase
        for key, entry in metrics.items():
            if str(key).lower() == name.lower() and isinstance(entry, dict):
                try:
                    return float(entry.get("RawValue"))
                except (TypeError, ValueError):
                    continue
    return None


def metric_max(metrics: Any, *names: str) -> float | None:
    if not isinstance(metrics, dict):
        return None
    for name in names:
        entry = metrics.get(name)
        if isinstance(entry, dict) and entry.get("MaxValue") is not None:
            try:
                return float(entry["MaxValue"])
            except (TypeError, ValueError):
                continue
    return None


def summarize_instance(raw: dict[str, Any]) -> dict[str, Any]:
    metrics = raw.get("Metrics") if isinstance(raw.get("Metrics"), dict) else raw.get("metrics")
    state = raw.get("AppState", raw.get("State", raw.get("state")))
    cpu = metric_raw(metrics, "CPU Usage", "CPU")
    mem = metric_raw(metrics, "Memory Usage", "Memory")
    mem_max = metric_max(metrics, "Memory Usage", "Memory")
    users = metric_raw(metrics, "Active Users", "Players", "Online Players")
    users_max = metric_max(metrics, "Active Users", "Players", "Online Players")
    tps = metric_raw(metrics, "TPS")
    return {
        "id": raw.get("InstanceID") or raw.get("InstanceId") or raw.get("instance_id") or "",
        "name": raw.get("InstanceName") or raw.get("instance_name") or "",
        "friendly_name": raw.get("FriendlyName") or raw.get("friendly_name") or raw.get("InstanceName") or "",
        "module": raw.get("Module") or raw.get("module") or "",
        "running": bool(raw.get("Running", raw.get("running", False))),
        "suspended": bool(raw.get("Suspended", raw.get("suspended", False))),
        "state": state_label(state),
        "state_code": int(state) if isinstance(state, (int, float)) else None,
        "uptime_seconds": parse_uptime(raw.get("Uptime") or raw.get("uptime")),
        "disk_usage_mb": raw.get("DiskUsageMB"),
        "cpu_percent": cpu,
        "memory_used": mem,
        "memory_max": mem_max,
        "players": users,
        "players_max": users_max,
        "tps": tps,
    }


def flatten_instances(payload: Any) -> list[dict[str, Any]]:
    """Normalize GetInstances responses across AMP versions."""
    if payload is None:
        return []
    if isinstance(payload, list):
        # Either a list of targets or a list of instances.
        out: list[dict[str, Any]] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            available = item.get("AvailableInstances") or item.get("available_instances")
            if isinstance(available, list):
                out.extend([i for i in available if isinstance(i, dict)])
            elif item.get("InstanceID") or item.get("InstanceId") or item.get("InstanceName"):
                out.append(item)
        return out
    if isinstance(payload, dict):
        for key in ("result", "Result", "AvailableInstances", "instances", "Instances"):
            if key in payload:
                return flatten_instances(payload[key])
        # Single wrapped target
        available = payload.get("AvailableInstances")
        if isinstance(available, list):
            return [i for i in available if isinstance(i, dict)]
    return []


def main() -> int:
    raw_in = sys.stdin.read().strip() or "{}"
    try:
        stdin_obj = json.loads(raw_in)
    except json.JSONDecodeError:
        print(json.dumps({"quality": "error", "error": "invalid stdin json", "data": {}}))
        return 0

    cfg = merge_settings(stdin_obj if isinstance(stdin_obj, dict) else {})
    base = cfg["base_url"]
    insecure = bool(cfg.get("tls_insecure"))
    data: dict[str, Any] = {
        "base_url": base,
        "fetched_at": utc_now(),
        "mode": "unknown",
        "module_name": None,
        "instance_count": 0,
        "running_count": 0,
        "ready_count": 0,
        "players_online": 0,
        "instances": [],
    }

    username = str(cfg.get("username") or "")
    password = str(cfg.get("password") or "")
    if not username or not password:
        print(
            json.dumps(
                {
                    "quality": "error",
                    "error": "AMP username/password required (config.json or AMP_USERNAME/AMP_PASSWORD)",
                    "data": data,
                }
            )
        )
        return 0

    try:
        login = http_post(
            f"{base}/API/Core/Login",
            {
                "username": username,
                "password": password,
                "token": "",
                "rememberMe": False,
            },
            insecure=insecure,
        )
    except RuntimeError as e:
        print(json.dumps({"quality": "error", "error": str(e), "data": data}))
        return 0

    if not isinstance(login, dict):
        print(json.dumps({"quality": "error", "error": "login returned non-object", "data": data}))
        return 0

    session = login.get("sessionID") or login.get("SessionID")
    success = login.get("success", bool(session))
    if not success or not session:
        reason = login.get("resultReason") or login.get("ResultReason") or "login failed"
        print(json.dumps({"quality": "error", "error": str(reason), "data": data}))
        return 0

    quality = "ok"
    errors: list[str] = []

    try:
        info = http_post(f"{base}/API/Core/GetModuleInfo", {}, session_id=str(session), insecure=insecure)
    except RuntimeError as e:
        print(json.dumps({"quality": "error", "error": str(e), "data": data}))
        return 0

    module_name = ""
    if isinstance(info, dict):
        module_name = str(info.get("ModuleName") or info.get("Name") or "")
        data["module_name"] = module_name

    is_ads = "ADS" in module_name.upper() or module_name == "ADS"
    instances: list[dict[str, Any]] = []

    if is_ads:
        data["mode"] = "controller"
        try:
            payload = http_post(
                f"{base}/API/ADSModule/GetInstances",
                {},
                session_id=str(session),
                insecure=insecure,
            )
            instances = [summarize_instance(i) for i in flatten_instances(payload)]
        except RuntimeError as e:
            quality = "error"
            errors.append(str(e))
    else:
        data["mode"] = "standalone"
        try:
            status = http_post(
                f"{base}/API/Core/GetStatus",
                {},
                session_id=str(session),
                insecure=insecure,
            )
            if isinstance(status, dict):
                # Blend module info identity into status summary.
                blended = {
                    "InstanceID": (info or {}).get("InstanceId") if isinstance(info, dict) else "",
                    "InstanceName": (info or {}).get("InstanceName") if isinstance(info, dict) else module_name,
                    "FriendlyName": (info or {}).get("FriendlyName") if isinstance(info, dict) else module_name,
                    "Module": module_name.replace("Module", "") if module_name.endswith("Module") else module_name,
                    "Running": True,
                    "AppState": status.get("State"),
                    "Uptime": status.get("Uptime"),
                    "Metrics": status.get("Metrics"),
                }
                # If State looks stopped, mark not running.
                state = status.get("State")
                if state in (0, "Stopped", "stopped"):
                    blended["Running"] = False
                instances = [summarize_instance(blended)]
        except RuntimeError as e:
            quality = "error"
            errors.append(str(e))

    data["instances"] = instances[:40]
    data["instance_count"] = len(instances)
    data["running_count"] = sum(1 for i in instances if i.get("running"))
    data["ready_count"] = sum(1 for i in instances if i.get("state") == "Ready")
    players = 0.0
    for i in instances:
        if isinstance(i.get("players"), (int, float)):
            players += float(i["players"])
    data["players_online"] = int(players)

    if quality == "ok" and data["instance_count"] == 0:
        quality = "degraded"
        errors.append("no instances visible to monitoring user")
    if any(i.get("state") == "Failed" for i in instances):
        quality = "degraded"
        errors.append("one or more instances in Failed state")

    out: dict[str, Any] = {"quality": quality, "data": data}
    if errors:
        out["error"] = "; ".join(errors[:5])
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
