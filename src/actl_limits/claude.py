"""What Claude Code tells its status line, kept: the two usage windows and the cost of a session.

Standard library and the core's kernel only: it runs in the status line recorder."""

from __future__ import annotations

import math
import time

from agentctl_core.kernel.store import JsonStore

from .files import plain
from .model import window

THROTTLE = 20  # seconds between statusline writes
HEARTBEAT = 300  # an unchanged file is still rewritten this often, so its age stays honest
USAGE_THROTTLE = 60
DAY = 86400


def from_statusline(payload: object, ts: float | None = None) -> dict | None:
    rl = payload.get("rate_limits") if isinstance(payload, dict) else None
    if not isinstance(rl, dict):
        return None
    five, week = window(rl.get("five_hour")), window(rl.get("seven_day"))
    if not (five or week):
        return None
    return {
        "kind": "claude",
        "ts": time.time() if ts is None else ts,
        "source": "statusline",
        "five_hour": five,
        "seven_day": week,
    }


def carry(data: dict, old: dict | None, now: float) -> dict:
    """A statusline payload may carry only one of the two windows (Claude reports each
    independently, and none before the first reply of a session). A window the new payload lacks
    keeps its last value while that window has not reset yet, so the usage ring never loses half of
    itself between two payloads."""
    out = dict(data)
    for name in ("five_hour", "seven_day"):
        w = window((old or {}).get(name))
        if not out.get(name) and w and w["resets_at"] > now:
            out[name] = w
    return out


def save_claude(st: JsonStore, data: dict, now: float | None = None) -> bool:
    """Throttled, change-only write of claude.json. True when written."""
    now = time.time() if now is None else now
    written = []

    def change(stored: dict) -> dict | None:
        old = plain(stored)
        merged = carry(data, old, now)
        same = all(old.get(k) == merged.get(k) for k in ("five_hour", "seven_day"))
        age = now - float(old.get("ts") or 0)
        if 0 <= age < THROTTLE or (same and 0 <= age < HEARTBEAT):  # below 0: the clock was set
            return None
        written.append(True)
        return {**merged, "ts": now}

    st.update(change)
    return bool(written)


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return value


def save_cost(
    st: JsonStore, payload: object, now: float | None = None, keep_days: float = 90.0
) -> bool:
    """Write cost/duration from the statusline input under its session, at most every 60 s per
    session. Sessions not heard of for `keep_days` are dropped. True when written."""
    now = time.time() if now is None else now
    if not isinstance(payload, dict):
        return False
    sid, cost = payload.get("session_id"), payload.get("cost")
    if not isinstance(sid, str) or not sid or len(sid) > 200 or not isinstance(cost, dict):
        return False
    new = {
        "cost_usd": _number(cost.get("total_cost_usd")),
        "lines_added": _number(cost.get("total_lines_added")),
        "lines_removed": _number(cost.get("total_lines_removed")),
    }
    duration = _number(cost.get("total_duration_ms"))
    new["duration_s"] = None if duration is None else duration / 1000
    written = []

    def change(stored: dict) -> dict | None:
        sessions = stored.get("sessions") or {}
        old = sessions.get(sid) or {}
        if 0 <= now - float(old.get("as_of") or 0) < USAGE_THROTTLE:
            return None
        kept = {
            k: v for k, v in sessions.items() if now - float(v.get("as_of") or 0) < keep_days * DAY
        }
        kept[sid] = {**old, **{k: v for k, v in new.items() if v is not None}, "as_of": now}
        written.append(True)
        return {"sessions": kept}

    st.update(change)
    return bool(written)
