"""`statusline install|uninstall` on a made-up settings file."""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import pytest
from orberad.kernel.errors import Refused

from conftest import NOW
from orberad_limits import install
from orberad_limits.files import read, store
from orberad_limits.settings import Settings

OURS = "python -c orberad_limits.statusline"
OWN = {"type": "command", "command": "tern-line --wide", "padding": 2}


@pytest.fixture
def file(tmp_path) -> Path:
    return tmp_path / "claude" / "settings.json"


@pytest.fixture
def change(paths, file):
    """Plan and apply; returns the plan."""

    def run(mode: str, path: Path = file, cmd: str = OURS) -> dict:
        st = store(paths, "statusline")
        found = install.plan(path, mode=mode, cmd=cmd, store=st)
        install.apply(found, store=st, now=NOW)
        return found

    return run


def write(path: Path, data: object) -> None:
    path.parent.mkdir(exist_ok=True)
    path.write_text(data if isinstance(data, str) else json.dumps(data))


def test_a_line_of_their_own_comes_back(paths, file, change):
    before = {"hooks": {"Stop": []}, "statusLine": OWN, "zoom": "großß"}
    write(file, before)
    file.chmod(0o604)
    assert len(change("install")["diff"]) == 2
    during = json.loads(file.read_text())
    assert during == {**before, "statusLine": {**OWN, "command": OURS}}
    assert list(during) == list(before) and "großß" in file.read_text()
    assert stat.S_IMODE(file.stat().st_mode) == 0o604
    assert [p.name for p in file.parent.iterdir()] == ["settings.json"]
    assert read(paths, "statusline")["previous"] == OWN
    change("uninstall")
    assert json.loads(file.read_text()) == before


def test_a_second_install_keeps_what_the_first_one_found(paths, file, change):
    write(file, {"statusLine": OWN})
    change("install")
    assert not change("install")["changed"]
    assert change("install", cmd=f"{OURS} --moved")["changed"]
    assert read(paths, "statusline")["previous"] == OWN


def test_without_a_file_or_a_line(file, change):
    change("install")
    assert stat.S_IMODE(file.stat().st_mode) == 0o600
    assert json.loads(file.read_text())["statusLine"]["command"] == OURS
    change("uninstall")
    assert json.loads(file.read_text()) == {}


def test_another_line_is_not_taken_out(file, change):
    text = json.dumps({"statusLine": OWN}, indent=7)
    write(file, text)
    assert not change("uninstall")["changed"]
    assert file.read_text() == text


@pytest.mark.parametrize("text", ['{"model": "tern",}', "null", "[]", "[" * 100_000, "\udcff"])
def test_what_is_not_a_json_object_is_left_as_it_is(file, change, text):
    file.parent.mkdir()
    file.write_bytes(text.encode("utf-8", "surrogateescape"))
    before = file.read_bytes()
    for mode in ("install", "uninstall"):
        with pytest.raises(Refused) as refused:
            change(mode)
        assert refused.value.code == "bad_request"
    assert file.read_bytes() == before


def test_a_file_that_changed_while_the_person_was_asked(paths, file):
    write(file, {})
    st = store(paths, "statusline")
    found = install.plan(file, mode="install", cmd=OURS, store=st)
    write(file, {"model": "tern"})
    with pytest.raises(Refused, match="changed meanwhile"):
        install.apply(found, store=st, now=NOW)
    assert json.loads(file.read_text()) == {"model": "tern"} and read(paths, "statusline") is None


@pytest.mark.parametrize("target_exists", [True, False])
def test_a_symbolic_link_stays_one(tmp_path, file, change, target_exists):
    real = tmp_path / "dotfiles" / "claude.json"
    if target_exists:
        write(real, {"statusLine": OWN})
    file.parent.mkdir()
    file.symlink_to("../dotfiles/claude.json")
    change("install")
    assert file.is_symlink() and not real.is_symlink()
    assert json.loads(real.read_text())["statusLine"]["command"] == OURS


def test_a_link_in_a_circle(file, change):
    file.parent.mkdir()
    file.symlink_to("settings.json")
    with pytest.raises(Refused):
        change("install")


@pytest.mark.skipif(os.geteuid() == 0, reason="nothing is read-only for root")
@pytest.mark.parametrize("read_only", ["file", "directory"])
def test_a_generated_file_is_not_replaced(paths, tmp_path, file, change, read_only):
    """As a dotfile manager leaves it: a link to something read-only."""
    real = tmp_path / "generated" / "claude.json"
    write(real, {"statusLine": OWN})
    file.parent.mkdir()
    file.symlink_to(real)
    locked = real if read_only == "file" else real.parent
    mode = stat.S_IMODE(locked.stat().st_mode)
    locked.chmod(mode & ~0o222)
    try:
        with pytest.raises(Refused, match="by hand") as refused:
            change("install")
    finally:
        locked.chmod(mode)
    assert OURS in str(refused.value)
    assert file.is_symlink() and json.loads(real.read_text()) == {"statusLine": OWN}
    # when they add it, their own line is known and goes on
    assert read(paths, "statusline")["previous"] == OWN


def test_status(paths, file, change):
    env = {"CLAUDE_CONFIG_DIR": str(file.parent)}

    def status() -> dict:
        return install.status(paths, Settings(statusline_inject=False), env, NOW)

    assert status() == {
        "file": str(file),
        "installed": False,
        "previous": None,
        "inject": False,
        "last_data_age_s": None,
    }
    write(file, {"statusLine": OWN})
    change("install")
    store(paths, "claude").write({"ts": NOW - 75})
    found = status()
    assert (found["installed"], found["previous"]) == (True, "tern-line --wide")
    assert found["last_data_age_s"] == 75
