"""Watch Meta's published messaging policy. Remote text can stop automation, never authorize it."""

import hashlib
import html
import threading
import time

import httpx

from . import settings

URL = "https://developers.facebook.com/documentation/business-messaging/messenger-platform/policy"
KEY = "dm_policy_review"
INTERVAL = 6 * 3600
_lock = threading.Lock()
_cache = (0, "")


def digest(raw):
    # The publisher offers Markdown. Don't baseline login, cookie, error or challenge pages.
    s = " ".join(html.unescape(raw).split()).lower()
    if (
        not s.startswith("# messenger platform")
        or not all(
            w in s for w in ("instagram", "standard messaging", "policy", "window")
        )
        or len(s) < 1200
    ):
        raise ValueError("No readable policy")
    return hashlib.sha256(s.encode()).hexdigest()


def fetch():
    with httpx.stream(
        "GET",
        URL,
        headers={"Accept": "text/markdown", "Accept-Language": "en-US"},
        timeout=5,
        follow_redirects=False,
    ) as r:
        r.raise_for_status()
        parts = bytearray()
        for chunk in r.iter_bytes():
            parts.extend(chunk)
            if len(parts) > 256000:
                raise ValueError()
    return digest(parts.decode())


def latest(now):
    global _cache
    with _lock:
        until, version = _cache
        if until <= now:
            try:
                version = fetch()
            except Exception:
                version = ""
            _cache = (now + (INTERVAL if version else 900), version)
        return version


def status():
    info = settings.get(KEY) or {}
    return {
        "url": URL,
        "current": current(time.time()),
        "checked": info.get("checked"),
        "changed": bool(info.get("pending")),
        "pending": info.get("pending"),
        "unavailable": bool(info.get("unavailable")),
    }


def current(now):
    info = settings.get(KEY) or {}
    checked = info.get("checked")
    return bool(
        type(checked) in (float, int)
        and info.get("approved")
        and not info.get("pending")
        and not info.get("unavailable")
        and 0 <= now - checked < INTERVAL
    )


def check(now):
    if current(now):
        return True
    info = settings.get(KEY) or {}
    version = latest(now)
    if not version:
        info.update(unavailable=True, checked=now)
    else:
        info.update(unavailable=False, checked=now)
        if info.get("approved") != version or info.get("pending"):
            info["pending"] = version
    settings.put(KEY, info, "system")
    return current(now)


def accept(revision, actor, now):
    info = settings.get(KEY) or {}
    if (
        not isinstance(revision, str)
        or not revision
        or revision != info.get("pending")
        or revision != latest(now)
    ):
        return False
    settings.put(KEY, {"approved": revision, "checked": now}, actor)
    return True
