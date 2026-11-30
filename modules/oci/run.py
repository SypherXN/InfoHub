#!/usr/bin/env python3
"""InfoHub module: Oracle Cloud Always Free caps, cost, and idle-reclaim-shaped metrics.

Read-only. Does not start/stop instances or change quotas.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any

IDLE_PERCENT = 20.0
FREE_SHAPES = {"VM.Standard.A1.Flex", "VM.Standard.E2.1.Micro"}
DEFAULT_CAPS = {
    "a1_ocpu": 2.0,
    "a1_gb": 12.0,
    "e2_micro": 2,
    "block_gb": 200.0,
    "volume_backups": 5,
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


def as_float(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def as_bool(v: Any, default: bool = False) -> bool:
    if v is None:
        return default
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() in {"1", "true", "yes", "on"}


def merge_settings(stdin_obj: dict[str, Any]) -> dict[str, Any]:
    cfg: dict[str, Any] = {
        "auth": os.environ.get("OCI_AUTH") or "local",
        "user": os.environ.get("OCI_USER") or "",
        "fingerprint": os.environ.get("OCI_FINGERPRINT") or "",
        "tenancy": os.environ.get("OCI_TENANCY") or "",
        "region": os.environ.get("OCI_REGION") or "",
        "key_file": os.environ.get("OCI_KEY_FILE") or "",
        "pass_phrase": os.environ.get("OCI_PASS_PHRASE") or os.environ.get("OCI_PASSPHRASE") or "",
        "oci_config": os.environ.get("OCI_CONFIG_FILE") or "",
        "oci_profile": os.environ.get("OCI_CLI_PROFILE") or os.environ.get("OCI_PROFILE") or "DEFAULT",
        "home_region": os.environ.get("OCI_HOME_REGION") or "",
        "payg": os.environ.get("OCI_PAYG") or "true",
        "cost_warn_usd": os.environ.get("OCI_COST_WARN_USD") or "0.01",
    }
    cfg.update(load_local_config())
    settings = stdin_obj.get("settings") or {}
    if isinstance(settings, dict):
        cfg.update({k: v for k, v in settings.items() if v is not None and v != ""})
    cfg["payg"] = as_bool(cfg.get("payg"), True)
    warn = as_float(cfg.get("cost_warn_usd"))
    cfg["cost_warn_usd"] = 0.01 if warn is None else warn
    caps = dict(DEFAULT_CAPS)
    extra = cfg.get("caps") if isinstance(cfg.get("caps"), dict) else {}
    for key, default in DEFAULT_CAPS.items():
        val = as_float(extra.get(key))
        caps[key] = default if val is None else val
    cfg["caps"] = caps
    cfg["auth"] = str(cfg.get("auth") or "local").strip().lower().replace("-", "_")
    if cfg.get("key_file"):
        cfg["key_file"] = os.path.expanduser(str(cfg["key_file"]))
        if not os.path.isabs(cfg["key_file"]):
            cfg["key_file"] = os.path.join(os.path.dirname(os.path.abspath(__file__)), cfg["key_file"])
    return cfg


def is_local_auth(auth: str) -> bool:
    return (auth or "local") in {"local", "imds", "approx", "approximate"}


def auth_ready(cfg: dict[str, Any]) -> str | None:
    auth = cfg.get("auth") or "local"
    if is_local_auth(auth):
        return None
    if auth in {"instance_principal", "instance_principals", "instance"}:
        return None
    if cfg.get("user") and cfg.get("fingerprint") and cfg.get("tenancy") and cfg.get("key_file"):
        if os.path.isfile(str(cfg["key_file"])):
            return None
        return f"OCI API key file not found: {cfg['key_file']}"
    config_file = str(cfg.get("oci_config") or os.path.expanduser("~/.oci/config"))
    if os.path.isfile(config_file):
        return None
    return "set auth=instance_principal or API key fields (user, fingerprint, tenancy, region, key_file)"


def is_a1(shape: str) -> bool:
    return "A1" in (shape or "").upper()


def is_e2_micro(shape: str) -> bool:
    return (shape or "") == "VM.Standard.E2.1.Micro"


def always_free_shape(shape: str) -> bool:
    return (shape or "") in FREE_SHAPES


REGION_ALIASES = {
    "iad": "us-ashburn-1",
    "ashburn": "us-ashburn-1",
    "phx": "us-phoenix-1",
    "phoenix": "us-phoenix-1",
    "ord": "us-chicago-1",
    "chicago": "us-chicago-1",
    "sjc": "us-sanjose-1",
    "sanjose": "us-sanjose-1",
    "us-sanjose-1": "us-sanjose-1",
}


def norm_region(value: str) -> str:
    key = (value or "").strip().lower()
    return REGION_ALIASES.get(key, key)


def shape_bandwidth_bps(shape: str, ocpus: float | None) -> float | None:
    if is_e2_micro(shape):
        return 50_000_000.0
    if is_a1(shape):
        cores = ocpus if ocpus and ocpus > 0 else 1.0
        return cores * 1_000_000_000.0
    return None


def reclaim_risk(
    state: str,
    cpu_p95: float | None,
    memory_p95: float | None,
    network_percent: float | None,
    a1: bool,
) -> str:
    st = (state or "").upper()
    if st == "STOPPED":
        return "stopped"
    if st and st not in {"RUNNING", "STARTING", "STOPPING"}:
        return "unknown"
    if st != "RUNNING":
        return "unknown"

    cpu_busy = cpu_p95 is not None and cpu_p95 >= IDLE_PERCENT
    mem_busy = a1 and memory_p95 is not None and memory_p95 >= IDLE_PERCENT
    net_busy = network_percent is not None and network_percent >= IDLE_PERCENT
    if cpu_busy or mem_busy or net_busy:
        return "low"
    if cpu_p95 is None:
        return "unknown"

    cpu_idle = cpu_p95 < IDLE_PERCENT
    mem_idle = (not a1) or (memory_p95 is not None and memory_p95 < IDLE_PERCENT)
    net_idle = network_percent is not None and network_percent < IDLE_PERCENT
    if cpu_idle and mem_idle and net_idle:
        return "likely"
    if cpu_idle and ((not a1) or memory_p95 is None or memory_p95 < IDLE_PERCENT):
        return "possible"
    return "unknown"


def worst_reclaim(risks: list[str]) -> str:
    order = ["stopped", "likely", "possible", "unknown", "low"]
    rank = {name: i for i, name in enumerate(order)}
    worst = "low"
    for risk in risks:
        if rank.get(risk, 99) < rank.get(worst, 99):
            worst = risk
    return worst if risks else "unknown"


def evaluate_caps(used: dict[str, float], caps: dict[str, float]) -> dict[str, Any]:
    labels = {
        "a1_ocpu": ("Ampere OCPU", "OCPU"),
        "a1_gb": ("Ampere RAM", "GB"),
        "e2_micro": ("E2 Micro VMs", "count"),
        "block_gb": ("Block storage", "GB"),
        "volume_backups": ("Volume backups", "count"),
    }
    rows: dict[str, Any] = {}
    breaches: list[dict[str, Any]] = []
    for key, cap in caps.items():
        have = float(used.get(key) or 0)
        limit = float(cap)
        label, unit = labels.get(key, (key, ""))
        row = {"used": have, "cap": limit, "unit": unit, "label": label, "ok": have <= limit + 1e-6}
        rows[key] = row
        if not row["ok"]:
            breaches.append({"id": key, "used": have, "cap": limit, "unit": unit, "label": label})
    rows["ok"] = len(breaches) == 0
    rows["breaches"] = breaches
    return rows


def network_percent(bytes_in: float | None, bytes_out: float | None, bandwidth_bps: float | None) -> float | None:
    if bandwidth_bps is None or bandwidth_bps <= 0:
        return None
    inn = bytes_in or 0.0
    out = bytes_out or 0.0
    if inn < 0 or out < 0:
        return None
    # OCI rate metrics are typically bytes/second. If the value looks like a
    # per-minute total, scale down so a quiet VM does not read as 100%+.
    bps = inn + out
    if bps > bandwidth_bps * 2 and bps / 60.0 <= bandwidth_bps * 2:
        bps = bps / 60.0
    return max(0.0, min(100.0, (bps * 8.0 / bandwidth_bps) * 100.0))


def build_report(
    *,
    instances: list[dict[str, Any]],
    block_gb: float,
    backups: int,
    cost_usd: float | None,
    cost_error: str | None,
    caps: dict[str, float],
    payg: bool,
    home_region: str,
    cost_warn_usd: float,
    fetched_at: str,
    auth: str,
    approximate: bool = False,
) -> dict[str, Any]:
    used = {
        "a1_ocpu": 0.0,
        "a1_gb": 0.0,
        "e2_micro": 0.0,
        "block_gb": float(block_gb or 0),
        "volume_backups": float(backups or 0),
    }
    paid_shapes: list[str] = []
    outside_region: list[str] = []
    home = (home_region or "").strip().lower()

    out_instances: list[dict[str, Any]] = []
    for inst in instances:
        shape = str(inst.get("shape") or "")
        ocpus = as_float(inst.get("ocpus")) or 0.0
        memory_gb = as_float(inst.get("memory_gb")) or 0.0
        name = str(inst.get("name") or inst.get("ocid") or "instance")
        region = str(inst.get("region") or "")
        state = str(inst.get("state") or "")
        if is_a1(shape):
            used["a1_ocpu"] += ocpus
            used["a1_gb"] += memory_gb
        if is_e2_micro(shape):
            used["e2_micro"] += 1
        free_shape = always_free_shape(shape)
        if not free_shape and shape:
            paid_shapes.append(name)
        if home and region and norm_region(home) != norm_region(region):
            outside_region.append(name)

        bw = as_float(inst.get("bandwidth_bps")) or shape_bandwidth_bps(shape, ocpus)
        net_pct = as_float(inst.get("network_percent"))
        if net_pct is None:
            net_pct = network_percent(as_float(inst.get("net_in_bps")), as_float(inst.get("net_out_bps")), bw)
        risk = reclaim_risk(
            state,
            as_float(inst.get("cpu_p95")),
            as_float(inst.get("memory_p95")),
            net_pct,
            is_a1(shape),
        )
        span_h = as_float(inst.get("sample_span_hours"))
        if risk in {"likely", "possible"} and span_h is not None and span_h < 24:
            risk = "unknown"
        out_instances.append(
            {
                "name": name,
                "ocid": inst.get("ocid") or "",
                "state": state,
                "shape": shape,
                "ocpus": ocpus,
                "memory_gb": memory_gb,
                "region": region,
                "always_free_shape": free_shape,
                "reclaim": {
                    "risk": risk,
                    "cpu_p95": as_float(inst.get("cpu_p95")),
                    "memory_p95": as_float(inst.get("memory_p95")),
                    "network_percent": None if net_pct is None else round(net_pct, 2),
                    "payg_exempt": payg,
                },
            }
        )

    cap_rows = evaluate_caps(used, caps)
    billed = (not approximate) and cost_usd is not None and cost_usd >= cost_warn_usd
    inventory_ok = not paid_shapes and not outside_region and bool(cap_rows.get("ok"))
    if approximate:
        staying = inventory_ok
    else:
        staying = cost_usd is not None and not billed and inventory_ok
    risks = [str((i.get("reclaim") or {}).get("risk") or "unknown") for i in out_instances]
    data: dict[str, Any] = {
        "source": "oci-local" if approximate else "oci",
        "fetched_at": fetched_at,
        "auth": auth,
        "payg": payg,
        "approximate": approximate,
        "home_region": home_region or None,
        "cost": {
            "month_usd": None if cost_usd is None else round(float(cost_usd), 4),
            "currency": "USD",
            "billed": billed,
            "skipped": approximate,
            "as_of": fetched_at,
            "error": None if approximate else cost_error,
        },
        "caps": cap_rows,
        "staying_free": staying if (approximate or cost_usd is not None) else None,
        "paid_shapes": paid_shapes,
        "outside_home_region": outside_region,
        "instances": out_instances,
        "reclaim": {
            "worst": worst_reclaim(risks),
            "payg_exempt": payg,
            "idle_percent": IDLE_PERCENT,
            "approximate": approximate,
        },
    }

    issues: list[str] = []
    quality = "ok"
    if cost_error and not approximate:
        issues.append(cost_error)
        quality = "degraded"
    if billed:
        issues.append(f"billed ${cost_usd:.2f} this month")
        quality = "error"
    if paid_shapes:
        issues.append("non-Always-Free shape: " + ", ".join(paid_shapes[:4]))
        quality = "error"
    if outside_region:
        issues.append("outside home region: " + ", ".join(outside_region[:4]))
        quality = "degraded" if quality == "ok" else quality
    if cap_rows.get("breaches"):
        labels = [str(b.get("label") or b.get("id")) for b in cap_rows["breaches"]]
        issues.append("over published cap: " + ", ".join(labels))
        if quality == "ok":
            quality = "degraded"
    if any(i.get("state") == "STOPPED" for i in out_instances):
        stopped = [str(i.get("name")) for i in out_instances if i.get("state") == "STOPPED"]
        issues.append("stopped: " + ", ".join(stopped[:4]))
        quality = "error"
    worst = data["reclaim"]["worst"]
    if worst in {"likely", "possible"} and quality == "ok" and not data.get("payg"):
        quality = "degraded"
        issues.append(f"reclaim-shaped idle ({worst})")

    return {"quality": quality, "data": data, "error": "; ".join(issues) if issues else ""}


def _attr(obj: Any, *names: str, default: Any = None) -> Any:
    for name in names:
        if isinstance(obj, dict) and name in obj:
            return obj[name]
        if hasattr(obj, name):
            return getattr(obj, name)
    return default


def _metric_values(items: Any) -> list[float]:
    out: list[float] = []
    for item in items or []:
        for point in _attr(item, "aggregated_datapoints", default=[]) or []:
            val = as_float(_attr(point, "value"))
            if val is not None:
                out.append(val)
    return out


def _metric_p95(values: list[float]) -> float | None:
    if not values:
        return None
    return max(values)


def month_window(now: datetime) -> tuple[datetime, datetime]:
    start = datetime(now.year, now.month, 1, tzinfo=timezone.utc)
    end = datetime(now.year, now.month, now.day, tzinfo=timezone.utc)
    if end <= start:
        end = start + timedelta(days=1)
    return start, end


def percentile(values: list[float], p: float = 0.95) -> float | None:
    if not values:
        return None
    xs = sorted(values)
    if len(xs) == 1:
        return xs[0]
    idx = (len(xs) - 1) * p
    lo = int(idx)
    hi = min(lo + 1, len(xs) - 1)
    frac = idx - lo
    return xs[lo] * (1.0 - frac) + xs[hi] * frac


def parse_imds(raw: dict[str, Any]) -> dict[str, Any]:
    shape_cfg = raw.get("shapeConfig") if isinstance(raw.get("shapeConfig"), dict) else {}
    region_info = raw.get("regionInfo") if isinstance(raw.get("regionInfo"), dict) else {}
    bw_gbps = as_float(shape_cfg.get("networkingBandwidthInGbps"))
    return {
        "ocid": str(raw.get("id") or ""),
        "name": str(raw.get("hostname") or raw.get("displayName") or "instance"),
        "display_name": str(raw.get("displayName") or ""),
        "state": str(raw.get("state") or "Running").upper(),
        "shape": str(raw.get("shape") or ""),
        "ocpus": as_float(shape_cfg.get("ocpus")) or 0.0,
        "memory_gb": as_float(shape_cfg.get("memoryInGBs")) or 0.0,
        "region": str(raw.get("canonicalRegionName") or region_info.get("regionIdentifier") or raw.get("region") or ""),
        "bandwidth_bps": None if bw_gbps is None else bw_gbps * 1_000_000_000.0,
    }


def fetch_imds(timeout: float = 2.0) -> dict[str, Any] | None:
    req = urllib.request.Request(
        "http://169.254.169.254/opc/v2/instance/",
        headers={"Authorization": "Bearer Oracle", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:  # noqa: BLE001
        return None


def cpu_busy_percent(sample_s: float = 0.4) -> float | None:
    def snap() -> tuple[float, float] | None:
        try:
            with open("/proc/stat", "r", encoding="utf-8") as f:
                parts = f.readline().split()
        except OSError:
            return None
        if len(parts) < 5:
            return None
        nums = [float(x) for x in parts[1:8]]
        idle = nums[3] + (nums[4] if len(nums) > 4 else 0)
        return (sum(nums), idle)

    a = snap()
    time.sleep(sample_s)
    b = snap()
    if not a or not b:
        return None
    dt, didle = b[0] - a[0], b[1] - a[1]
    if dt <= 0:
        return None
    return max(0.0, min(100.0, (1.0 - didle / dt) * 100.0))


def mem_used_percent() -> float | None:
    info: dict[str, float] = {}
    try:
        with open("/proc/meminfo", "r", encoding="utf-8") as f:
            for line in f:
                bits = line.split()
                if len(bits) >= 2:
                    info[bits[0].rstrip(":")] = float(bits[1])
    except OSError:
        return None
    total = info.get("MemTotal")
    avail = info.get("MemAvailable")
    if not total:
        return None
    used = total - avail if avail is not None else total - info.get("MemFree", 0)
    return max(0.0, min(100.0, used / total * 100.0))


def local_disk_gb() -> float:
    try:
        out = subprocess.check_output(
            ["lsblk", "-b", "-d", "-n", "-o", "SIZE,TYPE"],
            text=True,
            timeout=3,
        )
    except (OSError, subprocess.SubprocessError):
        return 0.0
    total = 0.0
    for line in out.splitlines():
        parts = line.split()
        if len(parts) < 2 or parts[1] != "disk":
            continue
        total += float(parts[0])
    return total / (1024.0 ** 3)


def local_net_bytes() -> int:
    skip = ("lo", "docker", "br-", "veth", "tun", "tailscale", "cni", "flannel", "virbr")
    total = 0
    base = "/sys/class/net"
    try:
        names = os.listdir(base)
    except OSError:
        return 0
    for name in names:
        if any(name == s or name.startswith(s) for s in skip):
            continue
        try:
            with open(os.path.join(base, name, "statistics", "rx_bytes"), encoding="utf-8") as f:
                total += int(f.read().strip() or "0")
            with open(os.path.join(base, name, "statistics", "tx_bytes"), encoding="utf-8") as f:
                total += int(f.read().strip() or "0")
        except (OSError, ValueError):
            continue
    return total


def state_path() -> str:
    candidates = [
        os.environ.get("INFOHUB_OCI_STATE"),
        os.path.join("/var/lib/infohub-agent", "oci-state.json"),
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "state.json"),
        os.path.join("/tmp", "infohub-oci-state.json"),
    ]
    for path in candidates:
        if not path:
            continue
        directory = os.path.dirname(path)
        if os.path.isdir(directory) and os.access(directory, os.W_OK):
            return path
        if os.path.isfile(path) and os.access(path, os.W_OK):
            return path
    return "/tmp/infohub-oci-state.json"


def load_state() -> dict[str, Any]:
    path = state_path()
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def save_state(state: dict[str, Any]) -> None:
    path = state_path()
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f)
    os.replace(tmp, path)


def collect_local(cfg: dict[str, Any]) -> dict[str, Any]:
    raw = fetch_imds()
    if not raw:
        raise RuntimeError("OCI IMDS not available (not an OCI instance, or metadata service blocked)")
    inst = parse_imds(raw)
    now = datetime.now(timezone.utc)
    cpu = cpu_busy_percent()
    mem = mem_used_percent()
    disk = local_disk_gb()
    net_now = local_net_bytes()
    state = load_state()
    samples = [s for s in (state.get("samples") or []) if isinstance(s, dict)]
    cutoff = (now - timedelta(days=7)).isoformat()
    samples = [s for s in samples if str(s.get("t") or "") >= cutoff]

    net_pct = None
    prev_bytes = as_float(state.get("net_bytes"))
    prev_at = str(state.get("net_at") or "")
    if prev_bytes is not None and prev_at:
        try:
            prev_time = datetime.fromisoformat(prev_at.replace("Z", "+00:00"))
            dt = (now - prev_time).total_seconds()
            if dt > 1:
                bps = max(0.0, (net_now - prev_bytes) / dt)
                net_pct = network_percent(bps, 0.0, inst.get("bandwidth_bps") or shape_bandwidth_bps(inst["shape"], inst["ocpus"]))
        except ValueError:
            pass

    samples.append(
        {
            "t": now.replace(microsecond=0).isoformat().replace("+00:00", "Z"),
            "cpu": cpu,
            "mem": mem,
            "net": net_pct,
        }
    )
    try:
        save_state({"net_bytes": net_now, "net_at": now.replace(microsecond=0).isoformat().replace("+00:00", "Z"), "samples": samples[-800:]})
    except OSError:
        pass

    cpu_vals = [v for s in samples if (v := as_float(s.get("cpu"))) is not None]
    mem_vals = [v for s in samples if (v := as_float(s.get("mem"))) is not None]
    net_vals = [v for s in samples if (v := as_float(s.get("net"))) is not None]
    span_h = 0.0
    times = [str(s.get("t") or "") for s in samples if s.get("t")]
    if len(times) >= 2:
        try:
            t0 = datetime.fromisoformat(times[0].replace("Z", "+00:00"))
            t1 = datetime.fromisoformat(times[-1].replace("Z", "+00:00"))
            span_h = max(0.0, (t1 - t0).total_seconds() / 3600.0)
        except ValueError:
            span_h = 0.0

    inst.update(
        {
            "cpu_p95": percentile(cpu_vals, 0.95),
            "memory_p95": percentile(mem_vals, 0.95),
            "network_percent": percentile(net_vals, 0.95) if net_vals else net_pct,
            "sample_span_hours": span_h,
            "sample_count": len(samples),
        }
    )
    home = str(cfg.get("home_region") or inst.get("region") or "")
    return build_report(
        instances=[inst],
        block_gb=disk,
        backups=0,
        cost_usd=None,
        cost_error=None,
        caps=cfg["caps"],
        payg=bool(cfg.get("payg")),
        home_region=home,
        cost_warn_usd=float(cfg.get("cost_warn_usd") or 0.01),
        fetched_at=utc_now(),
        auth="local",
        approximate=True,
    )


def fetch_tenancy(cfg: dict[str, Any]) -> dict[str, Any]:
    try:
        import oci  # type: ignore
    except ImportError:
        raise RuntimeError("install the oci SDK: python3 -m pip install -r requirements.txt") from None

    auth = cfg.get("auth") or "api_key"
    signer = None
    if auth in {"instance_principal", "instance_principals", "instance"}:
        signer = oci.auth.signers.InstancePrincipalsSecurityTokenSigner()
        region = str(cfg.get("region") or getattr(signer, "region", "") or "")
        tenancy = str(cfg.get("tenancy") or getattr(signer, "tenancy_id", "") or "")
        config = {"region": region, "tenancy": tenancy}
        client_kw: dict[str, Any] = {"config": config, "signer": signer}
    else:
        config_file = str(cfg.get("oci_config") or os.path.expanduser("~/.oci/config"))
        profile = str(cfg.get("oci_profile") or "DEFAULT")
        if cfg.get("user") and cfg.get("key_file"):
            config = {
                "user": str(cfg["user"]),
                "key_file": str(cfg["key_file"]),
                "fingerprint": str(cfg["fingerprint"]),
                "tenancy": str(cfg["tenancy"]),
                "region": str(cfg.get("region") or "us-ashburn-1"),
            }
            if cfg.get("pass_phrase"):
                config["pass_phrase"] = str(cfg["pass_phrase"])
        else:
            config = oci.config.from_file(file_location=config_file, profile_name=profile)
            if cfg.get("region"):
                config["region"] = str(cfg["region"])
        tenancy = str(cfg.get("tenancy") or config.get("tenancy") or "")
        region = str(cfg.get("region") or config.get("region") or "")
        client_kw = {"config": config}

    identity = oci.identity.IdentityClient(**client_kw)
    compute = oci.core.ComputeClient(**client_kw)
    block = oci.core.BlockstorageClient(**client_kw)
    usage = oci.usage_api.UsageapiClient(**client_kw)
    monitoring = oci.monitoring.MonitoringClient(**client_kw)

    if not tenancy:
        tenancy = identity.get_user(config["user"]).data.compartment_id if config.get("user") else ""
    if not tenancy:
        raise RuntimeError("tenancy OCID required")

    compartment_ids = [tenancy]
    try:
        comps = oci.pagination.list_call_get_all_results(
            identity.list_compartments,
            tenancy,
            compartment_id_in_subtree=True,
            access_level="ANY",
        ).data
        for comp in comps:
            state = str(_attr(comp, "lifecycle_state") or "")
            if state in {"", "ACTIVE"}:
                compartment_ids.append(str(_attr(comp, "id")))
    except Exception as exc:  # noqa: BLE001
        if "NotAuthorized" not in type(exc).__name__ and "404" not in str(exc):
            pass

    ads = []
    try:
        ads = identity.list_availability_domains(tenancy).data or []
    except Exception:  # noqa: BLE001
        ads = []

    raw_instances: list[Any] = []
    for cid in compartment_ids:
        try:
            raw_instances.extend(
                oci.pagination.list_call_get_all_results(compute.list_instances, cid).data or []
            )
        except Exception:  # noqa: BLE001
            continue

    instances: list[dict[str, Any]] = []
    for inst in raw_instances:
        state = str(_attr(inst, "lifecycle_state") or "")
        if state in {"TERMINATED", "TERMINATING"}:
            continue
        shape = str(_attr(inst, "shape") or "")
        shape_cfg = _attr(inst, "shape_config")
        instances.append(
            {
                "ocid": str(_attr(inst, "id") or ""),
                "name": str(_attr(inst, "display_name") or ""),
                "state": state,
                "shape": shape,
                "ocpus": as_float(_attr(shape_cfg, "ocpus")) or 0.0,
                "memory_gb": as_float(_attr(shape_cfg, "memory_in_gbs")) or 0.0,
                "region": str(_attr(inst, "region") or region),
                "compartment_id": str(_attr(inst, "compartment_id") or ""),
            }
        )

    block_gb = 0.0
    for cid in compartment_ids:
        try:
            for vol in oci.pagination.list_call_get_all_results(block.list_volumes, compartment_id=cid).data or []:
                if str(_attr(vol, "lifecycle_state") or "") in {"TERMINATED", "FAULTY"}:
                    continue
                block_gb += as_float(_attr(vol, "size_in_gbs")) or 0.0
        except Exception:  # noqa: BLE001
            pass
        for ad in ads:
            ad_name = str(_attr(ad, "name") or "")
            if not ad_name:
                continue
            try:
                boots = (
                    oci.pagination.list_call_get_all_results(
                        block.list_boot_volumes,
                        availability_domain=ad_name,
                        compartment_id=cid,
                    ).data
                    or []
                )
                for vol in boots:
                    if str(_attr(vol, "lifecycle_state") or "") in {"TERMINATED", "FAULTY"}:
                        continue
                    block_gb += as_float(_attr(vol, "size_in_gbs")) or 0.0
            except Exception:  # noqa: BLE001
                continue

    backups = 0
    for cid in compartment_ids:
        for lister in (block.list_volume_backups, block.list_boot_volume_backups):
            try:
                items = oci.pagination.list_call_get_all_results(lister, compartment_id=cid).data or []
            except Exception:  # noqa: BLE001
                continue
            for item in items:
                state = str(_attr(item, "lifecycle_state") or "")
                if state in {"AVAILABLE", "CREATING"}:
                    backups += 1

    now = datetime.now(timezone.utc)
    start, end = month_window(now)
    cost_usd: float | None = None
    cost_error: str | None = None
    try:
        details = oci.usage_api.models.RequestSummarizedUsagesDetails(
            tenant_id=tenancy,
            time_usage_started=start,
            time_usage_ended=end,
            granularity="DAILY",
            query_type="COST",
            group_by=["service"],
        )
        resp = usage.request_summarized_usages(details)
        items = _attr(resp, "data")
        rows = _attr(items, "items", default=items) or []
        total = 0.0
        for row in rows:
            total += as_float(_attr(row, "computed_amount")) or 0.0
        cost_usd = total
    except Exception as exc:  # noqa: BLE001
        cost_error = f"cost: {exc}"

    end_m = now
    start_m = now - timedelta(days=7)
    for inst in instances:
        ocid = inst["ocid"]
        cid = inst.get("compartment_id") or tenancy
        cpu = query_metric(monitoring, oci, cid, ocid, "oci_compute", "CpuUtilization[7d].percentile(0.95)", start_m, end_m)
        if cpu is None:
            cpu = query_metric(
                monitoring, oci, cid, ocid, "oci_computeagent", "CpuUtilization[7d].percentile(0.95)", start_m, end_m
            )
        mem = query_metric(
            monitoring, oci, cid, ocid, "oci_computeagent", "MemoryUtilization[7d].percentile(0.95)", start_m, end_m
        )
        net_in = query_metric(monitoring, oci, cid, ocid, "oci_compute", "NetworksBytesIn[1d].mean()", start_m, end_m)
        net_out = query_metric(monitoring, oci, cid, ocid, "oci_compute", "NetworksBytesOut[1d].mean()", start_m, end_m)
        inst["cpu_p95"] = cpu
        inst["memory_p95"] = mem
        inst["net_in_bps"] = net_in
        inst["net_out_bps"] = net_out

    home = str(cfg.get("home_region") or region or "")
    return build_report(
        instances=instances,
        block_gb=block_gb,
        backups=backups,
        cost_usd=cost_usd,
        cost_error=cost_error,
        caps=cfg["caps"],
        payg=bool(cfg.get("payg")),
        home_region=home,
        cost_warn_usd=float(cfg.get("cost_warn_usd") or 0.01),
        fetched_at=utc_now(),
        auth=auth if signer is None else "instance_principal",
    )


def mql_query(query: str, resource_id: str) -> str:
    idx = query.find("]")
    if idx >= 0:
        return query[: idx + 1] + f'{{resourceId = "{resource_id}"}}' + query[idx + 1 :]
    return query


def query_metric(
    monitoring: Any,
    oci: Any,
    compartment_id: str,
    resource_id: str,
    namespace: str,
    query: str,
    start: datetime,
    end: datetime,
) -> float | None:
    q = mql_query(query, resource_id)
    try:
        details = oci.monitoring.models.SummarizeMetricsDataDetails(
            namespace=namespace,
            query=q,
            start_time=start,
            end_time=end,
        )
        resp = monitoring.summarize_metrics_data(compartment_id, details)
        values = _metric_values(_attr(resp, "data") or [])
        if "percentile" in query:
            return _metric_p95(values)
        if not values:
            return None
        return sum(values) / len(values)
    except Exception:  # noqa: BLE001
        return None


def main() -> int:
    raw = sys.stdin.read().strip() or "{}"
    try:
        stdin_obj = json.loads(raw)
    except json.JSONDecodeError:
        print(json.dumps({"quality": "error", "error": "invalid stdin json", "data": {}}))
        return 0

    cfg = merge_settings(stdin_obj if isinstance(stdin_obj, dict) else {})
    missing = auth_ready(cfg)
    if missing:
        print(json.dumps({"quality": "error", "error": missing, "data": {"fetched_at": utc_now(), "source": "oci"}}))
        return 0

    try:
        if is_local_auth(str(cfg.get("auth") or "local")):
            result = collect_local(cfg)
        else:
            result = fetch_tenancy(cfg)
    except Exception as exc:  # noqa: BLE001
        print(
            json.dumps(
                {
                    "quality": "error",
                    "error": str(exc),
                    "data": {"fetched_at": utc_now(), "source": "oci"},
                }
            )
        )
        return 0

    out = {"quality": result["quality"], "data": result["data"]}
    if result.get("error"):
        out["error"] = result["error"]
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
