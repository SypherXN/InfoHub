#!/usr/bin/env python3
"""InfoHub module: playit.gg tunnel/agent status for the playit React page.

Uses the official API at https://api.playit.gg with an agent secret key:
  Authorization: agent-key <secret>

The secret can come from config/env or be read from a local playit.toml.
"""

from __future__ import annotations

import json
import os
import re
import sys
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


def read_secret_from_toml(path: str) -> str:
    if not path or not os.path.isfile(path):
        return ""
    try:
        text = open(path, "r", encoding="utf-8").read()
    except OSError:
        return ""
    # Common forms: secret_key = "..." or secret-key = '...'
    m = re.search(r'(?im)^\s*secret[_-]?key\s*=\s*["\']([^"\']+)["\']', text)
    return m.group(1) if m else ""


def merge_settings(stdin_obj: dict[str, Any]) -> dict[str, Any]:
    cfg: dict[str, Any] = {
        "base_url": os.environ.get("PLAYIT_API_URL", "https://api.playit.gg"),
        "secret_key": os.environ.get("PLAYIT_SECRET_KEY")
        or os.environ.get("PLAYIT_AGENT_KEY")
        or "",
        "playit_toml": os.environ.get("PLAYIT_TOML", ""),
        "auth_prefix": os.environ.get("PLAYIT_AUTH_PREFIX", "agent-key"),
    }
    cfg.update(load_local_config())
    settings = stdin_obj.get("settings") or {}
    if isinstance(settings, dict):
        cfg.update({k: v for k, v in settings.items() if v is not None and v != ""})
    cfg["base_url"] = str(cfg.get("base_url") or "https://api.playit.gg").rstrip("/")
    if not cfg.get("secret_key") and cfg.get("playit_toml"):
        cfg["secret_key"] = read_secret_from_toml(str(cfg["playit_toml"]))
    # Also try common local paths if still empty.
    if not cfg.get("secret_key"):
        for candidate in (
            os.path.expanduser("~/.config/playit_gg/playit.toml"),
            os.path.expanduser("~/playit.toml"),
            "/etc/playit/playit.toml",
        ):
            secret = read_secret_from_toml(candidate)
            if secret:
                cfg["secret_key"] = secret
                cfg["playit_toml"] = candidate
                break
    return cfg


def http_post(url: str, payload: dict[str, Any], auth_header: str, timeout: float = 12.0) -> Any:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Authorization": auth_header,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        try:
            body = json.loads(raw) if raw else {"error": e.reason}
        except json.JSONDecodeError:
            body = {"error": raw or e.reason}
        raise RuntimeError(f"{url}: HTTP {e.code}: {body}") from e
    except Exception as e:  # noqa: BLE001
        raise RuntimeError(f"{url}: {e}") from e


def unwrap(result: Any) -> Any:
    """Unwrap playit ApiResult envelopes when present."""
    if not isinstance(result, dict):
        return result
    status = result.get("status")
    if status == "success":
        return result.get("data")
    if status in {"fail", "error"}:
        raise RuntimeError(f"api {status}: {result.get('data')}")
    return result


def connect_address_strings(addrs: Any) -> list[str]:
    out: list[str] = []
    if not isinstance(addrs, list):
        return out
    for item in addrs:
        if isinstance(item, str):
            out.append(item)
            continue
        if not isinstance(item, dict):
            continue
        typ = item.get("type")
        value = item.get("value") if isinstance(item.get("value"), dict) else item
        if typ in {"addr4", "addr6", "ip4", "ip6"} and isinstance(value, dict):
            addr = value.get("address") or value.get("ip")
            if addr:
                out.append(str(addr))
        elif typ in {"domain", "auto"} and isinstance(value, dict):
            name = value.get("domain") or value.get("name") or value.get("address")
            if name:
                out.append(str(name))
        elif value.get("address"):
            out.append(str(value["address"]))
    return out[:6]


def origin_agent_and_local(origin: Any) -> tuple[str | None, str | None]:
    """Agent name + local bind from a v1 tunnel origin."""
    if not isinstance(origin, dict) or origin.get("type") != "agent":
        return None, None
    details = origin.get("details") if isinstance(origin.get("details"), dict) else {}
    agent_name = details.get("name")
    cfg = details.get("config_data") if isinstance(details.get("config_data"), dict) else {}
    fields: dict[str, Any] = {}
    for item in cfg.get("fields") or []:
        if isinstance(item, dict) and item.get("name"):
            fields[str(item["name"])] = item.get("value")
    ip = fields.get("local_ip")
    port = fields.get("local_port")
    local = None
    if ip not in (None, ""):
        local = f"{ip}:{port}" if port not in (None, "") else str(ip)
    return (str(agent_name) if agent_name else None), local


