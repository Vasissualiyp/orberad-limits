"""The two routes of the page: the numbers, and the usage table. Both only read. A viewer's table
has short ids where the owner's has the names of agents."""

from __future__ import annotations

from typing import Any

from agentctl_core.kernel.errors import Refused

from .usage import BY, DAY, anonymous, report

SINCE = {"1d": DAY, "7d": 7 * DAY, "30d": 30 * DAY}


def snapshot(req: Any, *, service: Any) -> dict:
    limits = service.limits()
    return {
        "limits": limits,
        "host": service.host,
        "now": service.clock.now(),
        "warn_at": service.settings.warn_at,
        "stale_s": service.settings.stale_s,
    }


def usage(req: Any, *, service: Any) -> dict:
    since, by = req.arg("since", "7d"), req.arg("by", "agent")
    if since not in SINCE or by not in BY:
        raise Refused("bad_request", "since is 1d, 7d or 30d; by is " + ", ".join(BY))
    now = service.clock.now()
    found = report(
        service.paths,
        since=now - SINCE[since],
        by=by,
        local=False,
        now=now,
        keep_days=service.settings.usage_keep_days,
    )
    return found if req.actor.role == "owner" else anonymous(found)
