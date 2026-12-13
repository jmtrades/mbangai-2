"""One structured line per link or web fetch. Host, status, reason and duration only: never the query, the path token, or a secret."""
from __future__ import annotations

import collections
import logging
import re
import time
import urllib.parse

_LOG = logging.getLogger("operator_ai.web_fetch")
RECENT = collections.deque(maxlen=40)
_SECRET = re.compile(r"(?i)(token|key|secret|password|bearer)=[^&\s]+")


def host_of(url):
    try:
        h = (urllib.parse.urlsplit(str(url or "")).hostname or "").lower().rstrip(".")
    except Exception:
        h = ""
    return h[:120]


def log(kind, url, status, reason, ms):
    host = host_of(url)
    reason = _SECRET.sub(r"\1=(redacted)", re.sub(r"\s+", " ", str(reason or ""))[:80])
    kind = re.sub(r"[^a-z0-9_]+", "", str(kind or "fetch").lower())[:24] or "fetch"
    try:
        code = int(status)
    except (TypeError, ValueError):
        code = 0
    try:
        took = int(ms)
    except (TypeError, ValueError):
        took = 0
    line = {"kind": kind, "host": host, "status": code, "reason": reason, "ms": took, "at": round(time.time(), 3)}
    RECENT.append(line)
    _LOG.info("web_fetch kind=%s host=%s status=%s reason=%s ms=%s", kind, host or "-", code, reason or "-", took)
    return line


def recent():
    return [dict(x) for x in RECENT]
