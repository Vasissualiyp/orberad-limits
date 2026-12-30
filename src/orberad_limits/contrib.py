"""What the main entry adds: the service, the command, the worker, the settings and the page."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from orberad.kernel.contrib import (
    AssetBundle,
    CliCommand,
    Policy,
    Route,
    SettingsSchema,
    Worker,
)
from orberad.kernel.lazy import lazy

from .node import Service, register_shared
from .settings import SCHEMA, read

STATIC = Path(__file__).resolve().parent / "static"


def register(api: Any) -> None:
    s = read(api.settings)
    service = Service(api, s)
    register_shared(api, service, s)
    api.services.provide("limits.windows", service, version="1.0")
    add = api.points.contribute
    add(
        "core.cli",
        CliCommand(
            "limits",
            "usage windows of your harnesses, cost and throughput",
            "orberad_limits.cli:Command",
        ),
    )
    refresh = lazy("orberad_limits.fleet:refresh")
    every = max(10.0, min(60.0, s.fleet_poll_s))
    add(
        "core.workers",
        Worker("limits.refresh", lambda stop: refresh(api.paths, s, api.clock), every=every),
    )
    usage_refresh = lazy("orberad_limits.usage:refresh")
    add(
        "core.workers",
        Worker(
            "limits.usage",
            lambda stop: usage_refresh(api.paths, api.clock.now(), s.usage_keep_days),
            every=300.0,
        ),
    )
    add("core.settings", SettingsSchema("limits", "server", SCHEMA))
    # the table asks the other machines each time: no more often than a search does
    for name, rate in (("snapshot", None), ("usage", "grep")):
        handler = lazy(f"orberad_limits.web:{name}")
        add(
            "core.routes",
            Route(
                "GET",
                f"/api/x/limits/{name}",
                lambda req, handler=handler: handler(req, service=service),
                Policy(role="viewer", rate=rate),
            ),
        )
    add(
        "core.assets",
        AssetBundle(
            "limits", str(STATIC), entries=("limits.js",), surface="app", css=("limits.css",)
        ),
    )
