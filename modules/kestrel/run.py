#!/usr/bin/env python3
"""InfoHub module: read-only status of the local NInfer, OpenCode, and OpenChamber stack.

Loopback HTTP probes only. Does not start or stop anything. Stdlib only.
"""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any

HTTP_TIMEOUT = 2.0
UA = "InfoHub-kestrel/0.1"
LOOPBACK_HOSTS = {"127.0.0.1", "::1"}
PROFILES = {65536: "64k", 150000: "150k", 262144: "262k"}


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
    userprofile = os.environ.get("USERPROFILE") or ""
    cfg: dict[str, Any] = {
        "ninfer_root": os.environ.get("INFOHUB_MODULE_NINFER_ROOT") or "C:\\Tools\\ninfer",
        "codex_config": os.environ.get("INFOHUB_MODULE_CODEX_CONFIG")
        or (os.path.join(userprofile, ".codex", "config.toml") if userprofile else ""),
        "models_url": os.environ.get("INFOHUB_MODULE_MODELS_URL") or "http://127.0.0.1:8080/v1/models",
        "shim_url": os.environ.get("INFOHUB_MODULE_SHIM_URL") or "http://127.0.0.1:18080/v1/models",
    }
    cfg.update(load_local_config())
    settings = stdin_obj.get("settings") or {}
    if isinstance(settings, dict):
        cfg.update({k: v for k, v in settings.items() if v is not None and v != ""})
    cfg["ninfer_root"] = str(cfg.get("ninfer_root") or "C:\\Tools\\ninfer").strip()
    cfg["codex_config"] = str(cfg.get("codex_config") or "").strip()
    cfg["models_url"] = str(cfg.get("models_url") or "http://127.0.0.1:8080/v1/models").strip()
    cfg["shim_url"] = str(cfg.get("shim_url") or "http://127.0.0.1:18080/v1/models").strip()
    return cfg


