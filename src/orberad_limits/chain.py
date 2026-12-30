"""The person's own status line: which command it is, and running it."""

from __future__ import annotations

import contextlib
import json
import os
import selectors
import signal
import stat
import subprocess
import time
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path

OURS = "orberad_limits.statusline"
CHAINED = "ORBERAD_LIMITS_CHAINED"
OUTPUT_MAX = 65536
SETTINGS_MAX = 4 * 1024 * 1024
ENDINGS = (signal.SIGTERM, signal.SIGHUP, signal.SIGINT)


def command_of(value: object) -> str | None:
    """The command of a `statusLine` object, or None."""
    command = value.get("command") if isinstance(value, dict) else None
    return command if isinstance(command, str) and command.strip() else None


def _text(path: Path) -> str:
    """A settings file's text. Only of a regular file: a project may hold anything under that name,
    and a pipe there would keep an agent from starting."""
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
    with os.fdopen(fd, "rb") as handle:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError("not a regular file")
        return handle.read(SETTINGS_MAX).decode("utf-8-sig")


def statusline_of(settings_file: Path) -> str | None:
    """The command of the statusLine of a Claude settings file, or None."""
    try:
        data = json.loads(_text(settings_file))
    except (OSError, ValueError, RecursionError):
        return None
    return command_of(data.get("statusLine")) if isinstance(data, dict) else None


def chain_command(
    chain_setting: str, previous: dict | None, claude_file: Path | None, env: Mapping[str, str]
) -> str | None:
    """The command whose output is the status line, or None. Inside a chain there is none: a
    status line that runs us again (also through another recorder) does not loop."""
    if env.get(CHAINED):
        return None
    if chain_setting.strip():
        command: str | None = chain_setting
    else:
        command = command_of(previous) or (statusline_of(claude_file) if claude_file else None)
    return command if command and OURS not in command else None


def _end(process: subprocess.Popen) -> None:
    """Stop the command with its children."""
    with contextlib.suppress(OSError):
        os.killpg(process.pid, signal.SIGKILL)


@contextlib.contextmanager
def _ends_with_us(started: list[subprocess.Popen]) -> Iterator[Callable[[], None]]:
    """Claude Code stops a recorder it no longer waits for: the command must not outlive it. Entered
    before the command starts; the function given back is called right after, for a signal that
    came in between."""
    stopped = False

    def stop(*_: object) -> None:
        nonlocal stopped
        stopped = True
        check()

    def check() -> None:
        if stopped and started:
            _end(started[0])
            os._exit(0)

    before = {}
    with contextlib.suppress(ValueError):  # not the main thread: nothing to do there
        for number in ENDINGS:
            before[number] = signal.signal(number, stop)
    try:
        yield check
    finally:
        for number, handler in before.items():
            signal.signal(number, handler)


def _talk(process: subprocess.Popen, data: bytes, until: float) -> bytes | None:
    """Give `data` to the command and take its output, cut to OUTPUT_MAX; None when it is late. Its
    own end counts, not that of the pipe: something it left in the background may hold that."""
    out, sent = bytearray(), 0
    with selectors.DefaultSelector() as ready:
        for stream, event in (
            (process.stdin, selectors.EVENT_WRITE),
            (process.stdout, selectors.EVENT_READ),
        ):
            os.set_blocking(stream.fileno(), False)
            ready.register(stream, event)
        reading = True
        while reading:
            ended = process.poll() is not None
            left = until - time.monotonic()
            if left <= 0:
                return None
            found = ready.select(0 if ended else min(left, 0.05))
            if ended and not any(key.fileobj is process.stdout for key, _ in found):
                break
            for key, _ in found:
                if key.fileobj is process.stdout:
                    part = process.stdout.read(65536)
                    reading = part != b""
                    out += (part or b"")[: OUTPUT_MAX - len(out)]
                    continue
                try:
                    sent += os.write(key.fd, data[sent : sent + 65536])
                except BlockingIOError:
                    continue
                except OSError:  # it does not read its input
                    sent = len(data)
                if sent >= len(data):
                    ready.unregister(process.stdin)
                    process.stdin.close()
    try:
        process.wait(max(0.0, until - time.monotonic()))
    except subprocess.TimeoutExpired:
        return None
    return bytes(out)


def run_chain(command: str, raw: str, env: Mapping[str, str], timeout: float = 3.0) -> str | None:
    """The output of the person's command, or None when it failed, was silent or was slow. It has a
    process group of its own, to be stopped whole, and keeps the terminal, whose size it may ask."""
    until = time.monotonic() + timeout
    started: list[subprocess.Popen] = []
    out = None
    try:
        with _ends_with_us(started) as check:
            try:
                process = subprocess.Popen(  # noqa: S603 - the person's own configured command
                    ["sh", "-c", command],  # noqa: S607
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    env={**env, CHAINED: "1"},
                    process_group=0,
                    bufsize=0,
                )
                started.append(process)
                check()
                out = _talk(process, raw.encode("utf-8", "replace"), until)
            finally:  # while the handlers are still ours: a signal now must not leave it running
                if started and out is None:
                    _end(started[0])
                    started[0].wait()
    except (OSError, ValueError):
        if not started:
            return None
        raise
    finally:
        for process in started:
            for stream in (process.stdin, process.stdout):
                with contextlib.suppress(OSError):
                    stream.close()
    text = (out or b"").decode("utf-8", "replace")
    if process.returncode != 0 or not text.strip():
        return None
    return text.rstrip("\n")
