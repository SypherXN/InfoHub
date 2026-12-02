#!/usr/bin/env python3
"""InfoHub module: Minecraft server status.

Server List Ping (modern handshake + status request), java process lookup,
latest.log tail counts, and crash-report summary. Reads only server-ip,
server-port, and max-players from server.properties; console access is not
implemented. Stdlib only, Python 3.12 on Windows or anywhere for tests.
"""

from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from typing import Any

PROTOCOL_VERSION = 767
DEFAULT_PORT = 25565
LOG_TAIL_BYTES = 200 * 1024
MAX_NAMES = 20
MAX_TEXT = 200
CONFIG_KEYS = ("server-ip", "server-port", "max-players")
CREATE_NO_WINDOW = 0x08000000
SECTION_RE = re.compile("\u00a7.")
CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
LEVEL_RE = re.compile(r"\[[^\]]*/(ERROR|WARN|WARNING)\]")
MAX_ACTIVITY = 30
MAX_CHAT = 120
OUTPUT_BUDGET = 30000  # module.json max_output_bytes is 32768
LOG_LINE_RE = re.compile(r"^\[(\d{2}):(\d{2}):(\d{2})(?: [A-Z]+)?\](?: \[[^\]]*\])?: (.*)$")
CHAT_RE = re.compile(r"^<([^<>\s]+)> (.+)$")
JOIN_RE = re.compile(r"^([^<>\s]+) joined the game(?: \(formerly known as [^)]*\))?$")
LEAVE_RE = re.compile(r"^([^<>\s]+) left the game(?: \(formerly known as [^)]*\))?$")

WINDOWS_PS_SCRIPT = (
    "Get-CimInstance Win32_Process -Filter \"Name='java.exe'\" | "
    "Select-Object ProcessId,CommandLine,WorkingSetSize,"
    "@{Name='UptimeSeconds';Expression={if ($_.CreationDate) "
    "{[int](((Get-Date) - $_.CreationDate).TotalSeconds)} else {$null}}} | "
    "ConvertTo-Json -Compress"
)


