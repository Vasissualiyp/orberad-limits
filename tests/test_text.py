"""The plain text of the numbers."""

from __future__ import annotations

import pytest

from conftest import DAY, FAR, HOUR, LATER, NOW, SOON, used
from orberad_limits.text import age_text, compact, fmt_time, summary_line, summary_lines


@pytest.mark.parametrize(
    ("epoch", "text"),
    [(SOON, "04:56"), (LATER, "Sun 15:33"), (NOW + 6 * DAY, "May 24"), (FAR, "Jun 04")],
)
def test_when_a_window_resets(epoch, text):
    assert fmt_time(epoch, NOW) == text  # now is Wed, May 18, 03:33 UTC


@pytest.mark.parametrize(
    ("ago", "text"), [(HOUR - 1, ""), (HOUR, "1h old"), (30 * HOUR, "1d old"), (-50, "")]
)
def test_how_old_the_numbers_are(ago, text):
    assert age_text(NOW - ago, NOW) == text


def line(kind: str, data: dict | None, own: str = "box1") -> str:
    return summary_line(kind, data, NOW, own)


def test_a_line_says_every_window_and_where_it_comes_from():
    both = {"ts": NOW, "host": "box1", "five_hour": used(22.6), "seven_day": used(70, LATER)}
    assert line("claude", both) == "claude    5h 23% ↻04:56 · wk 70% ↻Sun 15:33"
    assert line("claude", {**both, "ts": NOW - 5 * HOUR, "host": "box2"}).endswith(
        "↻Sun 15:33 (5h old) · via box2"
    )
    full = {"ts": NOW, "month": used(100, FAR), "reached": "primary"}
    assert line("codex", full) == "codex     mo 100% ↻Jun 04 · limit reached"


def test_a_line_without_numbers_or_with_a_passed_window():
    assert line("codex", None) == "codex     no data yet"
    assert line("claude", {"ts": NOW, "five_hour": used(88, NOW)}) == "claude    5h reset"
    failed = {"ts": 0, "error": "timeout"}
    assert line("opencode", failed) == "opencode  no data yet · unavailable: timeout"


def test_opencode_has_a_line_only_with_data():
    assert len(summary_lines({}, NOW)) == 2
    assert len(summary_lines({"opencode": {"error": "timeout"}}, NOW)) == 3


def test_the_short_form():
    limits = {
        "claude": {"five_hour": used(6)},
        "codex": {"month": used(48, FAR)},
        "opencode": {"five_hour": used(9, NOW - 1), "seven_day": used(17), "month": used(28)},
    }
    assert compact(limits, NOW) == "claude 6%/– · codex 48% · opencode reset/17%/28%"
    assert compact({"opencode": {"error": "network"}}, NOW) == "opencode unavailable"
    assert compact({}, NOW) == ""
