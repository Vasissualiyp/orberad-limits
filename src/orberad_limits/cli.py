"""`orberad limits [--local] [--json]`, `orberad limits usage`, `orberad limits statusline ...`."""

from __future__ import annotations

import argparse
import os
import sys
from typing import Any, TextIO

from orberad.agents.rails import cli_actor
from orberad.cli.output import clean, emit_json
from orberad.kernel.errors import Refused

from . import install, usage_cli
from .files import store
from .fleet import gather
from .settings import claude_settings_path
from .statusline import command as recorder_command
from .statusline import main as record
from .text import summary_line
from .windows import Windows, refresh_local

NO_RECORDER = " (run: orberad limits statusline install)"
NO_KEY = "no key (set opencode_key_file or opencode_key_env in [plugins.limits])"


class Command:
    @staticmethod
    def configure(parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--local", action="store_true", help="this machine only")
        sub = parser.add_subparsers(dest="action", metavar="SUB")
        usage_cli.configure(sub)
        text = "the recorder of Claude Code's usage windows"
        line = sub.add_parser("statusline", help=text, description=text)
        inner = line.add_subparsers(dest="statusline_action", metavar="ACTION", required=True)
        for name, help_text in (
            ("install", "write the recorder into your Claude Code user settings"),
            ("uninstall", "put your own status line back"),
            ("status", "whether the recorder is in place"),
            ("record", "read a status line payload on stdin (Claude Code runs this)"),
        ):
            action = inner.add_parser(name, help=help_text, description=help_text)
            if name in ("install", "uninstall"):
                action.add_argument("--yes", action="store_true", help="do not ask")

    @staticmethod
    def run(args: argparse.Namespace, out: TextIO) -> int:
        if args.action == "usage":
            return usage_cli.run(args, out)
        if args.action == "statusline":
            if args.statusline_action == "record":
                return record()
            service = args.booted.services.require("limits.windows", ">=1,<2")
            if args.statusline_action == "status":
                return _status(args, out, service)
            return _change(args, out, service)
        return _show(args, out, args.booted.services.require("limits.windows", ">=1,<2"))


def _show(args: argparse.Namespace, out: TextIO, service: Windows) -> int:
    paths, s = service.paths, service.settings
    now = service.clock.now()
    refresh_local(paths, s, service.env, now)
    if not args.local and s.fleet:
        gather(paths, s, now)
    if args.json:
        emit_json(out, service.snapshot(local=args.local))
        return 0
    limits = service.limits(local=args.local)
    installed = install.status(paths, s, service.env, now)["installed"]
    for kind in ("claude", "codex", "opencode"):
        data = limits.get(kind)
        if kind == "opencode" and not data and not s.opencode_enabled:
            continue
        line = summary_line(kind, data, now, service.host)
        if not data and kind == "claude" and not installed:
            line += NO_RECORDER
        if not data and kind == "opencode":
            from .opencode import opencode_key

            if not opencode_key(s, service.env):
                line = f"{kind:<9} {NO_KEY}"
        print(clean(line), file=out)
    return 0


def _status(args: argparse.Namespace, out: TextIO, service: Windows) -> int:
    found = install.status(service.paths, service.settings, service.env, service.clock.now())
    if args.json:
        emit_json(out, found)
        return 0
    if found["installed"]:
        own = f" (keeps your own: {found['previous']})" if found["previous"] else ""
        print(clean(f"recorder: installed in {found['file']}{own}"), file=out)
    else:
        print(clean(f"recorder: not installed in {found['file']}"), file=out)
    inject = "on" if found["inject"] else "off (statusline_inject)"
    print(f"agents started by orberad: {inject}", file=out)
    age = found["last_data_age_s"]
    word = "none yet" if age is None else f"{int(age // 60)} min ago"
    print(f"last Claude data: {word}", file=out)
    return 0


def _change(args: argparse.Namespace, out: TextIO, service: Windows) -> int:
    mode = args.statusline_action
    if cli_actor().agent:
        raise Refused(
            "inside_agent", f"a person runs `orberad limits statusline {mode}`, not an agent"
        )
    path = claude_settings_path(service.settings, os.environ)
    if path is None:
        raise Refused("bad_request", "HOME is not set, so Claude's settings file is not known")
    st = store(service.paths, "statusline")
    cmd = recorder_command(with_home=True)
    found = install.plan(path, mode=mode, cmd=cmd, store=st)
    say: Any = sys.stderr if args.json else out
    if found["changed"]:
        print(clean(f"Claude settings: {path}"), file=say)
        for line in found["diff"]:
            print(clean(line), file=say)
        if mode == "install" and found["previous"] is not None:
            print("Your own status line is kept and still shown: orberad runs it.", file=say)
        if not args.yes and found["writable"]:
            if not sys.stdin.isatty():
                raise Refused("confirm_required", "add --yes to write this without a terminal")
            print("Write this? [y/N] ", end="", file=say, flush=True)
            if sys.stdin.readline().strip().lower() not in ("y", "yes"):
                print("Nothing changed.", file=say)
                return 0
    install.apply(found, store=st, now=service.clock.now())
    if args.json:
        emit_json(out, {"file": str(path), "changed": found["changed"]})
    else:
        print("Written." if found["changed"] else "Nothing to change.", file=out)
    return 0
