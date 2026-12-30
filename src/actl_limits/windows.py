"""All tools' numbers together: this machine's files, the other machines' cached ones, freshest
first; and the service `limits.windows` that gives them to other plugins."""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from typing import Any

from agentctl_core.kernel import log
from agentctl_core.kernel.paths import Paths

from . import codex, opencode, text
from .files import read, store
from .model import KINDS, LABELS, WINDOWS, clean
from .settings import Settings

FLEET_KEEP_S = 86400  # a machine that stops answering keeps its last numbers this long
SCAN_EVERY_S = 30


def read_all(paths: Paths, s: Settings) -> dict:
    """This machine's numbers, from the files alone."""
    found = {}
    for kind in KINDS:
        if kind == "opencode" and not s.opencode_enabled:
            continue
        if data := clean(kind, read(paths, kind)):
            found[kind] = data
    return found


def scan(paths: Paths, s: Settings, env: Mapping[str, str]) -> None:
    try:
        if root := codex.codex_root(s, env):
            codex.scan_codex(store(paths, "codex"), root)
    except Exception:
        log.get("limits").warning("the Codex rollouts could not be read", exc_info=True)


def refresh_local(paths: Paths, s: Settings, env: Mapping[str, str], now: float) -> None:
    """Codex is scanned fresh and opencode asked when due; Claude is whatever its status line
    last wrote. Never raises."""
    scan(paths, s, env)
    try:
        opencode.refresh_opencode(store(paths, "opencode"), s, env, now)
    except Exception:
        log.get("limits").warning("the opencode usage could not be asked", exc_info=True)


def merge(snapshots: list) -> dict:
    """Freshest per kind across hosts; each entry remembers which host it came from."""
    best: dict = {}
    for host, limits in snapshots:
        for kind, data in (limits or {}).items():
            if isinstance(data, dict) and (
                kind not in best or float(data.get("ts") or 0) > float(best[kind].get("ts") or 0)
            ):
                best[kind] = {**data, "host": host}
    return best


def cached_fleet(paths: Paths, now: float) -> list[tuple[str, dict]]:
    hosts = (read(paths, "fleet") or {}).get("hosts") or {}
    found = []
    for host, entry in hosts.items():
        if not isinstance(entry, dict) or now - float(entry.get("polled_at") or 0) > FLEET_KEEP_S:
            continue
        limits = entry.get("limits") or {}
        cleaned = {k: c for k, v in limits.items() if (c := clean(k, v))}
        found.append((str(host), cleaned))
    return found


def merged(paths: Paths, s: Settings, now: float, host: str, *, local: bool = False) -> dict:
    """The freshest numbers per tool: this machine's, and unless `local` the other machines'."""
    snapshots = [(host, read_all(paths, s))]
    if not local and s.fleet:
        snapshots += cached_fleet(paths, now)
    return merge(snapshots)


def exhausted(limits: dict | None, now: float | None = None) -> tuple:
    """(reset_at, window) of the exhausted window of any tool that is not yet reset, else
    (None, None)."""
    now = time.time() if now is None else now
    hits = []
    for data in (limits or {}).values():
        if data.get("error") and not (data.get("five_hour") or data.get("seven_day")):
            continue
        for name, _ in WINDOWS:
            w = data.get(name)
            if not w or float(w["resets_at"]) <= now:
                continue
            pct = float(w["used_percentage"])
            if pct >= 100 or (name == "five_hour" and pct >= 99):
                hits.append((float(w["resets_at"]), name))
    return max(hits) if hits else (None, None)


def hold_of(kind: str, data: dict | None, now: float) -> dict | None:
    """Why a new turn of `kind` would be refused: a window used up (100 %), or Codex says the
    limit is reached. The one that resets last."""
    if not data:
        return None
    live = [
        (w["resets_at"], label, w["used_percentage"])
        for name, label in WINDOWS
        if (w := data.get(name)) and w["resets_at"] > now
    ]
    hits = [(at, f"{kind} {label} {pct:.0f}%") for at, label, pct in live if pct >= 100]
    if data.get("reached") and live:
        at = max(live, key=lambda w: w[2])[0]
        hits.append((at, f"{kind} limit reached"))
    if not hits:
        return None
    until, reason = max(hits)
    return {"reason": f"{reason} ↻{text.fmt_time(until, now)}", "until": until}


def tool_of(kind: str, data: dict, now: float, stale_s: float) -> dict:
    """The service's shape of one tool's numbers. A passed window counts as unused."""
    windows = []
    for name, label in WINDOWS:
        w = data.get(name)
        if not w:
            continue
        reset = w["resets_at"] <= now
        windows.append(
            {
                "id": name,
                "label": label,
                "used_percent": 0.0 if reset else w["used_percentage"],
                "resets_at": w["resets_at"],
                "reset": reset,
            }
        )
    return {
        "id": kind,
        "label": LABELS[kind],
        "as_of": data["ts"],
        "stale": now - data["ts"] >= stale_s,
        "source": data.get("source", ""),
        "windows": windows,
        "host": data.get("host", ""),
        "error": data.get("error"),
        "reached": bool(data.get("reached")),
    }


class Windows:
    """The service `limits.windows` 1.0. It reads files only and never raises."""

    def __init__(
        self,
        paths: Paths,
        settings: Settings,
        clock: Any,
        host: Callable[[], str],
        env: Mapping[str, str],
    ) -> None:
        self.paths, self.settings, self.clock, self.env = paths, settings, clock, env
        self._host = host
        self._scanned: float | None = None
        self._complained = 0.0

    @property
    def host(self) -> str:
        return self._host()

    def _fresh(self) -> float:
        """Now, after a look at the Codex rollouts if the last one is old: a process without the
        web server has no worker that does it."""
        now = self.clock.now()
        if self._scanned is None or now - self._scanned >= SCAN_EVERY_S:
            self._scanned = now
            scan(self.paths, self.settings, self.env)
        return now

    def _failed(self) -> None:
        if time.monotonic() - self._complained >= 60:
            self._complained = time.monotonic()
            log.get("limits").warning("limits.windows failed", exc_info=True)

    def limits(self, *, local: bool = False) -> dict:
        """The stored shape per tool, with `host`: what the page and the CLI show."""
        now = self._fresh()
        return merged(self.paths, self.settings, now, self.host, local=local)

    def missing(self, found: Mapping[str, Any]) -> list[str]:
        enabled = [k for k in KINDS if k != "opencode" or self.settings.opencode_enabled]
        return [k for k in enabled if k not in found]

    def snapshot(self, *, local: bool = False) -> dict:
        try:
            found = self.limits(local=local)
            now = self.clock.now()
            tools = [tool_of(k, found[k], now, self.settings.stale_s) for k in KINDS if k in found]
            return {"tools": tools, "missing": self.missing(found)}
        except Exception:
            self._failed()
            return {"tools": [], "missing": []}

    def hold(self, kind: str) -> dict | None:
        try:
            found = self.limits()
            return hold_of(kind, found.get(kind), self.clock.now())
        except Exception:
            self._failed()
            return None

    def line(self) -> str:
        try:
            found = self.limits()
            return text.compact(found, self.clock.now())
        except Exception:
            self._failed()
            return ""
