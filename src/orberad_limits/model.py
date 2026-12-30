"""The shape of the numbers of one tool, as the recorder and the readers store them:
{kind, ts, source, five_hour: {used_percentage, resets_at}, seven_day, month, error, reached}."""

from __future__ import annotations

import math

KINDS = ("claude", "codex", "opencode")
LABELS = {"claude": "Claude Code", "codex": "Codex", "opencode": "opencode"}
WINDOWS = (("five_hour", "5h"), ("seven_day", "wk"), ("month", "mo"))
USED_MAX = 1000  # a harness may count past its limit
TIME_MAX = 1e11  # seconds; later is not a time that can be shown
ERRORS = ("unauthorized", "malformed response", "timeout", "network", "insecure url")


def window(w: object) -> dict | None:
    """One window as {used_percentage, resets_at}; None for what is no percentage or no time."""
    try:
        used, resets = float(w["used_percentage"]), float(w["resets_at"])  # type: ignore[index]
    except (TypeError, KeyError, ValueError, OverflowError):
        return None
    if not (0 <= used <= USED_MAX and 0 < resets <= TIME_MAX):  # false for nan too
        return None
    return {"used_percentage": used, "resets_at": resets}


def _error(text: object) -> str | None:
    if not isinstance(text, str):
        return None
    words = text.startswith("http ") and text[5:].isdigit()
    return text if words or text in ERRORS else "network"


def clean(kind: str, data: object) -> dict | None:
    """Data of one tool from a file or another machine, cut to the known keys and types: nothing
    else of it reaches a page, a note or a node answer. None when it says nothing."""
    if kind not in KINDS or not isinstance(data, dict):
        return None
    try:
        ts = float(data.get("ts") or 0)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(ts):
        return None
    out: dict = {"kind": kind, "ts": ts}
    source = data.get("source")
    out["source"] = source if source in ("statusline", "rollout", "api") else ""
    for name, _ in WINDOWS:
        out[name] = window(data.get(name))
    if error := _error(data.get("error")):
        out["error"] = error
    reached = data.get("reached")
    if isinstance(reached, str) and reached:
        out["reached"] = "".join(c for c in reached if c.isalnum() or c in "_-")[:40] or "yes"
    if not (error or out.get("reached") or any(out[n] for n, _ in WINDOWS)):
        return None
    return out
