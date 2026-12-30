"""What the recorder keeps of a status line payload."""

from __future__ import annotations

import pytest

from conftest import DAY, LATER, NOW, SOON, status, used
from orberad_limits.claude import HEARTBEAT, THROTTLE, from_statusline, save_claude, save_cost
from orberad_limits.files import read, store


def save(paths, at: float, **windows) -> bool:
    return save_claude(store(paths, "claude"), from_statusline(status(**windows), at), now=at)


def kept(paths, name: str) -> float | None:
    window = read(paths, "claude")[name]
    return window and window["used_percentage"]


def test_windows_of_a_payload():
    found = from_statusline(status(five=8.25), NOW)
    assert found["five_hour"] == used(8.25) and found["seven_day"] == used(64.0, LATER)
    assert (found["kind"], found["ts"], found["source"]) == ("claude", NOW, "statusline")
    assert from_statusline(status(five=None), NOW)["five_hour"] is None


@pytest.mark.parametrize(
    "window",
    [
        {},
        {"used_percentage": 7},
        {"used_percentage": "much", "resets_at": SOON},
        {"used_percentage": -4, "resets_at": SOON},
        {"used_percentage": 1e300, "resets_at": SOON},
        {"used_percentage": float("nan"), "resets_at": SOON},
        {"used_percentage": 7, "resets_at": 1e300},
        {"used_percentage": 7, "resets_at": float("inf")},
    ],
)
def test_a_window_that_says_nothing_usable_is_no_window(window):
    assert from_statusline({"rate_limits": {"seven_day": window}}, NOW) is None


@pytest.mark.parametrize("payload", [None, 3, [], {}, {"rate_limits": "none"}, {"rate_limits": {}}])
def test_a_payload_without_limits(payload):
    assert from_statusline(payload, NOW) is None


def test_writes_are_rare_and_an_unchanged_one_is_a_heartbeat(paths):
    assert save(paths, NOW)
    assert not save(paths, NOW + THROTTLE - 1, five=29.0)
    assert save(paths, NOW + THROTTLE, five=29.0) and kept(paths, "five_hour") == 29.0
    last = NOW + THROTTLE
    assert not save(paths, last + HEARTBEAT - 1, five=29.0)
    assert save(paths, last + HEARTBEAT, five=29.0)
    assert read(paths, "claude")["ts"] == last + HEARTBEAT


def test_a_clock_that_was_set_back_does_not_stop_the_writes(paths):
    assert save(paths, NOW + DAY)
    assert save(paths, NOW, five=2.0) and read(paths, "claude")["ts"] == NOW


def test_a_window_left_out_is_kept_until_its_reset(paths):
    save(paths, NOW, five=35.0)
    assert save(paths, NOW + 100, five=None, week=66.0)
    assert (kept(paths, "five_hour"), kept(paths, "seven_day")) == (35.0, 66.0)
    assert save(paths, SOON + 1, five=None, week=66.0)
    assert kept(paths, "five_hour") is None


def spent(session: str, dollars: float) -> dict:
    cost = {"total_cost_usd": dollars, "total_duration_ms": 420_000}
    return {"session_id": session, "cost": {**cost, "total_lines_added": 212}}


def test_cost_is_kept_per_session(paths):
    st = store(paths, "cost")
    assert save_cost(st, spent("kite-1", 0.35), now=NOW)
    assert not save_cost(st, spent("kite-1", 0.4), now=NOW + 59)
    assert save_cost(st, spent("kite-2", 7.0), now=NOW + 59)
    assert save_cost(st, spent("kite-1", 0.6), now=NOW + 60)
    first = read(paths, "cost")["sessions"]["kite-1"]
    assert first == {"cost_usd": 0.6, "lines_added": 212, "duration_s": 420.0, "as_of": NOW + 60}


def test_cost_of_old_sessions_is_dropped(paths):
    st = store(paths, "cost")
    save_cost(st, spent("kite-1", 1.0), now=NOW)
    save_cost(st, spent("kite-2", 1.0), now=NOW + 8 * DAY, keep_days=7)
    assert set(read(paths, "cost")["sessions"]) == {"kite-2"}


@pytest.mark.parametrize(
    "payload", [None, {}, {"session_id": "kite"}, {"cost": {}}, {"session_id": 5, "cost": {}}]
)
def test_a_payload_without_a_session_or_cost(paths, payload):
    assert not save_cost(store(paths, "cost"), payload, now=NOW)