def summarize_tunnel_v1(t: dict[str, Any]) -> dict[str, Any]:
    offline = t.get("offline_reasons") or []
    if not isinstance(offline, list):
        offline = [offline] if offline else []
    enabled = bool(t.get("user_enabled", True))
    online = enabled and len(offline) == 0
    agent_name, local = origin_agent_and_local(t.get("origin"))
    # Older allocation-style fields may also appear via public_allocations.
    addresses = connect_address_strings(t.get("connect_addresses"))
    for alloc in t.get("public_allocations") or []:
        if not isinstance(alloc, dict):
            continue
        details = alloc.get("details") if isinstance(alloc.get("details"), dict) else {}
        for key in ("auto_domain", "ip_hostname", "ip"):
            if details.get(key):
                addresses.append(str(details[key]))
    # de-dupe
    seen: set[str] = set()
    uniq: list[str] = []
    for a in addresses:
        if a not in seen:
            seen.add(a)
            uniq.append(a)

    return {
        "id": t.get("id"),
        "name": t.get("name") or "unnamed",
        "tunnel_type": t.get("tunnel_type"),
        "port_type": t.get("port_type"),
        "port_count": t.get("port_count"),
        "enabled": enabled,
        "online": online,
        "offline_reasons": [str(x) for x in offline],
        "addresses": uniq[:8],
        "agent_name": agent_name,
        "local": local,
    }


def summarize_tunnel_legacy(t: dict[str, Any]) -> dict[str, Any]:
    alloc = t.get("alloc") if isinstance(t.get("alloc"), dict) else {}
    alloc_status = alloc.get("status")
    alloc_data = alloc.get("data") if isinstance(alloc.get("data"), dict) else {}
    addresses: list[str] = []
    if alloc_status == "allocated":
        for key in ("assigned_domain", "ip_hostname", "tunnel_ip"):
            if alloc_data.get(key):
                addresses.append(str(alloc_data[key]))
        port_start = alloc_data.get("port_start")
        port_end = alloc_data.get("port_end")
        if port_start is not None:
            if port_end and port_end != port_start:
                addresses = [f"{a}:{port_start}-{port_end}" if ":" not in a else a for a in addresses]
            else:
                addresses = [f"{a}:{port_start}" if ":" not in str(a) else str(a) for a in addresses]
    origin = t.get("origin") if isinstance(t.get("origin"), dict) else None
    agent_name = None
    local = None
    if isinstance(origin, dict) and origin.get("type") == "agent":
        data = origin.get("data") if isinstance(origin.get("data"), dict) else {}
        agent_name = data.get("agent_name")
        if data.get("local_ip") is not None:
            local = f"{data.get('local_ip')}:{data.get('local_port')}"
    disabled = t.get("disabled_reason")
    active = bool(t.get("active", True))
    online = active and not disabled and alloc_status == "allocated"
    return {
        "id": t.get("id"),
        "name": t.get("name") or "unnamed",
        "tunnel_type": t.get("tunnel_type"),
        "port_type": t.get("port_type"),
        "port_count": t.get("port_count"),
        "enabled": active,
        "online": online,
        "offline_reasons": [str(disabled)] if disabled else ([] if online else [str(alloc_status or "unknown")]),
        "addresses": addresses[:8],
        "agent_name": agent_name,
        "local": local,
        "region": t.get("region") or alloc_data.get("region"),
    }


