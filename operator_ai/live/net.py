"""One HTTP layer for every live integration: timeouts, retries with exponential backoff + jitter (429 / 5xx / connection
errors, honouring Retry-After), a client-side token bucket per (tenant, host), and redaction so a token never reaches a log,
an exception message or the audit table.

Test doubles plug in at exactly one place, the network boundary: set_transport(httpx.MockTransport(...)) swaps the
transport for every client built here. Production code paths are identical with or without it."""
from __future__ import annotations
import random, re, threading, time
import httpx

_TRANSPORT = None                       # httpx transport override (tests: fake Meta / Google servers). None = real network.
_SLEEP = time.sleep                     # tests may replace to keep backoff instant
RETRY_STATUS = {429, 500, 502, 503, 504}
SECRET_KEYS = ("access_token", "appsecret_proof", "client_secret", "refresh_token", "code", "token", "key", "password")

def set_transport(t): global _TRANSPORT; _TRANSPORT = t
def set_sleep(fn): global _SLEEP; _SLEEP = fn or time.sleep

_RX = re.compile(r"(?i)((?:%s)=)[^&\s\"']+" % "|".join(SECRET_KEYS))
_BEARER = re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-]+")
def redact(s) -> str:
    s = str(s); s = _RX.sub(r"\1[redacted]", s); s = _BEARER.sub(r"\1[redacted]", s)
    return re.sub(r"\bEAA[A-Za-z0-9]{10,}\b|\bya29\.[A-Za-z0-9._\-]+|\b1//[A-Za-z0-9._\-]{4,}", "[redacted]", s)

class LiveError(Exception):
    """A live call failed. The message is always redacted; status/code are kept for callers."""
    def __init__(self, msg, status=None, code=None, retryable=False):
        super().__init__(redact(msg)); self.status, self.code, self.retryable = status, code, retryable

class Bucket:
    """Token bucket: `rate` requests per second, burst `cap`. Thread-safe. Blocks (sleeps) rather than fails."""
    def __init__(self, rate=5.0, cap=10):
        self.rate, self.cap, self.tokens, self.t, self.lock = rate, cap, float(cap), time.monotonic(), threading.Lock()
    def take(self):
        while True:
            with self.lock:
                now = time.monotonic(); self.tokens = min(self.cap, self.tokens + (now - self.t) * self.rate); self.t = now
                if self.tokens >= 1: self.tokens -= 1; return
                wait = (1 - self.tokens) / self.rate
            _SLEEP(wait)

_BUCKETS: dict = {}; _BL = threading.Lock()
def bucket(key, rate=5.0, cap=10):
    with _BL:
        if key not in _BUCKETS: _BUCKETS[key] = Bucket(rate, cap)
        return _BUCKETS[key]

def _retry_after(r):
    v = r.headers.get("retry-after")
    try: return min(60.0, float(v)) if v else None
    except ValueError: return None

def request(method, url, *, tenant="-", params=None, data=None, json=None, headers=None, timeout=20.0, attempts=4,
            base_delay=0.5, rate=5.0, idempotent=None):
    """Make one HTTP call with retries. Non-idempotent POSTs are retried only on connection errors before any response,
    or when the caller marks them idempotent (e.g. Google event insert with a client-chosen id)."""
    if idempotent is None: idempotent = method.upper() in ("GET", "HEAD", "PUT", "DELETE")
    from ..media_providers import guard_url; guard_url(url)      # Higgsfield-only image/video generation
    host = httpx.URL(url).host
    bucket(f"{tenant}|{host}", rate=rate).take()
    last = None
    uncertain = False
    for i in range(attempts):
        try:
            with httpx.Client(transport=_TRANSPORT, timeout=timeout) as c:
                r = c.request(method, url, params=params, data=data, json=json, headers=headers)
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as e:
            last = LiveError(f"{method} {host}: {type(e).__name__}", retryable=True)
            last.definitely_refused = not uncertain          # never reached the server: safe to retry
        except httpx.TimeoutException as e:
            uncertain = True
            last = LiveError(f"{method} {host}: {type(e).__name__}", retryable=idempotent)
            if not idempotent: raise last
        else:
            if r.status_code < 400: return r
            body = r.text[:300]
            last = LiveError(f"{method} {host}{httpx.URL(url).path} -> HTTP {r.status_code}: {body}", status=r.status_code,
                             retryable=r.status_code in RETRY_STATUS)
            # An earlier timeout or 5xx may hide an accepted idempotent order.
            # A later refusal never authorizes a second supplier in that case.
            last.definitely_refused = not uncertain and r.status_code in (402, 429)
            uncertain |= r.status_code not in (402, 429)
            if not last.retryable or not (idempotent or r.status_code == 429): raise last
            ra = _retry_after(r)
            if ra is not None and i < attempts - 1: _SLEEP(ra); continue
        if i < attempts - 1: _SLEEP(base_delay * (2 ** i) * (0.5 + random.random()))
    raise last
