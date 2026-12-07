"""Per-tenant HTTP surface: /t/<tenant>/...  (mounted on the main app; also runnable pinned to one tenant on its own port).

Every handler binds exactly one tenant (tenancy.use) for its whole body, so its database, vault, settings, KB scope and
calendar are that tenant's only. Sessions are per tenant: a cookie opai_t_<id> scoped to /t/<id>, looked up in that
tenant's own sessions table, so a session minted in tenant A is simply unknown in tenant B (tested).

RBAC (tenant roles = the app's roles): owner does everything; setter/closer can see leads, record replies, propose
bookings and outcomes; only the owner can approve a calendar invite (it may send a real invitation) or change settings."""
from __future__ import annotations
import json, time
from fastapi import APIRouter, Body, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse, PlainTextResponse
from . import auth, db, tenancy, chain, settings, connections
from .live import meta, gcal

router = APIRouter()
SESSION_TTL = 12 * 3600
ROLE_OK = {"view": {"owner", "setter", "closer", "coach"}, "work": {"owner", "setter", "closer"}, "owner": {"owner"}}

def _tenant(tid):
    t = tenancy.get(tid)
    if not t or t["status"] != "active": raise HTTPException(404, "unknown tenant")
    return t

def _tok(request: Request, tid):
    tok = request.cookies.get(f"opai_t_{tid}") or request.headers.get("x-tenant-session")
    # launch48: buyer/programme main-door session is T.<tid>.… — same workspace, so it counts for /t/<tid>/…
    if not tok:
        main = request.cookies.get("opai_session") or request.headers.get("x-session") or ""
        if isinstance(main, str) and main.startswith(f"T.{tid}."): tok = main
    return tok if isinstance(tok, str) and 0 < len(tok) <= 200 else None

def _user(request: Request, tid):
    tok = _tok(request, tid)
    if not tok: return None
    # sweep t981u: the owner's read-only "view as member" session keeps its rules on this door too. The main middleware only sees the
    # opai_session cookie, so the same token sent as x-tenant-session (or as this door's cookie) used to be able to write and never ended.
    from . import view_as
    if view_as.is_view(tok):
        if view_as.expired(tok): return None
        if request.method.upper() not in ("GET", "HEAD", "OPTIONS"):
            raise HTTPException(403, view_as.READ_ONLY.format(name=(tenancy.get(tid) or {}).get("name") or tid))
    r = db.q("SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=? AND s.created>?", (db.tok_hash(tok), time.time() - SESSION_TTL), one=True)
    if r:
        r.pop("pw", None)
        from . import usage; usage.set_user(r.get("username"))
    return r

def _need(request, tid, level):
    u = _user(request, tid)
    if not u: raise HTTPException(401, "Sign in to this workspace first")
    if u["role"] not in ROLE_OK[level]: raise HTTPException(403, f"Role '{u['role']}' can't do that here")
    # sweep t981u: the membership paywall holds on this door as well (it was only checked for the opai_session cookie in the middleware)
    from . import paywall, view_as
    if not view_as.is_view(_tok(request, tid) or ""):
        paid = paywall.tenant_paid(tenancy.get(tid))
        if paid is None: raise HTTPException(503, "We couldn't check your membership just now. Try again in a moment.", headers={"Retry-After": "5"})
        if not paid: raise HTTPException(402, paywall.MSG)
    return u

# ---------------- webhooks (public, signature-verified)
@router.get("/{tid}/webhooks/meta")
def meta_verify(tid: str, request: Request):
    with tenancy.use(_tenant(tid)):
        p = request.query_params
        ch = chain.verify_subscription(p.get("hub.mode"), p.get("hub.verify_token"), p.get("hub.challenge"))
        if ch is None: raise HTTPException(403, "verification failed")
        return PlainTextResponse(ch)

@router.post("/{tid}/webhooks/meta")
async def meta_webhook(tid: str, request: Request):
    t = _tenant(tid)
    raw = await request.body()
    with tenancy.use(t):
        try: r = chain.ingest_webhook(raw, request.headers.get("x-hub-signature-256", ""))
        except chain.SignatureError: raise HTTPException(403, "bad signature")
    return {"ok": True, **r}

