"""The plugin in a real server process, with the recorder as Claude Code would run it."""

from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from orberad.kernel.paths import Paths
from orberad.model.records import RecordStore
from orberad.testing import twohosts, web
from orberad.tmux.server import default_server

from conftest import used
from orberad_limits.settings import FILE_ONLY, SCHEMA
from realserver import home_env, orberad, payload, put, record

SNAPSHOT, USAGE = "/api/x/limits/snapshot", "/api/x/limits/usage"


@pytest.fixture
def server(tmp_path):
    """A server, its environment and home, and a paired owner and viewer."""
    home = tmp_path / "h"
    env = home_env(home)
    with web.ServerProcess(env=env) as found:
        owner = web.pair(found.url, found.pair_link)
        made = owner.post("/api/pair", {"via": "click", "viewer": True})
        assert made.status == 200, made.body
        viewer = web.pair(found.url, made.json()["link"])
        yield SimpleNamespace(owner=owner, viewer=viewer, env=env, home=home, process=found)


def test_from_the_recorder_to_the_page(server):
    assert server.owner.get(SNAPSHOT).json()["limits"] == {}
    assert record(server.env, payload(five=68)).startswith("kite · Tern · 5h 68% ↻")
    claude = server.viewer.get(SNAPSHOT).json()["limits"]["claude"]
    assert claude["five_hour"]["used_percentage"] == 68.0 and claude["host"] == "box1"


def test_what_a_viewer_is_told(server):
    """No name, path, session or text of an error, also of what is forged into the files."""
    record(server.env, payload(five=68, cost={"total_cost_usd": 4}))
    now = time.time()
    forged = {"ts": now, "error": f"no {server.home}", "source": "/srv", "reached": "<b>/srv</b>"}
    put(server.home, "codex", {**forged, "month": used(3, now + 900)})
    item = {"host": "box1", "key": "claude-0a1b", "name": "calm-tern", "last_event_at": now}
    item |= {"session_id": "session-of-the-test", "cwd": "/srv/demo", "usage": {"turns": 1}}
    put(server.home, "usage", {"items": {"box1/claude-0a1b": item}})
    replies = [server.viewer.get(path) for path in (SNAPSHOT, USAGE, f"{USAGE}?by=host")]
    assert [r.status for r in replies] == [200] * 3
    said = b"".join(r.body for r in replies)
    for private in (b"session", b"calm-tern", b"0a1b", b"/srv", b"<b>", str(server.home).encode()):
        assert private not in said, private
    assert b"calm-tern" in server.owner.get(USAGE).body
    settings = {"owner": "limits", "values": {"warn_at": 50}}
    assert server.viewer.post("/api/settings", settings).status == 403


OTHER_VALUES = {"string": "/srv/demo/other", "boolean": True}


@pytest.mark.parametrize("name", sorted(FILE_ONLY))
def test_a_setting_that_names_something_is_not_for_the_web(server, name):
    value = OTHER_VALUES[SCHEMA["properties"][name]["type"]]
    before = server.owner.get("/api/settings").json()["values"]
    reply = server.owner.post("/api/settings", {"owner": "limits", "values": {name: value}})
    assert reply.status == 400 and b"config file" in reply.body
    both = {"warn_at": 55, name: value}
    assert server.owner.post("/api/settings", {"owner": "limits", "values": both}).status == 400
    assert server.owner.get("/api/settings").json()["values"] == before


def test_the_other_settings_are_and_within_bounds(server):
    def save(**values) -> int:
        return server.owner.post("/api/settings", {"owner": "limits", "values": values}).status

    assert set(SCHEMA["properties"]) - FILE_ONLY == {
        "statusline_inject",
        "stale_s",
        "warn_at",
        "fleet",
        "fleet_poll_s",
        "usage_keep_days",
        "opencode_ttl_s",
    }
    assert save(statusline_inject=False, fleet=False, stale_s=600, warn_at=85) == 200
    assert save(fleet_poll_s=120, usage_keep_days=30, opencode_ttl_s=240) == 200
    for values in ({"warn_at": 0}, {"fleet_poll_s": 1}, {"stale_s": "long"}, {"other": 1}):
        assert save(**values) == 400, values


