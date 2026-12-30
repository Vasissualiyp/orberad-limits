"""The opencode endpoint, against a stand-in on this machine."""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Iterator
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest
from orberad.kernel.clock import FakeClock

from conftest import FAR, LATER, NOW, SOON, used
from orberad_limits import fleet, opencode
from orberad_limits.files import read, store
from orberad_limits.settings import Settings

SECRET = "not-a-real-key-5d1f"


def usage(**percents: float) -> dict:
    ends = {"rolling": SOON, "weekly": LATER, "monthly": FAR}
    return {
        "usage": {
            name: {"percent": p, "resetsAt": datetime.fromtimestamp(ends[name], UTC).isoformat()}
            for name, p in percents.items()
        }
    }


class Endpoint:
    """Answers with `status`, `body` and `headers`, and notes what it was asked."""

    def __init__(self) -> None:
        self.status, self.body, self.headers = 200, usage(rolling=0, weekly=36.5), {}
        self.asked: list[tuple[str, str | None]] = []
        self.answer = threading.Event()
        self.answer.set()
        me = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                me.asked.append((self.path, self.headers.get("Authorization")))
                me.answer.wait(20)
                body = me.body if isinstance(me.body, bytes) else json.dumps(me.body).encode()
                self.send_response(me.status)
                for name, value in {**me.headers, "Content-Length": str(len(body))}.items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_) -> None: ...

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self._server.server_port}/windows"
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.answer.set()
        self._server.shutdown()
        self._server.server_close()


@pytest.fixture
def endpoint() -> Iterator[Endpoint]:
    found = Endpoint()
    yield found
    found.close()


@pytest.fixture
def ask(paths, endpoint):
    """Refresh the stored numbers at a time, with the key in KITE_KEY."""

    def refresh(at: float = NOW, env: dict | None = None, **settings) -> dict | None:
        base = {"opencode_enabled": True, "opencode_url": endpoint.url}
        s = Settings(**{**base, "opencode_key_env": "KITE_KEY", **settings})
        env = {"KITE_KEY": SECRET} if env is None else env
        return opencode.refresh_opencode(store(paths, "opencode"), s, env, at)

    return refresh


def test_windows_of_an_answer():
    found = opencode.parse_opencode(usage(rolling=0, weekly=36.5, monthly=71))
    assert found == {
        "five_hour": used(0.0),
        "seven_day": used(36.5, LATER),
        "month": used(71.0, FAR),
    }
    assert opencode.parse_opencode(usage(monthly=5))["five_hour"] is None


@pytest.mark.parametrize(
    "body", ["usage", {"usage": []}, usage(), {"usage": {"weekly": {"percent": 3, "resetsAt": 0}}}]
)
def test_an_answer_without_windows(body):
    assert opencode.parse_opencode(body) is None


def test_it_is_asked_with_the_key_and_not_before_its_time(ask, endpoint):
    assert ask()["seven_day"] == used(36.5, LATER)
    assert endpoint.asked == [("/windows", f"Bearer {SECRET}")]
    ask(NOW + 119)
    assert len(endpoint.asked) == 1
    assert ask(NOW + 120)["ts"] == NOW + 120
    assert len(endpoint.asked) == 2


def test_a_failure_keeps_the_numbers_and_waits_too(ask, endpoint):
    ask()
    endpoint.status = 403
    failed = ask(NOW + 200)
    assert (failed["error"], failed["ts"], failed["checked"]) == ("unauthorized", NOW, NOW + 200)
    assert failed["seven_day"] == used(36.5, LATER)
    ask(NOW + 300)
    assert len(endpoint.asked) == 2
    endpoint.status = 200
    assert "error" not in ask(NOW + 400)


@pytest.mark.parametrize(
    ("status", "body", "word"),
    [
        (401, b"", "unauthorized"),
        (429, b"slow down", "http 429"),
        (200, b"<html>", "malformed response"),
        (200, b"[" * 100_000, "malformed response"),
        (200, {"usage": None}, "malformed response"),
    ],
)
def test_an_error_is_a_word_of_ours(endpoint, status, body, word):
    endpoint.status, endpoint.body = status, body
    assert opencode.fetch_opencode(endpoint.url, SECRET) == (None, word)


def test_an_endpoint_that_does_not_answer(endpoint):
    endpoint.answer.clear()
    assert opencode.fetch_opencode(endpoint.url, SECRET, timeout=0.3) == (None, "timeout")
    endpoint.close()
    assert opencode.fetch_opencode(endpoint.url, SECRET) == (None, "network")


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
def test_the_key_does_not_follow_a_redirect(endpoint, status):
    other = Endpoint()
    try:
        endpoint.status, endpoint.headers = status, {"Location": other.url}
        assert opencode.fetch_opencode(endpoint.url, SECRET) == (None, f"http {status}")
        assert other.asked == []
    finally:
        other.close()


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com/windows",
        "http://192.0.2.7/windows",
        "http://127.0.0.1.example.com/",
        "http://localhost@example.com/",
        "file:///srv/demo",
        "https:///windows",
        "//example.com",
        "",
    ],
)
def test_the_key_goes_out_only_encrypted_or_to_this_machine(url):
    assert opencode.fetch_opencode(url, SECRET) == (None, "insecure url")


def test_where_the_key_comes_from(tmp_path):
    env, file = {"KITE_KEY": f" {SECRET}\n", "HOME": str(tmp_path)}, tmp_path / "key"
    s = Settings(opencode_key_file=str(file), opencode_key_env="KITE_KEY")
    assert opencode.opencode_key(s, env) == SECRET  # there is no such file yet
    file.write_text("of-the-file\n")
    assert opencode.opencode_key(s, env) == "of-the-file"
    assert opencode.opencode_key(Settings(), env) is None


def test_it_is_not_asked_when_off_or_without_a_key(paths, ask, endpoint):
    ask(opencode_enabled=False)
    ask(env={})
    assert endpoint.asked == [] and read(paths, "opencode") is None


@pytest.mark.parametrize("status", [200, 302, 401, 500])
@pytest.mark.parametrize("key", [SECRET, SECRET + "\nX-Other: 1", SECRET + "€"])
def test_the_key_is_nowhere_but_in_the_request(paths, endpoint, monkeypatch, caplog, status, key):
    """Not in the state files, the log, or what this machine answers to another one, also when the
    endpoint sends it back and when it cannot be sent at all."""
    caplog.set_level(logging.DEBUG)
    endpoint.status = status
    endpoint.body = {"error": SECRET, "usage": {"rolling": {"percent": SECRET}}}
    endpoint.headers = {"X-Echo": SECRET, "Location": f"{endpoint.url}?key={SECRET}"}
    monkeypatch.setenv("KITE_KEY", key)
    monkeypatch.setattr(fleet.inventory, "own", lambda: "box1")
    s = Settings(
        opencode_enabled=True,
        opencode_url=endpoint.url,
        opencode_key_env="KITE_KEY",
        codex_home="/x",
    )
    answer = fleet.node_op({}, paths=paths, s=s, clock=SimpleNamespace(now=FakeClock(NOW).now))
    assert answer["limits"]["opencode"]["error"]
    kept = b"".join(p.read_bytes() for p in paths.state_dir.rglob("*") if p.is_file())
    assert b"opencode" in kept
    for text in (json.dumps(answer), kept.decode(), caplog.text):
        assert SECRET not in text