# ---------------- auth
@router.post("/{tid}/auth/login")
def login(tid: str, request: Request, resp: Response, p: dict = Body(...)):
    username, password = p.get("username", ""), p.get("password", "")
    if not isinstance(username, str) or not isinstance(password, str) or not username or not password or len(username) > 200 or len(password) > 500:
        raise HTTPException(400, "Enter a username and password")
    from .buyer import client_ip   # G2: the one trusted-hop helper, never the forgeable leftmost X-Forwarded-For
    ip, key = client_ip(request), f"{tid}:{username}"
    dev = request.cookies.get(f"{auth.DEVICE_COOKIE}_{tid}")
    wait = auth.throttled(ip, key, dev)
    if wait: raise HTTPException(429, auth.LOCKED_MSG.format(m=max(1, wait // 60)), headers={"Retry-After": str(wait)})
    with tenancy.use(_tenant(tid)):
        from . import mfa
        code = p.get("code") if isinstance(p.get("code"), str) and len(p.get("code") or "") <= 40 else None
        u, need = mfa.gate_login(username, password, code)   # master e3
        tok = auth._session(u) if u else None
        if not tok and need:
            if code: auth.note_failure(ip, key, dev)
            raise HTTPException(401, mfa.WRONG_CODE if code else mfa.NEED_CODE, headers={"X-MFA-Required": "1"})
        if not tok: auth.note_failure(ip, key, dev); raise HTTPException(401, "Wrong username or password")
        auth.clear_failures(ip, key, dev, signin=True); auth.note_success(ip, key)
        kd = auth.remember_device(key, dev)
        if kd: resp.set_cookie(f"{auth.DEVICE_COOKIE}_{tid}", kd, httponly=True, samesite="lax", path=f"/t/{tid}", secure=auth.COOKIE_SECURE, max_age=auth.DEVICE_TTL)
        resp.set_cookie(f"opai_t_{tid}", tok, httponly=True, samesite="lax", path=f"/t/{tid}", secure=auth.COOKIE_SECURE, max_age=int(auth.SESSION_TTL))
        return {"ok": True}
@router.post("/{tid}/auth/logout")
def logout(tid: str, request: Request, resp: Response):
    with tenancy.use(_tenant(tid)):
        tok = request.cookies.get(f"opai_t_{tid}") or request.headers.get("x-tenant-session")
        if tok: db.x("DELETE FROM sessions WHERE token=?", (db.tok_hash(tok),))
    resp.delete_cookie(f"opai_t_{tid}", path=f"/t/{tid}"); return {"ok": True}
@router.get("/{tid}/me")
def me(tid: str, request: Request):
    t = _tenant(tid)
    with tenancy.use(t):
        u = _need(request, tid, "view")
        return {"user": {k: u[k] for k in ("username", "role", "display")}, "tenant": {k: t[k] for k in ("id", "name", "kind", "kb_scope")},
                "brand": settings.get("brand")}

# ---------------- chain
@router.get("/{tid}/leads")
def leads(tid: str, request: Request):
    with tenancy.use(_tenant(tid)):
        _need(request, tid, "view"); chain.init()
        rows = db.q("SELECT id,leadgen_id,name,email,phone,business,score,tier,stage,qualification,loop_id,created FROM chain_leads ORDER BY id DESC LIMIT 200")
        for r in rows: r["qualification"] = json.loads(r["qualification"] or "{}")
        return {"leads": rows}
@router.post("/{tid}/leads/{lid}/reply")
def reply(tid: str, lid: int, request: Request, p: dict = Body(...)):
    with tenancy.use(_tenant(tid)):
        u = _need(request, tid, "work"); return chain.record_reply(lid, p.get("text", ""), by=u["username"])
@router.post("/{tid}/leads/{lid}/book")
def book(tid: str, lid: int, request: Request, p: dict = Body(...)):
    with tenancy.use(_tenant(tid)):
        u = _need(request, tid, "work")
        try: return chain.propose_booking(lid, p["start"], p["attendee"], by=u["username"])
        except (gcal.BlockedAttendee, gcal.SlotTaken) as e: raise HTTPException(400, str(e))
@router.post("/{tid}/leads/{lid}/outcome")
def outcome(tid: str, lid: int, request: Request, p: dict = Body(...)):
    with tenancy.use(_tenant(tid)):
        u = _need(request, tid, "work"); chain.mark_outcome(lid, p.get("outcome"), by=u["username"]); return {"ok": True}
@router.post("/{tid}/chain/process")
def process(tid: str, request: Request):
    with tenancy.use(_tenant(tid)):
        _need(request, tid, "owner"); return {"processed": chain.process_pending()}
@router.get("/{tid}/calendar/slots")
def slots(tid: str, request: Request, n: int = 4):
    with tenancy.use(_tenant(tid)):
        _need(request, tid, "work"); cal = gcal.for_tenant(); return {"calendar": cal.mode, "slots": gcal.offer_slots(cal, n=min(max(n, 1), 10))}

# ---------------- queue
@router.get("/{tid}/queue")
def queue(tid: str, request: Request, status: str = "pending"):
    with tenancy.use(_tenant(tid)):
        _need(request, tid, "view")
        rows = db.q("SELECT id,agent,kind,channel,recipient,subject,body,meta,status,created FROM queue WHERE status=? ORDER BY id DESC LIMIT 200", (status,))
        for r in rows: r["meta"] = json.loads(r["meta"] or "{}")
        return {"items": rows}
@router.post("/{tid}/queue/{qid}/decide")
def decide(tid: str, qid: int, request: Request, p: dict = Body(...)):
    with tenancy.use(_tenant(tid)):
        u = _need(request, tid, "work")
        if p.get("decision") not in ("approved", "rejected"): raise HTTPException(400, "decision must be approved or rejected")
        item = db.q("SELECT kind FROM queue WHERE id=?", (qid,), one=True)
        if not item: raise HTTPException(404)
        from . import spend_guard as _SG
        if _SG.owner_only_kind(item["kind"]) and u["role"] != "owner":
            raise HTTPException(403, "Only the workspace owner can approve this: it sends, spends or changes a connected account")
        if p.get("decision") == "approved":   # audit 596beae5 item 3: a send with no real recipient can't be approved
            _full = db.q("SELECT * FROM queue WHERE id=?", (qid,), one=True)
            from . import recipients as _rcp
            if _full and _full.get("status") in db.OPEN and _rcp.problem(_full): raise HTTPException(409, _rcp.REFUSAL)
        try:
            with _SG.human_tap(u, "queue", f"queue:{qid}"):   # this request IS the person's tap on this one card
                r = db.decide(qid, p["decision"], u["username"], p.get("note", ""), p.get("body"))
        except PermissionError as e: raise HTTPException(403, str(e))
        if not r: raise HTTPException(404)
        from . import action_safety as _AS
        r["meta"] = json.loads(r["meta"] or "{}")
        if r.get("already_decided"):   # agentichard-v1: a repeat tap never re-runs the booking/delivery
            r["delivery"] = "Nothing new: this was already decided, so nothing ran again."; r["confirmation"] = _AS.confirm(r); return r
        if r["kind"] == "calendar-invite":
            b = db.q("SELECT status,mode,error FROM chain_bookings WHERE queue_id=?", (qid,), one=True) or {}
            e = b.get("error") or ""   # member sees plain words; the provider's raw text stays in the audit log
            r["delivery"] = {"booking": b.get("status"), "calendar": b.get("mode"),
                             "error": (e if e.startswith(("calendar changed", "attendee must", "that address is on")) else _AS.plain(Exception(e))[0]) if e else None}
        elif r["status"] == "approved" and (r["meta"].get("outreach_loop") or (r.get("channel") or "").startswith("instagram")):
            from . import outreach_loop
            r["delivery"] = _AS.safe_deliver(r, outreach_loop.deliver_instagram_mock, "Instagram DM (mock)", u["username"])["text"] \
                if _AS.once(f"deliver:queue:{qid}:0", u["username"]) else "Already delivered from your first tap; not sent again."
        r["confirmation"] = _AS.confirm(r, {"ok": not str(r.get("delivery") or "").startswith("NOT"), "text": r["delivery"] if isinstance(r.get("delivery"), str) else "practice booking"} if r["status"] == "approved" else None)
        return r

# ---------------- reporting, live status, connections (fields-set only), ads insights
@router.get("/{tid}/report")
def report(tid: str, request: Request):
    with tenancy.use(_tenant(tid)):
        _need(request, tid, "view"); return chain.report()
@router.get("/{tid}/live")
def live(tid: str, request: Request):
    with tenancy.use(_tenant(tid)):
        _need(request, tid, "owner")
        return {"meta": meta.gates(), "calendar": gcal.gates(), "live_meta_enabled": settings.get("live_meta_enabled", False),
                "live_calendar_enabled": settings.get("live_calendar_enabled", False), "allowlist": meta.allowlist(),
                "connections": connections.status("meta_ads") + connections.status("google_calendar"),
                "note": "Live switches are flipped only by the platform operator on the box (scripts/tenant_admin.py), never over HTTP."}
@router.get("/{tid}/connections")
def conns(tid: str, request: Request):
    with tenancy.use(_tenant(tid)):
        _need(request, tid, "owner"); return {"connections": connections.status(for_member=True)}      # which fields are set; never values
@router.post("/{tid}/connections/{cid}")
def conn_save(tid: str, cid: str, request: Request, p: dict = Body(...)):
    with tenancy.use(_tenant(tid)):
        u = _need(request, tid, "owner")
        if cid not in connections.CONN: raise HTTPException(404, "unknown connection")
        vals = p.get("values")
        if not isinstance(vals, dict) or set(p) - {"values"}: raise HTTPException(400, "body must be {\"values\": {field: value}}")
        bad = set(vals) - {f["id"] for f in connections.CONN[cid]["fields"]}
        if bad: raise HTTPException(400, f"unknown field(s) for {cid}: {sorted(bad)} (live switches are changed only on the box)")
        connections.save(cid, vals, u["username"]); return connections.status(cid)[0]
@router.get("/{tid}/ads/insights")
def ads_insights(tid: str, request: Request, account: str = "", level: str = "adset"):
    from .adapters import ads as ads_mod
    from . import connectors
    with tenancy.use(_tenant(tid)):
        _need(request, tid, "owner")
        if level not in ("campaign", "adset", "ad"): raise HTTPException(400, "level: campaign | adset | ad")
        try: a = ads_mod.get_adapter(account or None)
        except connectors.NeedsLogin as e: raise HTTPException(409, str(e))
        return ads_mod.practice_payload({"adapter": a.name, "account": account, "rows": a.insights(level)}, a.name == "mock")   # G26

def mount(app: FastAPI):
    app.include_router(router, prefix="/t")

def pinned(tid):
    """A standalone ASGI app serving ONE tenant at '/' (per-tenant port mode): requests are rewritten to /t/<tid>/..."""
    inner = FastAPI(title=f"Operator tenant {tid}", docs_url=None, redoc_url=None, openapi_url=None)
    inner.include_router(router, prefix="/t")
    @inner.get("/t/{x}/healthz")
    def _h(x: str): return {"ok": True, "tenant": tid}
    async def app(scope, receive, send):
        if scope["type"] == "http":
            path = scope["path"]
            if not path.startswith(f"/t/{tid}/"):
                if path.startswith("/t/"):                                         # another tenant's path on this port: not served
                    await JSONResponse({"detail": "not found"}, status_code=404)(scope, receive, send); return
                scope = {**scope, "path": f"/t/{tid}" + (path if path.startswith("/") else "/" + path)}
        await inner(scope, receive, send)
    return app
