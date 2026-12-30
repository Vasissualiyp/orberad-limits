"""The two routes."""

from __future__ import annotations

import pytest
from orberad.kernel.paths import Paths
from orberad.testing import web as testweb

import orberad_limits
from conftest import used
from orberad_limits.files import store

YEAR_2100 = 4_102_444_800


@pytest.fixture
def server(monkeypatch):
    from orberad_limits import usage

    monkeypatch.setattr(usage.agents, "list_agents", lambda **_: [])
    monkeypatch.setattr(usage, "_remote", lambda since: ([], []))
    with testweb.InProcessServer([orberad_limits.contributor]) as found:
        yield found


def test_the_numbers_for_a_viewer(server):
    data = {"kind": "claude", "ts": 5, "five_hour": used(64, YEAR_2100)}
    store(Paths.from_env(), "claude").write(data)
    reply = server.session(role="viewer").get("/api/x/limits/snapshot")
    found = reply.json()
    now = found.pop("now")
    assert now > 1e9 and found == {
        "limits": {
            "claude": {**data, "source": "", "seven_day": None, "month": None, "host": "box1"}
        },
        "host": "box1",
        "warn_at": 90.0,
        "stale_s": 1800.0,
    }


@pytest.mark.parametrize("route", ["snapshot", "usage"])
def test_nobody_reads_it_without_a_device_or_writes_it_with_one(server, route):
    path = f"/api/x/limits/{route}"
    assert testweb.HttpSession(server.url).get(path).status == 401
    assert server.session().post(path, {}).status in (404, 405)


def put_agent(name: str) -> None:
    item = {"host": "box1", "key": "claude-0a1b", "name": name, "kind": "claude", "project": "kite"}
    item |= {"session_id": "s-77", "last_event_at": YEAR_2100, "usage": {"turns": 3}}
    store(Paths.from_env(), "usage").write({"items": {"box1/claude-0a1b": item}})


def test_a_viewer_sees_no_name_of_an_agent(server):
    put_agent("calm-tern")
    path = "/api/x/limits/usage?by=agent"
    [mine] = server.session().get(path).json()["rows"]
    assert (mine["group"], mine["ref"]) == ("calm-tern", "box1/claude-0a1b")
    reply = server.session(role="viewer").get(path)
    [row] = reply.json()["rows"]
    assert row["group"] == mine["sid"] and row["turns"] == 3
    for private in (b"calm-tern", b"claude-0a1b", b"s-77"):
        assert private not in reply.body


@pytest.mark.parametrize("query", ["by=origin", "by=", "since=4d", "since=1d%20", "since=0"])
def test_only_the_offered_words(server, query):
    assert server.session().get(f"/api/x/limits/usage?{query}").status == 400


def test_a_device_cannot_make_it_ask_the_machines_all_the_time(server):
    session = server.session(role="viewer")
    seen = [session.get("/api/x/limits/usage").status for _ in range(40)]
    assert seen[0] == 200 and seen[-1] == 429