# ---------------------------------------------------------------- time / text


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def iso_from_epoch(value: Any) -> str | None:
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        return None
    if seconds <= 0:
        return None
    return datetime.fromtimestamp(seconds, timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def as_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def clean_text(value: Any, limit: int = MAX_TEXT) -> str:
    text = SECTION_RE.sub("", str(value or ""))
    text = CONTROL_RE.sub("", text)
    return " ".join(text.split())[:limit]


def chat_text(node: Any) -> str:
    """Flatten a Minecraft chat component (dict/list/JSON string) to text."""
    if isinstance(node, str):
        stripped = node.strip()
        if stripped.startswith(("{", "[")):
            try:
                return chat_text(json.loads(stripped))
            except json.JSONDecodeError:
                return node
        return node
    if isinstance(node, list):
        return "".join(chat_text(item) for item in node)
    if isinstance(node, dict):
        parts: list[str] = []
        text = node.get("text")
        if isinstance(text, str):
            parts.append(text)
        elif text is not None:
            parts.append(chat_text(text))
        extra = node.get("extra")
        if isinstance(extra, list):
            parts.append("".join(chat_text(item) for item in extra))
        if not parts and isinstance(node.get("translate"), str):
            parts.append(node["translate"])
        return "".join(parts)
    return ""


def strip_motd(raw: Any) -> str | None:
    text = clean_text(chat_text(raw))
    return text or None


# ------------------------------------------------------------------ varint/io


def encode_varint(value: int) -> bytes:
    if value < 0:
        value += 1 << 32
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        out.append(byte | 0x80 if value else byte)
        if not value:
            return bytes(out)


def decode_varint(data: bytes, offset: int = 0) -> tuple[int, int]:
    result = 0
    shift = 0
    for index in range(5):
        position = offset + index
        if position >= len(data):
            raise ValueError("truncated varint")
        byte = data[position]
        result |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return result, position + 1
        shift += 7
    raise ValueError("varint too long")


def encode_string(text: str) -> bytes:
    raw = text.encode("utf-8")
    return encode_varint(len(raw)) + raw


def handshake_packet(host: str, port: int) -> bytes:
    body = encode_varint(0) + encode_varint(PROTOCOL_VERSION) + encode_string(host)
    body += int(port).to_bytes(2, "big") + encode_varint(1)
    return encode_varint(len(body)) + body


def recv_exact(sock: Any, size: int) -> bytes:
    buf = bytearray()
    while len(buf) < size:
        chunk = sock.recv(size - len(buf))
        if not chunk:
            raise ConnectionError("connection closed during response")
        buf.extend(chunk)
    return bytes(buf)


def read_varint_socket(sock: Any) -> int:
    result = 0
    for index in range(5):
        byte = recv_exact(sock, 1)[0]
        result |= (byte & 0x7F) << (index * 7)
        if not byte & 0x80:
            return result
    raise ValueError("varint too long")


def parse_status_packet(body: bytes) -> dict[str, Any]:
    packet_id, offset = decode_varint(body)
    if packet_id != 0:
        raise ValueError(f"unexpected packet id {packet_id}")
    size, offset = decode_varint(body, offset)
    raw = body[offset : offset + size]
    if len(raw) != size:
        raise ValueError("truncated status payload")
    payload = json.loads(raw.decode("utf-8", errors="replace"))
    if not isinstance(payload, dict):
        raise ValueError("status payload is not an object")
    return payload


def slp_query(
    host: str,
    port: int,
    timeout: float,
    *,
    connect: Any = None,
    clock: Any = time.perf_counter,  # monotonic() ticks at ~15.6 ms on Windows
) -> tuple[dict[str, Any], float]:
    """Modern server list ping. Returns (status payload, latency_ms)."""
    connect = connect or socket.create_connection
    started = clock()
    sock = connect((host, port), timeout)
    try:
        sock.settimeout(timeout)
        sock.sendall(handshake_packet(host, port))
        sock.sendall(b"\x01\x00")  # status request: length 1, packet id 0
        length = read_varint_socket(sock)
        if not 0 < length <= 2_000_000:
            raise ValueError(f"invalid status length {length}")
        body = recv_exact(sock, length)
    finally:
        sock.close()
    payload = parse_status_packet(body)
    return payload, round((clock() - started) * 1000.0, 1)


def status_summary(payload: dict[str, Any]) -> dict[str, Any]:
    version = payload.get("version") if isinstance(payload.get("version"), dict) else {}
    players = payload.get("players") if isinstance(payload.get("players"), dict) else {}
    names: list[str] = []
    sample = players.get("sample")
    if isinstance(sample, list):
        for item in sample:
            if isinstance(item, dict) and isinstance(item.get("name"), str) and item["name"].strip():
                names.append(clean_text(item["name"], 64))
            elif isinstance(item, str) and item.strip():
                names.append(clean_text(item, 64))
    return {
        "version": version.get("name") if isinstance(version.get("name"), str) and version["name"] else None,
        "protocol": as_int(version.get("protocol")),
        "motd": strip_motd(payload.get("description")),
        "online": as_int(players.get("online")),
        "max": as_int(players.get("max")),
        "names": names[:MAX_NAMES],
    }


# ---------------------------------------------------------------- properties


def parse_properties(text: str | None, keys: tuple[str, ...] = CONFIG_KEYS) -> dict[str, str]:
    """Only the requested keys are ever returned, so secrets stay unread."""
    found: dict[str, str] = {}
    for line in (text or "").splitlines():
        line = line.strip()
        if not line or line[0] in "#!":
            continue
        key, sep, value = line.partition("=")
        if not sep:
            continue
        key = key.strip()
        if key in keys:
            found[key] = value.strip()
    return found


def read_file_text(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError:
        return ""


def read_properties(server_dir: str) -> dict[str, str]:
    if not server_dir:
        return {}
    return parse_properties(read_file_text(os.path.join(server_dir, "server.properties")))


def resolve_target(cfg: dict[str, Any], props: dict[str, str]) -> tuple[str, int]:
    host = str(cfg.get("host") or "").strip() or str(props.get("server-ip") or "").strip()
    if host in ("", "0.0.0.0"):
        host = "127.0.0.1"
    port = as_int(cfg.get("port")) or 0
    if port <= 0:
        port = as_int(props.get("server-port")) or DEFAULT_PORT
    if not 0 < port < 65536:
        port = DEFAULT_PORT
    return host, port


# --------------------------------------------------------------------- logs


def summarize_log(text: str | None, age_seconds: Any = None) -> dict[str, Any]:
    errors = warnings = behind = 0
    last_error: str | None = None
    for line in (text or "").splitlines():
        match = LEVEL_RE.search(line)
        if match:
            if match.group(1) == "ERROR":
                errors += 1
                last_error = line
            else:
                warnings += 1
        if "Can't keep up!" in line:
            behind += 1
    age = as_int(age_seconds)
    return {
        "errors_recent": errors,
        "warnings_recent": warnings,
        "cant_keep_up_recent": behind,
        "last_error": clean_text(last_error) or None,
        "age_seconds": max(0, age) if age is not None else None,
    }


def empty_logs() -> dict[str, Any]:
    return {
        "errors_recent": None,
        "warnings_recent": None,
        "cant_keep_up_recent": None,
        "last_error": None,
        "age_seconds": None,
    }


def read_log_summary(path: str, now: float) -> dict[str, Any]:
    if not path:
        return empty_logs()
    try:
        with open(path, "rb") as handle:
            handle.seek(0, os.SEEK_END)
            size = handle.tell()
            handle.seek(max(0, size - LOG_TAIL_BYTES))
            raw = handle.read()
        mtime = os.path.getmtime(path)
    except OSError:
        return empty_logs()
    text = raw.decode("utf-8", errors="replace")
    if size > LOG_TAIL_BYTES and "\n" in text:
        text = text.split("\n", 1)[1]
    return summarize_log(text, int(now - mtime))


def parse_activity(
    text: str | None,
    mtime: float | None,
    limit: int = MAX_ACTIVITY,
    tz: Any = None,
) -> list[dict[str, Any]]:
    """Join/leave/chat events from a log tail, newest first.

    Log lines carry only a time of day. The date comes from the file mtime
    (in `tz`, default local) and steps back one day whenever time of day jumps
    forward while walking from the end of the log to the start.
    """
    stamped: list[tuple[int, str]] = []
    for line in (text or "").splitlines():
        match = LOG_LINE_RE.match(line.rstrip("\r"))
        if match:
            seconds = int(match.group(1)) * 3600 + int(match.group(2)) * 60 + int(match.group(3))
            stamped.append((seconds, match.group(4)))

    base = None
    ref_seconds = 0
    if mtime is not None:
        try:
            base = datetime.fromtimestamp(float(mtime), timezone.utc).astimezone(tz)
            ref_seconds = base.hour * 3600 + base.minute * 60 + base.second
        except (OverflowError, OSError, ValueError, TypeError):
            base = None

    events: list[dict[str, Any]] = []
    day_offset = 0
    for seconds, message in reversed(stamped):
        if base is not None and seconds > ref_seconds:
            day_offset += 1
        ref_seconds = seconds
        event = classify_activity(message)
        if event is None:
            continue
        at = None
        if base is not None:
            try:
                local = (base - timedelta(days=day_offset)).replace(
                    hour=seconds // 3600, minute=seconds % 3600 // 60, second=seconds % 60, microsecond=0
                )
                at = local.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
            except (OverflowError, ValueError):
                at = None
        events.append({"at": at, **event})
        if len(events) >= limit:
            break
    return events


def classify_activity(message: str) -> dict[str, Any] | None:
    message = message.strip()
    if message.startswith("[Not Secure] "):
        message = message[len("[Not Secure] "):]
    chat = CHAT_RE.match(message)
    if chat:
        text = clean_text(chat.group(2), MAX_CHAT)
        player = clean_text(chat.group(1), 32)
        return {"type": "chat", "player": player, "text": text} if player and text else None
    joined = JOIN_RE.match(message)
    if joined:
        return {"type": "join", "player": clean_text(joined.group(1), 32)}
    left = LEAVE_RE.match(message)
    if left:
        return {"type": "leave", "player": clean_text(left.group(1), 32)}
    return None


def read_log_activity(path: str, now: float | None = None) -> list[dict[str, Any]]:
    if not path:
        return []
    try:
        with open(path, "rb") as handle:
            handle.seek(0, os.SEEK_END)
            size = handle.tell()
            handle.seek(max(0, size - LOG_TAIL_BYTES))
            raw = handle.read()
        mtime = os.path.getmtime(path)
    except OSError:
        return []
    text = raw.decode("utf-8", errors="replace")
    if size > LOG_TAIL_BYTES and "\n" in text:
        text = text.split("\n", 1)[1]
    return parse_activity(text, mtime)


def read_crash_summary(dirpath: str) -> dict[str, Any]:
    if not dirpath or not os.path.isdir(dirpath):
        return {"count": 0, "latest_at": None}
    count = 0
    newest = -1.0
    try:
        with os.scandir(dirpath) as entries:
            for entry in entries:
                try:
                    if not entry.is_file():
                        continue
                    mtime = entry.stat().st_mtime
                except OSError:
                    continue
                count += 1
                newest = max(newest, mtime)
    except OSError:
        return {"count": 0, "latest_at": None}
    return {"count": count, "latest_at": iso_from_epoch(newest) if newest >= 0 else None}


# ------------------------------------------------------------------ process


def run_cmd(args: list[str], timeout: float = 8.0) -> str:
    kwargs: dict[str, Any] = {
        "args": args,
        "capture_output": True,
        "text": True,
        "timeout": timeout,
        "check": False,
    }
    if os.name == "nt":
        kwargs["creationflags"] = CREATE_NO_WINDOW
    try:
        proc = subprocess.run(**kwargs)
    except (OSError, subprocess.SubprocessError):
        return ""
    return proc.stdout or ""


def parse_windows_processes(text: str | None) -> list[dict[str, Any]]:
    if not (text or "").strip():
        return []
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return []
    rows = payload if isinstance(payload, list) else [payload]
    found: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        pid = as_int(row.get("ProcessId"))
        if pid is None:
            continue
        memory: float | None = None
        try:
            if row.get("WorkingSetSize") is not None:
                memory = float(row["WorkingSetSize"]) / (1024.0 * 1024.0)
        except (TypeError, ValueError):
            memory = None
        found.append(
            {
                "pid": pid,
                "cmdline": str(row.get("CommandLine") or ""),
                "uptime_seconds": as_int(row.get("UptimeSeconds")),
                "memory_mb": round(memory, 1) if memory else None,
            }
        )
    return found


def parse_unix_processes(text: str | None) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for line in (text or "").splitlines():
        parts = line.split(None, 3)
        if len(parts) < 4:
            continue
        pid = as_int(parts[0])
        rss_kb = as_int(parts[1])
        elapsed = as_int(parts[2])
        args = parts[3]
        command = args.split()[0] if args.split() else ""
        if pid is None or os.path.basename(command.replace("\\", "/")).lower() not in ("java", "java.exe"):
            continue
        found.append(
            {
                "pid": pid,
                "cmdline": args,
                "uptime_seconds": elapsed,
                "memory_mb": round(rss_kb / 1024.0, 1) if rss_kb else None,
            }
        )
    return found


def powershell_exe() -> str:
    """The agent's restricted PATH may omit PowerShell; prefer its absolute path."""
    root = os.environ.get("SystemRoot") or r"C:\Windows"
    candidate = os.path.join(root, "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    return candidate if os.path.isfile(candidate) else "powershell"


def windows_processes(run: Any = run_cmd) -> list[dict[str, Any]]:
    return parse_windows_processes(
        run([powershell_exe(), "-NoProfile", "-NonInteractive", "-Command", WINDOWS_PS_SCRIPT], timeout=8.0)
    )


def default_java_processes() -> list[dict[str, Any]]:
    if os.name == "nt":
        return windows_processes()
    return parse_unix_processes(run_cmd(["ps", "-eo", "pid=,rss=,etimes=,args="], timeout=8.0))


def norm_path(text: str | None) -> str:
    return (text or "").replace("\\", "/").lower()


def select_process(rows: list[dict[str, Any]], server_dir: str, pid_text: str) -> dict[str, Any]:
    text = (pid_text or "").strip()
    pid = as_int(text.split()[0]) if text else None
    chosen: dict[str, Any] | None = None
    if pid is not None:
        chosen = next((row for row in rows if row.get("pid") == pid), None)
    if chosen is None and server_dir:
        wanted = norm_path(server_dir)
        chosen = next((row for row in rows if wanted and wanted in norm_path(row.get("cmdline"))), None)
    if chosen is None:
        return {"running": False, "pid": None, "uptime_seconds": None, "memory_mb": None}
    return {
        "running": True,
        "pid": chosen.get("pid"),
        "uptime_seconds": chosen.get("uptime_seconds"),
        "memory_mb": chosen.get("memory_mb"),
    }


def probe_process(server_dir: str, *, list_processes: Any = None, read_text: Any = None) -> dict[str, Any]:
    list_processes = list_processes or default_java_processes
    read_text = read_text or read_file_text
    pid_text = read_text(os.path.join(server_dir, "pid.txt")) if server_dir else ""
    return select_process(list_processes(), server_dir, pid_text)


# ------------------------------------------------------------------ assemble


def merge_settings(stdin_obj: dict[str, Any]) -> dict[str, Any]:
    cfg: dict[str, Any] = {
        "server_dir": os.environ.get("INFOHUB_MODULE_SERVER_DIR") or "",
        "host": os.environ.get("INFOHUB_MODULE_HOST") or "",
        "port": os.environ.get("INFOHUB_MODULE_PORT") or 0,
        "timeout_seconds": os.environ.get("INFOHUB_MODULE_TIMEOUT_SECONDS") or 3,
    }
    cfg.update(load_local_config())
    settings = stdin_obj.get("settings") or {}
    if isinstance(settings, dict):
        cfg.update({key: value for key, value in settings.items() if value is not None and value != ""})
    cfg["server_dir"] = str(cfg.get("server_dir") or "").strip()
    cfg["host"] = str(cfg.get("host") or "").strip()
    cfg["port"] = as_int(cfg.get("port")) or 0
    cfg["timeout_seconds"] = clamp_timeout(cfg.get("timeout_seconds"))
    return cfg


def load_local_config() -> dict[str, Any]:
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def clamp_timeout(value: Any) -> float:
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        seconds = 3.0
    return min(10.0, max(0.5, seconds))


def collect(
    cfg: dict[str, Any],
    *,
    ping: Any = None,
    process: Any = None,
    log_summary: Any = None,
    crash_summary: Any = None,
    now: Any = None,
    activity: Any = None,
) -> dict[str, Any]:
    activity = activity or read_log_activity
    ping = ping or slp_query
    process = process or probe_process
    log_summary = log_summary or read_log_summary
    crash_summary = crash_summary or read_crash_summary
    now = now or time.time
    server_dir = str(cfg.get("server_dir") or "").strip()
    props = read_properties(server_dir)
    host, port = resolve_target(cfg, props)
    timeout = clamp_timeout(cfg.get("timeout_seconds"))
    now_ts = float(now())

    payload: dict[str, Any] | None = None
    latency: float | None = None
    ping_error: str | None = None
    try:
        payload, latency = ping(host, port, timeout)
    except Exception as exc:  # noqa: BLE001 - ping failure is data, not a crash
        ping_error = clean_text(f"{type(exc).__name__}: {exc}") or "ping failed"
        payload = None

    status = (
        status_summary(payload)
        if payload is not None
        else {
            "version": None,
            "protocol": None,
            "motd": None,
            "online": None,
            "max": None,
            "names": [],
        }
    )
    max_players = status["max"] if status["max"] is not None else as_int(props.get("max-players"))

    try:
        proc = process(server_dir)
    except Exception:  # noqa: BLE001 - process probe must never fail the module
        proc = {"running": False, "pid": None, "uptime_seconds": None, "memory_mb": None}

    logs = (
        log_summary(os.path.join(server_dir, "logs", "latest.log"), now_ts)
        if server_dir
        else empty_logs()
    )
    try:
        events = activity(os.path.join(server_dir, "logs", "latest.log"), now_ts) if server_dir else []
    except Exception:  # noqa: BLE001 - activity is best-effort
        events = []
    crashes = (
        crash_summary(os.path.join(server_dir, "crash-reports"))
        if server_dir
        else {"count": 0, "latest_at": None}
    )

    if payload is not None:
        quality = "ok"
        error = None
    elif proc.get("running"):
        quality = "degraded"
        error = f"server list ping failed: {ping_error}"
    else:
        quality = "error"
        error = f"server list ping failed: {ping_error}; server process not running"

    data = {
        "source": "minecraft",
        "fetched_at": iso_from_epoch(now_ts) or utc_now(),
        "server": {
            "up": payload is not None,
            "host": host,
            "port": port,
            "version": status["version"],
            "protocol": status["protocol"],
            "motd": status["motd"],
            "latency_ms": latency,
            "error": ping_error,
        },
        "players": {"online": status["online"], "max": max_players, "names": status["names"]},
        "process": {
            "running": bool(proc.get("running")),
            "pid": proc.get("pid"),
            "uptime_seconds": proc.get("uptime_seconds"),
            "memory_mb": proc.get("memory_mb"),
        },
        "logs": logs,
        "activity": events,
        "crashes": crashes,
    }
    return {"quality": quality, "error": error, "data": data}


def build_output(result: dict[str, Any]) -> dict[str, Any]:
    """Module output, with the oldest activity events dropped to fit the byte budget.

    json.dumps escapes non-BMP characters to 12 bytes each, so the size is
    measured on the final serialization rather than estimated from text length.
    """
    out: dict[str, Any] = {"quality": result["quality"], "data": result["data"]}
    if result.get("error"):
        out["error"] = result["error"]
    events = out["data"].get("activity")
    if isinstance(events, list):
        events = list(events)
        while events and len(json.dumps({**out, "data": {**out["data"], "activity": events}}).encode()) > OUTPUT_BUDGET:
            events.pop()  # newest first, so this drops the oldest
        out["data"] = {**out["data"], "activity": events}
    return out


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
        print(json.dumps(build_output(result)))
    except Exception as exc:  # noqa: BLE001 - the agent needs JSON, not a traceback
        print(
            json.dumps(
                {
                    "quality": "error",
                    "error": clean_text(exc, 300),
                    "data": {"source": "minecraft", "fetched_at": utc_now()},
                }
            )
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
