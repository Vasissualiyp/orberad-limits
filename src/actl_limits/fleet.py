"""The other machines: the node op that answers with this one's numbers, and asking theirs."""

from __future__ import annotations

import os
import threading
from typing import Any

from agentctl_core.hosts import inventory, node
from agentctl_core.kernel import log
from agentctl_core.kernel.errors import ActlError, Refused
from agentctl_core.kernel.paths import Paths

from .files import read, store
from .model import clean
from .settings import Settings
from .windows import FLEET_KEEP_S, read_all, refresh_local

OP = "limits.windows"
AT_ONCE = 8
_polled: dict[str, float] = {}


def node_op(payload: dict, *, paths: Paths, s: Settings, clock: Any) -> dict:
    """This machine's numbers, fresh. No path, key or error text is in them."""
    now = clock.now()
    refresh_local(paths, s, os.environ, now)
    return {"host": inventory.own(), "limits": read_all(paths, s)}


def _ask(name: str, timeout: float, slots: threading.Semaphore, out: dict) -> None:
    with slots:
        try:
            out[name] = node.call(name, OP, {}, timeout)
        except Refused as error:
            out[name] = error
        except Exception as error:
            log.get("limits").warning("asking %s failed: %s", name, type(error).__name__)
            out[name] = error


def _entry(answer: Any, old: dict, now: float) -> dict | None:
    """What to keep of one machine; None drops it. A machine without the plugin is not listed."""
    if isinstance(answer, dict):
        limits = answer.get("limits")
        limits = limits if isinstance(limits, dict) else {}
        cleaned = {k: c for k, v in limits.items() if (c := clean(k, v))}
        for data in cleaned.values():  # a clock that runs ahead must not win over every other
            data["ts"] = min(data["ts"], now)
        return {"polled_at": now, "limits": cleaned, "error": None}
    if isinstance(answer, Refused) and answer.code == "unsupported":
        return None
    if now - float(old.get("polled_at") or 0) > FLEET_KEEP_S:
        return None
    word = answer.code if isinstance(answer, ActlError) else "timeout"
    return {**old, "error": word}


def gather(paths: Paths, s: Settings, now: float, timeout: float = 10.0) -> dict:
    """Ask every other machine, at most 8 at once, and keep what they say in fleet.json."""
    names = [
        h.name for h in inventory.hosts() if not h.local and h.mode == "node" and h.error is None
    ]
    answers: dict[str, Any] = {}
    slots = threading.Semaphore(AT_ONCE)
    threads = [
        threading.Thread(target=_ask, args=(n, timeout, slots, answers), daemon=True) for n in names
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout + 1)
    old = (read(paths, "fleet") or {}).get("hosts") or {}
    hosts = {}
    for name in names:
        entry = _entry(answers.get(name), old.get(name) or {}, now)
        if entry is not None:
            hosts[name] = entry
    store(paths, "fleet").write({"hosts": hosts})
    return hosts


def refresh(paths: Paths, s: Settings, clock: Any) -> None:
    """One pass of the server's worker."""
    now = clock.now()
    refresh_local(paths, s, os.environ, now)
    key = str(paths.plugin_state_dir)
    if s.fleet and now - _polled.get(key, 0.0) >= s.fleet_poll_s - 1:
        _polled[key] = now
        gather(paths, s, now)
