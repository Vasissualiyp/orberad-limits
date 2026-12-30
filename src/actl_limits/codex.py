"""Codex's windows from the rollout files it writes anyway."""

from __future__ import annotations

import json
import os
import stat
from collections.abc import Mapping
from pathlib import Path

from agentctl_core.kernel.store import JsonStore

from .files import plain
from .model import WINDOWS, window
from .settings import Settings, in_home

TAIL = 512 * 1024


def _window_name(minutes: float) -> str | None:
    if minutes <= 360:
        return "five_hour"
    if minutes >= 40320:  # the free plan's single window of 30 days
        return "month"
    return "seven_day" if 1440 <= minutes <= 20160 else None


def parse_rollout_tail(text: str) -> dict | None:
    """The last rate_limits object that carries a window, from the tail of a rollout (first and last
    lines may be cut). `used_percent` is what is used."""
    for line in reversed(text.splitlines()):
        if '"rate_limits"' not in line:
            continue
        try:
            row = json.loads(line)
            payload = row.get("payload") or {}
            rl = payload.get("rate_limits") or row.get("rate_limits")
        except (ValueError, AttributeError, RecursionError):
            continue
        if not isinstance(rl, dict):
            continue
        out: dict = {name: None for name, _ in WINDOWS}
        for w in (rl.get("primary"), rl.get("secondary")):
            try:
                minutes = float(w["window_minutes"])
                mapped = window(
                    {"used_percentage": w.get("used_percent"), "resets_at": w.get("resets_at")}
                )
            except (TypeError, KeyError, ValueError, AttributeError):
                continue
            if name := _window_name(minutes):
                out[name] = mapped
        if any(out.values()):
            if rl.get("rate_limit_reached_type"):
                out["reached"] = str(rl["rate_limit_reached_type"])
            return out
    return None


def codex_root(s: Settings, env: Mapping[str, str] | None = None) -> Path | None:
    """Where the rollouts are, or None when `env` has no home to look in."""
    env = os.environ if env is None else env
    home = in_home(s.codex_home or env.get("CODEX_HOME") or "~/.codex", env)
    return home / "sessions" if home else None


def recent_rollouts(root: Path, limit: int = 10) -> list[tuple[float, Path]]:
    """(mtime, path) of the newest rollouts in the last three day directories, newest first."""
    root = Path(root)
    days: list[Path] = []
    try:
        for y in sorted((d for d in root.iterdir() if d.is_dir()), reverse=True)[:3]:
            for m in sorted((d for d in y.iterdir() if d.is_dir()), reverse=True)[:3]:
                days += sorted((d for d in m.iterdir() if d.is_dir()), reverse=True)[:3]
    except OSError:
        return []
    found = []
    for d in sorted(days, reverse=True)[:3]:
        for f in d.glob("rollout-*.jsonl"):
            try:
                info = f.stat()
            except OSError:
                continue
            if stat.S_ISREG(info.st_mode):
                found.append((info.st_mtime, f))
    return sorted(found, reverse=True)[:limit]


def scan_codex(st: JsonStore, root: Path) -> dict | None:
    """Refresh codex.json from the newest rollout that reports limits, if newer than what is stored.
    A session refused for being over the limit carries none, so the newest file alone is not
    enough."""
    old = plain(st.read()) or None
    for mtime, path in recent_rollouts(root):
        if old and mtime <= float(old.get("ts") or 0):
            return old
        try:
            with open(path, "rb") as f:
                f.seek(0, 2)
                f.seek(max(0, f.tell() - TAIL))
                text = f.read().decode(errors="replace")
        except OSError:
            continue
        parsed = parse_rollout_tail(text)
        if not parsed:
            continue
        data = {"kind": "codex", "ts": mtime, "source": "rollout", **parsed}
        st.write(data)
        return data
    return old
