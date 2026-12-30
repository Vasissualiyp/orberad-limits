"""What exists in every process of the plugin, also where only the node entry loads (`actl node
call`, `actl mcp`, a machine that runs the base from an archive): the node operations, the fleet
tool and the recorder for agents started there.

Standard library and agentctl_core only at import time."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from agentctl_core.kernel.contrib import LaunchSettings, McpTool, NodeOp
from agentctl_core.kernel.lazy import lazy

from .chain import OURS, statusline_of
from .mcp import SCHEMA as TOOL_SCHEMA
from .settings import Settings, claude_settings_path, read
from .statusline import command

DESCRIPTION = (
    "Usage windows of Claude Code, Codex and opencode on every machine: percent used and reset "
    "time per window."
)


def make_service(api: Any, s: Settings) -> Any:
    from agentctl_core.model.ids import own_host

    from .windows import Windows

    return Windows(api.paths, s, api.clock, own_host, os.environ)


class Service:
    """The service object, made on first use so that booting stays cheap."""

    def __init__(self, api: Any, s: Settings) -> None:
        self._api, self._settings, self._found = api, s, None

    def __getattr__(self, name: str) -> Any:
        if self._found is None:
            self._found = make_service(self._api, self._settings)
        return getattr(self._found, name)


def launch_settings(spec: Any, s: Settings) -> dict | None:
    """The `statusLine` of an agent actl starts: our recorder, which shows the person's own line.
    None when switched off, or when the agent's project sets its own status line (which ours
    would hide, and which is not ours to run)."""
    if not s.statusline_inject:
        return None
    user = claude_settings_path(s, os.environ)
    user_file = user.resolve() if user else None
    for name in ("settings.local.json", "settings.json"):
        project = Path(spec.cwd) / ".claude" / name
        if not spec.cwd or project.resolve() == user_file:
            continue
        own = statusline_of(project)
        if own and OURS not in own:
            return None
    return {"statusLine": {"type": "command", "command": command(with_home=True), "padding": 0}}


def register_shared(api: Any, service: Service, s: Settings) -> None:
    show = lazy("actl_limits.mcp:limits_show")
    node_windows = lazy("actl_limits.fleet:node_op")
    node_usage = lazy("actl_limits.usage:node_op")
    keep = s.usage_keep_days
    add = api.points.contribute
    add(
        "core.node_ops",
        NodeOp(
            "limits.windows",
            lambda payload: node_windows(payload, paths=api.paths, s=s, clock=api.clock),
        ),
    )
    add(
        "core.node_ops",
        NodeOp(
            "limits.usage",
            lambda payload: node_usage(payload, paths=api.paths, keep_days=keep, clock=api.clock),
        ),
    )
    add(
        "core.mcp_tools",
        McpTool(
            "limits_show",
            TOOL_SCHEMA,
            lambda args, caller: show(args, caller, service=service),
            rails="read",
            description=DESCRIPTION,
        ),
    )
    add(
        "core.launch_settings",
        LaunchSettings(
            "limits.statusline",
            "claude",
            lambda spec: launch_settings(spec, s),
            budget_ms=500,  # it reads three small files; a loaded machine must not lose it
        ),
    )


class _NodeContributor:
    id = owner = "limits"
    requires: tuple[str, ...] = ()
    optional: tuple[str, ...] = ()

    def register(self, api: Any) -> None:
        s = read(api.settings)
        register_shared(api, Service(api, s), s)


contributor = _NodeContributor()
