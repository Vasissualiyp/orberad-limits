"""`orberad limits` as a command."""

from __future__ import annotations

import json
import subprocess
import time

import pytest

from conftest import used
from realserver import home_env, orberad, put

YEAR_2100 = 4_102_444_800


@pytest.fixture
def run(tmp_path):
    env = home_env(tmp_path / "h")

    def command(*args: str, **options) -> subprocess.CompletedProcess:
        return orberad(env, "limits", *args, **options)

    command.home, command.env = tmp_path / "h", env
    return command


def test_before_there_is_anything(run):
    done = run()
    assert (done.returncode, done.stdout) == (
        0,
        "claude    no data yet (run: orberad limits statusline install)\ncodex     no data yet\n",
    )
    assert json.loads(run("--json").stdout) == {"tools": [], "missing": ["claude", "codex"]}


def test_the_lines(run):
    now = time.time()
    put(run.home, "claude", {"ts": now, "five_hour": used(82, YEAR_2100)})
    entry = {"polled_at": now, "limits": {"codex": {"ts": now, "month": used(7, YEAR_2100)}}}
    put(run.home, "fleet", {"hosts": {"box2": entry}})
    with (run.home / "config" / "config.toml").open("a") as config:
        config.write("[plugins.limits]\nopencode_enabled = true\n")
    claude, codex, opencode = run("--local").stdout.splitlines()
    assert claude == "claude    5h 82% ↻Jan 01" and codex == "codex     no data yet"
    assert opencode.startswith("opencode  no key (set opencode_key_file")
    [tool] = json.loads(run("--json", "--local").stdout)["tools"]
    assert (tool["id"], tool["windows"][0]["used_percent"]) == ("claude", 82.0)


@pytest.fixture
def settings(run, tmp_path):
    """The person's Claude Code settings, with a status line of their own."""
    file = tmp_path / "claude" / "settings.json"
    file.parent.mkdir()
    file.write_text(json.dumps({"statusLine": {"type": "command", "command": "echo tern-line"}}))
    run.env["CLAUDE_CONFIG_DIR"] = str(file.parent)
    return file


def test_install_and_uninstall(run, settings):
    before = settings.read_text()
    done = run("statusline", "install", "--yes")
    assert done.returncode == 0, done.stderr
    shown = done.stdout.splitlines()
    assert shown[0] == f"Claude settings: {settings}"
    assert shown[1].startswith('- "statusLine"') and shown[2].startswith('+ "statusLine"')
    command = json.loads(settings.read_text())["statusLine"]["command"]
    line = subprocess.run(["sh", "-c", command], input="{}", env=run.env, check=False, **TEXT)
    assert line.stdout == "tern-line\n"
    assert run("statusline", "record", stdin="{}").stdout == "tern-line\n"
    assert "(keeps your own: echo tern-line)" in run("statusline", "status").stdout
    assert run("statusline", "uninstall", "--yes").returncode == 0
    assert json.loads(settings.read_text()) == json.loads(before)


TEXT = {"capture_output": True, "text": True, "timeout": 60}


@pytest.mark.parametrize("mode", ["install", "uninstall"])
def test_nothing_is_written_without_a_yes(run, settings, mode):
    if mode == "uninstall":
        assert run("statusline", "install", "--yes").returncode == 0
    before = settings.read_bytes()
    done = run("statusline", mode, stdin="y\n")  # a pipe is nobody who can agree
    assert done.returncode == 3 and "--yes" in done.stderr
    assert settings.read_bytes() == before


@pytest.mark.parametrize("agent", ["claude-0a1b2c3d4e5f", "no such/agent", ""])
@pytest.mark.parametrize("mode", ["install", "uninstall"])
def test_an_agent_cannot_change_the_settings(run, settings, mode, agent):
    """Whatever it calls itself."""
    before = settings.read_bytes()
    run.env["ORBERAD_AGENT"] = agent
    done = run("statusline", mode, "--yes")
    assert done.returncode == 3 and "not an agent" in done.stderr
    assert settings.read_bytes() == before
    assert not (run.home / "state" / "plugins" / "limits" / "statusline.json").exists()


def test_usage(run):
    assert run("usage", "--local").stdout == "No usage recorded.\n"
    bad = run("usage", "--since", "a while")
    assert bad.returncode == 2 and "bad --since: 'a while'" in bad.stderr
    assert run("usage", "--by", "origin").returncode == 2


def test_text_of_agents_cannot_steer_the_terminal(run):
    now = time.time()
    item = {"host": "box1", "key": "k1", "kind": "claude", "last_event_at": now, "usage": {}}
    item |= {"name": "\x1b[2J\x1b]52;c;aGk=\x07tern\r\u202e", "project": "kite\nline"}
    put(run.home, "usage", {"items": {"box1/k1": item}})
    for by in ("agent", "project"):
        shown = run("usage", "--local", "--by", by).stdout
        assert len(shown.splitlines()) == 3
        assert all(line.isprintable() for line in shown.splitlines())
