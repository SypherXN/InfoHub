"""Newest backup file in a directory (filename timestamp preferred over mtime)."""

from __future__ import annotations

import os
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_SKIP_SUFFIXES = ("-wal", "-shm", ".wal", ".shm")

_TS_PATTERNS = (
    re.compile(r"(20\d{2})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})Z"),
    re.compile(r"(20\d{2})-(\d{2})-(\d{2})-(\d{2})(\d{2})(?!\d)"),
    re.compile(r"(20\d{2})(\d{2})(\d{2})[-_](\d{2})(\d{2})(?!\d)"),
)


def parse_backup_timestamp(name: str) -> datetime | None:
    for pat in _TS_PATTERNS:
        m = pat.search(name)
        if not m:
            continue
        g = m.groups()
        try:
            if len(g) == 6:
                return datetime(
                    int(g[0]), int(g[1]), int(g[2]), int(g[3]), int(g[4]), int(g[5]), tzinfo=timezone.utc
                )
            return datetime(int(g[0]), int(g[1]), int(g[2]), int(g[3]), int(g[4]), tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def parse_systemd_timestamp(raw: str | None) -> datetime | None:
    text = (raw or "").strip()
    if not text or text in {"n/a", "-", "0"}:
        return None
    text = re.sub(r"\.\d+", "", text)
    text = re.sub(r"\s+(UTC|utc|GMT|gmt)$", "", text)
    try:
        return datetime.strptime(text, "%a %Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def skip_sidecar(name: str) -> bool:
    lower = name.lower()
    return lower.endswith(_SKIP_SUFFIXES)


def iso_z(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def resolve_backup_dir(explicit: str | None, candidates: list[str]) -> str | None:
    exp = (explicit or "").strip()
    if exp:
        return exp
    existing = [p.strip() for p in candidates if p and str(p).strip() and os.path.isdir(str(p).strip())]
    if existing:
        return existing[0]
    for p in candidates:
        p = (p or "").strip()
        if p:
            return p
    return None


def inspect_backups(
    dir_path: str | None,
    globs: list[str],
    max_age_hours: float,
    now: datetime | None = None,
) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    out: dict[str, Any] = {
        "path": dir_path,
        "found": False,
        "filename": None,
        "newest_at": None,
        "age_hours": None,
        "size_bytes": None,
        "stale": True,
        "max_age_hours": max_age_hours,
        "error": None,
    }
    if not dir_path:
        out["error"] = "no backup directory"
        return out
    root = Path(dir_path)
    try:
        exists = root.is_dir()
    except OSError as e:
        out["error"] = f"unreadable: {e}"
        return out
    if not exists:
        out["error"] = "directory missing"
        return out

    best: tuple[datetime, Path] | None = None
    try:
        for pattern in globs:
            for path in root.glob(pattern):
                if not path.is_file() or skip_sidecar(path.name):
                    continue
                when = parse_backup_timestamp(path.name)
                if when is None:
                    when = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
                if best is None or when > best[0]:
                    best = (when, path)
    except OSError as e:
        out["error"] = f"unreadable: {e}"
        return out

    if best is None:
        out["error"] = "no backups"
        return out

    when, path = best
    if when > now:
        when = now
    age_hours = (now - when).total_seconds() / 3600.0
    try:
        size = path.stat().st_size
    except OSError:
        size = None
    out.update(
        {
            "found": True,
            "filename": path.name,
            "newest_at": iso_z(when),
            "age_hours": round(age_hours, 1),
            "size_bytes": size,
            "stale": age_hours > float(max_age_hours),
            "error": None,
        }
    )
    return out


def inspect_systemd_backup(unit: str) -> dict[str, Any] | None:
    name = (unit or "").strip()
    if not name:
        return None
    try:
        proc = subprocess.run(
            [
                "systemctl",
                "show",
                name,
                "--property=LoadState,Result,ExecMainStatus,ExecMainExitTimestamp,InactiveExitTimestamp",
            ],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    props: dict[str, str] = {}
    for line in proc.stdout.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            props[key] = value
    if props.get("LoadState") in {None, "not-found", "masked"}:
        return None
    when = parse_systemd_timestamp(props.get("ExecMainExitTimestamp")) or parse_systemd_timestamp(
        props.get("InactiveExitTimestamp")
    )
    ok = props.get("Result") == "success" or props.get("ExecMainStatus") == "0"
    return {"when": when, "ok": bool(ok and when), "unit": name}


def apply_gdrive_success(local: dict[str, Any], unit: str, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    out = dict(local)
    remote = inspect_systemd_backup(unit)
    gdrive = {
        "enabled": remote is not None,
        "unit": (unit or "").strip() or None,
        "last_success_at": None,
        "ok": False,
    }
    if remote:
        gdrive["ok"] = bool(remote.get("ok"))
        if remote.get("when"):
            gdrive["last_success_at"] = iso_z(remote["when"])
    out["gdrive"] = gdrive

    candidates: list[datetime] = []
    if local.get("found") and local.get("newest_at"):
        try:
            candidates.append(datetime.fromisoformat(str(local["newest_at"]).replace("Z", "+00:00")))
        except ValueError:
            pass
    if gdrive["ok"] and remote and remote.get("when"):
        candidates.append(remote["when"])
    if not candidates:
        return out

    newest = max(candidates)
    if newest > now:
        newest = now
    age_hours = (now - newest).total_seconds() / 3600.0
    out.update(
        {
            "found": True,
            "newest_at": iso_z(newest),
            "age_hours": round(age_hours, 1),
            "stale": age_hours > float(local.get("max_age_hours") or 0),
            "error": None,
        }
    )
    if not local.get("found"):
        out["filename"] = local.get("filename") or "google-drive"
    return out


def degrade_for_backup(quality: str, errors: list[str], backup: dict[str, Any]) -> str:
    if not backup.get("stale"):
        return quality
    msg = "no backup" if not backup.get("found") else "backup stale"
    if msg not in errors:
        errors.append(msg)
    if quality == "ok":
        return "degraded"
    return quality