def summarize_rundata(rd: dict[str, Any]) -> dict[str, Any]:
    tunnels = []
    for t in rd.get("tunnels") or []:
        if not isinstance(t, dict):
            continue
        disabled = t.get("disabled") or t.get("disabled_reason")
        addr = t.get("display_address") or t.get("assigned_domain") or t.get("custom_domain")
        local_ip = t.get("local_ip")
        local_port = t.get("local_port")
        local = None
        if local_ip is not None:
            local = f"{local_ip}:{local_port}" if local_port is not None else str(local_ip)
        tunnels.append(
            {
                "id": t.get("id"),
                "name": t.get("name") or "unnamed",
                "tunnel_type": t.get("tunnel_type") or t.get("tunnel_type_display"),
                "port_type": t.get("port_type") or t.get("proto"),
                "enabled": not bool(disabled),
                "online": not bool(disabled),
                "offline_reasons": [str(disabled)] if disabled else [],
                "addresses": [str(addr)] if addr else [],
                "local": local,
            }
        )
    pending = []
    for p in rd.get("pending") or []:
        if isinstance(p, dict):
            pending.append(
                {
                    "id": p.get("id"),
                    "name": p.get("name"),
                    "status": p.get("status_msg") or "pending",
                    "tunnel_type": p.get("tunnel_type") or p.get("tunnel_type_display"),
                }
            )
    perms = rd.get("permissions") if isinstance(rd.get("permissions"), dict) else {}
    return {
        "agent_id": rd.get("agent_id"),
        "account_status": rd.get("account_status") or perms.get("account_status"),
        "has_premium": perms.get("has_premium"),
        "tunnels": tunnels,
        "pending": pending,
        "notices": [
            {
                "priority": n.get("priority"),
                "message": n.get("message"),
            }
            for n in (rd.get("notices") or [])
            if isinstance(n, dict)
        ][:10],
    }


def main() -> int:
    raw = sys.stdin.read().strip() or "{}"
    try:
        stdin_obj = json.loads(raw)
    except json.JSONDecodeError:
        print(json.dumps({"quality": "error", "error": "invalid stdin json", "data": {}}))
        return 0

    cfg = merge_settings(stdin_obj if isinstance(stdin_obj, dict) else {})
    base = cfg["base_url"]
    secret = str(cfg.get("secret_key") or "")
    prefix = str(cfg.get("auth_prefix") or "agent-key").strip()
    data: dict[str, Any] = {
        "base_url": base,
        "fetched_at": utc_now(),
        "auth_mode": prefix,
        "tunnel_count": 0,
        "online_count": 0,
        "offline_count": 0,
        "tunnels": [],
        "agent": None,
    }

    if not secret:
        print(
            json.dumps(
                {
                    "quality": "error",
                    "error": "PLAYIT_SECRET_KEY / secret_key / playit.toml required",
                    "data": data,
                }
            )
        )
        return 0

    auth = f"{prefix} {secret}" if prefix else secret
    quality = "ok"
    errors: list[str] = []
    tunnels: list[dict[str, Any]] = []

    # Prefer v1 tunnels list (richer offline reasons / connect addresses).
    try:
        payload = unwrap(http_post(f"{base}/v1/tunnels/list", {}, auth))
        if isinstance(payload, dict):
            for t in payload.get("tunnels") or []:
                if isinstance(t, dict):
                    tunnels.append(summarize_tunnel_v1(t))
    except RuntimeError as e:
        errors.append(f"v1/tunnels/list: {e}")
        # Fallback to legacy endpoint
        try:
            payload = unwrap(http_post(f"{base}/tunnels/list", {"tunnel_id": None, "agent_id": None}, auth))
            if isinstance(payload, dict):
                for t in payload.get("tunnels") or []:
                    if isinstance(t, dict):
                        tunnels.append(summarize_tunnel_legacy(t))
                errors = [x for x in errors if not x.startswith("v1/tunnels/list")]
        except RuntimeError as e2:
            errors.append(f"tunnels/list: {e2}")

    # Agent rundata is useful with agent keys; ignore failures for account-scoped keys.
    try:
        rd = unwrap(http_post(f"{base}/v1/agents/rundata", {}, auth))
        if isinstance(rd, dict):
            data["agent"] = summarize_rundata(rd)
            # If tunnels list was empty, fall back to rundata tunnels.
            if not tunnels and data["agent"].get("tunnels"):
                tunnels = list(data["agent"]["tunnels"])
    except RuntimeError as e:
        # Non-fatal unless we have no tunnels either.
        errors.append(f"v1/agents/rundata: {e}")

    data["tunnels"] = tunnels[:50]
    data["tunnel_count"] = len(tunnels)
    data["online_count"] = sum(1 for t in tunnels if t.get("online"))
    data["offline_count"] = sum(1 for t in tunnels if not t.get("online"))

    if data["tunnel_count"] == 0 and not data.get("agent"):
        quality = "error"
    elif data["offline_count"] > 0:
        quality = "degraded"
    elif errors and data["tunnel_count"] == 0:
        quality = "degraded"

    out: dict[str, Any] = {"quality": quality, "data": data}
    if errors:
        out["error"] = "; ".join(errors[:4])
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
