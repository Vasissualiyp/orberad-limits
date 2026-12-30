"""Plain-text forms of the numbers: the reset time, one line per tool, the one-line header."""

from __future__ import annotations

import time

from .model import KINDS, WINDOWS

DAY = 86400


def fmt_time(epoch: float, now: float | None = None) -> str:
    """04:56 today, Sun 15:33 within six days, else Jun 04."""
    now = time.time() if now is None else now
    t, n = time.localtime(epoch), time.localtime(now)
    if (t.tm_year, t.tm_yday) == (n.tm_year, n.tm_yday):
        return time.strftime("%H:%M", t)
    if abs(epoch - now) < 6 * DAY:
        return time.strftime("%a %H:%M", t)
    return time.strftime("%b %d", t)


def view(w: dict | None, now: float | None = None) -> dict | str | None:
    """None (no data), 'reset' (window passed), or the window."""
    now = time.time() if now is None else now
    if not w:
        return None
    return "reset" if float(w["resets_at"]) <= now else w


def part(label: str, w: dict | None, now: float, short_reset: bool) -> str | None:
    v = view(w, now)
    if v is None:
        return None
    if v == "reset":
        return f"{label} reset"
    when = fmt_time(v["resets_at"], now)
    if short_reset and when[:1].isalpha() and ":" in when:
        when = when.split()[0]  # the weekday only
    return f"{label} {v['used_percentage']:.0f}% ↻{when}"


def age_text(ts: float | None, now: float | None = None) -> str:
    if not ts:
        return ""
    secs = max(0, (time.time() if now is None else now) - float(ts or 0))
    if secs < 3600:
        return ""
    return f"{int(secs // 3600)}h old" if secs < DAY else f"{int(secs // DAY)}d old"


def unavailable(data: dict | None) -> bool:
    """True when the last fetch failed (the windows shown, if any, are stale)."""
    return bool(data and data.get("error"))


def summary_line(kind: str, data: dict | None, now: float | None = None, own: str = "") -> str:
    """`claude    5h 23% ↻04:56 · wk 70% ↻Sun 15:33 (5h old) · via box2`, plain text."""
    now = time.time() if now is None else now
    head = f"{kind:<9} "
    if not data:
        return head + "no data yet"
    parts = [p for name, lab in WINDOWS if (p := part(lab, data.get(name), now, False))]
    line = " · ".join(parts) or "no data yet"
    if age := age_text(data.get("ts"), now):
        line += f" ({age})"
    if own and data.get("host") and data["host"] != own:
        line += f" · via {data['host']}"
    if data.get("reached"):
        line += " · limit reached"
    if unavailable(data):
        line += f" · unavailable: {data['error']}"
    return head + line


def summary_lines(limits: dict, now: float | None = None, own: str = "") -> list[str]:
    """One line per tool; claude and codex always have one, opencode only with data."""
    return [
        summary_line(k, (limits or {}).get(k), now, own)
        for k in KINDS
        if k != "opencode" or (limits or {}).get(k)
    ]


def compact(limits: dict, now: float | None = None) -> str:
    """`claude 6%/70% · codex 48%` for one-line headers."""
    now = time.time() if now is None else now
    out = []
    for kind in KINDS:
        data = (limits or {}).get(kind)
        if not data:
            continue
        if not any(data.get(name) for name, _ in WINDOWS):
            if unavailable(data):
                out.append(f"{kind} unavailable")
            continue
        names = ["five_hour", "seven_day"]
        if not any(data.get(n) for n in names):
            names = []  # a plan with a month window only
        if data.get("month"):
            names.append("month")
        pcts = []
        for name in names:
            v = view(data.get(name), now)
            pcts.append(
                "–" if v is None else "reset" if v == "reset" else f"{v['used_percentage']:.0f}%"
            )
        out.append(f"{kind} {'/'.join(pcts)}")
    return " · ".join(out)
