"""The settings of [plugins.limits]: flat keys, neutral defaults.

What names a command, file, directory, address or key can only be changed in the config file
(`x-file-only`); the web page shows it and refuses to write it.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

from agentctl_core.kernel import log

OPENCODE_URL = "https://opencode.ai/inference/go/v1/usage"


@dataclass(frozen=True)
class Settings:
    statusline_inject: bool = True
    statusline_chain: str = ""
    claude_settings: str = ""
    codex_home: str = ""
    stale_s: float = 1800.0
    warn_at: float = 90.0
    fleet: bool = True
    fleet_poll_s: float = 60.0
    usage_keep_days: float = 90.0
    opencode_enabled: bool = False
    opencode_url: str = OPENCODE_URL
    opencode_key_file: str = ""
    opencode_key_env: str = ""
    opencode_ttl_s: float = 120.0


DEFAULTS = Settings()
FILE_ONLY = frozenset(
    {
        "statusline_chain",
        "claude_settings",
        "codex_home",
        "opencode_enabled",
        "opencode_url",
        "opencode_key_file",
        "opencode_key_env",
    }
)
TITLES = {
    "statusline_inject": "Add the usage recorder to Claude Code agents that actl starts",
    "statusline_chain": "Command whose output is the status line (empty: your own)",
    "claude_settings": "Claude Code user settings file (empty: the usual one)",
    "codex_home": "Codex home directory (empty: the usual one)",
    "stale_s": "Seconds after which numbers count as old",
    "warn_at": "Percent from which the chat warns and the gauge turns red",
    "fleet": "Ask your other machines too",
    "fleet_poll_s": "Seconds between asking the other machines",
    "usage_keep_days": "Days the usage of an agent is kept",
    "opencode_enabled": "Ask the opencode usage endpoint",
    "opencode_url": "opencode usage endpoint",
    "opencode_key_file": "File that holds the opencode key",
    "opencode_key_env": "Environment variable that holds the opencode key",
    "opencode_ttl_s": "Seconds between asking the opencode endpoint",
}
BOUNDS = {
    "stale_s": (60, 86400),
    "warn_at": (1, 100),
    "fleet_poll_s": (10, 86400),
    "usage_keep_days": (1, 3650),
    "opencode_ttl_s": (30, 86400),
}
_TYPES = {bool: "boolean", float: "number", str: "string"}


def _schema() -> dict[str, Any]:
    properties: dict[str, Any] = {}
    for f in fields(Settings):
        default = getattr(DEFAULTS, f.name)
        rule: dict[str, Any] = {
            "type": _TYPES[type(default)],
            "default": default,
            "title": TITLES[f.name],
        }
        if f.name in BOUNDS:
            rule["minimum"], rule["maximum"] = BOUNDS[f.name]
        if f.name in FILE_ONLY:
            rule["x-file-only"] = True
        properties[f.name] = rule
    return {"type": "object", "properties": properties, "additionalProperties": False}


SCHEMA = _schema()
_complained: set[str] = set()


def read(view: Mapping[str, Any]) -> Settings:
    """The settings of a section; a value of the wrong type or out of bounds is the default."""
    found: dict[str, Any] = {}
    for f in fields(Settings):
        value = view.get(f.name)
        if value is None:
            continue
        default = getattr(DEFAULTS, f.name)
        wanted = (int, float) if isinstance(default, float) else type(default)
        ok = isinstance(value, wanted) and (isinstance(default, bool) or type(value) is not bool)
        if ok and f.name in BOUNDS:
            low, high = BOUNDS[f.name]
            ok = low <= value <= high
        if ok:
            found[f.name] = float(value) if isinstance(default, float) else value
        elif f.name not in _complained:
            _complained.add(f.name)
            log.get("limits").warning("setting %s is not usable; the default is used", f.name)
    return Settings(**found)


def from_config(config: Any) -> Settings:
    """From a loaded core config (the recorder and other processes that boot nothing)."""
    return read(config.section("plugins.limits"))


def in_home(text: str, env: Mapping[str, str]) -> Path | None:
    """A path that may start with `~/`. The home is the one `env` names: without HOME there is none.
    The account's own home is never looked up, since what is found there may be run."""
    if not text.startswith("~"):
        return Path(text)
    home = env.get("HOME")
    return Path(home + text[1:]) if home and text[1:2] in ("", "/") else None


def claude_settings_path(s: Settings, env: Mapping[str, str]) -> Path | None:
    """Claude Code's settings file of the person, or None when `env` does not say where it is."""
    if s.claude_settings:
        return in_home(s.claude_settings, env)
    base = env.get("CLAUDE_CONFIG_DIR")
    return Path(base) / "settings.json" if base else in_home("~/.claude/settings.json", env)
