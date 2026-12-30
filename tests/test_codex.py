"""Codex's windows from rollout files."""

from __future__ import annotations

import json
import os

import pytest

from conftest import FAR, LATER, NOW, SOON, codex_day, reading, used
from orberad_limits import codex
from orberad_limits.files import read, store
from orberad_limits.settings import Settings


def parse(*lines: str) -> dict | None:
    return codex.parse_rollout_tail("\n".join(lines))


def test_used_percent_counts_what_is_used():
    """The number grows while a session works. Read the other way round, as what is left, a session
    that had used 37 % would show 63 %."""
    rising = [reading((percent, 300, SOON)) for percent in (4.0, 18.0, 37.0)]
    seen = [parse(*rising[: n + 1])["five_hour"]["used_percentage"] for n in range(3)]
    assert seen == [4.0, 18.0, 37.0]


@pytest.mark.parametrize(
    ("minutes", "name"),
    [(300, "five_hour"), (10080, "seven_day"), (43200, "month"), (600, None), (30000, None)],
)
def test_the_length_of_a_window_says_which_it_is(minutes, name):
    found = parse(reading((58.0, minutes, FAR)))
    if name is None:
        assert found is None
    else:
        assert {k: v for k, v in found.items() if v} == {name: used(58.0, FAR)}


def test_the_order_of_the_two_windows_does_not_matter():
    found = parse(reading((72.0, 10080, LATER), (3.0, 300, SOON)))
    assert (found["five_hour"], found["seven_day"]) == (used(3.0), used(72.0, LATER))


def test_an_unused_window_is_a_window():
    assert parse(reading((0.0, 43200, FAR)))["month"] == used(0.0, FAR)


def test_the_limit_reached_is_kept():
    assert parse(reading((100.0, 300, SOON), rate_limit_reached_type="weekly"))["reached"]
    assert "reached" not in parse(reading((100.0, 300, SOON), rate_limit_reached_type=None))


def test_lines_that_say_nothing_are_passed_over():
    good = reading((44.0, 300, SOON))
    deep = '{"rate_limits": ' + "[" * 200_000
    for noise in (good[:-20], reading(), '{"rate_limits": {"secondary": 1}}', "[]", deep):
        assert parse(good, noise)["five_hour"] == used(44.0), noise[:40]
        assert parse(noise) is None


def test_a_text_that_quotes_a_reading_is_not_one():
    said = {"payload": {"type": "message", "content": reading((99.0, 300, SOON))}}
    assert parse(json.dumps(said)) is None


@pytest.fixture
def look(paths, tmp_path):
    """The stored numbers after a look at a sessions directory."""

    def scan() -> dict | None:
        return codex.scan_codex(store(paths, "codex"), tmp_path / "sessions")

    return scan


def test_the_newest_rollout_is_read_once(paths, tmp_path, look):
    root = tmp_path / "sessions"
    codex_day(root, "2033/05/11", reading((61.0, 300, SOON)), at=NOW - 900)
    newest = codex_day(root, "2033/05/18", reading((14.0, 300, SOON)))
    assert look()["five_hour"] == used(14.0)
    assert read(paths, "codex")["ts"] == NOW and read(paths, "codex")["source"] == "rollout"
    newest.write_text(reading((15.0, 300, SOON)))
    os.utime(newest, (NOW, NOW))
    assert look()["five_hour"] == used(14.0)  # not newer than what is stored
    os.utime(newest, (NOW + 1, NOW + 1))
    assert look()["five_hour"] == used(15.0)


def test_a_refused_session_has_no_reading_and_the_one_before_counts(tmp_path, look):
    root = tmp_path / "sessions"
    codex_day(root, "2033/05/17", reading((100.0, 300, SOON)), at=NOW - 60)
    codex_day(root, "2033/05/18", '{"payload": {"type": "error"}}')
    assert look()["five_hour"] == used(100.0)


def test_only_the_end_of_a_large_rollout_is_read(tmp_path, look):
    early, late = reading((9.0, 300, SOON)), reading((41.0, 10080, LATER))
    filler = "." * codex.TAIL
    codex_day(tmp_path / "sessions", "2033/05/18", "\n".join([early, filler, late]))
    assert look()["seven_day"] == used(41.0, LATER)
    assert look()["five_hour"] is None


def test_old_days_and_things_that_are_no_files_are_left_alone(tmp_path, look):
    root = tmp_path / "sessions"
    codex_day(root, "2032/12/30", reading((5.0, 300, SOON)))
    for day in ("16", "17", "18"):
        codex_day(root, f"2033/05/{day}", "{}")
    os.mkfifo(root / "2033/05/18" / "rollout-pipe.jsonl")
    assert look() is None


def test_where_the_sessions_are():
    env = {"HOME": "/srv/kite", "CODEX_HOME": "/srv/other"}
    assert str(codex.codex_root(Settings(codex_home="/srv/set"), env)) == "/srv/set/sessions"
    assert str(codex.codex_root(Settings(), env)) == "/srv/other/sessions"
    del env["CODEX_HOME"]
    assert str(codex.codex_root(Settings(), env)) == "/srv/kite/.codex/sessions"
    assert str(codex.codex_root(Settings(codex_home="~/c"), env)) == "/srv/kite/c/sessions"
    assert codex.codex_root(Settings(), {}) is None  # never the home of the account
    assert codex.codex_root(Settings(codex_home="~/c"), {}) is None
