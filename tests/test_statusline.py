"""The status line a person sees, and the chain to their own."""

from __future__ import annotations

import io
import json
import os
import shlex
import signal
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from types import SimpleNamespace

import orberad
import pytest
from orberad.kernel.paths import Paths

from conftest import NOW, TREE, status
from orberad_limits import chain
from orberad_limits import statusline as recorder
from orberad_limits.chain import CHAINED, chain_command, run_chain
from orberad_limits.files import read
from orberad_limits.settings import Settings, claude_settings_path

SRC = str(TREE / "src")
CORE = str(Path(orberad.__file__).parent.parent)
SHELL = {"PATH": os.environ.get("PATH", ""), "HOME": os.environ["HOME"]}  # see homeguard


@pytest.fixture
def show(paths):
    """The line for a payload, in this process."""

    def line(data: object) -> str:
        raw = data if isinstance(data, str) else json.dumps(data)
        return recorder.statusline(raw, paths=paths, env=dict(os.environ), now=NOW)

    return line


def chain_to(paths: Paths, command: str) -> None:
    paths.config_file.parent.mkdir(parents=True, exist_ok=True)
    text = f"[plugins.limits]\nstatusline_chain = {json.dumps(command)}\n"
    paths.config_file.write_text(text)


def as_claude_does(command: str, env: dict, data: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["/bin/sh", "-c", command],
        input=json.dumps(status()) if data is None else data,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


# ---- our own line


def test_a_line_of_ours(paths, show):
    assert show(status()) == "kite · Tern · 5h 23% ↻04:56 · wk 64% ↻Sun"
    assert read(paths, "claude")["seven_day"]["used_percentage"] == 64.0


def test_only_what_is_known_is_in_the_line(paths, show):
    assert show({"workspace": {"current_dir": "/srv/demo/reef"}, "cwd": "/srv/x"}) == "reef"
    assert show(status(five=None)) == "kite · Tern · wk 64% ↻Sun"
    assert show({"cwd": os.environ["HOME"], "model": {"display_name": "Tern"}}) == "~ · Tern"


@pytest.mark.parametrize(
    "raw",
    [
        " ",
        "{",
        "17",
        '"rate_limits"',
        '{"rate_limits": [1], "model": [], "workspace": "w", "cwd": {}}',
        '{"rate_limits": {"seven_day": "all"}, "session_id": 4, "cost": 2}',
        '{"rate_limits": {"five_hour": {"used_percentage": 1, "resets_at": 1e200}}}',
        "[" * 100_000,
        "\x00\ufffd",
    ],
)
def test_there_is_a_line_whatever_comes_in(paths, show, raw):
    assert show(raw) == "~"
    assert read(paths, "claude") is None


def test_a_broken_config_or_state_does_not_take_the_line_away(paths, show):
    paths.config_file.parent.mkdir(parents=True, exist_ok=True)
    paths.config_file.write_text("[plugins.limits\n")
    assert show(status()).startswith("kite · Tern")
    state = paths.plugin_state_dir / "limits"
    for file in state.iterdir():
        file.unlink()
    state.rmdir()
    state.write_text("in the way")
    assert show(status()).startswith("kite · Tern")


def test_the_place():
    assert recorder.place("/srv/demo/kite/", "/srv/demo") == "kite"
    assert recorder.place("/srv/demo", "/srv/demo/") == "~"
    assert recorder.place("/srv/reef/worktrees/fast/src", "") == "reef/wt:fast"
    assert recorder.place("/", "") == "" and recorder.place("/srv", "") == "srv"


# ---- the person's own line


def test_which_command_is_the_persons_own(tmp_path):
    file = tmp_path / "settings.json"
    kept = {"command": "kept-line"}

    def own(line: object, setting: str = "", previous: dict | None = None, env: dict | None = None):
        file.write_text(json.dumps({"statusLine": line}))
        return chain_command(setting, previous, file, env or {})

    in_file = {"type": "command", "command": "file-line"}
    assert own(in_file, "set-line", kept) == "set-line"
    assert own(in_file, " ", kept) == "kept-line"
    assert own(in_file) == "file-line"
    assert own(None) is None and own("file-line") is None and own({"command": 3}) is None
    assert own(in_file, "set-line", kept, {CHAINED: "1"}) is None


@pytest.mark.parametrize("place", ["setting", "previous", "file"])
def test_the_recorder_is_never_its_own_chain(tmp_path, place):
    """Also where the mark in the environment is lost on the way (`env -i`)."""
    ours = recorder.command(with_home=False)
    file = tmp_path / "settings.json"
    file.write_text(json.dumps({"statusLine": {"command": ours if place == "file" else ""}}))
    previous = {"command": ours} if place == "previous" else None
    assert chain_command(ours if place == "setting" else "", previous, file, {}) is None


def test_a_settings_file_that_is_no_file(tmp_path):
    os.mkfifo(tmp_path / "pipe")
    for file in (tmp_path / "pipe", tmp_path, tmp_path / "none"):
        assert chain_command("", None, file, {}) is None


@pytest.mark.parametrize(
    ("command", "shown"),
    [
        ("printf 'two\\nlines\\n\\n'", "two\nlines"),
        ('read -r x; echo "got $x"', "got kite"),
        ('echo "$ORBERAD_LIMITS_CHAINED"', "1"),
        ("echo early; exec >&-; sleep 0.2", "early"),
        ("echo no; exit 4", None),
        ("echo wrong >&2", None),
        ("no-such-command-here", None),
        ("printf ' \\n'", None),
        ("kill -9 $$", None),
        ("printf '\\377'", "\ufffd"),
    ],
)
def test_what_a_chained_command_says(command, shown):
    assert run_chain(command, "kite", SHELL, timeout=20) == shown


def alive(pid: int) -> bool:
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
    except (FileNotFoundError, ProcessLookupError):
        return False
    return stat.rsplit(")", 1)[1].split()[0] != "Z"


def gone(pid: int) -> bool:
    until = time.monotonic() + 20
    while alive(pid) and time.monotonic() < until:
        time.sleep(0.05)
    return not alive(pid)


def test_a_command_that_hangs_is_stopped_with_its_children(tmp_path):
    note = tmp_path / "pid"
    command = f"sleep 300 & echo $! >{note}; echo begun; wait"
    assert run_chain(command, "", SHELL, timeout=0.5) is None
    assert gone(int(note.read_text()))


def test_a_child_that_left_the_group_cannot_hold_the_line(tmp_path):
    """It keeps the pipe open and no signal of ours reaches it."""
    note = tmp_path / "pid"
    hold = (
        "import os, time; os.setsid(); "
        f"open({str(note)!r}, 'a').write(str(os.getpid()) + chr(10)); time.sleep(300)"
    )
    command = shlex.join([sys.executable, "-c", hold]) + f" & while ! [ -s {note} ]; do :; done; "
    try:
        assert run_chain(command + "sleep 300", "", SHELL, timeout=5) is None
        first = note.read_text()
        note.write_text("")
        assert run_chain(f"echo done; {command}", "", SHELL, timeout=30) == "done"
        note.write_text(first + note.read_text())
    finally:
        for pid in note.read_text().split():
            os.kill(int(pid), signal.SIGKILL)


def test_a_command_that_prints_without_end_does_not_fill_the_memory():
    import resource

    before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    assert run_chain("yes kite", "", SHELL, timeout=1) is None
    assert resource.getrusage(resource.RUSAGE_SELF).ru_maxrss - before < 50_000  # KiB
    long = run_chain("yes kite | head -c 300000", "", SHELL, timeout=30)
    assert len(long) == 65536


def test_a_command_that_does_not_read_a_long_payload():
    assert run_chain("echo short", "x" * 1_000_000, SHELL, timeout=30) == "short"
    assert run_chain("wc -c", "x" * 1_000_000, SHELL, timeout=30).strip() == "1000000"


def test_a_recorder_that_is_stopped_stops_the_command_too(paths, tmp_path):
    """Claude Code ends a status line it no longer waits for."""
    note = tmp_path / "pid"
    chain_to(paths, f"echo $$ >{note}; sleep 300")
    command = recorder.command(with_home=True).split(" 2>/dev/null || ")[0]
    argv = ["/bin/sh", "-c", command.replace(sys.executable, f"exec {sys.executable}", 1)]
    with subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
        process.stdin.close()
        until = time.monotonic() + 30
        while not (note.exists() and note.read_text().strip()) and time.monotonic() < until:
            time.sleep(0.02)
        process.send_signal(signal.SIGTERM)
        process.wait(20)
    assert gone(int(note.read_text()))


@pytest.mark.parametrize("moment", ["before", "after"])
def test_a_recorder_that_is_stopped_while_the_command_starts(tmp_path, moment):
    note = tmp_path / "pid"
    code = f"""
import os, signal, subprocess, sys
sys.path[:0] = [{SRC!r}, {CORE!r}]
from orberad_limits.chain import run_chain
start = subprocess.Popen
def interrupted(*args, **options):
    if {moment!r} == "before":
        os.kill(os.getpid(), signal.SIGTERM)
    process = start(*args, **options)
    open({str(note)!r}, "w").write(str(process.pid))
    if {moment!r} == "after":
        os.kill(os.getpid(), signal.SIGTERM)
    return process
subprocess.Popen = interrupted
run_chain("sleep 300", "", os.environ, timeout=20)
print("went on")
"""
    argv = [sys.executable, "-P", "-c", code]
    done = subprocess.run(argv, capture_output=True, text=True, timeout=60, check=False)
    assert (done.returncode, done.stdout, done.stderr) == (0, "", "")
    assert gone(int(note.read_text()))


def test_the_handlers_are_ours_until_the_command_is_gone_and_are_put_back(tmp_path, monkeypatch):
    def handlers() -> list:
        return [signal.getsignal(number) for number in chain.ENDINGS]

    before, seen, end = handlers(), [], chain._end

    def watched(process: subprocess.Popen) -> None:
        seen.append(handlers())
        end(process)

    monkeypatch.setattr(chain, "_end", watched)
    assert run_chain("echo kite", "", SHELL, timeout=20) == "kite"
    assert (handlers(), seen) == (before, [])
    assert run_chain("sleep 300", "", SHELL, timeout=0.2) is None
    assert handlers() == before
    assert len(seen) == 1 and not set(map(id, seen[0])) & set(map(id, before))


def test_a_command_that_cannot_be_started(tmp_path):
    before = [signal.getsignal(number) for number in chain.ENDINGS]
    assert run_chain("echo kite", "", {**SHELL, "PATH": str(tmp_path)}) is None  # no `sh` there
    assert run_chain("echo \0", "", SHELL) is None
    assert [signal.getsignal(number) for number in chain.ENDINGS] == before


def test_the_configured_command_is_shown_and_the_numbers_are_kept(paths, show):
    chain_to(paths, "echo my own")
    assert show(status()) == "my own"
    assert read(paths, "claude")
    chain_to(paths, "exit 1")
    assert show(status()).startswith("kite · Tern")


# ---- the command in Claude Code's settings


def test_without_a_home_no_status_line_is_looked_for(paths, monkeypatch):
    """The account's own home is never asked for: what is found there would be run. In this process,
    where nothing can be started by mistake."""

    def never(*_: object) -> None:
        raise AssertionError("a command was started")

    monkeypatch.setattr(Path, "home", never)
    monkeypatch.setattr(chain, "run_chain", never)
    line = recorder.statusline(json.dumps(status()), paths=paths, env={}, now=NOW)
    assert line.startswith("kite · Tern · 5h 23%")
    for text in ("", "~/s.json", "~someone/s.json"):
        assert claude_settings_path(Settings(claude_settings=text), {}) is None


def test_without_any_home_the_recorder_reads_and_runs_nothing(monkeypatch, capsysbinary):
    """The core would take the account's own home, and its config may name a command."""

    def never(*_: object, **__: object) -> None:
        raise AssertionError("a home was looked for, or a command started")

    for name in ("HOME", "ORBERAD_HOME"):
        monkeypatch.delenv(name)
    monkeypatch.setattr(Path, "home", never)
    monkeypatch.setattr(Paths, "from_env", never)
    monkeypatch.setattr(chain, "run_chain", never)
    raw = json.dumps(status()).encode()
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(raw)))
    assert recorder.main() == 0
    assert capsysbinary.readouterr().out.decode().startswith("kite · Tern · 5h ")