def http_json(url: str, timeout: float = HTTP_TIMEOUT) -> Any:
    """GET loopback JSON, ignoring HTTP_PROXY so 127.0.0.1 is not sent off-box."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(url, method="GET", headers={"User-Agent": UA, "Accept": "application/json"})
    with opener.open(req, timeout=timeout) as resp:
        return json.loads(resp.read(2_000_000).decode("utf-8", errors="replace"))


def model_facts(payload: Any) -> dict[str, Any]:
    """Normalize NInfer `{data:[]}` and the Codex shim `{models:[]}` catalogs."""
    out: dict[str, Any] = {"up": isinstance(payload, (dict, list))}
    first: dict[str, Any] | None = None
    if isinstance(payload, dict):
        for key in ("data", "models"):
            rows = payload.get(key)
            if isinstance(rows, list) and rows and isinstance(rows[0], dict):
                first = rows[0]
                break
        if first is None and ("id" in payload or "slug" in payload):
            first = payload
    elif isinstance(payload, list) and payload and isinstance(payload[0], dict):
        first = payload[0]
    if not isinstance(first, dict):
        return out
    model_id = first.get("id") or first.get("slug")
    if isinstance(model_id, str) and model_id:
        out["model_id"] = model_id
    meta = first.get("meta") if isinstance(first.get("meta"), dict) else {}
    for candidate in (
        first.get("n_ctx"),
        meta.get("n_ctx"),
        first.get("max_model_len"),
        first.get("context_window"),
        first.get("max_context_window"),
    ):
        try:
            if candidate is not None:
                out["n_ctx"] = int(candidate)
                break
        except (TypeError, ValueError):
            continue
    return out


def probe_models(url: str, timeout: float = HTTP_TIMEOUT) -> dict[str, Any]:
    try:
        return model_facts(http_json(url, timeout=timeout))
    except Exception as e:  # noqa: BLE001
        return {"up": False, "error": str(e)[:160]}


def profile_from_nctx(n_ctx: Any) -> str | None:
    try:
        value = int(n_ctx)
    except (TypeError, ValueError):
        return None
    return PROFILES.get(value, "unknown")


def classify_listen(addr: str | None) -> str | None:
    """Classify a netstat local-address field: loopback vs leak vs none."""
    if not addr:
        return None
    host = addr.rsplit(":", 1)[0].strip("[]").lower()
    if host in LOOPBACK_HOSTS:
        return "loopback"
    return "leak"


def parse_backend(text: str | None) -> str:
    """Extract the Codex backend from config.toml text without logging contents."""
    if not text:
        return "unknown"
    marker = re.search(r"# >>> CODEX_BACKEND\s+(.+?)\s*(?:#.*|$)", text)
    if marker:
        return marker.group(1).strip() or "unknown"
    match = re.search(r'^\s*model_provider\s*=\s*"([^"]+)"', text, re.MULTILINE)
    if match:
        return match.group(1).strip() or "unknown"
    return "unknown"


def decide_quality(
    listen_class: str | None,
    ninfer_up: bool,
    shim_up: bool,
    probe_errors: list[str] | None = None,
) -> tuple[str, list[str]]:
    problems: list[str] = list(probe_errors or [])
    if listen_class == "leak":
        problems.append("ninfer listening off loopback")
    if ninfer_up and not shim_up:
        problems.append("shim down while ninfer up")
    if problems:
        return "degraded", problems
    return "ok", []


def run_hidden(args: list[str], timeout: float = 8.0) -> str | None:
    env = os.environ.copy()
    system_root = env.get("SystemRoot") or r"C:\Windows"
    env["SystemRoot"] = system_root
    system32 = os.path.join(system_root, "System32")
    env["PATH"] = system32 + os.pathsep + env.get("PATH", "")
    kwargs: dict[str, Any] = {
        "stdout": subprocess.PIPE,
        "stderr": subprocess.DEVNULL,
        "text": True,
        "timeout": timeout,
        "env": env,
    }
    if platform.system() == "Windows":
        kwargs["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
    try:
        proc = subprocess.run(args, **kwargs)
    except Exception:  # noqa: BLE001
        return None
    out = proc.stdout or ""
    if proc.returncode != 0 and not out.strip():
        return None
    return out


def parse_listening(line: str) -> tuple[str, int] | None:
    """Windows netstat row: state is column 4 (index 3), not the PID."""
    parts = (line or "").split()
    if len(parts) < 4 or parts[0].upper() != "TCP":
        return None
    if parts[3].upper() != "LISTENING":
        return None
    host, sep, port_s = parts[1].rpartition(":")
    if not sep:
        return None
    try:
        port = int(port_s.strip("]"))
    except ValueError:
        return None
    return host.strip("[]"), port


def listeners(ports: set[int], errors: list[str] | None = None) -> dict[int, list[str]]:
    """Listening hosts per port. A failed netstat is appended to `errors` instead of reading as no listeners."""
    found = {port: [] for port in ports}
    raw = run_hidden(["netstat", "-ano", "-p", "TCP"])
    if raw is None:
        if errors is not None:
            errors.append("netstat probe failed")
        return found
    if not raw:
        return found
    for line in raw.splitlines():
        parsed = parse_listening(line)
        if parsed is None:
            continue
        host, port = parsed
        if port in found:
            found[port].append(host)
    return found


def client_apps(errors: list[str] | None = None) -> dict[str, bool]:
    """Whether opencode.exe and OpenChamber.exe are running. False off Windows.

    A failed tasklist is appended to `errors` instead of reading as not running.
    """
    found = {"opencode": False, "openchamber": False}
    if platform.system() != "Windows":
        return found
    raw = run_hidden(["tasklist", "/FO", "CSV", "/NH"])
    if raw is None:
        if errors is not None:
            errors.append("tasklist probe failed")
        return found
    if not raw:
        return found
    for line in raw.splitlines():
        name = line.split(",", 1)[0].strip().strip('"').lower()
        if name == "opencode.exe":
            found["opencode"] = True
        elif name == "openchamber.exe":
            found["openchamber"] = True
    return found


def read_profile_log(ninfer_root: str, name: str) -> dict[str, Any] | None:
    path = os.path.join(ninfer_root, "logs", name)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            payload = json.load(f)
    except Exception:  # noqa: BLE001
        return None
    return payload if isinstance(payload, dict) else None


def find_nvidia_smi() -> str | None:
    found = shutil.which("nvidia-smi")
    if found:
        return found
    for path in (
        r"C:\Windows\System32\nvidia-smi.exe",
        r"C:\Program Files\NVIDIA Corporation\NVSMI\nvidia-smi.exe",
    ):
        if os.path.isfile(path):
            return path
    return None


def parse_measure(value: Any) -> tuple[float, str] | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value), ""
    text = str(value).strip()
    if not text or text == "-":
        return None
    number = []
    for i, ch in enumerate(text):
        if ch == "-" and i == 0:
            number.append(ch)
            continue
        if ch.isdigit() or ch == ".":
            number.append(ch)
            continue
        break
    if not number or number == ["-"]:
        return None
    try:
        return float("".join(number)), text[len(number):].strip().lower()
    except ValueError:
        return None


def to_mib(value: float, unit: str) -> float:
    if unit in ("mb", "mbyte", "megabyte"):
        return value * 1_000_000 / (1024 * 1024)
    if unit in ("gb", "gbyte"):
        return value * 1_000_000_000 / (1024 * 1024)
    return value


def gpu_from_lhm(payload: Any) -> dict[str, Any] | None:
    """VRAM and board power from LibreHardwareMonitor, which the Windows service can read."""
    found: dict[str, Any] = {}

    def walk(node: Any, nvidia: bool) -> None:
        if not isinstance(node, dict):
            return
        text = str(node.get("Text") or "")
        sensor = str(node.get("SensorId") or node.get("SensorID") or "")
        kind = str(node.get("Type") or "")
        label = text.lower()
        here = nvidia or "/gpu-nvidia/" in sensor.lower() or "nvidia" in label or "geforce" in label
        if here and not found.get("name") and ("nvidia" in label or "geforce" in label):
            found["name"] = text
        measured = parse_measure(node.get("Value"))
        if "/gpu-nvidia/" in sensor.lower() and measured is not None:
            number, unit = measured
            if kind.lower() == "power" and "package" in label:
                found["power_w"] = number
            elif kind.lower() == "smalldata" and label == "gpu memory used":
                found["mem_used_mib"] = to_mib(number, unit)
            elif kind.lower() == "smalldata" and label == "gpu memory total":
                found["mem_total_mib"] = to_mib(number, unit)
            elif kind.lower() == "smalldata" and label == "gpu memory free":
                found["mem_free_mib"] = to_mib(number, unit)
            elif kind.lower() == "temperature" and label == "gpu core":
                found["temp_c"] = number
            elif kind.lower() == "load" and label == "gpu core":
                found["util_percent"] = number
        for child in node.get("Children") or []:
            walk(child, here)

    walk(payload, False)
    if found.get("mem_used_mib") is None and found.get("power_w") is None:
        return None
    return found


def gpu_status() -> dict[str, Any] | None:
    smi = find_nvidia_smi()
    if smi is not None:
        raw = run_hidden(
            [
                smi,
                "--query-gpu=name,memory.used,memory.total,memory.free,utilization.gpu,power.draw,temperature.gpu",
                "--format=csv,noheader,nounits",
            ]
        )
        if raw:
            fields = [f.strip() for f in raw.splitlines()[0].split(",")]
            if len(fields) >= 7:
                def num(idx: int) -> float | None:
                    try:
                        return float(fields[idx])
                    except (ValueError, IndexError):
                        return None

                return {
                    "name": fields[0] or None,
                    "mem_used_mib": num(1),
                    "mem_total_mib": num(2),
                    "mem_free_mib": num(3),
                    "util_percent": num(4),
                    "power_w": num(5),
                    "temp_c": num(6),
                }
    try:
        return gpu_from_lhm(http_json("http://127.0.0.1:18085/data.json"))
    except Exception:  # noqa: BLE001
        return None


def empty_tokens() -> dict[str, int]:
    return {"requests": 0, "prompt": 0, "output": 0, "cache": 0, "total": 0}


def record_tokens(rec: Any) -> dict[str, int]:
    if not isinstance(rec, dict):
        return empty_tokens()
    prompt = int(round(float(rec.get("prompt") or 0)))
    output = int(round(float(rec.get("output") or 0)))
    return {
        "requests": int(rec.get("requests") or 0),
        "prompt": prompt,
        "output": output,
        "cache": int(round(float(rec.get("cache") or 0))),
        "total": prompt + output,
    }


def merge_tokens(parts: list[dict[str, int]]) -> dict[str, int]:
    out = empty_tokens()
    for part in parts:
        for key in out:
            out[key] += int(part.get(key) or 0)
    out["total"] = out["prompt"] + out["output"]
    return out


def token_snapshot(ninfer_root: str, profile: str | None) -> dict[str, Any]:
    """Session counts for the running profile, plus all-time counts, matching Kestrel."""
    ledger = read_profile_log(ninfer_root, "token-lifetime.json")
    files = ledger.get("files") if isinstance(ledger, dict) else None
    if not isinstance(files, dict):
        return {"session": empty_tokens(), "lifetime": empty_tokens(), "decode_tps": None}
    names = []
    if profile in ("64k", "150k", "262k"):
        names = [
            f"ninfer-{profile}.err.log",
            f"ninfer-{profile}.out.log",
            f"ninfer-{profile}.requests.jsonl",
            "shim-usage.jsonl",
        ]
    session = merge_tokens([record_tokens(files.get(name)) for name in names])
    lifetime = merge_tokens([record_tokens(rec) for rec in files.values()])
    decode = None
    active = files.get(f"ninfer-{profile}.err.log") if profile else None
    if isinstance(active, dict):
        try:
            if active.get("live_tps") is not None:
                decode = float(active["live_tps"])
            else:
                card = active.get("last_card")
                if isinstance(card, dict) and card.get("decode_tps") is not None:
                    decode = float(card["decode_tps"])
        except (TypeError, ValueError):
            decode = None
    return {"session": session, "lifetime": lifetime, "decode_tps": decode}


def collect(cfg: dict[str, Any]) -> dict[str, Any]:
    ninfer = probe_models(str(cfg["models_url"]))
    shim = probe_models(str(cfg["shim_url"]))
    probe_errors: list[str] = []
    ports = listeners({8080, 18080}, probe_errors)
    listen_hosts = ports.get(8080) or []
    listen_addr = listen_hosts[0] if listen_hosts else None
    listen_class = classify_listen(listen_addr) if listen_addr else None
    if not ninfer["up"] and listen_hosts:
        ninfer["up"] = True
        if listen_class is None:
            listen_class = "loopback" if all(classify_listen(h) == "loopback" for h in listen_hosts) else "leak"
    if listen_hosts and any(classify_listen(h) == "leak" for h in listen_hosts):
        listen_class = "leak"
        listen_addr = next(h for h in listen_hosts if classify_listen(h) == "leak")
    if not shim["up"] and ports.get(18080):
        shim["up"] = True

    model_id = ninfer.get("model_id") or shim.get("model_id")
    n_ctx = ninfer.get("n_ctx", shim.get("n_ctx"))
    profile = profile_from_nctx(n_ctx)
    vision_log = read_profile_log(str(cfg["ninfer_root"]), "ninfer-vision.json")
    vision = bool(vision_log.get("vision")) if vision_log else False
    spec_log = read_profile_log(str(cfg["ninfer_root"]), "ninfer-spec.json")
    dflash2 = bool(spec_log.get("dflash2")) if spec_log else False

    if not ninfer["up"]:
        profile_log = read_profile_log(str(cfg["ninfer_root"]), "ninfer-profile.json")
        if profile_log:
            if model_id is None and isinstance(profile_log.get("model"), str):
                model_id = profile_log["model"]
            if profile is None:
                profile = profile_from_nctx(profile_log.get("n_ctx")) or profile_log.get("profile")
                if profile not in ("64k", "150k", "262k", "unknown"):
                    profile = None
        if vision_log and model_id is None and isinstance(vision_log.get("model"), str):
            model_id = vision_log["model"]

    codex_path = str(cfg.get("codex_config") or "")
    backend = "unknown"
    if codex_path and os.path.isfile(codex_path):
        try:
            with open(codex_path, "r", encoding="utf-8", errors="replace") as f:
                backend = parse_backend(f.read())
        except OSError:
            backend = "unknown"

    tokens = token_snapshot(str(cfg["ninfer_root"]), profile if isinstance(profile, str) else None)
    apps = client_apps(probe_errors)
    quality, problems = decide_quality(listen_class, ninfer["up"], shim["up"], probe_errors)
    data: dict[str, Any] = {
        "source": "kestrel",
        "fetched_at": utc_now(),
        "ninfer_up": bool(ninfer["up"]),
        "shim_up": bool(shim["up"]),
        "listen_addr": listen_addr,
        "listen_class": listen_class,
        "profile": profile,
        "vision": vision,
        "dflash2": dflash2,
        "decode_tps": tokens["decode_tps"],
        "tokens": {"session": tokens["session"], "lifetime": tokens["lifetime"]},
        "model_id": model_id,
        "opencode_up": apps["opencode"],
        "openchamber_up": apps["openchamber"],
        "backend": backend,
        "gpu": gpu_status(),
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
