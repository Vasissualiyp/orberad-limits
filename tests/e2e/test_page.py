"""The page, the banner and the status chips in a real browser: over the made-up fleet, and over a
real server with the recorder and a stand-in claude."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

pytest.importorskip("playwright.sync_api")

from agentctl_core.kernel.paths import Paths
from agentctl_core.testing import browser, web
from agentctl_core.tmux.server import default_server
from playwright.sync_api import expect

from actl_limits.files import read
from realserver import SHOTS, home_env, payload, put, record

pytestmark = pytest.mark.e2e

SIZES = {"desktop": browser.DESKTOP, "phone": browser.PHONE}
FIXTURE = ("--fixture", "--seed", "0", "--clock", "manual")
HOSTILE = '<img src=x onerror="document.title=1">'


def window(used: float, resets_at: float) -> dict:
    return {"used_percentage": used, "resets_at": resets_at}


def fill(home: Path, now: float) -> None:
    """Claude hot, Codex cool, and three agents, one with a name that tries to be markup."""
    five, week = window(94, now + 11_400), window(77, now + 4.2 * 86400)
    base = {"ts": now - 45, "source": "statusline"}
    put(home, "claude", {**base, "five_hour": five, "seven_day": week})
    put(home, "codex", {**base, "source": "rollout", "month": window(37, now + 13 * 86400)})

    def item(key: str, name: str | None, **usage) -> dict:
        about = {"host": "box1", "key": key, "name": name, "kind": "claude", "project": "kite"}
        return {**about, "last_event_at": now - 500, "usage": usage}

    items = [
        item("k1", "calm-tern", cost_usd=12.75, tokens_out=386_000, working_s=8_820, turns=57),
        item("k2", HOSTILE, cost_usd=0.4, tokens_out=9_100, working_s=700, turns=5),
        item("k3", None, tokens_out=640, working_s=45, turns=1),
    ]
    put(home, "usage", {"items": {f"box1/{i['key']}": i for i in items}})


def shot(page, name: str) -> None:
    SHOTS.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=SHOTS / f"{name}.png", full_page=True)


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("size", ["desktop", "phone"])
def test_the_page(tmp_path, size, theme):
    home = tmp_path / "h"
    env = home_env(home)
    with (
        web.ServerProcess(*FIXTURE, env=env) as server,
        browser.browser_page("chromium", SIZES[size], theme) as page,
    ):
        watch = browser.watch_console(page)
        browser.paired_page(server, page)
        page.goto(f"{server.url}app/x/limits")
        expect(page.get_by_test_id("limits-empty")).to_contain_text("statusline install")
        expect(page.get_by_test_id("limits-usage")).not_to_be_empty()
        shot(page, f"empty-{size}-{theme}")
        now = page.evaluate("fetch('/api/x/limits/snapshot').then(r => r.json()).then(s => s.now)")
        fill(home, now)
        page.reload()
        claude = page.get_by_test_id("limits-card-claude")
        expect(claude).to_contain_text("94% !!")
        expect(claude).to_contain_text("resets in 3h")
        expect(claude.locator(".gauge .gmark")).to_have_text("!!")
        expect(claude.locator(".gauge .gtime")).to_have_text("3:10")
        ring = claude.locator(".gauge .gout .gg-fill")
        expect(ring).to_have_attribute("stroke-dasharray", "94 6")
        # Codex's 37 % used is an arc of 37 and a bar of 37 %
        codex = page.get_by_test_id("limits-card-codex")
        ring = codex.locator(".gauge .gin .gg-fill")
        expect(ring).to_have_attribute("stroke-dasharray", "37 63")
        expect(codex.get_by_role("progressbar")).to_have_attribute("aria-valuenow", "37")
        rows = page.get_by_test_id("limits-usage-row")
        expect(rows).to_have_count(3)
        expect(rows.first).to_contain_text("calm-tern")
        expect(rows.first).to_contain_text("$12.75")
        expect(rows.nth(1)).to_contain_text(HOSTILE)
        # desktop shows both tools at the rail's foot; a phone only the one that is hot
        chips = page.get_by_test_id("limits-chips").locator(".lim-chip")
        expect(chips).to_have_count(2 if size == "desktop" else 1)
        shot(page, f"limits-{size}-{theme}")
        # the page scrolls inside itself: a second picture of its end, where the table is
        usage = page.get_by_test_id("limits-usage")
        usage.scroll_into_view_if_needed()
        shot(page, f"usage-{size}-{theme}")
        assert usage.evaluate("e => e.scrollWidth <= e.clientWidth"), "a column is out of sight"
        page.get_by_role("button", name="kind", exact=True).click()
        expect(rows).to_have_count(1)
        expect(rows).to_contain_text("claude")
        browser.assert_clean(watch)


def test_a_phone_has_no_status_bar_while_nothing_is_warm(tmp_path):
    home = tmp_path / "h"
    env = home_env(home)
    with (
        web.ServerProcess(*FIXTURE, env=env) as server,
        browser.browser_page("chromium", browser.PHONE) as page,
    ):
        watch = browser.watch_console(page)
        browser.paired_page(server, page)
        page.goto(f"{server.url}app/x/limits")
        now = page.evaluate("fetch('/api/x/limits/snapshot').then(r => r.json()).then(s => s.now)")
        # 74 % is not warm yet; what was used before a reset counts no more
        windows = {"five_hour": window(99, now - 30), "seven_day": window(74, now + 90_000)}
        put(home, "claude", {"ts": now, **windows})
        page.reload()
        claude = page.get_by_test_id("limits-card-claude")
        expect(claude).to_contain_text("74%")
        expect(claude.locator(".gauge .gtime")).to_have_text("now")
        expect(page.get_by_test_id("limits-chips")).to_be_hidden()
        browser.assert_clean(watch)


@pytest.fixture
def claude_stub(tmp_path, monkeypatch, real_tmux_bin):
    stub = tmp_path / "bin" / "claude"
    stub.parent.mkdir()
    stub.write_text("#!/bin/sh\nexec sleep 300\n")
    stub.chmod(0o755)
    monkeypatch.setenv("PATH", f"{stub.parent}{os.pathsep}{os.environ['PATH']}")
    yield
    default_server(Paths.from_env({"ACTL_HOME": str(tmp_path / "h")})).kill_server()


@pytest.mark.parametrize(("size", "theme"), [("desktop", "light"), ("phone", "dark")])
def test_a_real_server_from_the_recorder_to_banner_and_chips(tmp_path, claude_stub, size, theme):
    home = tmp_path / "h"
    env = home_env(home)
    with (
        web.ServerProcess(env=env) as server,
        browser.browser_page("chromium", SIZES[size], theme) as page,
    ):
        watch = browser.watch_console(page)
        browser.paired_page(server, page)
        session = page.evaluate("fetch('/api/session').then(r => r.json())")
        ref = page.evaluate(
            """([csrf, cwd]) => fetch('/api/new', {method: 'POST', headers: {
                'content-type': 'application/json', 'x-actl-csrf': csrf, 'x-actl-via': 'click'},
                body: JSON.stringify({kind: 'claude', cwd})}).then(r => r.json())
                .then(r => r.card.ref)""",
            [session["csrf"], str(tmp_path)],
        )
        record(env, payload(five=52, week=91))
        page.goto(f"{server.url}app/agents/{ref}")
        banner = page.get_by_test_id("limits-banner")
        expect(banner).to_have_text("Claude Code is at 91% of its weekly window · resets in 5d 11h")
        expect(banner).to_have_class("banner limits-banner tone-warn")
        chip = page.get_by_test_id("limits-chips").locator(".lim-chip")
        expect(chip).to_have_count(1)
        shot(page, f"banner-near-{size}-{theme}")
        # the next payload comes after the recorder's throttle: the window is used up
        stored = read(Paths.from_env(env), "claude")
        put(home, "claude", {**stored, "ts": stored["ts"] - 60})
        record(env, payload(five=100, week=91))
        page.reload()
        expect(banner).to_contain_text("Claude Code is out of its 5-hour usage limit")
        expect(banner).to_have_class("banner limits-banner tone-error")
        shot(page, f"banner-out-{size}-{theme}")
        chip.click()
        expect(page.get_by_test_id("limits-card-claude")).to_contain_text("100% !!")
        browser.assert_clean(watch)
