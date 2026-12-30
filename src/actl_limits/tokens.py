"""Token totals from the transcripts the harnesses write."""

from __future__ import annotations

import contextlib
import json
import stat
from pathlib import Path

FIELDS = ("tokens_in", "tokens_out", "cache_read", "cache_write")
SOURCES = (
    "input_tokens",
    "output_tokens",
    "cache_read_input_tokens",
    "cache_creation_input_tokens",
)
TAIL = 262144


def sum_transcript(path: Path, state: dict) -> tuple[dict | None, dict]:
    """Claude transcript token totals, incrementally: a byte offset is kept; a partial last line
    waits for its newline; a file smaller than the offset (rotation) restarts from zero.
    `state` is what the last call returned; returns (totals, new state)."""
    path = Path(path)
    totals = dict(state.get("totals") or {f: 0 for f in FIELDS})
    offset = int(state.get("offset") or 0)
    if state.get("path") != str(path):
        totals, offset = {f: 0 for f in FIELDS}, 0
    try:
        size = _size(path)
        if size < offset:
            totals, offset = {f: 0 for f in FIELDS}, 0
        with path.open("rb") as f:
            f.seek(offset)
            for raw in f:  # line by line: a transcript can be larger than the memory
                if not raw.endswith(b"\n"):
                    break
                offset += len(raw)
                _add(totals, raw)
    except OSError:
        return (totals if offset else None), state
    return totals, {**state, "path": str(path), "offset": offset, "totals": totals}


def _size(path: Path) -> int:
    """The size of a regular file. The path is what an agent reported: a pipe or a device under it
    would never end."""
    info = path.stat()
    if not stat.S_ISREG(info.st_mode):
        raise OSError("not a regular file")
    return info.st_size


def _add(totals: dict, raw: bytes) -> None:
    if b'"usage"' not in raw:
        return
    try:
        u = (json.loads(raw).get("message") or {}).get("usage") or {}
    except (ValueError, AttributeError, RecursionError):
        return
    for field, src in zip(FIELDS, SOURCES, strict=True):
        with contextlib.suppress(TypeError, ValueError, AttributeError, OverflowError):
            totals[field] += int(u.get(src) or 0)


def codex_tokens(path: Path | str) -> dict | None:
    """The last token_count event's running total in a Codex rollout."""
    try:
        _size(Path(path))
        with open(path, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - TAIL))
            text = f.read().decode(errors="replace")
    except OSError:
        return None
    for line in reversed(text.splitlines()):
        if "token_count" not in line:
            continue
        try:
            row = json.loads(line)
            t = ((row.get("payload") or row).get("info") or {}).get("total_token_usage")
        except (ValueError, AttributeError, RecursionError):
            continue
        if isinstance(t, dict):
            return {
                "tokens_in": _int(t.get("input_tokens")),
                "tokens_out": _int(t.get("output_tokens")),
                "cache_read": _int(t.get("cached_input_tokens")),
                "cache_write": None,
            }
    return None


def _int(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None
