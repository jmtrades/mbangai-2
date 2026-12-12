"""Master P1-11 (O13): the platform owner can look at a member workspace exactly as its member sees it: read-only, short-lived, audited.

* POST /api/owner/view-as/{tid}: platform owner only (a member workspace's own owner gets 403). Issues a 30-minute session inside that
  workspace, bound to its member owner account, with a token marked "V<expiry>" so the request middleware refuses every write.
  The owner's own session is kept in a separate http-only cookie and restored by POST /api/owner/view-as/end.
* Start and end are audited in BOTH databases (the owner's and the workspace's). The member's last sign-in is not touched.
* /api/me reports {"view_as": {...}} so the app shows "Viewing as <workspace> (read-only)".
"""
from __future__ import annotations

import secrets
import time

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from . import auth, db, tenancy

MINUTES = 30
RETURN_COOKIE = "opai_owner_return"
READ_ONLY = "Viewing as {name} (read-only). Nothing can be changed from here."
ALLOWED_WRITES = ("/api/owner/view-as/end", "/api/auth/logout")

router = APIRouter()


def parts(tok):
    """(tid, expiry) for a view-as token 'T.<tid>.V<expiry>.<random>', else None."""
    if not isinstance(tok, str) or not tok.startswith("T.") or len(tok) > 200: return None
    p = tok.split(".", 3)
    if len(p) != 4 or not p[2].startswith("V") or not p[2][1:].isdigit(): return None
    return p[1], int(p[2][1:])


def is_view(tok): return parts(tok) is not None


def expired(tok, now=None):
    pa = parts(tok)
    return bool(pa) and (now if now is not None else time.time()) > pa[1]


def blocked(tok, method, path):
    """The middleware's rule: a view-as session may read, never write."""
    return is_view(tok) and method.upper() not in ("GET", "HEAD", "OPTIONS") and path not in ALLOWED_WRITES


def info(tok):
    pa = parts(tok)
    if not pa: return None
    t = tenancy.get(pa[0]) or {}
    return {"tenant": pa[0], "name": t.get("name") or pa[0], "expires": pa[1], "read_only": True}


def _platform_owner(request):
    u = auth.current(request)
    if not u or u.get("role") != "owner" or tenancy.is_client():
        raise HTTPException(403, "Only the platform owner can view a member workspace.")
    return u


def _own_session_live(tok):
    """True when `tok` is a live sign-in in the owner workspace's database (or, on a split install, the practice one)."""
    if not tok or not isinstance(tok, str) or len(tok) > 200: return False
    for p in ((db.DB, db.DEMO_DB) if db.split() else (db.DB,)):
        try:
            with db.use(p):
                if db.session_live(tok): return True
        except Exception: pass
    return False


@router.post("/api/owner/view-as/end")
def end(request: Request, resp: Response):
    import sqlite3
    try:
        return _end_view(request, resp)
    except sqlite3.OperationalError as exc:
        if "no such table" in str(exc).lower():
            raise HTTPException(401, "Sign in first.")
        raise


def _end_view(request: Request, resp: Response):
    tok = request.cookies.get("opai_session") or ""
    pa = parts(tok)
    t = tenancy.get(pa[0]) if pa else None
    back = request.cookies.get(RETURN_COOKIE)
    # Audit 596 item 35: this route sits outside the workspace binding (a view-as cookie has to reach it), so it used to answer anyone,
    # signed in or not, with 200. It now needs one of: a live view-as session, the owner's own kept session, or an ordinary sign-in.
    live_view = False
    if t:
        with tenancy.use(t): live_view = bool(db.session_live(tok))
    if not _own_session_live(back): back = None   # a return cookie that is not a live session is never handed back as one
    if not (live_view or back or auth.current(request)):
        raise HTTPException(401, "Sign in first.")
    if pa:
        if t:
            with tenancy.use(t):
                db.x("DELETE FROM sessions WHERE token=?", (db.tok_hash(tok),))
                db.audit("owner", "view_as_end", f"tenant:{pa[0]}", "read-only view ended")
        db.audit("owner", "view_as_end", f"tenant:{pa[0]}", "read-only view ended")
        try: db.sessions_changed()
        except Exception: pass
    if back: resp.set_cookie("opai_session", back, httponly=True, samesite="lax", secure=auth.COOKIE_SECURE, max_age=int(auth.SESSION_TTL))
    else: resp.delete_cookie("opai_session", httponly=True, samesite="lax", secure=auth.COOKIE_SECURE)
    resp.delete_cookie(RETURN_COOKIE, httponly=True, samesite="lax", secure=auth.COOKIE_SECURE)
    return {"ok": True, "ended": bool(pa)}


@router.post("/api/owner/view-as/{tid}")
def start(tid: str, request: Request, resp: Response, _u=Depends(auth.require("console"))):   # console = platform owner only (TENANT_HIDE)
    u = _platform_owner(request)
    t = tenancy.get(tid)
    if not t or t.get("kind") != "client" or t.get("status") != "active": raise HTTPException(404, "No such member workspace.")
    exp = int(time.time()) + MINUTES * 60
    with tenancy.use(t):
        row = (db.q("SELECT * FROM users WHERE demo=0 AND role='owner' ORDER BY id LIMIT 1", one=True)
               or db.q("SELECT * FROM users WHERE demo=0 ORDER BY id LIMIT 1", one=True))
        if not row: raise HTTPException(404, "That workspace has no member account yet.")
        tok = f"T.{tid}.V{exp}." + secrets.token_urlsafe(24)
        db.x("INSERT INTO sessions VALUES(?,?,?)", (db.tok_hash(tok), row["id"], time.time()))   # not auth._session: no member sign-in recorded
        db.audit(u["username"], "view_as_start", f"tenant:{tid}", f"read-only as {row['username']} for {MINUTES} min")
    db.audit(u["username"], "view_as_start", f"tenant:{tid}", f"read-only for {MINUTES} min")
    own = request.cookies.get("opai_session") or ""
    if own and not is_view(own):
        resp.set_cookie(RETURN_COOKIE, own, httponly=True, samesite="lax", secure=auth.COOKIE_SECURE, max_age=MINUTES * 60 + 300)
    resp.set_cookie("opai_session", tok, httponly=True, samesite="lax", secure=auth.COOKIE_SECURE, max_age=MINUTES * 60)
    return {"ok": True, "tenant": tid, "name": t.get("name") or tid, "expires": exp, "read_only": True}
