"""CLAUDE_JUNIOR_ITEMS_d108d5db JI-06 (NJ-10): first-party, cookieless page-view counting for PUBLIC pages only.

OFF unless OPERATOR_ANALYTICS=self (Junior sets it). Stored in the platform database:
  page_views(day, path, site, referrer, country, n)     aggregates, kept 13 months
  page_view_uniques(day, path, h)                        one row per visitor hash per day, dropped after 24 h
The visitor hash is sha256(daily salt + IP + user agent). The salt is random, held in memory for that day only and never stored, so a
hash can't be linked across days or back to an IP. No raw IP, no full URL, no query string, no cookie, no client-side storage, no request
to any other host. The page's response (headers included, CSP too) is not touched."""
import hashlib
import os
import re
import secrets
import time

from fastapi import APIRouter, Depends

from . import auth, db

ENV = "OPERATOR_ANALYTICS"
KEEP_DAYS = 400   # about 13 months of aggregates
PUBLIC = {"/", "/pricing", "/terms", "/privacy", "/refunds", "/acceptable-use", "/cookies", "/ai-disclaimer", "/support", "/data-deletion",
          "/subprocessors", "/dpa"}
SITE = re.compile(r"^/s/([a-z0-9][a-z0-9-]{0,62})(?:/.*)?$")
_SALT = {}
router = APIRouter()


def enabled(): return (os.environ.get(ENV) or "").strip().lower() == "self"


def init():
    db.x("CREATE TABLE IF NOT EXISTS page_views(day TEXT, path TEXT, site TEXT, referrer TEXT, country TEXT, n INTEGER, "
         "PRIMARY KEY(day, path, referrer, country))")
    db.x("CREATE TABLE IF NOT EXISTS page_view_uniques(day TEXT, path TEXT, h TEXT, PRIMARY KEY(day, path, h))")


def _day(ts=None): return time.strftime("%Y-%m-%d", time.gmtime(ts or time.time()))


def _salt(day):
    for d in [k for k in _SALT if k != day]: _SALT.pop(d, None)   # yesterday's salt is discarded
    return _SALT.setdefault(day, secrets.token_bytes(32))


def visitor_hash(ip, ua, day):
    return hashlib.sha256(_salt(day) + f"{ip}|{ua}".encode("utf-8", "replace")).hexdigest()[:32]


def counted(path):
    return path in PUBLIC or bool(SITE.match(path))


def _ref_host(ref):
    m = re.match(r"^https?://([^/?#:]+)", str(ref or ""), re.I)
    return m.group(1).lower()[:120] if m else ""


def record(request, status):
    """Called by the public edge after a response. Never raises, never changes the response."""
    try:
        if not enabled() or request.method != "GET" or status != 200: return
        path = request.url.path
        if not counted(path): return
        m = SITE.match(path); site = m.group(1) if m else ""
        if m: path = f"/s/{site}"
        day = _day(); h = request.headers
        from .buyer import client_ip   # G2: the one trusted-proxy-aware reader of the visitor address
        ip = client_ip(request)
        country = re.sub(r"[^A-Z]", "", (h.get("cf-ipcountry") or h.get("x-country") or "").upper())[:2]
        ref = _ref_host(h.get("referer"))
        with db.use(db.DB):
            init()
            db.x("INSERT INTO page_views(day,path,site,referrer,country,n) VALUES(?,?,?,?,?,1) "
                 "ON CONFLICT(day,path,referrer,country) DO UPDATE SET n=n+1", (day, path, site, ref, country))
            db.x("INSERT OR IGNORE INTO page_view_uniques(day,path,h) VALUES(?,?,?)", (day, path, visitor_hash(ip, h.get("user-agent", ""), day)))
    except Exception:
        pass


def prune(now=None):
    now = now or time.time()
    db.x("DELETE FROM page_view_uniques WHERE day<?", (_day(now - 86400),))
    db.x("DELETE FROM page_views WHERE day<?", (_day(now - KEEP_DAYS * 86400),))


def summary(days=30):
    if not enabled():
        return {"enabled": False, "how": "Off. Set OPERATOR_ANALYTICS=self on the server to count public page visits without cookies.",
                "visits": 0, "uniques": 0, "top_pages": [], "top_referrers": []}
    with db.use(db.DB):
        init(); prune(); since = _day(time.time() - days * 86400)
        v = db.q("SELECT COALESCE(SUM(n),0) n FROM page_views WHERE day>=?", (since,), one=True)["n"]
        u = db.q("SELECT COUNT(*) n FROM page_view_uniques", one=True)["n"]
        pages = [(r["path"], r["n"]) for r in db.q("SELECT path, SUM(n) n FROM page_views WHERE day>=? GROUP BY path ORDER BY n DESC LIMIT 10", (since,))]
        refs = [(r["referrer"], r["n"]) for r in db.q("SELECT referrer, SUM(n) n FROM page_views WHERE day>=? AND referrer!='' GROUP BY referrer "
                                                      "ORDER BY n DESC LIMIT 10", (since,))]
    return {"enabled": True, "how": "On: counted without cookies or tracking identifiers.", "visits": v, "uniques": u,
            "uniques_note": "unique visitors in the last 24 hours", "top_pages": pages, "top_referrers": refs}


@router.get("/api/owner/analytics")
def api_summary(u=Depends(auth.require("usage_admin"))):
    return summary()
