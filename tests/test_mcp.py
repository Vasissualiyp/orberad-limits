"""The plugin booted by the base: the fleet tool and the launch settings."""

from __future__ import annotations

import json
import os
from types import SimpleNamespace

import pytest
from orberad.testing import plugins

from conftest import TREE, used
from orberad_limits.files import store
from orberad_limits.node import launch_settings
from orberad_limits.settings import Settings

YEAR_2100 = 4_102_444_800


def test_the_fleet_tool(tmp_path):
    booted = plugins.boot_with(TREE, home=tmp_path / "h")
    data = {"kind": "claude", "ts": 1, "seven_day": used(64, YEAR_2100), "cwd": "/srv/demo"}
    store(booted.paths, "claude").write(data)
    [tool] = [t for t in booted.points.items("core.mcp_tools") if t.name == "limits_show"]
    found = tool.handler({}, None)
    assert tool.rails == "read" and set(found) == {"tools", "missing", "lines"}
    assert found["tools"][0]["windows"][0]["used_percent"] == 64.0
    assert found["lines"][0].startswith("claude    wk 64% ↻Jan 01 (")
    assert "/srv/demo" not in json.dumps(found)


@pytest.fixture
def start(tmp_path):
    """The launch settings of an agent in a directory, whose .claude has the given files."""

    def settings(files: dict[str, str], **options) -> dict | None:
        for name, line in files.items():
            (tmp_path / ".claude").mkdir(exist_ok=True)
            text = json.dumps({"statusLine": {"command": line}})
            (tmp_path / ".claude" / name).write_text(text)
        return launch_settings(SimpleNamespace(cwd=str(tmp_path)), Settings(**options))

    return settings


def test_an_agent_gets_the_recorder(start):
    line = start({})["statusLine"]
    assert (line["type"], "orberad_limits.statusline" in line["command"]) == ("command", True)
    assert start({}, statusline_inject=False) is None


@pytest.mark.parametrize("name", ["settings.json", "settings.local.json"])
def test_the_line_of_a_project_is_not_hidden(start, tmp_path, name):
    assert start({name: "project-line"}) is None
    own = tmp_path / ".claude" / name
    assert start({}, claude_settings=str(own))  # it is the person's own file: chained


def test_a_pipe_in_a_project_does_not_keep_an_agent_from_starting(start, tmp_path):
    (tmp_path / ".claude").mkdir()
    os.mkfifo(tmp_path / ".claude" / "settings.json")
    assert start({})
