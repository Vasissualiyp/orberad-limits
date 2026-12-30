"""opencode's subscription windows: one cached HTTP GET, switched on in the config file. The key
is read when it is used and is never printed, logged or stored."""

from __future__ import annotations

import contextlib
import datetime
import ipaddress
import json
import os
import time
import urllib.error
import urllib.request
from collections.abc import Mapping
from urllib.parse import urlsplit

from agentctl_core.kernel.store import JsonStore

from .files import plain
from .settings import Settings, in_home

OPENCODE_TIMEOUT = 6


def opencode_key(s: Settings, env: Mapping[str, str] | None = None) -> str | None:
    """The key from the file named in the settings, else from the environment variable."""
    env = os.environ if env is None else env
    if s.opencode_key_file:
        try:
            file = in_home(s.opencode_key_file, env)
            key = file.read_text().strip() if file else ""
        except (OSError, UnicodeDecodeError):
            key = ""
        if key:
            return key
    return (env.get(s.opencode_key_env) or "").strip() or None if s.opencode_key_env else None


def _loopback(host: str) -> bool:
    try:
        return host == "localhost" or ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def url_ok(url: str) -> bool:
    """https anywhere, plain http only to this machine: the key goes with the request."""
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
    except ValueError:
        return False
    return bool(host) and (parts.scheme == "https" or (parts.scheme == "http" and _loopback(host)))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: object) -> None:
        return None  # the key is never sent to where an answer points


def _opener(url: str) -> urllib.request.OpenerDirector:
    handlers: list = [_NoRedirect()]
    if url.startswith("http:"):
        handlers.append(urllib.request.ProxyHandler({}))  # a proxy would read the key
    return urllib.request.build_opener(*handlers)


def _iso_epoch(text: object) -> float:
    return datetime.datetime.fromisoformat(str(text).replace("Z", "+00:00")).timestamp()


def parse_opencode(body: object) -> dict | None:
    """{'five_hour','seven_day','month'} windows from the endpoint's JSON, or None when it has none.
    percent 0 is valid."""
    usage = body.get("usage") if isinstance(body, dict) else None
    if not isinstance(usage, dict):
        return None
    out = {}
    for name, src in (("five_hour", "rolling"), ("seven_day", "weekly"), ("month", "monthly")):
        w = usage.get(src)
        try:
            out[name] = {
                "used_percentage": float(w["percent"]),
                "resets_at": _iso_epoch(w["resetsAt"]),
            }
        except (TypeError, KeyError, ValueError, AttributeError, OverflowError):
            out[name] = None
    return out if any(out.values()) else None


def fetch_opencode(
    url: str, key: str, timeout: float = OPENCODE_TIMEOUT
) -> tuple[dict | None, str | None]:
    """(windows, None) or (None, short error). Never raises; the error is one of fixed words."""
    if not url_ok(url):
        return None, "insecure url"
    try:
        req = urllib.request.Request(  # noqa: S310 - url_ok above
            url,
            headers={
                "Authorization": f"Bearer {key}",
                "Accept": "application/json",
                "User-Agent": "actl-limits",
            },
        )
        with _opener(url).open(req, timeout=timeout) as r:
            raw = r.read(1048576)
    except urllib.error.HTTPError as e:
        return None, "unauthorized" if e.code in (401, 403) else f"http {e.code}"
    except TimeoutError:
        return None, "timeout"
    except urllib.error.URLError as e:
        return None, "timeout" if isinstance(e.reason, TimeoutError) else "network"
    except Exception:
        return None, "network"
    try:
        parsed = parse_opencode(json.loads(raw.decode("utf-8", "replace")))
    except (ValueError, RecursionError):
        parsed = None
    return (parsed, None) if parsed else (None, "malformed response")


def refresh_opencode(
    st: JsonStore,
    s: Settings,
    env: Mapping[str, str] | None = None,
    now: float | None = None,
    force: bool = False,
) -> dict | None:
    """Refresh opencode.json when this machine has a key and the cache is older than the TTL.
    On failure the last good windows are kept (stale-while-error) with `error` and `checked` set.
    Returns the stored data."""
    now = time.time() if now is None else now
    old = plain(st.read()) or None
    if not s.opencode_enabled:
        return old
    if (
        not force
        and old
        and now - float(old.get("checked") or old.get("ts") or 0) < s.opencode_ttl_s
    ):
        return old
    key = opencode_key(s, env)
    if not key:
        return old
    got, err = fetch_opencode(s.opencode_url, key)
    if got:
        data = {"kind": "opencode", "ts": now, "checked": now, "source": "api", **got}
    else:
        empty = {"kind": "opencode", "ts": 0, "source": "api"}
        data = {**(old or empty), "checked": now, "error": err}
    with contextlib.suppress(OSError):
        st.write(data)
    return data
