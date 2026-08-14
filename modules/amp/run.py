#!/usr/bin/env python3
"""InfoHub module: CubeCoders AMP panel status for the amp React page.

Authenticates via Core/Login (AMP has no API keys), then reads:
- ADS controller: ADSModule/GetInstances
- Standalone instance: Core/GetStatus
- Running instances: Core/GetUpdates (console) and Core/GetUserList (who is online)

Prefer a least-privilege monitoring user without 2FA. Enable Read Console
(Core.AppManagement.ReadConsole) for live console lines; never grant Send
Console Input or Start/Stop.

When no password is configured, falls back to AMP's local instances.json
plus a TCP probe of each instance's management port (works on the AMP host
without sudo). Player/CPU metrics need the HTTP monitoring user.
"""

from __future__ import annotations

import json
import os
import re
import socket
import ssl
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any, Callable

UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
UUID_HEX_RE = re.compile(r"^[0-9a-fA-F]{32}$")

CONSOLE_LINES = 50
CONSOLE_CHARS = 200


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
        "instances_json": os.environ.get("AMP_INSTANCES_JSON", ""),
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


def metric_entry(metrics: Any, *names: str) -> dict[str, Any] | None:
    if not isinstance(metrics, dict):
        return None
    for name in names:
        entry = metrics.get(name)
        if isinstance(entry, dict):
            return entry
        for key, item in metrics.items():
            if str(key).lower() == name.lower() and isinstance(item, dict):
                return item
    return None


def metric_raw(metrics: Any, *names: str) -> float | None:
    entry = metric_entry(metrics, *names)
    if not isinstance(entry, dict) or entry.get("RawValue") is None:
        return None
    try:
        return float(entry["RawValue"])
    except (TypeError, ValueError):
        return None


def metric_max(metrics: Any, *names: str) -> float | None:
    entry = metric_entry(metrics, *names)
    if not isinstance(entry, dict) or entry.get("MaxValue") is None:
        return None
    try:
        return float(entry["MaxValue"])
    except (TypeError, ValueError):
        return None


def to_mb(value: float | None, units: Any) -> float | None:
    if value is None:
        return None
    kind = str(units or "MB").strip().upper()
    if kind in {"B", "BYTE", "BYTES"}:
        return value / (1024.0 * 1024.0)
    if kind in {"KB", "KIB"}:
        return value / 1024.0
    if kind in {"GB", "GIB"}:
        return value * 1024.0
    return value


def memory_mb_from_metrics(metrics: Any) -> tuple[float | None, float | None]:
    entry = metric_entry(metrics, "Memory Usage", "Memory")
    units = entry.get("Units") if isinstance(entry, dict) else "MB"
    return to_mb(metric_raw(metrics, "Memory Usage", "Memory"), units), to_mb(
        metric_max(metrics, "Memory Usage", "Memory"), units
    )


SKIP_PORT_NAMES = ("sftp", "unknown endpoint")
PROTO_NAMES = {0: "tcp", 1: "udp", 2: "both"}


def skip_port_name(name: str) -> bool:
    lowered = name.lower().strip()
    return lowered in SKIP_PORT_NAMES or "sftp" in lowered or "rcon" in lowered


