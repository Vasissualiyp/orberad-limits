"""The numbers together and the service `limits.windows`."""

from __future__ import annotations

import pytest
from orberad.kernel.clock import FakeClock

from conftest import DAY, FAR, LATER, NOW, SOON, codex_day, reading, used
from orberad_limits.files import store
from orberad_limits.settings import Settings
from orberad_limits.windows import Windows, exhausted, hold_of, merge


@pytest.fixture
def make(paths, tmp_path):
    """A service on box1 whose Codex home is empty, and its clock."""

    def service(**settings) -> Windows:
        s = Settings(**{"codex_home": str(tmp_path / "codex"), **settings})
        return Windows(paths, s, FakeClock(NOW), lambda: "box1", {})

    return service


def keep(paths, kind: str, at: float = NOW, **data) -> None:
    store(paths, kind).write({"kind": kind, "ts": at, **data})


def test_the_shape_of_a_snapshot(paths, make):
    keep(paths, "claude", source="statusline", five_hour=used(23.5), seven_day=used(64, LATER))
    found = make().snapshot()
    five = {"id": "five_hour", "label": "5h", "used_percent": 23.5, "resets_at": SOON}
    week = {"id": "seven_day", "label": "wk", "used_percent": 64.0, "resets_at": LATER}
    claude = {
        "id": "claude",
        "label": "Claude Code",
        "as_of": NOW,
        "stale": False,
        "source": "statusline",
        "windows": [{**five, "reset": False}, {**week, "reset": False}],
        "host": "box1",
        "error": None,
        "reached": False,
    }
    assert found == {"tools": [claude], "missing": ["codex"]}


def test_a_window_counts_as_unused_from_its_reset_on(paths, make):
    keep(paths, "claude", five_hour=used(100, SOON), seven_day=used(33, LATER))
    service = make()
    assert service.hold("claude")
    service.clock.advance(SOON - NOW)
    [five, week] = service.snapshot()["tools"][0]["windows"]
    assert (five["used_percent"], five["reset"]) == (0.0, True)
    assert (week["used_percent"], week["reset"]) == (33.0, False)
    assert service.hold("claude") is None
    assert service.line() == "claude reset/33%"


def test_when_numbers_are_stale(paths, make):
    keep(paths, "claude", at=NOW - 300, five_hour=used(10))
    assert not make(stale_s=301).snapshot()["tools"][0]["stale"]
    assert make(stale_s=300).snapshot()["tools"][0]["stale"]


def test_a_hold_begins_at_a_hundred(paths, make):
    service = make()
    assert service.hold("claude") is None
    keep(paths, "claude", five_hour=used(99.9), seven_day=used(20, LATER))
    assert service.hold("claude") is None and service.hold("no such tool") is None
    keep(paths, "claude", five_hour=used(100), seven_day=used(20, LATER))
    assert service.hold("claude") == {"reason": "claude 5h 100% ↻04:56", "until": SOON}
    keep(paths, "claude", five_hour=used(100), seven_day=used(103, LATER))
    assert service.hold("claude") == {"reason": "claude wk 103% ↻Sun 15:33", "until": LATER}


def test_a_hold_when_codex_says_the_limit_is_reached():
    data = {"five_hour": used(12), "seven_day": used(97, LATER), "reached": "weekly"}
    want = {"reason": "codex limit reached ↻Sun 15:33", "until": LATER}
    assert hold_of("codex", data, NOW) == want
    assert hold_of("codex", data, LATER) is None


def test_a_codex_month_from_unused_to_used_up(tmp_path, make):
    """The free plan's one window. 0 % is all of it left, 100 % is none: the other reading would
    hold a fresh account and let a spent one start."""
    root = tmp_path / "codex" / "sessions"
    codex_day(root, "2033/05/18", reading((0.0, 43200, FAR)))
    service = make()
    assert service.hold("codex") is None and service.line() == "codex 0%"
    codex_day(root, "2033/05/18", reading((100.0, 43200, FAR)), at=NOW + 1)
    service.clock.advance(30)
    assert service.hold("codex") == {"reason": "codex mo 100% ↻Jun 04", "until": FAR}


def test_codex_is_looked_at_again_after_half_a_minute(tmp_path, make):
    """In a process without the server's worker."""
    root = tmp_path / "codex" / "sessions"
    codex_day(root, "2033/05/18", reading((19.0, 300, SOON)))
    service = make()
    assert service.line() == "codex 19%/–"
    codex_day(root, "2033/05/18", reading((26.0, 300, SOON)), at=NOW + 1)
    service.clock.advance(29)
    assert service.line() == "codex 19%/–"
    service.clock.advance(1)
    assert service.line() == "codex 26%/–"


def test_it_never_raises(make, monkeypatch, caplog):
    service = make()
    monkeypatch.setattr(service, "limits", lambda **_: 1 / 0)
    assert service.snapshot() == {"tools": [], "missing": []}
    assert (service.hold("claude"), service.line()) == (None, "")
    assert caplog.text.count("limits.windows failed") <= 1  # once a minute


@pytest.mark.parametrize("text", ["", "{", "[]", '{"ts": {}}', '{"ts": 5, "five_hour": [1]}'])
def test_a_broken_state_file_is_no_data(paths, make, text):
    for kind in ("claude", "fleet"):
        keep(paths, kind)
        store(paths, kind).path.write_text(text)
    assert make().snapshot() == {"tools": [], "missing": ["claude", "codex"]}


def test_opencode_counts_only_while_it_is_on(paths, make):
    keep(paths, "opencode", month=used(52, FAR))
    assert make().snapshot() == {"tools": [], "missing": ["claude", "codex"]}
    assert make(opencode_enabled=True).line() == "opencode 52%"


def test_the_freshest_numbers_of_a_tool_win():
    old, new = {"ts": NOW - 1}, {"ts": NOW}
    found = merge([("box1", {"claude": old, "codex": new}), ("box2", {"claude": new}), ("x", None)])
    assert {kind: data["host"] for kind, data in found.items()} == {
        "claude": "box2",
        "codex": "box1",
    }


def test_the_other_machines_count_for_a_day(paths, make):
    entry = {"polled_at": NOW, "limits": {"codex": {"ts": NOW, "month": used(52, FAR)}}}
    store(paths, "fleet").write({"hosts": {"box2": entry}})
    service = make()
    assert service.snapshot()["tools"][0]["host"] == "box2"
    assert service.snapshot(local=True)["tools"] == []
    assert make(fleet=False).snapshot()["tools"] == []
    service.clock.advance(DAY + 1)
    assert service.snapshot()["tools"] == []


def test_exhausted_counts_the_short_window_from_99():
    def of(five: float, week: float) -> tuple:
        return exhausted({"claude": {"five_hour": used(five), "seven_day": used(week, LATER)}}, NOW)

    assert of(98.9, 99.9) == (None, None)
    assert of(99, 99.9) == (SOON, "five_hour")
    assert of(99, 100) == (LATER, "seven_day")


def test_nothing_unknown_of_a_file_is_shown(paths, make):
    said = "failed in /srv/demo/kite"
    keep(paths, "codex", five_hour=used(5), error=said, note=said, source=said, reached=f"<{said}>")
    found = make(codex_home="/x").limits()["codex"]
    assert found["error"] == "network" and found["source"] == "" and "note" not in found
    assert found["reached"] == "failedinsrvdemokite"
