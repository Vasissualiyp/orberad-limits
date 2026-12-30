"""The node entry: light, complete, and answering `orberad node call`."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from conftest import used
from realserver import home_env, orberad, put

# What `orberad node call` and `orberad mcp` boot, and what it brought.
LIGHT = """
import json, os, sys
from orberad import builtin
from orberad.kernel import boot, config
from orberad.kernel.paths import Paths
paths = Paths.from_env()
settings = config.load(paths)
found = boot.boot(
    builtin.light_contributors(config=settings, env=os.environ),
    paths=paths, config=settings, surface="cli",
)
points = {
    "tools": [i.name for i in found.points.items("core.mcp_tools")],
    "ops": [getattr(i, "name", None) or i.op for i in found.points.items("core.node_ops")],
    "launch": [i.id for i in found.points.items("core.launch_settings")],
}
print(json.dumps({**points, "modules": list(sys.modules)}))
"""


@pytest.fixture
def env(tmp_path) -> dict:
    return home_env(tmp_path / "h")


def test_it_is_light_and_complete(env):
    argv = [sys.executable, "-P", "-c", LIGHT]
    done = subprocess.run(argv, env=env, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    found = json.loads(done.stdout)
    assert "limits_show" in found["tools"] and "limits.statusline" in found["launch"]
    assert {"limits.windows", "limits.usage"} <= set(found["ops"])
    ours = {m.partition(".")[2] for m in found["modules"] if m.startswith("orberad_limits.")}
    assert ours <= {"node", "chain", "mcp", "settings", "statusline", "text", "model"}
    assert not {"starlette", "uvicorn"} & set(found["modules"])


def test_the_two_operations(env, tmp_path):
    put(tmp_path / "h", "claude", {"ts": 9, "five_hour": used(46), "cwd": "/srv/demo"})

    def call(op: str, payload: dict) -> dict:
        request = json.dumps({"v": 1, "op": op, "from": "box2", "payload": payload})
        done = orberad(env, "node", "call", op, person=False, stdin=request)
        mark, version, answer = done.stdout.splitlines()[-1].split(" ", 2)
        assert (mark, version) == ("ORBERAD-NODE", "1"), done.stdout + done.stderr
        return json.loads(answer)

    windows = call("limits.windows", {"path": "/srv"})
    assert windows["ok"] and "/srv" not in json.dumps(windows)
    assert '"used_percentage": 46' in json.dumps(windows)
    for since in (0, "soon", None, float("nan"), -1e308):
        assert call("limits.usage", {"since": since})["ok"]