def parse_ports(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        return []
    out: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for item in raw:
        if not isinstance(item, dict):
            continue
        name = str(item.get("Name") or item.get("DisplayName") or item.get("name") or "").strip()
        if skip_port_name(name):
            continue
        port = item.get("Port") if item.get("Port") is not None else item.get("port")
        endpoint = str(item.get("Endpoint") or item.get("endpoint") or "")
        if port is None and ":" in endpoint:
            try:
                port = int(endpoint.rsplit(":", 1)[-1])
            except ValueError:
                continue
        try:
            port_i = int(port)
        except (TypeError, ValueError):
            continue
        proto_raw = item.get("Protocol")
        proto: str | None
        if proto_raw in PROTO_NAMES:
            proto = PROTO_NAMES[int(proto_raw)]
        elif isinstance(proto_raw, str) and proto_raw.strip():
            proto = proto_raw.strip().lower()
        else:
            proto = None
        listening = item.get("Listening")
        if not isinstance(listening, bool):
            listening = None
        key = (port_i, proto or "", name.lower())
        if key in seen:
            continue
        seen.add(key)
        row: dict[str, Any] = {"name": name or f"Port {port_i}", "port": port_i}
        if proto:
            row["protocol"] = proto
        if listening is not None:
            row["listening"] = listening
        out.append(row)
    return out


def apply_metrics(inst: dict[str, Any], metrics: Any) -> None:
    if not isinstance(metrics, dict) or not metrics:
        return
    cpu = metric_raw(metrics, "CPU Usage", "CPU")
    if cpu is not None:
        inst["cpu_percent"] = cpu
    mem, mem_max = memory_mb_from_metrics(metrics)
    if mem is not None:
        inst["memory_used"] = mem
        inst["memory_max"] = mem_max
    users = metric_raw(metrics, "Active Users", "Players", "Online Players")
    users_max = metric_max(metrics, "Active Users", "Players", "Online Players")
    if users is not None:
        inst["players"] = users
        inst["players_max"] = users_max
    tps = metric_raw(metrics, "TPS")
    if tps is not None:
        inst["tps"] = tps


def summarize_instance(raw: dict[str, Any]) -> dict[str, Any]:
    metrics = raw.get("Metrics") if isinstance(raw.get("Metrics"), dict) else raw.get("metrics")
    state = raw.get("AppState", raw.get("State", raw.get("state")))
    cpu = metric_raw(metrics, "CPU Usage", "CPU")
    mem, mem_max = memory_mb_from_metrics(metrics)
    users = metric_raw(metrics, "Active Users", "Players", "Online Players")
    users_max = metric_max(metrics, "Active Users", "Players", "Online Players")
    tps = metric_raw(metrics, "TPS")
    update = raw.get("MustUpdate")
    return {
        "id": raw.get("InstanceID") or raw.get("InstanceId") or raw.get("instance_id") or "",
        "name": raw.get("InstanceName") or raw.get("instance_name") or "",
        "friendly_name": raw.get("FriendlyName") or raw.get("friendly_name") or raw.get("InstanceName") or "",
        "module": raw.get("Module") or raw.get("module") or "",
        "module_display": raw.get("ModuleDisplayName") or raw.get("module_display_name") or None,
        "running": bool(raw.get("Running", raw.get("running", False))),
        "suspended": bool(raw.get("Suspended", raw.get("suspended", False))),
        "state": state_label(state),
        "state_code": int(state) if isinstance(state, (int, float)) else None,
        "uptime_seconds": parse_uptime(raw.get("Uptime") or raw.get("uptime")),
        "disk_usage_mb": reported_disk_mb(raw.get("DiskUsageMB")),
        "cpu_percent": cpu,
        "memory_used": mem,
        "memory_max": mem_max,
        "players": users,
        "players_max": users_max,
        "tps": tps,
        "ports": parse_ports(raw.get("Ports") or raw.get("ApplicationEndpoints")),
        "update_available": bool(update) if isinstance(update, bool) else False,
        "online": [],
        "console": [],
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


def is_ads_controller(raw: dict[str, Any]) -> bool:
    module = str(raw.get("Module") or raw.get("module") or "").strip().upper()
    if module == "ADS":
        return True
    for key in ("InstanceName", "FriendlyName", "instance_name", "friendly_name", "name"):
        name = str(raw.get(key) or "").strip().upper()
        if name == "ADS" or (name.startswith("ADS") and name[3:].isdigit()):
            return True
    return False


def port_open(host: str, port: int, timeout: float = 0.4) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def instances_json_candidates(cfg: dict[str, Any]) -> list[str]:
    out: list[str] = []
    explicit = str(cfg.get("instances_json") or "").strip()
    if explicit:
        out.append(explicit)
    data_dir = os.environ.get("INFOHUB_AGENT_DATA_DIR", "").strip()
    if data_dir:
        out.append(os.path.join(data_dir, "ampdata", "instances.json"))
        out.append(os.path.join(data_dir, "amp-instances.json"))
    out.extend(
        (
            "/home/amp/.ampdata/instances.json",
            "/var/lib/infohub-agent/ampdata/instances.json",
            "/var/lib/infohub-agent/amp-instances.json",
        )
    )
    seen: set[str] = set()
    uniq: list[str] = []
    for path in out:
        if path and path not in seen:
            seen.add(path)
            uniq.append(path)
    return uniq


def reported_disk_mb(value: Any) -> float | None:
    try:
        mb = float(value)
    except (TypeError, ValueError):
        return None
    return mb if mb > 0 else None


def parse_du_sk(stdout: str) -> float | None:
    """Parse `du -sk` stdout. Last numeric line is the total, even if some children failed."""
    for line in reversed(stdout.splitlines()):
        parts = line.split()
        if not parts:
            continue
        try:
            kb = int(parts[0])
        except ValueError:
            continue
        return kb / 1024.0
    return None


def dir_size_mb(path: str, timeout: float = 20.0) -> float | None:
    """Allocated size of a directory in MiB via `du -sk`. None if unreadable."""
    if not path or not os.path.isdir(path):
        return None
    try:
        proc = subprocess.run(
            ["du", "-sk", path],
            capture_output=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    out = (proc.stdout or b"").decode("utf-8", errors="replace")
    if not out.strip() and proc.stderr:
        out = proc.stderr.decode("utf-8", errors="replace")
    return parse_du_sk(out)


def instance_data_roots(cfg: dict[str, Any]) -> list[str]:
    roots: list[str] = []
    seen: set[str] = set()
    for json_path in instances_json_candidates(cfg):
        root = os.path.join(os.path.dirname(json_path), "instances")
        if root not in seen:
            seen.add(root)
            if os.path.isdir(root):
                roots.append(root)
    return roots


def fill_local_disk(instances: list[dict[str, Any]], cfg: dict[str, Any]) -> None:
    """AMP's DiskUsageMB is often 0 for Docker instances; use the instance data dir."""
    roots = instance_data_roots(cfg)
    if not roots:
        return
    for inst in instances:
        if reported_disk_mb(inst.get("disk_usage_mb")) is not None:
            continue
        name = str(inst.get("name") or "").strip()
        if not name or "/" in name or name in {".", ".."}:
            continue
        for root in roots:
            mb = dir_size_mb(os.path.join(root, name))
            if mb is not None:
                inst["disk_usage_mb"] = round(mb, 1)
                inst["disk_source"] = "local_dir"
                break


def amp_payload_ok(payload: Any) -> bool:
    if payload is None:
        return False
    if isinstance(payload, list):
        return True
    if not isinstance(payload, dict):
        return False
    title = str(payload.get("Title") or "")
    return title not in {"Missing Method", "Unauthorized Access", "Invalid Module", "Missing Field"}


def is_uuidish(value: str) -> bool:
    text = value.strip()
    return bool(UUID_RE.match(text) or UUID_HEX_RE.match(text))


def clip_text(value: Any, limit: int = CONSOLE_CHARS) -> str:
    text = " ".join(str(value or "").split())
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 1)] + "…"


def parse_console_entries(entries: Any) -> list[dict[str, Any]]:
    if not isinstance(entries, list):
        return []
    out: list[dict[str, Any]] = []
    for item in entries[-CONSOLE_LINES:]:
        if isinstance(item, str):
            text = clip_text(item)
            if text:
                out.append({"ts": None, "source": "Console", "type": "Console", "text": text})
            continue
        if not isinstance(item, dict):
            continue
        text = item.get("Contents") or item.get("contents") or item.get("Message") or item.get("text") or ""
        text = clip_text(text)
        if not text:
            continue
        kind = item.get("Type") or item.get("type") or "Console"
        if isinstance(kind, (int, float)):
            kind = str(int(kind))
        out.append(
            {
                "ts": item.get("Timestamp") or item.get("timestamp") or None,
                "source": str(item.get("Source") or item.get("source") or "Console"),
                "type": str(kind),
                "text": text,
            }
        )
    return out[-CONSOLE_LINES:]


def parse_user_list(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return parse_player_list(payload)
    if not isinstance(payload, dict) or not amp_payload_ok(payload):
        return []
    if payload.get("Title") and payload.get("Message") and len(payload) <= 4:
        return []
    out: list[dict[str, Any]] = []
    for key, raw in payload.items():
        if key in {"Title", "Message", "StackTrace", "success", "resultReason"}:
            continue
        key_s = str(key)
        if isinstance(raw, dict):
            name = raw.get("Name") or raw.get("name") or raw.get("Username")
            uid = raw.get("UID") or raw.get("UUID") or raw.get("Id") or raw.get("id") or key_s
            if name:
                row: dict[str, Any] = {"name": clip_text(name, 64)}
                if uid:
                    row["id"] = str(uid)
                out.append(row)
            continue
        val_s = "" if raw is None else str(raw)
        if is_uuidish(key_s) and val_s:
            name, uid = val_s, key_s
        elif is_uuidish(val_s) and key_s:
            name, uid = key_s, val_s
        else:
            name, uid = (val_s or key_s), (key_s if key_s != val_s else None)
        if not name:
            continue
        row = {"name": clip_text(name, 64)}
        if uid and uid != name:
            row["id"] = str(uid)
        out.append(row)
    return out


def parse_player_list(payload: Any) -> list[dict[str, Any]]:
    if payload is None:
        return []
    if isinstance(payload, dict):
        if not amp_payload_ok(payload):
            return []
        for key in ("result", "Result", "players", "Players", "UserList", "Users"):
            if key in payload:
                return parse_player_list(payload[key])
        return parse_user_list(payload)
    if not isinstance(payload, list):
        return []
    out: list[dict[str, Any]] = []
    for item in payload:
        if isinstance(item, str):
            name = clip_text(item, 64)
            if name:
                out.append({"name": name})
            continue
        if not isinstance(item, dict):
            continue
        name = item.get("Name") or item.get("name") or item.get("Username") or item.get("Ign")
        if not name:
            continue
        row: dict[str, Any] = {"name": clip_text(name, 64)}
        uid = item.get("UID") or item.get("UUID") or item.get("Id") or item.get("id")
        if uid:
            row["id"] = str(uid)
        ping = item.get("Ping") or item.get("ping")
        if isinstance(ping, (int, float)):
            row["ping"] = int(ping)
        out.append(row)
    return out


def console_from_lines(lines: list[str], source: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for line in lines[-CONSOLE_LINES:]:
        text = clip_text(line)
        if text:
            out.append({"ts": None, "source": source, "type": "Console", "text": text})
    return out


def tail_lines(path: str, max_lines: int = CONSOLE_LINES, max_bytes: int = 65536) -> list[str]:
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - max_bytes), os.SEEK_SET)
            raw = f.read().decode("utf-8", errors="replace")
    except OSError:
        return []
    lines = [ln.rstrip("\r") for ln in raw.split("\n")]
    if size > max_bytes and lines:
        lines = lines[1:]
    return [ln for ln in lines if ln.strip()][-max_lines:]


def newest_log(dirpath: str) -> str | None:
    try:
        names = os.listdir(dirpath)
    except OSError:
        return None
    best: str | None = None
    best_mtime = -1.0
    for name in names:
        if not name.endswith(".log"):
            continue
        path = os.path.join(dirpath, name)
        try:
            mtime = os.path.getmtime(path)
        except OSError:
            continue
        if mtime > best_mtime:
            best_mtime = mtime
            best = path
    return best


def game_log_candidates(instance_name: str, roots: list[str]) -> list[str]:
    out: list[str] = []
    for root in roots:
        base = os.path.join(root, instance_name)
        out.extend(
            (
                os.path.join(base, "Minecraft", "logs", "latest.log"),
                os.path.join(base, "minecraft", "logs", "latest.log"),
                os.path.join(base, "server.log"),
            )
        )
    return out


def attach_disk_console(instances: list[dict[str, Any]], cfg: dict[str, Any]) -> None:
    roots = instance_data_roots(cfg)
    if not roots:
        return
    for inst in instances:
        if inst.get("console"):
            continue
        name = str(inst.get("name") or "").strip()
        if not name or "/" in name or name in {".", ".."}:
            continue
        lines: list[str] = []
        source = "game_log"
        for path in game_log_candidates(name, roots):
            lines = tail_lines(path)
            if lines:
                break
        if not lines:
            source = "amp_log"
            for root in roots:
                newest = newest_log(os.path.join(root, name, "AMP_Logs"))
                if newest:
                    lines = tail_lines(newest)
                    if lines:
                        break
        if lines:
            inst["console"] = console_from_lines(lines, source)
            inst["console_source"] = source


def instance_api_base(base: str, instance_id: str, ads: bool) -> str:
    if ads and instance_id:
        return f"{base}/API/ADSModule/Servers/{instance_id}/API"
    return f"{base}/API"


def login_instance_session(
    base: str,
    instance_id: str,
    *,
    ads: bool,
    ads_session: str,
    username: str,
    password: str,
    insecure: bool,
) -> str | None:
    login_body = {
        "username": username,
        "password": password,
        "token": "",
        "rememberMe": False,
    }
    if ads and instance_id:
        login = http_post(
            f"{instance_api_base(base, instance_id, True)}/Core/Login",
            login_body,
            session_id=ads_session,
            insecure=insecure,
            timeout=8.0,
        )
    else:
        return ads_session
    if not isinstance(login, dict) or not login.get("success", True):
        return None
    session = login.get("sessionID") or login.get("SessionID")
    return str(session) if session else None


def apply_instance_status(inst: dict[str, Any], status: Any) -> None:
    """Copy fields ADS GetInstances omits, notably Uptime, ports, and live metrics."""
    if not isinstance(status, dict):
        return
    uptime = parse_uptime(status.get("Uptime") or status.get("uptime"))
    if uptime is not None:
        inst["uptime_seconds"] = uptime
    apply_metrics(inst, status.get("Metrics"))
    ports = parse_ports(status.get("Ports"))
    if ports:
        inst["ports"] = ports


def fetch_instance_live(
    api_base: str,
    session_id: str,
    *,
    module: str,
    insecure: bool,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any] | None]:
    console: list[dict[str, Any]] = []
    online: list[dict[str, Any]] = []
    status: dict[str, Any] | None = None
    try:
        updates = http_post(
            f"{api_base}/Core/GetUpdates",
            {},
            session_id=session_id,
            insecure=insecure,
            timeout=8.0,
        )
        if amp_payload_ok(updates) and isinstance(updates, dict):
            console = parse_console_entries(updates.get("ConsoleEntries"))
            st = updates.get("Status") if isinstance(updates.get("Status"), dict) else {}
            status = dict(st)
            if updates.get("Ports") and not status.get("Ports"):
                status["Ports"] = updates["Ports"]
            if not status:
                status = None
    except RuntimeError:
        pass
    if status is None or parse_uptime(status.get("Uptime") or status.get("uptime")) is None:
        try:
            st = http_post(
                f"{api_base}/Core/GetStatus",
                {},
                session_id=session_id,
                insecure=insecure,
                timeout=8.0,
            )
            if amp_payload_ok(st) and isinstance(st, dict):
                status = st
        except RuntimeError:
            pass
    try:
        users = http_post(
            f"{api_base}/Core/GetUserList",
            {},
            session_id=session_id,
            insecure=insecure,
            timeout=8.0,
        )
        online = parse_user_list(users)
    except RuntimeError:
        pass
    if "minecraft" in module.lower():
        try:
            players = http_post(
                f"{api_base}/MinecraftModule/GetPlayerList",
                {},
                session_id=session_id,
                insecure=insecure,
                timeout=8.0,
            )
            listed = parse_player_list(players)
            if listed:
                online = listed
        except RuntimeError:
            pass
    return online, console, status


