"""The plugin as the base sees it."""

from __future__ import annotations

import json
import os

from agentctl_core.testing import plugins

from conftest import TREE, codex_day, reading
from realserver import actl, home_env

YEAR_2100 = 4_102_444_800


def test_contract():
    assert plugins.contract(TREE) == []


def test_it_boots_and_reads_codex(tmp_path):
    env = home_env(tmp_path / "h") | {"CODEX_HOME": str(tmp_path / "codex")}
    [entry] = [
        e for e in json.loads(actl(env, "doctor", "--json").stdout)["boot"] if e["id"] == "limits"
    ]
    assert entry["status"] == "ok", entry
    text = reading((58.0, 43200, YEAR_2100))
    codex_day(tmp_path / "codex" / "sessions", "2033/05/18", text)
    [tool] = json.loads(actl(env, "limits", "--json", "--local").stdout)["tools"]
    [window] = tool["windows"]
    assert (tool["id"], window["id"], window["used_percent"]) == ("codex", "month", 58.0)


def test_the_base_without_it(tmp_path):
    env = {**os.environ, "ACTL_HOME": str(tmp_path / "bare")}
    assert actl(env, "doctor", "--json").stdout
    assert actl(env, "limits").returncode == 2
