"""Token totals from transcripts."""

from __future__ import annotations

import json
import os

from orberad_limits.tokens import FIELDS, SOURCES, codex_tokens, sum_transcript


def reply(*numbers: int) -> str:
    """A transcript line with (input, output, cache read, cache write) tokens."""
    usage = dict(zip(SOURCES, numbers, strict=False))
    return json.dumps({"message": {"role": "assistant", "usage": usage}}) + "\n"


def totals(*numbers: int) -> dict:
    return dict(zip(FIELDS, numbers, strict=True))


def test_only_what_was_added_is_read(tmp_path):
    log = tmp_path / "log"
    log.write_text(reply(20, 300, 4000, 50) + '{"summary": "usage"}\n')
    found, state = sum_transcript(log, {})
    assert found == totals(20, 300, 4000, 50) and state["offset"] == log.stat().st_size
    # what was read already is not read again, even when it changed
    log.write_text(log.read_text().replace("300", "999") + reply(1, 2, 3, 4))
    found, _ = sum_transcript(log, state)
    assert found == totals(21, 302, 4003, 54)


def test_a_line_that_is_being_written_waits(tmp_path):
    log, line = tmp_path / "log", reply(6, 70)
    log.write_text(line + line[:25])
    found, state = sum_transcript(log, {})
    assert found["tokens_out"] == 70
    log.write_text(line + line)
    assert sum_transcript(log, state)[0]["tokens_out"] == 140


def test_a_replaced_transcript_starts_at_zero(tmp_path):
    log = tmp_path / "log"
    log.write_text(reply(0, 800) + reply(0, 25))
    _, state = sum_transcript(log, {})
    log.write_text(reply(0, 33))
    assert sum_transcript(log, state)[0]["tokens_out"] == 33
    moved = log.rename(tmp_path / "moved")
    moved.write_text(reply(0, 12) * 40)
    assert sum_transcript(moved, state)[0]["tokens_out"] == 480


def test_odd_lines_count_nothing(tmp_path):
    log = tmp_path / "log"
    odd = ['{"usage"', '{"message": "usage", "usage": 1}', '{"message": {"usage": [2]}}']
    odd += ['{"message": {"usage": {"output_tokens": "many", "input_tokens": 1e999}}}']
    log.write_text("\n".join(odd) + "\n" + reply(0, 8))
    assert sum_transcript(log, {})[0] == totals(0, 8, 0, 0)


def test_codex_says_its_running_total(tmp_path):
    def total(sent: int, got: int) -> str:
        usage = {"input_tokens": sent, "output_tokens": got, "cached_input_tokens": sent // 2}
        payload = {"type": "token_count", "info": {"total_token_usage": usage}}
        return json.dumps({"payload": payload})

    log = tmp_path / "rollout"
    log.write_text("\n".join([total(100, 30), total(240, 65), '{"type": "token_count"', ""]))
    assert codex_tokens(log) == {
        "tokens_in": 240,
        "tokens_out": 65,
        "cache_read": 120,
        "cache_write": None,
    }


def test_a_path_that_is_no_regular_file_is_not_read(tmp_path):
    """An agent says where its transcript is: a pipe or a device there must not hang the reader."""
    os.mkfifo(tmp_path / "pipe")
    for path in (tmp_path / "pipe", tmp_path / "none", tmp_path, "/dev/zero"):
        assert sum_transcript(path, {}) == (None, {})
        assert codex_tokens(path) is None