def test_the_command_in_a_bare_environment(paths):
    command = recorder.command(with_home=True)
    done = as_claude_does(command, {"HOME": os.environ["HOME"]})
    assert (done.returncode, done.stderr) == (0, "")
    assert done.stdout.startswith("kite · Tern · 5h 23%")
    assert read(paths, "claude")["five_hour"]["used_percentage"] == 23.0


@pytest.mark.parametrize("chain", ["exit 7", "yes kite", "sleep 300", "true"])
def test_the_command_with_a_chain_that_is_no_use(paths, chain):
    chain_to(paths, chain)
    done = as_claude_does(recorder.command(with_home=True), SHELL)
    assert (done.returncode, done.stderr) == (0, "")
    assert done.stdout.startswith("kite · Tern · 5h 23%") and done.stdout.count("\n") == 1


def test_a_chain_of_recorders_ends(paths, tmp_path):
    """The person's line is another recorder, whose own chain leads back to ours."""
    other, calls = tmp_path / "other", tmp_path / "calls"
    ours = recorder.command(with_home=True)
    other.write_text(f"#!/bin/sh\necho x >>{calls}\n{ours}\n")
    other.chmod(0o755)
    chain_to(paths, str(other))
    done = as_claude_does(ours, SHELL)
    assert done.returncode == 0 and done.stdout.startswith("kite · Tern")
    assert calls.read_text() == "x\n"


