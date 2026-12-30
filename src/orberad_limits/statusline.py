"""The status line recorder Claude Code runs: `python -m orberad_limits.statusline`.

It reads the status line JSON on stdin, keeps the usage windows and the cost, and prints the
person's own status line when they have one, else a short one of ours. It never fails: whatever
is wrong or missing, it prints a line and exits 0. It boots nothing of the core."""

from __future__ import annotations

import json
import os
import re
import shlex
import sys
import time
from collections.abc import Mapping
from pathlib import Path

STDIN_MAX = 1_048_576


def place(cwd: str, home: str) -> str:
    """The last component of a directory, home as ~, worktrees as repo/wt:name."""
    cwd = cwd.rstrip("/")
    if not cwd:
        return ""
    home = home.rstrip("/")
    m = re.match(r"(?:/home|/Users)/[^/]+", cwd)
    for prefix in ([home] if home else []) + ([m.group(0)] if m else []):
        if cwd == prefix or cwd.startswith(prefix + "/"):
            cwd = "~" + cwd[len(prefix) :]
            break
    parts = [p for p in cwd.split("/") if p]
    for i, name in enumerate(parts):
        if name in {".worktrees", "worktrees"} and 0 < i < len(parts) - 1:
            return f"{parts[i - 1]}/wt:{parts[i + 1]}"
    return parts[-1] if parts else "/"


def _place_of(payload: dict, home: str) -> str:
    workspace = payload.get("workspace")
    cwd = (workspace.get("current_dir") if isinstance(workspace, dict) else None) or payload.get(
        "cwd"
    )
    return place(cwd, home) or "~" if isinstance(cwd, str) else "~"


def statusline_text(payload: dict, now: float, home: str) -> str:
    from .model import window
    from .text import part

    rl = payload.get("rate_limits")
    rl = rl if isinstance(rl, dict) else {}
    model = payload.get("model")
    name = model.get("display_name") if isinstance(model, dict) else None
    parts = [_place_of(payload, home), name if isinstance(name, str) else None]
    parts += [
        part("5h", window(rl.get("five_hour")), now, False),
        part("wk", window(rl.get("seven_day")), now, True),
    ]
    return " · ".join(p for p in parts if p)


def _record(payload: dict, paths, s, now: float) -> None:
    from .claude import from_statusline, save_claude, save_cost
    from .files import store

    if data := from_statusline(payload, now):
        save_claude(store(paths, "claude"), data, now)
    save_cost(store(paths, "cost"), payload, now, s.usage_keep_days)


def _chain(raw: str, paths, s, env: Mapping[str, str]) -> str | None:
    from .chain import chain_command, run_chain
    from .files import read
    from .settings import claude_settings_path

    previous = (read(paths, "statusline") or {}).get("previous")
    claude_file = claude_settings_path(s, env)
    command = chain_command(s.statusline_chain, previous, claude_file, env)
    return run_chain(command, raw, env) if command else None


def statusline(raw: str, *, paths, env: Mapping[str, str], now: float) -> str:
    """The recorder's work: record limits, return the line. Never raises. Without `paths` nothing
    is read, kept or run: the line is our own."""
    payload: dict = {}
    s = None
    try:
        found = json.loads(raw)
        payload = found if isinstance(found, dict) else {}
    except Exception:
        payload = {}
    try:
        if paths is not None:
            from orberad.kernel import config

            from .settings import Settings, from_config

            try:
                s = from_config(config.load(paths))
            except Exception:  # a broken config file must not take the status line away
                s = Settings()
            _record(payload, paths, s, now)
    except Exception:  # noqa: S110 - the line must be printed, and stderr is nobody's
        pass
    try:
        if s is not None and (chained := _chain(raw, paths, s, env)) is not None:
            return chained
    except Exception:  # noqa: S110 - the line must be printed, and stderr is nobody's
        pass
    try:
        return statusline_text(payload, now, env.get("HOME", "")) or "~"
    except Exception:
        return "~"


def main() -> int:
    try:
        raw = sys.stdin.buffer.read(STDIN_MAX).decode("utf-8", "replace")
    except Exception:
        raw = ""
    try:
        from orberad.kernel.paths import Paths

        # without a home the core takes the account's own, and its config may name a command
        named = os.environ.get("ORBERAD_HOME") or os.environ.get("HOME")
        paths = Paths.from_env() if named else None
        line = statusline(raw, paths=paths, env=os.environ, now=time.time())
    except Exception:
        line = "~"
    sys.stdout.buffer.write(line.encode("utf-8", "replace") + b"\n")
    sys.stdout.flush()
    return 0


def command(*, with_home: bool, env: Mapping[str, str] | None = None) -> str:
    """The shell command for Claude's `statusLine`. It names this installation's own files (a
    directory or a zip); when they are gone (the plugin was updated or removed) it falls back to
    `orberad`, and then to `~`. The path is added inside the program, so the person's own
    command, run as a chain, keeps their environment. `-s`: no code from the site directory of a
    home."""
    import orberad

    env = os.environ if env is None else env
    roots = [
        str(Path(__file__).absolute().parent.parent),
        str(Path(orberad.__file__).absolute().parent.parent),
    ]
    code = (
        f"import runpy, sys; sys.path[:0] = {roots!r}; "
        "runpy.run_module('orberad_limits.statusline', run_name='__main__', alter_sys=True)"
    )
    home = env.get("ORBERAD_HOME") if with_home else None
    before = f"ORBERAD_HOME={shlex.quote(home)} " if home else ""
    ours = before + shlex.join([sys.executable, "-P", "-s", "-B", "-c", code])
    other = f"{before}orberad limits statusline record"
    return f"{ours} 2>/dev/null || {other} 2>/dev/null || echo '~'"


if __name__ == "__main__":
    sys.exit(main())
