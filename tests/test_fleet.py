"""Asking other machines and answering them."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from agentctl_core.kernel.clock import FakeClock
from agentctl_core.kernel.errors import Refused

from actl_limits import fleet
from actl_limits.files import read, store
from actl_limits.settings import Settings
from conftest import DAY, NOW, used

QUIET = Settings(codex_home="/x")


@pytest.fixture
def machines(monkeypatch) -> dict:
    """Other machines by name: what each answers, or the error it raises."""
    answers: dict = {}

    def hosts() -> list:
        here = SimpleNamespace(name="box1", local=True, mode="node", error=None)
        return [here] + [
            SimpleNamespace(name=name, local=False, mode="node", error=None) for name in answers
        ]

    def call(name: str, op: str, payload: dict, _timeout: float) -> dict:
        assert (op, payload) == ("limits.windows", {})
        if isinstance(answers[name], Exception):
            raise answers[name]
        return answers[name]

    monkeypatch.setattr(fleet.inventory, "hosts", hosts)
    monkeypatch.setattr(fleet.inventory, "own", lambda: "box1")
    monkeypatch.setattr(fleet.node, "call", call)
    return answers


def says(**claude) -> dict:
    return {"limits": {"claude": {"ts": NOW, "five_hour": used(37), **claude}}}


def test_what_a_machine_says_is_cut_to_the_numbers(paths, machines):
    machines["box2"] = says(cwd="/srv/demo/kite", five_hour={**used(37), "session": "kite"})
    machines["box2"]["host"] = "box9"
    kept = fleet.gather(paths, QUIET, NOW)["box2"]
    assert kept["limits"]["claude"]["five_hour"] == used(37)
    text = store(paths, "fleet").path.read_text()
    assert "kite" not in text and "box9" not in text
    assert read(paths, "fleet") == {"hosts": {"box2": kept}}


@pytest.mark.parametrize("answer", [{}, {"limits": []}, {"limits": {"claude": 4, "other": {}}}])
def test_an_answer_that_says_nothing(paths, machines, answer):
    machines["box2"] = answer
    assert fleet.gather(paths, QUIET, NOW)["box2"]["limits"] == {}


def test_a_clock_that_runs_ahead_does_not_win_for_ever(paths, machines):
    machines["box2"] = says(ts=NOW + 30 * DAY)
    assert fleet.gather(paths, QUIET, NOW)["box2"]["limits"]["claude"]["ts"] == NOW


def test_a_machine_without_the_plugin_is_not_listed(paths, machines):
    machines["box2"] = Refused("unsupported", "no such operation")
    assert fleet.gather(paths, QUIET, NOW) == {}


def test_a_machine_that_is_away_keeps_its_numbers_for_a_day(paths, machines):
    machines["box2"] = says()
    fleet.gather(paths, QUIET, NOW)
    machines["box2"] = Refused("host_down", "box2: ssh said something")
    kept = fleet.gather(paths, QUIET, NOW + DAY)["box2"]
    assert (kept["polled_at"], kept["error"]) == (NOW, "host_down")
    assert "ssh said" not in store(paths, "fleet").path.read_text()
    assert fleet.gather(paths, QUIET, NOW + DAY + 1) == {}


def test_what_this_machine_answers(paths, machines):
    store(paths, "claude").write({"kind": "claude", "ts": NOW, "seven_day": used(8), "x": "/srv"})
    store(paths, "fleet").write({"hosts": {"box2": {"polled_at": NOW, **says()}}})
    found = fleet.node_op({}, paths=paths, s=QUIET, clock=FakeClock(NOW))
    assert found["host"] == "box1" and set(found["limits"]) == {"claude"}
    assert found["limits"]["claude"]["seven_day"] == used(8) and "/srv" not in str(found)


def test_the_worker_asks_as_often_as_the_settings_say(paths, monkeypatch):
    asked: list[float] = []
    monkeypatch.setattr(fleet, "gather", lambda _paths, _s, now: asked.append(now))
    clock = FakeClock(NOW)
    slow = Settings(codex_home="/x", fleet_poll_s=300)
    for _ in range(11):
        fleet.refresh(paths, slow, clock)
        fleet.refresh(paths, Settings(codex_home="/x", fleet=False), clock)
        clock.advance(60)
    assert asked == [NOW, NOW + 300, NOW + 600]