def enrich_live_details(
    instances: list[dict[str, Any]],
    *,
    base: str,
    ads: bool,
    ads_session: str,
    username: str,
    password: str,
    insecure: bool,
) -> None:
    for inst in instances:
        if not inst.get("running"):
            continue
        iid = str(inst.get("id") or "")
        if ads and not iid:
            continue
        try:
            session = login_instance_session(
                base,
                iid,
                ads=ads,
                ads_session=ads_session,
                username=username,
                password=password,
                insecure=insecure,
            )
        except RuntimeError:
            inst["detail_error"] = "instance login failed"
            continue
        if not session:
            inst["detail_error"] = "instance login failed"
            continue
        api_base = instance_api_base(base, iid, ads)
        online, console, status = fetch_instance_live(
            api_base,
            session,
            module=str(inst.get("module") or ""),
            insecure=insecure,
        )
        apply_instance_status(inst, status)
        inst["online"] = online
        if console:
            inst["console"] = console
            inst["console_source"] = "amp"
        if ads and session != ads_session:
            try:
                http_post(
                    f"{api_base}/Core/Logout",
                    {},
                    session_id=session,
                    insecure=insecure,
                    timeout=4.0,
                )
            except RuntimeError:
                pass


def load_instances_json(path: str) -> list[dict[str, Any]]:
    with open(path, "r", encoding="utf-8") as f:
        raw = json.load(f)
    if isinstance(raw, list):
        return [i for i in raw if isinstance(i, dict)]
    if isinstance(raw, dict):
        for key in ("instances", "Instances", "AvailableInstances"):
            val = raw.get(key)
            if isinstance(val, list):
                return [i for i in val if isinstance(i, dict)]
    return []


