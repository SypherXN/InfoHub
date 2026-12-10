"""Pure parsers for the Desk collector. No process, HTTP, or file I/O."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

LOOPBACK_HOSTS = {"127.0.0.1", "::1"}
PROFILES = {65536: "64k", 150000: "150k", 262144: "262k"}
BUSY_WINDOW_MS = 20 * 60 * 1000
SERVICE_STATES = {
    "RUNNING": "running",
    "STOPPED": "stopped",
    "START_PENDING": "starting",
    "STOP_PENDING": "stopping",
    "PAUSED": "paused",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def iso_from_ms(value: Any) -> str | None:
    try:
        ms = int(value)
    except (TypeError, ValueError):
        return None
    if ms <= 0:
        return None
    return datetime.fromtimestamp(ms / 1000, timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def classify_listen(addr: str | None) -> str | None:
    """Classify a host or host:port. IPv6 loopback is `::1`, which has more than one colon."""
    if not addr:
        return None
    text = addr.strip().lower()
    if text.startswith("[") and "]" in text:
        host = text[1:text.index("]")]
    elif text.count(":") == 1 and text.rsplit(":", 1)[-1].isdigit():
        host = text.rsplit(":", 1)[0]
    else:
        host = text.strip("[]")
    if host in LOOPBACK_HOSTS:
        return "loopback"
    return "leak"


def classify_hosts(hosts: list[str]) -> str | None:
    if not hosts:
        return None
    if any(classify_listen(host) == "leak" for host in hosts):
        return "leak"
    return "loopback"


def parse_listening(line: str) -> tuple[str, int, int] | None:
    """Windows netstat row: local host, port, and PID."""
    parts = (line or "").split()
    if len(parts) < 5 or parts[0].upper() != "TCP" or parts[3].upper() != "LISTENING":
        return None
    host, sep, port_s = parts[1].rpartition(":")
    if not sep:
        return None
    try:
        return host.strip("[]"), int(port_s.strip("]")), int(parts[-1])
    except ValueError:
        return None


def parse_listeners(text: str | None) -> list[tuple[str, int, int]]:
    found = []
    for line in (text or "").splitlines():
        parsed = parse_listening(line)
        if parsed is not None:
            found.append(parsed)
    return found


def parse_tasklist(text: str | None) -> dict[str, list[int]]:
    found: dict[str, list[int]] = {}
    for line in (text or "").splitlines():
        line = line.strip()
        if not line.startswith('"'):
            continue
        name, _, rest = line[1:].partition('"')
        pid_s = rest.split(",", 2)[1].strip().strip('"') if rest.startswith(",") and "," in rest[1:] else ""
        try:
            pid = int(pid_s)
        except ValueError:
            continue
        found.setdefault(name.lower(), []).append(pid)
    return found


def parse_service_state(text: str | None) -> str | None:
    if not text:
        return None
    for line in text.splitlines():
        if "STATE" not in line.upper() or ":" not in line:
            continue
        words = line.split(":", 1)[1].split()
        if not words:
            continue
        state = words[-1].strip().upper()
        return SERVICE_STATES.get(state, state.lower())
    lowered = text.lower()
    if "1060" in text or "does not exist" in lowered:
        return "missing"
    return None


def port_from_url(url: str, default: int) -> int:
    try:
        port = urlparse(url).port
    except ValueError:
        return default
    return port or default


def norm_model(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.lower())


def model_matches(model_id: str | None, expected: str) -> bool:
    if not model_id or not expected:
        return False
    return norm_model(model_id) == norm_model(expected)


def profile_from_nctx(n_ctx: Any) -> str | None:
    try:
        value = int(n_ctx)
    except (TypeError, ValueError):
        return None
    return PROFILES.get(value, "unknown")


def _n_ctx(row: dict[str, Any]) -> int | None:
    meta = row.get("meta") if isinstance(row.get("meta"), dict) else {}
    for candidate in (
        row.get("n_ctx"),
        meta.get("n_ctx"),
        row.get("max_model_len"),
        row.get("context_window"),
        row.get("max_context_window"),
    ):
        try:
            if candidate is not None:
                return int(candidate)
        except (TypeError, ValueError):
            continue
    return None


def catalog_models(payload: Any) -> list[dict[str, Any]]:
    rows: list[Any] = []
    if isinstance(payload, dict):
        for key in ("data", "models"):
            if isinstance(payload.get(key), list):
                rows = payload[key]
                break
        if not rows and ("id" in payload or "slug" in payload):
            rows = [payload]
    elif isinstance(payload, list):
        rows = payload
    out = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        model_id = row.get("id") or row.get("slug")
        if not isinstance(model_id, str) or not model_id:
            continue
        out.append({"model_id": model_id, "n_ctx": _n_ctx(row)})
    return out


def pick_model(models: list[dict[str, Any]], expected: str) -> dict[str, Any] | None:
    for row in models:
        if model_matches(str(row.get("model_id") or ""), expected):
            return row
    return models[0] if models else None


def _as_int(value: Any) -> int | None:
    try:
        if value is None or value == "":
            return None
        return int(value)
    except (TypeError, ValueError):
        return None


def parse_model_field(value: Any) -> dict[str, str | None]:
    row: Any = value
    if isinstance(value, str) and value.strip().startswith("{"):
        try:
            row = json.loads(value)
        except json.JSONDecodeError:
            row = value
    if isinstance(row, dict):
        model_id = row.get("id") or row.get("modelID")
        provider = row.get("providerID") or row.get("provider")
        variant = row.get("variant")
        return {
            "model": model_id if isinstance(model_id, str) and model_id else None,
            "provider": provider if isinstance(provider, str) and provider else None,
            "variant": variant.strip()[:60] if isinstance(variant, str) and variant.strip() else None,
        }
    if isinstance(row, str) and row.strip():
        return {"model": row.strip()[:80], "provider": None, "variant": None}
    return {"model": None, "provider": None, "variant": None}


def is_reviewer_dir(directory: str | None) -> bool:
    return "opencode-reviewer" in (directory or "").replace("\\", "/").lower()


def project_name(directory: str | None) -> str:
    text = (directory or "").replace("\\", "/").rstrip("/")
    if not text:
        return ""
    return text.rsplit("/", 1)[-1][:80]


def session_busy(updated: Any, idle: Any, now_ms: int, window_ms: int = BUSY_WINDOW_MS) -> bool:
    updated_ms = _as_int(updated)
    if updated_ms is None or now_ms - updated_ms > window_ms or now_ms < updated_ms:
        return False
    idle_ms = _as_int(idle)
    return idle_ms is None or updated_ms > idle_ms


def summarize_sessions(rows: list[dict[str, Any]] | None, now_ms: int) -> dict[str, Any]:
    empty: dict[str, Any] = {
        "known": rows is not None,
        "open": 0 if rows is not None else None,
        "busy": 0 if rows is not None else None,
        "children": 0 if rows is not None else None,
        "active": None,
    }
    if not rows:
        return empty
    open_roots = []
    children = 0
    busy = 0
    for row in rows:
        if row.get("time_archived") not in (None, "", 0):
            continue
        if is_reviewer_dir(row.get("directory") if isinstance(row.get("directory"), str) else None):
            continue
        parent = row.get("parent_id")
        is_root = parent in (None, "")
        updated = row.get("time_updated")
        idle = row.get("time_idle")
        working = session_busy(updated, idle, now_ms)
        if not is_root:
            children += 1
            continue
        if working:
            busy += 1
        open_roots.append((int(_as_int(updated) or 0), working, row))
    active = None
    if open_roots:
        working_roots = [item for item in open_roots if item[1]]
        _, working, row = max(working_roots or open_roots, key=lambda item: item[0])
        parsed = parse_model_field(row.get("model"))
        agent = row.get("agent") if isinstance(row.get("agent"), str) else None
        active = {
            "project": project_name(row.get("directory") if isinstance(row.get("directory"), str) else None),
            "provider": parsed["provider"],
            "model": parsed["model"],
            "variant": parsed["variant"],
            "agent": agent.strip()[:40] if agent and agent.strip() else None,
            "busy": working,
            "updated_at": iso_from_ms(row.get("time_updated")),
        }
    return {"known": True, "open": len(open_roots), "busy": busy, "children": children, "active": active}


def chamber_facts(payload: Any) -> dict[str, Any]:
    out: dict[str, Any] = {
        "ok": False,
        "version": None,
        "runtime": None,
        "opencode_running": False,
        "opencode_ready": False,
        "opencode_port": None,
        "error": None,
    }
    if not isinstance(payload, dict):
        return out
    err = payload.get("lastOpenCodeError")
    version = payload.get("openchamberVersion")
    runtime = payload.get("runtime")
    out.update({
        "ok": str(payload.get("status") or "").lower() == "ok",
        "version": version if isinstance(version, str) and version else None,
        "runtime": runtime if isinstance(runtime, str) and runtime else None,
        "opencode_running": bool(payload.get("openCodeRunning")),
        "opencode_ready": bool(payload.get("isOpenCodeReady")),
        "opencode_port": _as_int(payload.get("openCodePort")),
        "error": err.strip()[:160] if isinstance(err, str) and err.strip() else None,
    })
    return out


def _parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def remote_clients(payload: Any, now: datetime, recent_seconds: int = 600) -> dict[str, Any]:
    clients = payload.get("clients") if isinstance(payload, dict) else None
    if not isinstance(clients, list):
        return {"known": False, "paired": None, "recent": False, "label": None, "platform": None, "last_used_at": None}
    paired = []
    for row in clients:
        if not isinstance(row, dict) or row.get("revokedAt"):
            continue
        paired.append(row)
    latest = None
    latest_at = None
    for row in paired:
        seen = _parse_time(row.get("lastUsedAt"))
        if latest is None or (seen is not None and (latest_at is None or seen > latest_at)):
            latest = row
            latest_at = seen
    label = latest.get("label") if isinstance(latest, dict) else None
    platform = latest.get("devicePlatform") if isinstance(latest, dict) else None
    last_used = latest_at.replace(microsecond=0).isoformat().replace("+00:00", "Z") if latest_at else None
    recent = bool(latest_at and abs((now - latest_at).total_seconds()) <= recent_seconds)
    return {
        "known": True,
        "paired": len(paired),
        "recent": recent,
        "label": label.strip()[:40] if isinstance(label, str) and label.strip() else None,
        "platform": platform.strip()[:20] if isinstance(platform, str) and platform.strip() else None,
        "last_used_at": last_used,
    }


def crd_status(service: str | None, process_up: bool, installed: bool) -> dict[str, Any]:
    present = installed or process_up or service not in (None, "missing")
    if service == "running" or process_up:
        state = "online"
    elif present:
        state = "stopped"
    else:
        state = "missing"
    return {
        "installed": present,
        "service": service if service else ("missing" if not present else "unknown"),
        "process": process_up,
        "state": state,
    }


def ports_for(pids: set[int], listeners: list[tuple[str, int, int]]) -> dict[int, list[str]]:
    found: dict[int, list[str]] = {}
    for host, port, pid in listeners:
        if pid in pids:
            found.setdefault(port, []).append(host)
    return found


def opencode_db_from_image(path: str | None) -> str | None:
    """User profile OpenCode DB from an opencode.exe image path. No hardcoded username."""
    if not isinstance(path, str) or not path.strip():
        return None
    text = path.replace("/", "\\")
    marker = "\\.opencode\\"
    idx = text.lower().find(marker)
    if idx <= 0:
        return None
    return text[:idx] + "\\.local\\share\\opencode\\opencode.db"


SESSION_COLUMNS = ("parent_id", "directory", "agent", "model", "time_updated", "time_archived", "time_idle")
SESSION_TABLES = ("session_v2", "session")


def session_table(names: set[str] | list[str]) -> str | None:
    """Prefer the current OpenCode table. Older installs only have `session`."""
    have = set(names)
    for name in SESSION_TABLES:
        if name in have:
            return name
    return None


def session_query(columns: set[str] | list[str], table: str = "session") -> str | None:
    """Select status columns only. Titles and message text are never read."""
    if table not in SESSION_TABLES:
        return None
    names = set(columns)
    if "time_updated" not in names:
        return None
    wanted = [name for name in SESSION_COLUMNS if name in names]
    where = " WHERE time_archived IS NULL" if "time_archived" in names else ""
    return f"SELECT {', '.join(wanted)} FROM {table}{where} ORDER BY time_updated DESC LIMIT 400"


def _pid_set(processes: dict[str, Any], name: str) -> set[int]:
    raw = processes.get(name) or []
    found: set[int] = set()
    if not isinstance(raw, list):
        return found
    for item in raw:
        try:
            found.add(int(item))
        except (TypeError, ValueError):
            continue
    return found


def _listen_summary(port_map: dict[int, list[str]]) -> tuple[str | None, list[int]]:
    hosts = [host for group in port_map.values() for host in group]
    return classify_hosts(hosts), sorted(port_map)


def decide_quality(
    opencode_listen: str | None,
    chamber_listen: str | None,
    ninfer_listen: str | None,
    ninfer_http: bool,
    ninfer_loaded: bool,
    ninfer_listening: bool,
    chamber_process: bool,
    chamber_health: bool | None,
    sessions_error: bool,
    expected_model: str,
    allow_openchamber_network_access: bool = False,
    probe_errors: list[str] | None = None,
) -> tuple[str, list[str]]:
    problems: list[str] = list(probe_errors or [])
    if opencode_listen == "leak":
        problems.append("opencode listening off loopback")
    if chamber_listen == "leak" and not allow_openchamber_network_access:
        problems.append("openchamber listening off loopback")
    if ninfer_listen == "leak":
        problems.append("ninfer listening off loopback")
    if ninfer_listening and not ninfer_http:
        problems.append("ninfer port open but models probe failed")
    elif ninfer_http and not ninfer_loaded:
        problems.append(f"ninfer up without {expected_model}")
    if chamber_process and chamber_health is False:
        problems.append("openchamber health failed")
    if sessions_error:
        problems.append("opencode database unreadable")
    if problems:
        return "degraded", problems
    return "ok", []


def build_snapshot(cfg: dict[str, Any], facts: dict[str, Any]) -> dict[str, Any]:
    expected = str(cfg.get("expected_model") or "qwen3.8-27b").strip() or "qwen3.8-27b"
    try:
        ninfer_port = int(cfg.get("ninfer_port") or 8080)
    except (TypeError, ValueError):
        ninfer_port = 8080
    processes = facts.get("processes") if isinstance(facts.get("processes"), dict) else {}
    listeners = facts.get("listeners") if isinstance(facts.get("listeners"), list) else []
    oc_pids = _pid_set(processes, "opencode.exe")
    ch_pids = _pid_set(processes, "openchamber.exe")
    crd_pids = _pid_set(processes, "remoting_host.exe")
    oc_listen, oc_ports = _listen_summary(ports_for(oc_pids, listeners))
    ch_listen, ch_ports = _listen_summary(ports_for(ch_pids, listeners))
    ninfer_hosts = [host for host, port, _pid in listeners if port == ninfer_port]
    ni_listen = classify_hosts(ninfer_hosts)
    ni_addr = None
    if ninfer_hosts:
        shown_host = next((host for host in ninfer_hosts if classify_listen(host) == "leak"), ninfer_hosts[0])
        ni_addr = f"{shown_host}:{ninfer_port}"
    http = bool(facts.get("models_http"))
    models = catalog_models(facts.get("models_payload")) if http else []
    match = next((row for row in models if model_matches(str(row.get("model_id") or ""), expected)), None)
    shown = match or (models[0] if models else None)
    listening = bool(ninfer_hosts)
    chamber_process = bool(ch_pids)
    probed = bool(facts.get("chamber_probed"))
    health = chamber_facts(facts.get("chamber_payload")) if probed else None
    if not chamber_process:
        chamber_flag = None
    elif isinstance(health, dict) and health.get("ok"):
        chamber_flag = True
    else:
        chamber_flag = False
    sessions_error = bool(facts.get("sessions_error"))
    if sessions_error:
        sessions: dict[str, Any] = {"known": False, "open": None, "busy": None, "children": None, "active": None}
    else:
        rows = facts.get("sessions")
        sessions = summarize_sessions(rows if isinstance(rows, list) else None, int(facts.get("now_ms") or 0))
    service = parse_service_state(facts.get("service_text") if isinstance(facts.get("service_text"), str) else None)
    crd = crd_status(service, bool(crd_pids), False)
    chamber_network_allowed = cfg.get("allow_openchamber_network_access") is True
    quality, problems = decide_quality(
        oc_listen,
        ch_listen,
        ni_listen,
        http,
        match is not None,
        listening,
        chamber_process,
        chamber_flag,
        sessions_error,
        expected,
        chamber_network_allowed,
        [str(item) for item in facts.get("probe_errors") or []],
    )
    data = {
        "source": "desk",
        "fetched_at": facts.get("fetched_at") or utc_now(),
        "opencode": {
            "up": bool(oc_pids),
            "processes": len(oc_pids),
            "listen": oc_listen,
            "ports": oc_ports,
            "sessions": sessions,
        },
        "openchamber": {
            "up": chamber_process,
            "processes": len(ch_pids),
            "listen": ch_listen,
            "network_access_allowed": chamber_network_allowed,
            "ports": ch_ports,
            "health": health,
        },
        "chrome_remote_desktop": crd,
        "ninfer": {
            "up": http or listening,
            "http": http,
            "listen": ni_listen,
            "addr": ni_addr,
            "loaded": match is not None,
            "model_id": shown.get("model_id") if shown else None,
            "expected": expected,
            "profile": profile_from_nctx(shown.get("n_ctx")) if shown else None,
            "n_ctx": shown.get("n_ctx") if shown else None,
        },
    }
    return {"quality": quality, "problems": problems, "data": data}
