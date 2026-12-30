"""A home with the plugin for a real server, and the numbers to put in it."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

from agentctl_core.kernel.paths import Paths
from agentctl_core.testing import plugins
from agentctl_core.testing.web import PERSON

from actl_limits.files import store
from actl_limits.statusline import command

TREE = Path(__file__).resolve().parent.parent
SHOTS = TREE / "test-results" / "shots"


def home_env(home: Path) -> dict[str, str]:
    """The environment of a process whose ACTL_HOME has the plugin, without PYTHONPATH."""
    plugins.home_with(TREE, home)
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    return {**env, "ACTL_HOME": str(home)}


def actl(
    env: dict[str, str], *args: str, person: bool = True, stdin: str | None = None
) -> subprocess.CompletedProcess:
    """An `actl` command as a person types it; else as whatever runs these tests is seen."""
    program = ["-c", PERSON] if person else ["-m", "agentctl_core"]
    return subprocess.run(
        [sys.executable, "-P", *program, *args],
        env=env,
        input=stdin or "",
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def record(env: dict[str, str], payload: dict) -> str:
    """Pipe a status line payload into the recorder, as Claude Code does."""
    done = subprocess.run(
        ["sh", "-c", command(with_home=True, env=env)],
        input=json.dumps(payload),
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    return done.stdout.strip()


def payload(five: float, week: float = 34.0, **more) -> dict:
    now = time.time()
    return {
        "session_id": "session-of-the-test",
        "cwd": "/srv/demo/kite",
        "model": {"display_name": "Tern"},
        "rate_limits": {
            "five_hour": {"used_percentage": five, "resets_at": now + 4 * 3600 + 1000},
            "seven_day": {"used_percentage": week, "resets_at": now + 5.5 * 86400},
        },
        **more,
    }


def put(home: Path, name: str, data: dict) -> None:
    """Write one of the plugin's state files in a server's home."""
    store(Paths.from_env({"ACTL_HOME": str(home)}), name).write(data)
