"""Usage per agent: kept, joined, aggregated."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from agentctl_core.kernel.errors import Refused

from actl_limits import usage
from actl_limits.files import read, store
from conftest import DAY, HOUR, NOW


@pytest.mark.parametrize(
    ("text", "seconds"), [("45m", 2700), ("36h", 129_600), (" 2W ", 1_209_600), ("500", 500)]
)
def test_since(text, seconds):
    assert usage.parse_since(text, NOW) == NOW - seconds


@pytest.mark.parametrize("text", ["", "d", "yesterday", "-3h", "inf", "nanw", "4y"])
def test_since_that_is_no_time(text):
    with pytest.raises(ValueError, match="bad --since"):
        usage.parse_since(text, NOW)


@pytest.fixture
def agents(monkeypatch) -> list:
    """The records of this machine; add to it with `agent`."""
    found: list = []
    monkeypatch.setattr(usage.agents, "list_agents", lambda **_: list(found))
    return found


def agent(key: str, *, at: float = NOW, turns: int = 3, **more) -> SimpleNamespace:
    said = datetime.fromtimestamp(at, UTC).isoformat()
    fields = {"name": f"{key}-name", "kind": "claude", "project": "kite", "parent": None}
    fields |= {"session_id": None, "transcript_path": None, "started_at": said}
    fields |= {
        "last_event_at": said,
        "usage": SimpleNamespace(working_s=turns * 100.0, turns=turns),
    }
    return SimpleNamespace(host="box1", key=key, **{**fields, **more})


def transcript(path, *tokens_out: int) -> str:
    rows = [{"message": {"usage": {"output_tokens": n}}} for n in tokens_out]
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))
    return str(path)


def test_what_an_agent_used_outlives_its_record(paths, agents, tmp_path):
    store(paths, "cost").write({"sessions": {"kite-7": {"cost_usd": 0.85, "lines_added": 31}}})
    log = transcript(tmp_path / "log", 640, 1100)
    agents.append(agent("tern", session_id="kite-7", transcript_path=log))
    agents.append(agent("helper", parent="tern"))
    usage.refresh(paths, NOW)
    agents.clear()
    [item] = usage.local_items(paths, NOW - HOUR, NOW + 2 * DAY, keep_days=3)
    assert item == {
        "host": "box1",
        "key": "tern",
        "name": "tern-name",
        "kind": "claude",
        "project": "kite",
        "last_event_at": NOW,
        "usage": {
            "working_s": 300.0,
            "turns": 3,
            "cost_usd": 0.85,
            "lines_added": 31,
            "tokens_in": 0,
            "tokens_out": 1740,
            "cache_read": 0,
            "cache_write": 0,
        },
    }
    assert usage.local_items(paths, NOW + 1, NOW + 2 * DAY) == []
    usage.refresh(paths, NOW + 4 * DAY, keep_days=3)
    assert read(paths, "usage") == {"items": {}}


def test_a_transcript_is_read_every_five_minutes(paths, agents, tmp_path):
    log = tmp_path / "log"
    agents.append(agent("tern", transcript_path=transcript(log, 90)))

    def tokens(at: float) -> int:
        return usage.local_items(paths, 0, at)[0]["usage"]["tokens_out"]

    assert tokens(NOW) == 90
    transcript(log, 90, 15)
    assert tokens(NOW + 299) == 90
    assert tokens(NOW + 300) == 105


def test_one_record_that_cannot_be_read_does_not_hide_the_others(paths, agents):
    agents += [agent("odd", usage=None), agent("tern")]
    assert [i["key"] for i in usage.local_items(paths, 0, NOW)] == ["tern"]


def item(host: str, key: str, project: str, kind: str = "claude", **numbers) -> dict:
    return {"host": host, "key": key, "project": project, "kind": kind, "usage": numbers}


MADE = [
    item("box1", "k1", "reef", cost_usd=0.25, tokens_out=300, turns=4),
    item("box1", "k2", "dune", "codex", tokens_out=900, working_s=50),
    item("box2", "k1", "reef", cost_usd=2.5, tokens_out=70, turns=1) | {"name": "calm-tern"},
]


@pytest.mark.parametrize(
    ("by", "want"),
    [
        ("project", [("reef", 2, 2.75, 370), ("dune", 1, None, 900)]),
        ("kind", [("claude", 2, 2.75, 370), ("codex", 1, None, 900)]),
        ("host", [("box2", 1, 2.5, 70), ("box1", 2, 0.25, 1200)]),
        ("group", [("Ungrouped", 2, 2.5, 970), ("Birds", 1, 0.25, 300)]),
    ],
)
def test_rows_are_summed_and_the_dearest_is_first(by, want):
    rows, total = usage.aggregate(MADE, by, {"box1/k1": "Birds"})
    assert [(r["group"], r["agents"], r["cost_usd"], r["tokens_out"]) for r in rows] == want
    assert (total["agents"], total["cost_usd"], total["turns"]) == (3, 2.75, 5)


def test_rows_of_agents():
    rows, _ = usage.aggregate(MADE)
    assert [r["ref"] for r in rows] == ["box2/k1", "box1/k1", "box1/k2"]  # one key, two machines
    assert rows[0]["group"] == "calm-tern" and rows[1]["group"] == rows[1]["sid"]


def test_no_cost_at_all_is_not_a_cost_of_zero():
    assert usage.aggregate(MADE[1:2])[1]["cost_usd"] is None
    assert usage.aggregate([])[1]["agents"] == 0


def test_a_report_for_a_viewer_names_no_agent():
    rows, total = usage.aggregate(MADE)
    found = usage.anonymous({"rows": rows, "total": total})
    assert [r["group"] for r in found["rows"]] == [r["sid"] for r in rows]
    assert "calm-tern" not in str(found) and "k1" not in str(found)
    by_kind = {"rows": usage.aggregate(MADE, "kind")[0]}
    assert usage.anonymous(by_kind) == by_kind


@pytest.fixture
def others(monkeypatch) -> dict:
    from agentctl_core.hosts import inventory, node

    answers: dict = {}

    def call(name: str, op: str, payload: dict, _timeout: float) -> dict:
        assert (op, set(payload)) == ("limits.usage", {"since"})
        if isinstance(answers[name], str):
            raise Refused(answers[name], f"{name} said something")
        return {"items": answers[name]}

    def hosts() -> list:
        return [SimpleNamespace(name=n, local=False, mode="node", error=None) for n in answers]

    monkeypatch.setattr(inventory, "hosts", hosts)
    monkeypatch.setattr(node, "call", call)
    return answers


def test_a_report_of_every_machine(paths, agents, others):
    agents.append(agent("tern"))
    others |= {"box2": [item("box2", "k9", "reef")], "box3": "unsupported", "box4": "host_down"}

    def report(local: bool) -> dict:
        return usage.report(paths, since=NOW - DAY, by="host", local=local, now=NOW)

    assert {r["group"] for r in report(False)["rows"]} == {"box1", "box2"}
    assert report(False)["hosts_down"] == ["box4"]  # box3 has no plugin
    assert [r["group"] for r in report(True)["rows"]] == ["box1"]
    assert report(True)["hosts_down"] == []


def test_a_machine_cannot_break_the_table_or_speak_for_another(paths, agents, others):
    odd = [None, 5, {}, {"key": "k", "usage": 1}, {"key": ["k"], "usage": {}}]
    lies = item("box1", "k9", "p" * 5000, tokens_out="many", turns=True, cost_usd=float("nan"))
    others["box2"] = [*odd, lies | {"name": {"a": 1}, "cwd": "/srv/demo"}]
    for by in usage.BY:
        [row] = usage.report(paths, since=0, by=by, local=False, now=NOW)["rows"]
        assert (row["tokens_out"], row["turns"], row["cost_usd"]) == (0, 0, 0)
        assert len(row["group"]) <= 200 and "/srv" not in json.dumps(row)
    [row] = usage.report(paths, since=0, by="agent", local=False, now=NOW)["rows"]
    assert row["ref"] == "box2/k9" and row["name"] is None
