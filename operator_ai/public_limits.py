"""P1-SEC-2: per-visitor limits on the public, unauthenticated chat surfaces (the website chat widget, the webinar room chat and the
evergreen replay chat). Each POST counts against two sliding one-minute windows, one per client IP (buyer.client_ip: the same
trusted-proxy rules as sign-up) and one per public key (widget key, event id or page slug), so one visitor can't flood a page and a
botnet can't flood one key. Over the limit -> 429 with Retry-After, before any database write or AI step runs.

Settings (names only; the defaults are the shipped values):
  OPERATOR_PUBLIC_CHAT_PER_IP_MIN   messages per IP per minute on one surface (default 30)
  OPERATOR_PUBLIC_CHAT_PER_KEY_MIN  messages per key per minute from everyone together (default 300)
The counters live in process memory (each worker counts on its own); they are bounded and reset when they grow too large."""
import os, threading, time
from fastapi import HTTPException

_HITS, _LOCK = {}, threading.Lock()
_MAX_KEYS = 20000
WINDOW = 60


def _n(name, default):
    try: return max(1, int((os.environ.get(name) or "").strip() or default))
    except ValueError: return default


def per_ip(): return _n("OPERATOR_PUBLIC_CHAT_PER_IP_MIN", 30)
def per_key(): return _n("OPERATOR_PUBLIC_CHAT_PER_KEY_MIN", 300)


def _take(key, n, now):
    xs = [x for x in _HITS.get(key, ()) if now - x < WINDOW]
    if len(xs) >= n:
        _HITS[key] = xs
        return int(WINDOW - (now - xs[0])) + 1
    xs.append(now); _HITS[key] = xs
    return 0


def check(request, surface, key):
    """Count one public chat message. Raises HTTPException(429) when this IP or this key is over its per-minute limit."""
    from .buyer import client_ip
    ip, k, now = client_ip(request), str(key or "")[:80], time.time()
    with _LOCK:
        if len(_HITS) > _MAX_KEYS: _HITS.clear()
        wait = _take((surface, "ip", ip), per_ip(), now)
        if not wait: wait = _take((surface, "key", k), per_key(), now)
    if wait:
        raise HTTPException(429, "Too many messages from this connection. Wait a minute and try again.", headers={"Retry-After": str(wait)})


def reset():
    with _LOCK: _HITS.clear()
