"""The Limits plugin of agentctl-core: usage windows of the coding harnesses, cost and
throughput."""

from __future__ import annotations

from typing import Any

__version__ = "0.1.0"


class _Contributor:
    id = owner = "limits"
    requires: tuple[str, ...] = ()
    optional: tuple[str, ...] = ()

    def register(self, api: Any) -> None:
        from actl_limits import contrib

        contrib.register(api)


contributor = _Contributor()
