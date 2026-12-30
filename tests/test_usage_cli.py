"""The table of `orberad limits usage`."""

from __future__ import annotations

from orberad_limits.usage import SUMS
from orberad_limits.usage_cli import usage_table


def row(group: str, agents: int, **numbers) -> dict:
    return {**dict.fromkeys(SUMS, 0), "cost_usd": None, "group": group, "agents": agents, **numbers}


def test_columns_line_up():
    rows = [
        row("reef", 12, cost_usd=17.456, tokens_out=1_250_000, working_s=36_300, turns=208),
        row("鳥", 1, tokens_out=999, working_s=59),  # a wide letter takes two columns
        row("", 1, tokens_out=1000, working_s=3599, turns=6),
    ]
    assert usage_table(rows, row("total", 14, cost_usd=17.456), "project") == [
        "PROJECT  AGENTS   ≈COST  TOKENS OUT  WORKING  TURNS",
        "reef         12  $17.46       1250k  10h 05m    208",
        "鳥            1       –         999       0m      0",
        "–             1       –          1k      59m      6",
        "total        14  $17.46           0       0m      0",
    ]


def test_a_name_cannot_steer_the_terminal():
    named = row("\x1b]0;title\x07\x1b[2Jtern\nother\u202e", 1)
    [_, line, _] = usage_table([named], row("total", 1), "agent")
    assert line.startswith("tern other ") and line.isprintable()
