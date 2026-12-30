"""Shared fixtures. Every value here is made up."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest
from agentctl_core.kernel.paths import Paths

import homeguard  # before anything of the plugin: from here on no home is the real one
from actl_limits import chain, install, node

pytest_plugins = ["agentctl_core.testing.isolation"]

TREE = Path(__file__).resolve().parent.parent
NOW = 2_000_000_000.0  # the clock of the parts that take one
HOUR, DAY = 3600, 86400
SOON, LATER, FAR = NOW + 5000, NOW + 4.5 * DAY, NOW + 17 * DAY  # when the three windows reset


@pytest.fixture(autouse=True)
def _utc(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("TZ", "UTC")
    for name in ("CLAUDE_CONFIG_DIR", "CODEX_HOME"):
        monkeypatch.delenv(name, raising=False)
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


@pytest.fixture(autouse=True)
def _no_real_status_line(monkeypatch: pytest.MonkeyPatch):
    """A status line is read from, and so run out of, a temporary settings file only."""
    look = chain.statusline_of

    def guarded(file: Path) -> str | None:
        if not homeguard.is_temporary(file):
            raise homeguard.RealHome(f"a test reads the status line of {file}")
        return look(file)

    for module in (chain, install, node):
        monkeypatch.setattr(module, "statusline_of", guarded)


@pytest.fixture
def paths() -> Paths:
    found = Paths.from_env()
    found.ensure()
    return found


def used(percent: float, resets_at: float = SOON) -> dict:
    """One window as the plugin keeps it."""
    return {"used_percentage": percent, "resets_at": resets_at}


def status(five: float | None = 23.0, week: float | None = 64.0, **more) -> dict:
    """What Claude Code gives a status line; None leaves a window out."""
    windows = {
        "five_hour": None if five is None else used(five),
        "seven_day": None if week is None else used(week, LATER),
    }
    return {
        "cwd": "/srv/demo/kite",
        "model": {"display_name": "Tern"},
        "rate_limits": {name: w for name, w in windows.items() if w},
        **more,
    }


def reading(*windows: tuple[float, int, float], **more) -> str:
    """A Codex row whose windows are (used_percent, window_minutes, resets_at)."""
    names = ("primary", "secondary")
    found = dict.fromkeys(names) | {
        name: dict(zip(("used_percent", "window_minutes", "resets_at"), w, strict=True))
        for name, w in zip(names, windows, strict=False)
    }
    return json.dumps({"payload": {"type": "token_count", "rate_limits": found | more}})


def codex_day(root: Path, day: str, text: str, at: float = NOW) -> Path:
    """One rollout of `day` ("2033/05/18") under a sessions directory, last written at `at`."""
    folder = root / day
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"rollout-{len(list(folder.iterdir()))}.jsonl"
    path.write_text(text + "\n")
    os.utime(path, (at, at))
    return path
