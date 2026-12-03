#!/usr/bin/env python3
"""InfoHub module: Hermes Agent status.

Reports version/update info, gateway state, webapp health, the plugin
inventory (including community installs), skills, cron jobs, MCP servers
and configured platforms. config.yaml holds credentials: only whitelisted
keys are read and none are emitted. Stdlib only.
"""

from __future__ import annotations

import json
import math
import os
import re
import stat
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from typing import Any

DEFAULT_PORT = 9119
CLI_TIMEOUT = 30
HTTP_TIMEOUT = 4
MAX_DESC = 160
MAX_ITEMS = 200
OUTPUT_BUDGET = 60000  # module.json max_output_bytes is 65536
CREATE_NO_WINDOW = 0x08000000
KEY_RE = re.compile(r"^(\s*)([A-Za-z0-9_.-]+):\s*(.*)$")
VERSION_RE = re.compile(r"Hermes Agent v([0-9][^ ]*) \(([^)]*)\)")
PROFILE_SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
ALLOWED_PLATFORM_STATES = {
    "connected",
    "disconnected",
    "connecting",
    "error",
    "disabled",
    "stopped",
    "unknown",
    "running",
    "ok",
    "degraded",
    "starting",
}
START_TIME_TOLERANCE_SECONDS = 60.0


