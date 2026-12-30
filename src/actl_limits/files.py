"""The plugin's state files: <state>/plugins/limits/<name>.json, one JsonStore each."""

from __future__ import annotations

from agentctl_core.kernel.paths import Paths
from agentctl_core.kernel.store import JsonStore


def store(paths: Paths, name: str) -> JsonStore:
    return JsonStore(paths.plugin_state_dir / "limits" / f"{name}.json")


def plain(data: dict) -> dict:
    """A stored object without the store's own `v` and `rev`."""
    return {k: v for k, v in data.items() if k not in ("v", "rev")}


def read(paths: Paths, name: str) -> dict | None:
    """What is stored under `name`, or None when nothing is (or it cannot be read)."""
    try:
        return plain(store(paths, name).read()) or None
    except Exception:
        return None
