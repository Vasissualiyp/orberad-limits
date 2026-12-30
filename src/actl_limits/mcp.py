"""The fleet tool `limits_show`."""

from __future__ import annotations

from typing import Any

from .text import summary_lines

SCHEMA = {"type": "object", "properties": {}, "additionalProperties": False}


def limits_show(args: dict, caller: Any, *, service: Any) -> dict:
    """The usage windows from the files of this machine and the cached ones of the others."""
    snapshot = service.snapshot()
    now = service.clock.now()
    return {**snapshot, "lines": summary_lines(service.limits(), now, service.host)}
