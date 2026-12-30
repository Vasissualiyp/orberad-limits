"""Cost and throughput per agent: tokens from transcripts, history of gone agents, aggregation.

Standard library and the core's kernel, model and agents only: the node entry runs it."""

from __future__ import annotations

import math
import threading
from collections.abc import Mapping
from datetime import datetime
from typing import Any

from agentctl_core import agents
from agentctl_core.kernel import log
from agentctl_core.kernel.paths import Paths
from agentctl_core.model import ids

from .files import read, store
from .tokens import FIELDS, codex_tokens, sum_transcript

REFRESH_S = 300
SUMS = (*FIELDS, "cost_usd", "working_s", "turns", "lines_added", "lines_removed")
BY = ("agent", "project", "host", "kind", "group")
ITEMS_MAX = 2000
DAY = 86400
TEXTS = ("key", "name", "kind", "project")


def parse_since(text: str, now: float) -> float:
    text = str(text).strip().lower()
    units = {"m": 60, "h": 3600, "d": 86400, "w": 604800}
    try:
        secs = float(text[:-1]) * units[text[-1]] if text[-1] in units else float(text)
        if not math.isfinite(secs) or secs < 0:
            raise ValueError
    except (ValueError, IndexError, KeyError):
        raise ValueError(f"bad --since: {text!r}") from None
    return now - secs


