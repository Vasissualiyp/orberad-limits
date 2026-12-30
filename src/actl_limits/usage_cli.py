"""`actl limits usage`."""

from __future__ import annotations

import argparse
from typing import TextIO

from agentctl_core.cli.output import clean, emit_json, pad, width
from agentctl_core.kernel.errors import Refused

from .usage import BY, parse_since, report

HEADS = ("AGENTS", "≈COST", "TOKENS OUT", "WORKING", "TURNS")


def configure(sub: argparse._SubParsersAction) -> None:
    text = "cost and throughput (≈COST is what Claude reports, notional for subscriptions)"
    usage = sub.add_parser("usage", help=text, description=text)
    usage.add_argument("--since", default="7d", help="<n>m|h|d|w or seconds (default 7d)")
    usage.add_argument("--by", choices=BY, default="agent")
    usage.add_argument("--local", action="store_true", help="this machine only")


def _tokens(n: float) -> str:
    return f"{n / 1000:.0f}k" if n >= 1000 else f"{n:.0f}"


def _working(seconds: float) -> str:
    minutes = int(seconds // 60)
    return f"{minutes // 60}h {minutes % 60:02d}m" if minutes >= 60 else f"{minutes}m"


def usage_table(rows: list[dict], total: dict, by: str) -> list[str]:
    def cells(row: dict) -> list[str]:
        cost = row["cost_usd"]
        return [
            str(row["agents"]),
            "–" if cost is None else f"${cost:.2f}",
            _tokens(row["tokens_out"]),
            _working(row["working_s"]),
            f"{row['turns']:.0f}",
        ]

    table = [[by.upper(), *HEADS]]
    table += [[clean(str(row["group"])) or "–", *cells(row)] for row in rows]
    table.append(["total", *cells(total)])
    widths = [max(width(line[i]) for line in table) for i in range(len(table[0]))]
    return [
        "  ".join(pad(c, widths[i]) if i == 0 else c.rjust(widths[i]) for i, c in enumerate(line))
        for line in table
    ]


def run(args: argparse.Namespace, out: TextIO) -> int:
    paths, clock = args.booted.paths, args.booted.clock
    service = args.booted.services.require("limits.windows", ">=1,<2")
    now = clock.now()
    try:
        since = parse_since(args.since, now)
    except ValueError as error:
        raise Refused("bad_request", str(error)) from None
    keep = service.settings.usage_keep_days
    found = report(paths, since=since, by=args.by, local=args.local, now=now, keep_days=keep)
    if args.json:
        emit_json(out, found)
        return 0
    if found["rows"]:
        for line in usage_table(found["rows"], found["total"], args.by):
            print(line, file=out)
    else:
        print("No usage recorded.", file=out)
    for host in found["hosts_down"]:
        print(f"{clean(host)} did not answer", file=out)
    return 0