def test_the_chained_command_has_the_persons_environment(paths):
    chain_to(paths, 'echo "$PYTHONPATH $KITE"')
    env = {**SHELL, "PYTHONPATH": "/srv/lib", "KITE": "up"}
    assert as_claude_does(recorder.command(with_home=True), env).stdout == "/srv/lib up\n"


def test_when_the_plugin_is_gone(tmp_path):
    command = recorder.command(with_home=True).replace(SRC, str(tmp_path / "gone"))
    bare = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path)}
    done = as_claude_does(command, bare)
    assert (done.returncode, done.stdout, done.stderr) == (0, "~\n", "")
    # an `orberad` that still has the plugin takes over, in the same home
    program = tmp_path / "bin" / "orberad"
    program.parent.mkdir()
    program.write_text('#!/bin/sh\necho "$ORBERAD_HOME $*"\n')
    program.chmod(0o755)
    done = as_claude_does(command, {**bare, "PATH": f"{program.parent}:/usr/bin:/bin"})
    assert done.stdout == f"{os.environ['ORBERAD_HOME']} limits statusline record\n"


def test_the_command_from_an_archive(tmp_path):
    archive = tmp_path / "a b.pyz"  # a path with a blank in it
    with zipfile.ZipFile(archive, "w") as pack:
        for file in (TREE / "src" / "orberad_limits").glob("*.py"):
            pack.write(file, f"orberad_limits/{file.name}")
    code = f"import sys; sys.path[:0] = [{str(archive)!r}, {CORE!r}]; "
    code += "from orberad_limits.statusline import command; print(command(with_home=True))"
    made = subprocess.run(
        [sys.executable, "-P", "-c", code], capture_output=True, text=True, check=False
    )
    assert str(archive) in made.stdout and SRC not in made.stdout, made.stderr
    assert as_claude_does(made.stdout, SHELL).stdout.startswith("kite · Tern · 5h 23%")


def test_the_recorder_loads_little():
    """How fast it starts is seen by what it imports, not by a clock."""
    code = (
        f"import sys; sys.path[:0] = [{SRC!r}, {CORE!r}]\n"
        "from orberad_limits.statusline import main\nmain()\nprint(*sys.modules)\n"
    )
    done = subprocess.run(
        [sys.executable, "-P", "-c", code], input="{", capture_output=True, text=True, check=True
    )
    first, modules = done.stdout.splitlines()
    assert first == "~"
    assert not set(modules.split()) & {
        "argparse",
        "asyncio",
        "starlette",
        "urllib.request",
        "orberad.kernel.boot",
        "orberad.agents",
    }