def _epoch(text: str) -> float:
    try:
        return datetime.fromisoformat(str(text).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def _name(rec: Any) -> str | None:
    if rec.name:
        return rec.name
    try:
        from agentctl_core.agents import names

        return names.display(rec)[0]
    except Exception:
        return None


def _tokens(item: dict, rec: Any, now: float) -> None:
    """Fold transcript tokens into the item, at most once per record per 5 minutes."""
    if not rec.transcript_path or rec.kind not in {"claude", "codex"}:
        return
    scan = item.get("_scan") or {}
    if now - float(scan.get("checked") or 0) < REFRESH_S:
        return
    if rec.kind == "claude":
        found, scan = sum_transcript(rec.transcript_path, scan)
    else:
        found = codex_tokens(rec.transcript_path)
    item["_scan"] = {**scan, "checked": now}
    for name, value in (found or {}).items():
        if value is not None:
            item["usage"][name] = value


def _item(old: dict, rec: Any, cost: Mapping[str, dict], now: float) -> dict:
    item = {
        **old,
        "host": rec.host,
        "key": rec.key,
        "name": _name(rec),
        "kind": rec.kind,
        "project": rec.project,
        "session_id": rec.session_id,  # joins the cost; never leaves this file
        "last_event_at": _epoch(rec.last_event_at or rec.started_at),
        "usage": dict(old.get("usage") or {}),
    }
    if old.get("session_id") != rec.session_id:
        item.pop("_scan", None)
    item["usage"].update(working_s=rec.usage.working_s, turns=rec.usage.turns)
    session = cost.get(rec.session_id or "") if rec.kind == "claude" else None
    for name in ("cost_usd", "lines_added", "lines_removed"):
        if session and session.get(name) is not None:
            item["usage"][name] = session[name]
    _tokens(item, rec, now)
    return item


def refresh(paths: Paths, now: float, keep_days: float = 90.0) -> None:
    """Copy what the records, the cost file and the transcripts say into usage.json. An item stays
    after its record is gone, until it is `keep_days` old."""
    cost = (read(paths, "cost") or {}).get("sessions") or {}
    records = [r for r in agents.list_agents(include_dead=True) if not r.parent]

    def change(data: dict) -> dict:
        items = data.get("items") or {}
        for rec in records:
            ref = ids.ref(rec.host, rec.key)
            try:
                items[ref] = _item(items.get(ref) or {}, rec, cost, now)
            except Exception:
                log.get("limits").warning("usage of %s not read", ref, exc_info=True)
        oldest = now - keep_days * DAY
        return {"items": {k: v for k, v in items.items() if v.get("last_event_at", 0) >= oldest}}

    store(paths, "usage").update(change)


def local_items(paths: Paths, since: float, now: float, keep_days: float = 90.0) -> list[dict]:
    refresh(paths, now, keep_days)
    items = (read(paths, "usage") or {}).get("items") or {}
    found = [
        {k: v for k, v in item.items() if k not in ("_scan", "session_id")}
        for item in items.values()
        if item.get("last_event_at", 0) >= since
    ]
    return sorted(found, key=lambda i: -i["last_event_at"])[:ITEMS_MAX]


def node_op(payload: dict, *, paths: Paths, keep_days: float, clock: Any) -> dict:
    since = payload.get("since")
    since = since if isinstance(since, (int, float)) else 0
    return {"host": ids.own_host(), "items": local_items(paths, since, clock.now(), keep_days)}


def _group(item: dict, by: str, groups: Mapping[str, str]) -> str:
    if by == "agent":
        return item.get("key") or "?"
    if by == "group":
        return groups.get(ids.ref(item.get("host", ""), item.get("key", ""))) or "Ungrouped"
    return str(item.get(by) or "")


def _number(value: object) -> float | int:
    ok = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    return value if ok else 0


def aggregate(
    items: list[dict], by: str = "agent", groups: Mapping[str, str] | None = None
) -> tuple[list[dict], dict]:
    """Rows {group, agents, <sums>} and the total row. A missing number counts 0, but a row none of
    whose items has a cost keeps cost None."""
    groups = groups or {}
    rows: dict[str, dict] = {}
    total = {"group": "total", "agents": 0, **{k: 0 for k in SUMS}, "cost_usd": None}
    for item in items:
        u = item.get("usage") or {}
        label = _group(item, by, groups)
        key = f"{item.get('host')}/{label}" if by == "agent" else label
        row = rows.get(key)
        if row is None:
            row = rows[key] = {
                "group": label,
                "agents": 0,
                **{k: 0 for k in SUMS},
                "cost_usd": None,
            }
            if by == "agent":
                sid = ids.sid(item.get("host", ""), item.get("key", ""))
                name = item.get("name")
                row.update(group=name or sid, sid=sid, name=name)
                row["ref"] = ids.ref(item.get("host", ""), item.get("key", ""))
        for target in (row, total):
            target["agents"] += 1
            for k in SUMS:
                if k == "cost_usd":
                    if u.get(k) is not None:
                        target[k] = (target[k] or 0) + _number(u[k])
                else:
                    target[k] += _number(u.get(k))
    ordered = sorted(
        rows.values(), key=lambda r: (-(r["cost_usd"] or 0), -r["tokens_out"], str(r["group"]))
    )
    return ordered, total


def _groups() -> dict[str, str]:
    try:
        from agentctl_core.groups import hub

        registry = hub.view()
        names = {g.id: g.name for g in registry.groups}
        return {ref: names[a.group] for ref, a in registry.assign.items() if a.group in names}
    except Exception:
        log.get("limits").warning("the groups could not be read", exc_info=True)
        return {}


def _ask(host: str, since: float, out: dict) -> None:
    from agentctl_core.hosts import node

    try:
        out[host] = node.call(host, "limits.usage", {"since": since}, 15.0)
    except Exception as error:
        out[host] = error


def _clean(item: Any, host: str) -> dict | None:
    """An item of another machine, cut to what the table uses. Its host is the one that was asked,
    whatever it says."""
    if not isinstance(item, dict) or not isinstance(item.get("usage"), dict):
        return None
    if not isinstance(item.get("key"), str):
        return None
    texts = {k: v[:200] for k in TEXTS if isinstance(v := item.get(k), str)}
    return {**texts, "host": host, "usage": {k: item["usage"].get(k) for k in SUMS}}


def _remote(since: float) -> tuple[list[dict], list[str]]:
    """(items, machines that did not answer). A machine without the plugin is passed over."""
    from agentctl_core.hosts import inventory
    from agentctl_core.kernel.errors import Refused

    names = [
        h.name for h in inventory.hosts() if not h.local and h.mode == "node" and h.error is None
    ]
    answers: dict[str, Any] = {}
    threads = [threading.Thread(target=_ask, args=(n, since, answers), daemon=True) for n in names]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(16)
    items: list[dict] = []
    down = []
    for name in names:
        answer = answers.get(name)
        if isinstance(answer, dict) and isinstance(answer.get("items"), list):
            items += [i for raw in answer["items"][:ITEMS_MAX] if (i := _clean(raw, name))]
        elif not (isinstance(answer, Refused) and answer.code == "unsupported"):
            down.append(name)
    return items, down


def anonymous(found: dict) -> dict:
    """A report without the names and refs of agents: also of ones that are gone, and that the list
    of agents no longer shows. Each row keeps its short id."""
    rows = [
        {k: v for k, v in row.items() if k not in ("name", "ref")} | {"group": row["sid"]}
        if "sid" in row
        else row
        for row in found["rows"]
    ]
    return {**found, "rows": rows}


def report(
    paths: Paths, *, since: float, by: str, local: bool, now: float, keep_days: float = 90.0
) -> dict:
    items = local_items(paths, since, now, keep_days)
    down: list[str] = []
    if not local:
        others, down = _remote(since)
        items += others
    rows, total = aggregate(items, by, _groups() if by == "group" else None)
    return {"since": since, "by": by, "rows": rows, "total": total, "hosts_down": down}