def local_update_flags(cfg: dict[str, Any]) -> dict[str, bool]:
    """AMP stores MustUpdate in local instances.json, not in GetInstances."""
    flags: dict[str, bool] = {}
    for path in instances_json_candidates(cfg):
        if not os.path.isfile(path):
            continue
        try:
            rows = flatten_instances(load_instances_json(path)) or load_instances_json(path)
        except (OSError, json.JSONDecodeError):
            continue
        for raw in rows:
            if not isinstance(raw, dict):
                continue
            flag = raw.get("MustUpdate")
            if not isinstance(flag, bool):
                continue
            for key in (raw.get("InstanceID"), raw.get("InstanceId"), raw.get("InstanceName")):
                if key:
                    flags[str(key)] = flag
        if flags:
            break
    return flags


def apply_local_update_flags(instances: list[dict[str, Any]], cfg: dict[str, Any]) -> None:
    flags = local_update_flags(cfg)
    if not flags:
        return
    for inst in instances:
        if inst.get("update_available"):
            continue
        for key in (inst.get("id"), inst.get("name")):
            if key and str(key) in flags:
                inst["update_available"] = flags[str(key)]
                break


def summarize_local_instance(raw: dict[str, Any], running: bool) -> dict[str, Any]:
    disk = raw.get("DiskUsageMB")
    try:
        disk_mb = float(disk) if disk is not None else None
    except (TypeError, ValueError):
        disk_mb = None
    if disk_mb is not None and disk_mb <= 0:
        disk_mb = None
    return {
        "id": raw.get("InstanceID") or raw.get("InstanceId") or "",
        "name": raw.get("InstanceName") or "",
        "friendly_name": raw.get("FriendlyName") or raw.get("InstanceName") or "",
        "module": raw.get("Module") or raw.get("ModuleDisplayName") or "",
        "running": running,
        "suspended": bool(raw.get("Suspended", False)),
        "state": "Ready" if running else "Stopped",
        "state_code": 20 if running else 0,
        "uptime_seconds": None,
        "disk_usage_mb": disk_mb,
        "cpu_percent": None,
        "memory_used": None,
        "memory_max": None,
        "players": None,
        "players_max": None,
        "tps": None,
        "amp_port": raw.get("Port"),
        "ports": parse_ports(raw.get("ApplicationEndpoints") or raw.get("Ports")),
        "update_available": bool(raw["MustUpdate"]) if isinstance(raw.get("MustUpdate"), bool) else False,
        "online": [],
        "console": [],
    }