# ---------------------------------------------------------------- primitives


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def epoch_from_hermes(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        seconds = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(seconds) or seconds <= 0:
        return None
    # Hermes writes gateway start_time in hundredths of a second (179627498268
    # for 2026-12-02T21:16:22). Accept seconds, hundredths, milliseconds and
    # microseconds by magnitude: seconds stay below 1e10 until the year 2286.
    if seconds >= 1e14:
        seconds = seconds / 1e6
    elif seconds >= 1e12:
        seconds = seconds / 1e3
    elif seconds >= 1e10:
        seconds = seconds / 100.0
    return seconds


def iso_from_epoch(value: Any) -> str | None:
    seconds = epoch_from_hermes(value)
    if seconds is None:
        return None
    return datetime.fromtimestamp(seconds, timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def as_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(num):
        return None
    try:
        return int(num)
    except (TypeError, ValueError, OverflowError):
        return None


def as_pid(value: Any) -> int | None:
    pid = as_int(value)
    if pid is None or pid <= 0 or pid > 0xFFFFFFFF:
        return None
    return pid


def clamp(value: Any, limit: int = MAX_DESC) -> str:
    text = " ".join(str(value or "").split())
    return text[: limit - 1] + "\u2026" if len(text) > limit else text


def read_json(path: str) -> Any:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def scalar(text: str) -> Any:
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        return text[1:-1]
    low = text.lower()
    if low in ("true", "yes"):
        return True
    if low in ("false", "no"):
        return False
    if low in ("null", "~", ""):
        return None
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    if re.fullmatch(r"-?\d+\.\d+", text):
        return float(text)
    return text


def parse_yaml(text: str) -> dict[str, Any]:
    """Indentation-aware scan of simple mappings (no lists, no multi-line)."""
    root: dict[str, Any] = {}
    stack: list[tuple[int, dict[str, Any]]] = [(-1, root)]
    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        match = KEY_RE.match(raw)
        if not match:
            continue
        indent = len(match.group(1))
        key, rest = match.group(2), match.group(3)
        while len(stack) > 1 and indent <= stack[-1][0]:
            stack.pop()
        parent = stack[-1][1]
        if rest == "":
            node: dict[str, Any] = {}
            parent[key] = node
            stack.append((indent, node))
        else:
            parent[key] = scalar(rest)
    return root


# ---------------------------------------------------------------- subprocess


def profile_from_home(home: str) -> str:
    lowered = home.lower().rstrip("\\/")
    for suffix in ("appdata\\local\\hermes", "appdata/local/hermes"):
        if lowered.endswith(suffix):
            return os.path.dirname(os.path.dirname(os.path.dirname(home.rstrip("\\/"))))
    return ""


def child_env(home: str) -> dict[str, str]:
    """Hermes resolves its home from HERMES_HOME; a SYSTEM task has no profile."""
    env = dict(os.environ)
    windir = env.get("SYSTEMROOT") or env.get("WINDIR") or r"C:\Windows"
    env.update(
        {
            "HOME": home,
            "HERMES_HOME": home,
            "SYSTEMROOT": windir,
            "WINDIR": windir,
            "COMSPEC": env.get("COMSPEC") or os.path.join(windir, "System32", "cmd.exe"),
            "PATHEXT": env.get("PATHEXT") or ".COM;.EXE;.BAT;.CMD",
            "TEMP": env.get("TEMP") or os.path.join(windir, "Temp"),
            "TMP": env.get("TMP") or os.path.join(windir, "Temp"),
            "NO_COLOR": "1",
            "PYTHONIOENCODING": "utf-8",
        }
    )
    profile = profile_from_home(home)
    if profile:
        env["USERPROFILE"] = profile
        env["APPDATA"] = os.path.join(profile, "AppData", "Roaming")
        env["LOCALAPPDATA"] = os.path.join(profile, "AppData", "Local")
    return env
def cli_run(exe: str, args: list[str], home: str) -> tuple[bool, str]:
    flags = CREATE_NO_WINDOW if os.name == "nt" else 0
    try:
        proc = subprocess.run(
            [exe, *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=CLI_TIMEOUT,
            env=child_env(home),
            creationflags=flags,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)[:300]
    if proc.returncode != 0:
        return False, (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()[:300]
    return True, proc.stdout


def fetch_json(url: str) -> Any:
    try:
        with urllib.request.urlopen(url, timeout=HTTP_TIMEOUT) as resp:
            return json.loads(resp.read().decode("utf-8", "replace"))
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------- collectors


def collect_version(home: str) -> dict[str, Any]:
    exe = os.path.join(home, "bin", "hermes.exe" if os.name == "nt" else "hermes")
    info: dict[str, Any] = {"cli": os.path.isfile(exe)}
    if not info["cli"]:
        return info
    ok, text = cli_run(exe, ["--version"], home)
    info["ok"] = ok
    if not ok:
        info["error"] = text
        return info
    match = VERSION_RE.search(text)
    if match:
        info["version"] = match.group(1)
        info["release_date"] = match.group(2)
        parts = [p.strip() for p in text.splitlines()[0].split("\u00b7")]
        if len(parts) >= 3:
            info["channel"] = parts[1]
            info["revision"] = parts[2].replace("local ", "")
    for line in text.splitlines():
        if ":" not in line:
            if "up to date" in line.lower():
                info["update"] = "Up to date"
            continue
        key, value = line.split(":", 1)
        key, value = key.strip().lower(), value.strip()
        if key == "install directory":
            info["install_dir"] = value
        elif key == "install method":
            info["install_method"] = value
        elif key == "python":
            info["python"] = value
        elif key == "openai sdk":
            info["openai_sdk"] = value
    return info


def collect_gateway(home: str, status: dict[str, Any] | None) -> dict[str, Any]:
    state = read_json(os.path.join(home, "gateway_state.json")) or {}
    conns = read_json(os.path.join(home, "gateway-connections.json")) or {}
    gateway = {
        "running": bool((status or {}).get("gateway_running", state.get("gateway_state") == "running")),
        "state": (status or {}).get("gateway_state") or state.get("gateway_state"),
        "pid": as_int(state.get("pid")),
        "started_at": iso_from_epoch(state.get("start_time")),
        "active_agents": as_int(state.get("active_agents")) or 0,
        "restart_requested": bool(state.get("restart_requested")),
        "exit_reason": state.get("exit_reason") or None,
        "connections": len(conns.get("connections") or []),
    }
    if gateway["started_at"]:
        try:
            started = datetime.fromisoformat(gateway["started_at"].replace("Z", "+00:00"))
            gateway["uptime_seconds"] = max(0, int((datetime.now(timezone.utc) - started).total_seconds()))
        except ValueError:
            pass
    return gateway


def _lstat_non_link(path: str) -> os.stat_result | None:
    try:
        if os.path.islink(path):
            return None
        st = os.lstat(path)
    except OSError:
        return None
    if os.name == "nt" and getattr(st, "st_file_attributes", 0) & 0x0400:  # FILE_ATTRIBUTE_REPARSE_POINT
        return None
    return st


def read_safe_json(base_dir: str, filename: str, max_bytes: int = 262144) -> Any:
    path = os.path.join(base_dir, filename)
    st = _lstat_non_link(path)
    if st is None or not stat.S_ISREG(st.st_mode) or st.st_size > max_bytes:
        return None
    try:
        real_base = os.path.realpath(base_dir)
        real_path = os.path.realpath(path)
        if real_path == real_base or os.path.commonpath([real_base, real_path]) != real_base:
            return None
        with open(real_path, "r", encoding="utf-8") as fh:
            raw = fh.read(max_bytes + 1)
        if len(raw.encode("utf-8")) > max_bytes:
            return None
        return json.loads(raw)
    except (OSError, ValueError):
        return None


def verify_pid_identity(pid: int | None, expected_start_epoch: float | None = None) -> str:
    """Return 'alive' (proven), 'dead' (missing/exited/reused), or 'unverified'."""
    pid = as_pid(pid)
    if pid is None:
        return "unverified"
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        class FILETIME(ctypes.Structure):
            _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel32.GetExitCodeProcess.restype = wintypes.BOOL
        kernel32.GetProcessTimes.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(FILETIME),
            ctypes.POINTER(FILETIME),
            ctypes.POINTER(FILETIME),
            ctypes.POINTER(FILETIME),
        ]
        kernel32.GetProcessTimes.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            err = ctypes.get_last_error()
            return "dead" if err == 87 else "unverified"  # 87 = ERROR_INVALID_PARAMETER
        try:
            code = wintypes.DWORD()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return "unverified"
            if code.value != 259:  # STILL_ACTIVE
                return "dead"
            if expected_start_epoch is None:
                return "unverified"
            creation, exit_t, kernel_t, user_t = FILETIME(), FILETIME(), FILETIME(), FILETIME()
            if not kernel32.GetProcessTimes(
                handle, ctypes.byref(creation), ctypes.byref(exit_t), ctypes.byref(kernel_t), ctypes.byref(user_t)
            ):
                return "unverified"
            ft = (creation.dwHighDateTime << 32) | creation.dwLowDateTime
            proc_start_epoch = (ft - 116444736000000000) / 1e7
            if abs(proc_start_epoch - expected_start_epoch) > START_TIME_TOLERANCE_SECONDS:
                return "dead"  # PID reused by a different process
            return "alive"
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return "unverified"
    except ProcessLookupError:
        return "dead"
    except OSError:
        return "unverified"


def status_gateway_running(status: dict[str, Any] | None) -> bool | None:
    if not isinstance(status, dict):
        return None
    if isinstance(status.get("gateway_running"), bool):
        return status["gateway_running"]
    if isinstance(status.get("gateway_state"), str):
        st = status["gateway_state"].strip().lower()
        if st == "running":
            return True
        if st in ("stopped", "down", "exited", "inactive", "dead"):
            return False
        if st == "unknown":
            return None
    components = status.get("components")
    comp = components.get("gateway") if isinstance(components, dict) else None
    if isinstance(comp, dict):
        if isinstance(comp.get("running"), bool):
            return comp["running"]
        if isinstance(comp.get("state"), str):
            st = comp["state"].strip().lower()
            if st == "running":
                return True
            if st in ("stopped", "down", "exited", "inactive", "dead"):
                return False
            if st == "unknown":
                return None
        if isinstance(comp.get("status"), str):
            st = comp["status"].strip().lower()
            if st in ("ok", "running", "healthy"):
                return True
            if st in ("stopped", "down", "error", "unhealthy"):
                return False
            if st == "unknown":
                return None
    return None


def format_bot_name(profile_id: str) -> str:
    if profile_id == "default":
        return "Hermes"
    return profile_id.replace("-", " ").replace("_", " ").title()


def extract_bot_platforms(state: dict[str, Any], profile_id: str, shared: bool) -> list[dict[str, str]]:
    raw = state.get("platforms")
    if not isinstance(raw, dict):
        return []
    platforms: list[dict[str, str]] = []
    for key, val in raw.items():
        key_str = str(key)
        if ":" in key_str:
            owner, plat_name = key_str.split(":", 1)
            if owner != profile_id:
                continue
        else:
            if shared and profile_id != "default":
                continue
            plat_name = key_str
        plat_name = clamp(plat_name, 60)
        if not plat_name:
            continue
        st: Any = None
        if isinstance(val, dict):
            st = val.get("state") or val.get("status")
            if st is None and isinstance(val.get("connected"), bool):
                st = "connected" if val["connected"] else "disconnected"
        elif isinstance(val, bool):
            st = "connected" if val else "disconnected"
        elif isinstance(val, str):
            st = val
        if st is not None:
            norm = str(st).strip().lower()
            safe_state = norm if norm in ALLOWED_PLATFORM_STATES else "unknown"
            platforms.append({"name": plat_name, "state": safe_state})
    return sorted(platforms, key=lambda p: p["name"])


def inspect_runtime(base_dir: str, filename: str, status: dict[str, Any] | None = None, is_base: bool = False) -> dict[str, Any]:
    raw = read_safe_json(base_dir, filename)
    status_running = status_gateway_running(status) if is_base else None
    if not isinstance(raw, dict):
        if is_base and status_running is True:
            return {"status": "running", "live_mux": False, "state": {}, "has_state": False}
        if is_base and status_running is False:
            return {"status": "stopped", "live_mux": False, "state": {}, "has_state": False}
        return {"status": "unknown", "live_mux": False, "state": {}, "has_state": False}

    gw_state = str(raw.get("gateway_state") or "").strip().lower()
    pid = as_pid(raw.get("pid"))
    start_epoch = epoch_from_hermes(raw.get("start_time"))
    dated_consistent = start_epoch is not None and start_epoch <= time.time() + START_TIME_TOLERANCE_SECONDS
    pid_identity = verify_pid_identity(pid, start_epoch if dated_consistent else None)

    status_pid = None
    if is_base and isinstance(status, dict):
        status_pid = as_pid(status.get("pid"))
        if status_pid is None:
            components = status.get("components")
            gw_comp = components.get("gateway") if isinstance(components, dict) else None
            if isinstance(gw_comp, dict):
                status_pid = as_pid(gw_comp.get("pid"))
    pid_mismatch = status_pid is not None and pid is not None and status_pid != pid

    if is_base and status_running is False:
        return {"status": "stopped", "live_mux": False, "state": {}, "has_state": True}

    if gw_state in ("stopped", "exited", "inactive", "dead") or (raw.get("exit_reason") and gw_state != "running"):
        if is_base and status_running is True:
            return {"status": "unknown", "live_mux": False, "state": {}, "has_state": True}
        return {"status": "stopped", "live_mux": False, "state": {}, "has_state": True}

    if gw_state == "running":
        if pid_identity == "dead" or pid_mismatch:
            return {"status": "unknown" if status_running is True else "stopped", "live_mux": False, "state": {}, "has_state": True}
        if is_base:
            if status_running is True and pid_identity == "alive" and dated_consistent:
                return {"status": "running", "live_mux": True, "state": raw, "has_state": True}
            if status_running is True:
                return {"status": "running", "live_mux": False, "state": {}, "has_state": True}
            return {"status": "unknown", "live_mux": False, "state": {}, "has_state": True}
        if pid_identity == "alive":
            return {"status": "running", "live_mux": False, "state": raw, "has_state": True}
        return {"status": "unknown", "live_mux": False, "state": {}, "has_state": True}

    if is_base and status_running is True:
        return {"status": "running", "live_mux": False, "state": {}, "has_state": True}
    return {"status": "unknown", "live_mux": False, "state": {}, "has_state": True}


def is_safe_profile_dir(profiles_dir: str, entry: str) -> str | None:
    if entry == "default" or entry.startswith(".") or not PROFILE_SLUG_RE.fullmatch(entry):
        return None
    candidate = os.path.join(profiles_dir, entry)
    st = _lstat_non_link(candidate)
    if st is None or not stat.S_ISDIR(st.st_mode):
        return None
    try:
        real_base = os.path.realpath(profiles_dir)
        real_cand = os.path.realpath(candidate)
        if real_cand == real_base or os.path.commonpath([real_base, real_cand]) != real_base:
            return None
    except (OSError, ValueError):
        return None
    return real_cand


def discover_profiles(home: str, base_rt: dict[str, Any]) -> tuple[list[str], dict[str, str]]:
    dir_profiles: dict[str, str] = {}
    profiles_dir = os.path.join(home, "profiles")
    st = _lstat_non_link(profiles_dir)
    if st is not None and stat.S_ISDIR(st.st_mode):
        try:
            real_home = os.path.realpath(home)
            real_profiles = os.path.realpath(profiles_dir)
            if real_profiles != real_home and os.path.commonpath([real_home, real_profiles]) == real_home:
                entries = os.listdir(real_profiles)
            else:
                entries = []
        except (OSError, ValueError):
            entries = []
        for entry in entries:
            safe_dir = is_safe_profile_dir(real_profiles, entry)
            if safe_dir:
                dir_profiles[entry] = safe_dir
    names: set[str] = set(dir_profiles.keys())
    if base_rt.get("live_mux"):
        base_state = base_rt.get("state") or {}
        served = base_state.get("served_profiles")
        if isinstance(served, list):
            for item in served:
                if isinstance(item, str) and item != "default" and PROFILE_SLUG_RE.fullmatch(item):
                    names.add(item)
        parked = base_state.get("parked_profiles")
        if isinstance(parked, (dict, list)):
            for item in parked:
                if isinstance(item, str) and item != "default" and PROFILE_SLUG_RE.fullmatch(item):
                    names.add(item)
    return ["default", *sorted(names)], dir_profiles


def collect_bots(home: str, status: dict[str, Any] | None) -> list[dict[str, Any]]:
    base_rt = inspect_runtime(home, "gateway_state.json", status=status, is_base=True)
    base_state = base_rt.get("state") or {}
    served: set[str] = set()
    parked: set[str] = set()
    if base_rt["live_mux"]:
        raw_served = base_state.get("served_profiles")
        if isinstance(raw_served, list):
            served = {p for p in raw_served if isinstance(p, str) and (p == "default" or PROFILE_SLUG_RE.fullmatch(p))}
        raw_parked = base_state.get("parked_profiles")
        if isinstance(raw_parked, (dict, list)):
            parked = {p for p in raw_parked if isinstance(p, str) and (p == "default" or PROFILE_SLUG_RE.fullmatch(p))}
    mux_has_others = any(p != "default" for p in (served | parked))

    profile_ids, dir_profiles = discover_profiles(home, base_rt)
    bots: list[dict[str, Any]] = []
    for profile_id in profile_ids:
        bot: dict[str, Any] = {"id": profile_id, "name": format_bot_name(profile_id)}
        if profile_id == "default":
            if base_rt["live_mux"]:
                if "default" in parked and "default" not in served:
                    bot["status"] = "stopped"
                    bot["transport"] = "shared"
                else:
                    bot["status"] = "running"
                    bot["transport"] = "shared" if mux_has_others else "standalone"
                    plats = extract_bot_platforms(base_state, profile_id, shared=mux_has_others)
                    if plats:
                        bot["platforms"] = plats
            else:
                bot["status"] = base_rt["status"]
            bots.append(bot)
            continue

        profile_dir = dir_profiles.get(profile_id)
        own_rt = inspect_runtime(profile_dir, "gateway_state.json", is_base=False) if profile_dir else {"status": "unknown", "live_mux": False, "state": {}, "has_state": False}
        if own_rt["status"] == "running":
            bot["status"] = "running"
            bot["transport"] = "standalone"
            plats = extract_bot_platforms(own_rt["state"], profile_id, shared=False)
            if plats:
                bot["platforms"] = plats
        elif base_rt["live_mux"] and profile_id in served:
            bot["status"] = "running"
            bot["transport"] = "shared"
            plats = extract_bot_platforms(base_state, profile_id, shared=True)
            if plats:
                bot["platforms"] = plats
        elif base_rt["live_mux"] and profile_id in parked:
            bot["status"] = "stopped"
            bot["transport"] = "shared"
        elif own_rt["status"] == "stopped":
            bot["status"] = "stopped"
        else:
            bot["status"] = "unknown"
        bots.append(bot)
    return bots


def collect_webapp(cfg: dict[str, Any]) -> dict[str, Any]:
    web = cfg.get("webapp") or {}
    port = as_int(web.get("port")) or DEFAULT_PORT
    host = str(web.get("host") or "127.0.0.1")
    if host in ("0.0.0.0", "::", "[::]"):
        host = "127.0.0.1"
    info: dict[str, Any] = {
        "enabled": bool(web.get("enabled", True)),
        "host": web.get("host"),
        "port": port,
        "public_url": web.get("public_url") or "",
    }
    status = fetch_json(f"http://{host}:{port}/api/status")
    info["reachable"] = isinstance(status, dict)
    if not isinstance(status, dict):
        return info, None
    info["version"] = status.get("version")
    info["overall"] = status.get("overall")
    info["auth_required"] = bool(status.get("auth_required"))
    info["auth_providers"] = [str(p) for p in (status.get("auth_providers") or [])]
    info["error_count"] = as_int(((status.get("components") or {}).get("dashboard") or {}).get("recent_unhandled_errors")) or 0
    info["components"] = [
        {"name": name, "status": (val or {}).get("status"), "state": (val or {}).get("state")}
        for name, val in (status.get("components") or {}).items()
        if isinstance(val, dict)
    ]
    info["platforms"] = {
        "configured": as_int(((status.get("components") or {}).get("platforms") or {}).get("configured")) or 0,
        "connected": as_int(((status.get("components") or {}).get("platforms") or {}).get("connected")) or 0,
    }
    return info, status


def read_text(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


def read_frontmatter(path: str) -> dict[str, str]:
    lines = read_text(path).splitlines()[:80]
    out: dict[str, str] = {}
    if not lines or lines[0].strip() != "---":
        return out
    for line in lines[1:]:
        if line.strip() == "---":
            break
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        out[key.strip().lower()] = value
    return out


def scan_manifests(home: str) -> list[dict[str, str]]:
    base = os.path.join(home, "hermes-agent", "plugins")
    found: list[dict[str, str]] = []
    try:
        categories = sorted(os.listdir(base))
    except OSError:
        return found
    for category in categories:
        cdir = os.path.join(base, category)
        if category.startswith(("_", ".")) or not os.path.isdir(cdir):
            continue
        try:
            children = sorted(os.listdir(cdir))
        except OSError:
            continue
        for child in ["", *children]:
            path = os.path.join(cdir, child, "plugin.yaml") if child else os.path.join(cdir, "plugin.yaml")
            if not os.path.isfile(path):
                continue
            data = parse_yaml(read_text(path))
            if not data.get("name"):
                continue
            found.append(
                {
                    "name": str(data["name"]),
                    "version": str(data.get("version") or ""),
                    "kind": str(data.get("kind") or ""),
                    "category": category,
                    "description": clamp(data.get("description")),
                }
            )
    return found


def collect_plugins(home: str) -> dict[str, Any]:
    manifests = scan_manifests(home)
    meta = read_json(os.path.join(home, "plugins", ".install-metadata.json")) or {}
    exe = os.path.join(home, "bin", "hermes.exe" if os.name == "nt" else "hermes")
    rows: list[dict[str, Any]] = []
    cli_error = ""
    if os.path.isfile(exe):
        ok, text = cli_run(exe, ["plugins", "list", "--json"], home)
        if ok:
            try:
                parsed = json.loads(text)
                rows = [r for r in parsed if isinstance(r, dict)]
            except ValueError:
                cli_error = "plugin list returned invalid json"
        else:
            cli_error = text
    else:
        cli_error = "hermes CLI not found"

    used: set[int] = set()
    items: list[dict[str, Any]] = []

    def matches(manifest: dict[str, Any], name: str) -> bool:
        """Bundled CLI ids carry their category prefix (browser-browser-use)."""
        cname = manifest["name"]
        return name == cname or name == f"{manifest['category']}-{cname}" or name.endswith("-" + cname)

    def pick(name: str, version: str) -> dict[str, Any] | None:
        for cand in manifests:
            if id(cand) in used or not matches(cand, name):
                continue
            if cand["version"] == version or not version:
                used.add(id(cand))
                return cand
        return None

    for row in rows:
        name = str(row.get("name") or "")
        version = str(row.get("version") or "")
        manifest = pick(name, version)
        extra = meta.get(name) if isinstance(meta, dict) else None
        extra = extra if isinstance(extra, dict) else {}
        catalog = extra.get("catalog") if isinstance(extra.get("catalog"), dict) else {}
        source = str(row.get("source") or "")
        items.append(
            {
                "name": name,
                "version": version,
                "status": str(row.get("status") or "unknown"),
                "kind": (manifest or {}).get("kind") or "",
                "category": (manifest or {}).get("category") or "other",
                "description": clamp(row.get("description") or (manifest or {}).get("description")),
                "source": source,
                "tier": catalog.get("tier") or ("community" if source.startswith(("git", "catalog:community")) else "bundled"),
                "pinned": bool(extra.get("pinned")) or bool(catalog),
                "revision": str(extra.get("revision") or catalog.get("sha") or "")[:12],
            }
        )
    # The CLI list is authoritative for what is installed. Manifests only enrich it,
    # and stand in as rows only when the CLI could not be queried at all.
    if not rows:
        for manifest in manifests:
            if id(manifest) in used:
                continue
            items.append(
                {
                    "name": manifest["name"],
                    "version": manifest["version"],
                    "status": "unknown",
                    "kind": manifest["kind"],
                    "category": manifest["category"],
                    "description": manifest["description"],
                    "source": "bundled",
                    "tier": "bundled",
                    "pinned": False,
                    "revision": "",
                }
            )

    items.sort(key=lambda item: (item["category"], item["name"]))
    if len(items) > MAX_ITEMS:
        items = items[:MAX_ITEMS]

    groups: dict[str, dict[str, int]] = {}
    for item in items:
        group = groups.setdefault(item["category"], {"category": item["category"], "total": 0, "enabled": 0})
        group["total"] += 1
        if item["status"] == "enabled":
            group["enabled"] += 1

    enabled = sum(1 for item in items if item["status"] == "enabled")
    disabled = [item["name"] for item in items if item["status"] == "not enabled"]
    community = [item["name"] for item in items if item["tier"] == "community"]
    return {
        "total": len(items),
        "enabled": enabled,
        "disabled_count": len(disabled),
        "disabled": disabled,
        "community": community,
        "cli_ok": not cli_error,
        "cli_error": cli_error,
        "by_category": sorted(groups.values(), key=lambda g: (-g["total"], g["category"])),
        "items": items,
    }


def collect_skills(home: str) -> dict[str, Any]:
    base = os.path.join(home, "skills")
    items: list[dict[str, str]] = []
    try:
        categories = sorted(os.listdir(base))
    except OSError:
        categories = []
    for category in categories:
        cdir = os.path.join(base, category)
        if category.startswith(".") or not os.path.isdir(cdir):
            continue
        try:
            entries = sorted(os.listdir(cdir))
        except OSError:
            continue
        for entry in entries:
            path = os.path.join(cdir, entry, "SKILL.md")
            if not os.path.isfile(path):
                continue
            front = read_frontmatter(path)
            items.append(
                {
                    "name": front.get("name") or entry,
                    "category": category,
                    "description": clamp(front.get("description")),
                }
            )
    groups: dict[str, int] = {}
    for item in items:
        groups[item["category"]] = groups.get(item["category"], 0) + 1
    return {
        "total": len(items),
        "by_category": [{"category": name, "count": count} for name, count in sorted(groups.items(), key=lambda kv: (-kv[1], kv[0]))],
        "items": items[:MAX_ITEMS],
    }


def collect_cron(home: str) -> dict[str, Any]:
    raw = read_json(os.path.join(home, "cron", "jobs.json")) or {}
    jobs = [j for j in (raw.get("jobs") or []) if isinstance(j, dict)]
    items = []
    for job in jobs:
        schedule = job.get("schedule") if isinstance(job.get("schedule"), dict) else {}
        items.append(
            {
                "id": job.get("id"),
                "name": job.get("name"),
                "schedule": schedule.get("expr") or job.get("schedule_display") or "",
                "enabled": bool(job.get("enabled")),
                "state": job.get("state"),
                "deliver": job.get("deliver"),
                "next_run_at": job.get("next_run_at"),
                "last_run_at": job.get("last_run_at"),
                "last_status": job.get("last_status"),
                "failure_streak": as_int(job.get("failure_streak")) or 0,
            }
        )
    return {
        "total": len(items),
        "enabled": sum(1 for item in items if item["enabled"]),
        "failed": [item["name"] for item in items if item["enabled"] and (item["last_status"] in ("failed", "error") or item["failure_streak"] > 0)],
        "updated_at": raw.get("updated_at"),
        "items": items,
    }


def collect_integrations(cfg: dict[str, Any]) -> dict[str, Any]:
    mcp = []
    for name, value in (cfg.get("mcp_servers") or {}).items():
        if not isinstance(value, dict):
            continue
        mcp.append(
            {
                "name": name,
                "url": clamp(value.get("url"), 120),
                "enabled": bool(value.get("enabled", True)),
                "auth": clamp(value.get("auth"), 40),
            }
        )
    platforms = []
    for name, value in (cfg.get("platforms") or {}).items():
        if not isinstance(value, dict):
            continue
        extra = value.get("extra") if isinstance(value.get("extra"), dict) else {}
        platforms.append(
            {
                "name": name,
                "enabled": bool(value.get("enabled")),
                "port": as_int(extra.get("port")),
            }
        )
    model = cfg.get("model") if isinstance(cfg.get("model"), dict) else {}
    return {
        "mcp_servers": sorted(mcp, key=lambda m: m["name"]),
        "platforms": sorted(platforms, key=lambda p: p["name"]),
        "model": {"default": model.get("default") or model.get("model"), "provider": model.get("provider")},
    }


# ---------------------------------------------------------------- entrypoint


def load_local_config() -> dict[str, Any]:
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def resolve_home(settings: dict[str, Any]) -> str:
    configured = str(settings.get("hermes_home") or "").strip()
    candidates: list[str] = []
    if configured:
        candidates.append(os.path.expandvars(os.path.expanduser(configured)))
    local = os.environ.get("LOCALAPPDATA", "").strip()
    if local:
        candidates.append(os.path.join(local, "hermes"))
    userprofile = os.environ.get("USERPROFILE", "").strip()
    if userprofile:
        candidates.append(os.path.join(userprofile, "AppData", "Local", "hermes"))
    if os.name == "nt":
        import glob

        candidates.extend(sorted(glob.glob(r"C:\Users\*\AppData\Local\hermes"))[:5])
    for candidate in candidates:
        if candidate and os.path.isfile(os.path.join(candidate, "config.yaml")):
            return candidate
    return configured if configured and os.path.isdir(configured) else ""


def fit_payload(payload: dict[str, Any], limit: int = OUTPUT_BUDGET) -> dict[str, Any]:
    def size() -> int:
        # Match main(): json.dumps defaults to ensure_ascii=True (escaped ASCII bytes).
        return len(json.dumps(payload).encode("ascii"))

    if size() <= limit:
        return payload
    for item in (payload.get("plugins") or {}).get("items") or []:
        item["description"] = ""
    for item in (payload.get("skills") or {}).get("items") or []:
        item["description"] = ""
    if size() <= limit:
        return payload
    plugins = payload.get("plugins") or {}
    plugins["items"] = (plugins.get("items") or [])[:60]
    skills = payload.get("skills") or {}
    skills["items"] = (skills.get("items") or [])[:24]
    if size() <= limit:
        return payload
    for bot in payload.get("bots") or []:
        bot.pop("platforms", None)
    if size() <= limit:
        return payload
    cron = payload.get("cron") or {}
    if isinstance(cron.get("items"), list):
        cron["items"] = cron["items"][:24]
    if isinstance(plugins.get("items"), list):
        plugins["items"] = []
    if isinstance(skills.get("items"), list):
        skills["items"] = []
    if size() <= limit:
        return payload
    bots = payload.get("bots")
    if isinstance(bots, list) and bots:
        while bots and size() > limit:
            bots.pop()
        notes = payload.get("notes")
        if isinstance(notes, list):
            notes.append("bot list truncated to fit output budget")
    return payload


def collect(settings: dict[str, Any]) -> dict[str, Any]:
    home = resolve_home(settings)
    out: dict[str, Any] = {
        "hermes": {"home": home, "found": bool(home)},
        "collected_at": utc_now(),
    }
    if not home:
        return out

    cfg = parse_yaml(read_text(os.path.join(home, "config.yaml")))
    out["hermes"]["config_found"] = bool(cfg)

    version = collect_version(home)
    out["hermes"].update(version)

    webapp, status = collect_webapp(cfg)
    out["webapp"] = webapp
    out["gateway"] = collect_gateway(home, status)
    out["bots"] = collect_bots(home, status)
    out["plugins"] = collect_plugins(home)
    out["skills"] = collect_skills(home)
    out["cron"] = collect_cron(home)
    out.update(collect_integrations(cfg))

    if not out["hermes"].get("version") and isinstance(status, dict):
        out["hermes"]["version"] = status.get("version")
    if not out["hermes"].get("release_date") and isinstance(status, dict):
        out["hermes"]["release_date"] = status.get("release_date")

    notes: list[str] = []
    if not out["plugins"]["cli_ok"]:
        notes.append(f"plugin status from manifests only: {out['plugins']['cli_error']}")
    if not out["hermes"].get("cli"):
        notes.append("hermes CLI not found in bin/")
    if out["webapp"].get("error_count", 0) and out["webapp"].get("error_count", 0) > 0:
        notes.append(f"{out['webapp']['error_count']} recent unhandled dashboard error(s)")
    out["notes"] = notes
    return out


def main() -> None:
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw or "{}")
    except ValueError:
        payload = {}
    settings = payload.get("settings") if isinstance(payload, dict) else {}
    settings = settings if isinstance(settings, dict) else {}
    settings = {**load_local_config(), **{k: v for k, v in settings.items() if v not in (None, "")}}

    try:
        data = collect(settings)
    except Exception as exc:  # never break the agent loop on a collector bug
        print(json.dumps({"quality": "error", "data": {}, "error": f"hermes collector failed: {exc}"[:300]}))
        return

    if not data["hermes"]["found"]:
        print(json.dumps({"quality": "error", "data": data, "error": "hermes home not found; set hermes_home in config.json"}))
        return

    gateway = data.get("gateway") or {}
    webapp = data.get("webapp") or {}
    failing_cron = (data.get("cron") or {}).get("failed") or []
    errors: list[str] = []
    if not gateway.get("running"):
        errors.append("gateway not running")
    if not webapp.get("reachable"):
        errors.append("webapp not reachable")
    if webapp.get("overall") and webapp.get("overall") != "ok":
        errors.append(f"webapp overall {webapp['overall']}")
    if failing_cron:
        errors.append("cron job failing: " + ", ".join(str(n) for n in failing_cron[:3]))

    quality = "degraded" if errors else "ok"
    data["collected_at"] = utc_now()
    # ASCII-only output: the module runs under the Windows console codepage (cp1252),
    # where plugin/marketplace text with non-ASCII characters would raise on print.
    print(json.dumps({"quality": quality, "data": fit_payload(data), "error": "; ".join(errors) or None}))


if __name__ == "__main__":
    main()