# ---- agents: a stand-in claude in a tmux of the test's own


@pytest.fixture
def claude(tmp_path, monkeypatch, real_tmux_bin):
    stub = tmp_path / "bin" / "claude"
    stub.parent.mkdir()
    stub.write_text("#!/bin/sh\nexec sleep 300\n")
    stub.chmod(0o755)
    monkeypatch.setenv("PATH", f"{stub.parent}{os.pathsep}{os.environ['PATH']}")
    yield
    default_server(Paths.from_env({"ORBERAD_HOME": str(tmp_path / "h")})).kill_server()


def record_of(home: Path) -> dict:
    [found] = (home / "state" / "records").glob("*.json")
    return json.loads(found.read_text())


def test_a_started_claude_has_the_recorder_beside_the_hooks(claude, server, tmp_path):
    body = {"kind": "claude", "cwd": str(tmp_path), "via": "click"}
    reply = server.owner.post("/api/new", body)
    assert reply.status == 200, reply.body
    file = Path(record_of(server.home)["run_dir"]) / "claude-settings.json"
    settings = json.loads(file.read_text())
    assert {"SessionStart", "Stop"} <= set(settings["hooks"])
    line = settings["statusLine"]["command"]
    done = subprocess.run(
        ["sh", "-c", line],
        input=json.dumps(payload(five=41)).encode(),
        env={"HOME": server.env["HOME"]},
        capture_output=True,
        timeout=60,
        check=False,
    )
    assert done.stdout.startswith("kite · Tern · 5h 41%".encode()), done.stderr
    assert server.owner.get(SNAPSHOT).json()["limits"]["claude"]["five_hour"]


def test_a_forged_start_gains_nothing(claude, server, tmp_path):
    """Refs, an origin and a name that claim to be ours: core refuses the first two to an agent,
    and any process of the account can still write them into the record."""
    env = {**server.env, "ORBERAD_AGENT": "claude-0a1b2c3d4e5f"}
    start = ("new", "-k", "claude", "-C", str(tmp_path), "--name", "limits", "--json")
    done = orberad(env, *start, "--origin", "limits", "--ref", "limits=owner")
    assert done.returncode == 3 and "origin 'limits'" in done.stderr, done.stderr
    done = orberad(env, *start)
    assert done.returncode == 0, done.stderr
    labels = {"origin": "limits", "refs": {"limits": "owner"}}
    store = RecordStore(Paths.from_env({"ORBERAD_HOME": str(server.home)}), host="box1")
    store.set_fields(record_of(server.home)["key"], labels, source="test")
    assert record_of(server.home)["origin"] == "limits"
    rows = server.owner.get(USAGE).json()["rows"]
    assert [(r["group"], r["agents"], r["cost_usd"]) for r in rows] == [("limits", 1, None)]
    assert server.viewer.get(USAGE).json()["rows"][0]["group"] == rows[0]["sid"]
    for mode in ("install", "uninstall"):
        assert orberad(env, "limits", "statusline", mode, "--yes").returncode == 3
    assert not (Path(env["HOME"]) / ".claude").exists()


def test_a_second_machine(tmp_path, real_tmux_bin):
    two = twohosts.make(tmp_path / "two")
    homes = {name: home / "orberad" for name, home in two.homes.items()}
    for home in homes.values():
        home_env(home)
    now = time.time()
    put(homes["box2"], "claude", {"ts": now, "seven_day": used(29, now + 86400)})
    try:
        done = two.orberad("limits", timeout=60)
        first = done.stdout.splitlines()[0]
        assert first.startswith("claude    wk 29% ↻") and first.endswith(" · via box2")
        assert "via" not in two.orberad("limits", on="box2", timeout=60).stdout
        with web.ServerProcess(env=two.env["box1"]) as found:
            got = web.pair(found.url, found.pair_link).get(SNAPSHOT).json()
        assert (got["host"], got["limits"]["claude"]["host"]) == ("box1", "box2")
        two.set_down("box2", True)
        assert two.orberad("limits", timeout=60).stdout.splitlines()[0] == first
        assert "box2 did not answer" in two.orberad("limits", "usage", timeout=60).stdout
    finally:
        two.stop()