def collect_local_instances(
    path: str,
    *,
    probe: Callable[[str, int], bool] = port_open,
) -> list[dict[str, Any]]:
    instances: list[dict[str, Any]] = []
    for raw in load_instances_json(path):
        port = raw.get("Port")
        running = False
        try:
            if port is not None:
                running = probe("127.0.0.1", int(port))
        except (TypeError, ValueError):
            running = False
        summary = summarize_local_instance(raw, running)
        if is_ads_controller(raw) or is_ads_controller(summary):
            continue
        instances.append(summary)
    return instances


def empty_data(base: str) -> dict[str, Any]:
    return {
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


def attach_instances(data: dict[str, Any], instances: list[dict[str, Any]]) -> None:
    data["instances"] = instances[:40]
    data["instance_count"] = len(instances)
    data["running_count"] = sum(1 for i in instances if i.get("running"))
    data["ready_count"] = sum(1 for i in instances if i.get("state") == "Ready")
    players = 0.0
    for i in instances:
        if isinstance(i.get("players"), (int, float)):
            players += float(i["players"])
    data["players_online"] = int(players)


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
    data = empty_data(base)

    username = str(cfg.get("username") or "")
    password = str(cfg.get("password") or "")
    if not username or not password:
        json_path = next((p for p in instances_json_candidates(cfg) if os.path.isfile(p)), "")
        if not json_path:
            print(
                json.dumps(
                    {
                        "quality": "error",
                        "error": "AMP username/password or readable instances.json required",
                        "data": data,
                    }
                )
            )
            return 0
        try:
            instances = collect_local_instances(json_path)
        except (OSError, json.JSONDecodeError) as e:
            print(json.dumps({"quality": "error", "error": f"instances.json: {e}", "data": data}))
            return 0
        data["mode"] = "local"
        data["source"] = json_path
        data["module_name"] = "ADS"
        fill_local_disk(instances, cfg)
        apply_local_update_flags(instances, cfg)
        attach_disk_console(instances, cfg)
        attach_instances(data, instances)
        quality = "ok" if data["instance_count"] else "degraded"
        out: dict[str, Any] = {"quality": quality, "data": data}
        if quality != "ok":
            out["error"] = "no instances in local instances.json"
        print(json.dumps(out))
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
            instances = [
                summarize_instance(i) for i in flatten_instances(payload) if not is_ads_controller(i)
            ]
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

    fill_local_disk(instances, cfg)
    apply_local_update_flags(instances, cfg)
    if quality != "error":
        enrich_live_details(
            instances,
            base=base,
            ads=is_ads,
            ads_session=str(session),
            username=username,
            password=password,
            insecure=insecure,
        )
        attach_disk_console(instances, cfg)
    attach_instances(data, instances)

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
