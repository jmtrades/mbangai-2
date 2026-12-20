"""Sliding windows for interactive writes. No effect on reads, callbacks or stopping a job."""

from collections import OrderedDict, deque
import hashlib
import math
import os
import re
import secrets
import threading
import time
from urllib.parse import urlsplit

import httpx
from fastapi import Request, HTTPException
from starlette.concurrency import run_in_threadpool

WINDOW = 60
MAX_BUCKETS = 30000
_BUCKETS = OrderedDict()
_LOCK = threading.Lock()
_CHAT = re.compile(
    r"/api/mbang/(?:ask|agent/threads(?:/[^/]+/messages(?:/[^/]+/regenerate)?)?)"
)
_BUILD = re.compile(
    r"/api/(?:mbang/agent/(?:tts|stt)|(?:mbang/|studio/|agent/|webapps/|creative/|funnels/).*?(?:generate|render|revise|build))"
)
_AUTH = {"/api/auth/login", "/api/signup", "/api/auth/forgot", "/api/auth/reset"}
# All keys in a decision use one Redis Cluster slot. Time comes from the store.
_SCRIPT = """
local t=redis.call('TIME')
local now=tonumber(t[1])*1000+math.floor(tonumber(t[2])/1000)
local wait=0
for i,k in ipairs(KEYS) do
  redis.call('ZREMRANGEBYSCORE',k,'-inf',now-60000)
  if redis.call('ZCARD',k)>=tonumber(ARGV[i+1]) then
    local first=redis.call('ZRANGE',k,0,0,'WITHSCORES')
    wait=math.max(wait,math.ceil((tonumber(first[2])+60000-now)/1000))
  end
end
if wait>0 then return wait end
for _,k in ipairs(KEYS) do
  redis.call('ZADD',k,now,ARGV[1])
  redis.call('PEXPIRE',k,61000)
end
return 0
"""


def _local(limits, now=None):
    with _LOCK:
        now = time.monotonic() if now is None else now
        while _BUCKETS and next(iter(_BUCKETS.values()))[-1] <= now - WINDOW:
            _BUCKETS.popitem(last=False)
        wait = 0
        for key, cap in limits.items():
            hits = _BUCKETS.get(key)
            if hits:
                while hits and hits[0] <= now - WINDOW:
                    hits.popleft()
                if len(hits) >= cap:
                    wait = max(wait, math.ceil(hits[0] + WINDOW - now))
        if wait:
            return wait
        if len(_BUCKETS) + len(limits.keys() - _BUCKETS.keys()) > MAX_BUCKETS:
            return 1
        for key in limits:
            _BUCKETS.setdefault(key, deque()).append(now)
            _BUCKETS.move_to_end(key)
        return 0


async def _take(limits):
    # Keep a warm local window so losing the shared store cannot erase the last minute.
    wait = _local(limits)
    url = os.getenv("OPERATOR_LIMITS_REDIS_REST_URL", "")
    token = os.getenv("OPERATOR_LIMITS_REDIS_REST_TOKEN", "")
    if wait or not url or not token:
        return wait
    try:
        addr = urlsplit(url)
        if (
            addr.scheme != "https"
            or not addr.hostname
            or addr.username
            or addr.password
            or addr.query
            or addr.fragment
            or addr.path not in ("", "/")
        ):
            return wait
        command = [
            "EVAL",
            _SCRIPT,
            len(limits),
            *limits,
            secrets.token_hex(16),
            *limits.values(),
        ]
        async with httpx.AsyncClient(
            timeout=0.45, follow_redirects=False, trust_env=False
        ) as c:
            res = await c.post(
                url, json=command, headers={"Authorization": "Bearer " + token}
            )
            res.raise_for_status()
            result = res.json()["result"]
            return result if type(result) is int and 0 <= result <= WINDOW else wait
    except (ValueError, TypeError, KeyError, httpx.HTTPError):
        return wait


def _key(category, group, identity):
    digest = hashlib.sha256(str(identity).encode()).hexdigest()
    return f"mb:{{limits}}:{category}:{group}:{digest}"


def _block(wait):
    if wait:
        raise HTTPException(
            429,
            "Too many requests. Please wait a moment before trying again.",
            headers={"Retry-After": str(wait), "Cache-Control": "no-store"},
        )


async def guard(request: Request):
    if request.method != "POST":
        return
    path = request.url.path.rstrip("/")
    kind = (
        "auth"
        if path in _AUTH
        else "chat"
        if _CHAT.fullmatch(path) or path == "/api/coach"
        else "build"
        if _BUILD.fullmatch(path)
        else ""
    )
    if not kind:
        return
    from . import auth, buyer, tenancy

    ip = buyer.client_ip(request)
    # Limit anonymous traffic before any account lookup. Existing credential-specific
    # throttles in auth and buyer remain in effect.
    _block(await _take({_key(kind, "ip", ip): 120 if kind == "auth" else 300}))
    if kind == "auth":
        return
    member = await run_in_threadpool(auth.current, request)
    if not member:
        return  # endpoint auth returns its normal 401
    if kind == "chat":
        # Reserve a bounded window for safety controls. Ordinary messages cannot
        # spend that allowance, and control bursts do not block subsequent work.
        # The three entry points still share the aggregate IP window above.
        from . import control_intent

        try:
            data = await request.json()
        except (ValueError, UnicodeError):
            data = None
        field = "question" if path == "/api/coach" else "text"
        text = data.get(field) if isinstance(data, dict) else None
        if (
            isinstance(text, str)
            and len(text) <= 300
            and not path.endswith("/regenerate")
            and control_intent.is_control(text)
        ):
            kind = "control"
        elif path == "/api/mbang/ask":
            kind = "ask"
        elif path == "/api/coach":
            kind = "coach"
    workspace = (tenancy.current() or {}).get("id") or "platform"
    _block(
        await _take(
            {
                _key(kind, "workspace", workspace): 240,
                _key(kind, "member", (workspace, member["id"])): 60,
            }
        )
    )
