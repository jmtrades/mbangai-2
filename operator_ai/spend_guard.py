"""Ad-spend guard (hardening2, 3 Nov 2026): the ONE server-side choke point every ad-platform write passes through.

Covers every system that can touch an ad account: meta_ads (Meta launch / scale / resume / pause), exec_hub ad areas
(Google Ads, TikTok Ads and the one-tap ads fixes for Meta / Google / TikTok) and actions.py (the ads adapters: mock
practice account + MetaGraphAdapter). Practice / simulated accounts go through exactly the same checks as live ones.

Rules (all enforced here, nowhere else can switch them off):
 1. A write runs only after a PERSON's approval tap: the approving HTTP route opens `human_tap(...)` for that one item, and
    approve() refuses anything without it (routines, schedulers, agents, goal runners, swarms, webhooks, the AI itself).
    Only the workspace owner role can approve.
 2. The approval is bound to a fingerprint of the exact action and amount (sha256 of op + params + account + mode). It is
    single use, expires EXEC_WINDOW seconds after the tap, and is re-checked when the write starts: any change -> refused.
    Unapproved requests expire after REQUEST_TTL.
 3. Per-member hard caps (owner-configurable, conservative defaults): max new daily budget added in 24h and max daily budget
    of any one change, max % increase per change, max changes per 24h. Checked at request, at approval and at execution.
 4. Idempotent: execution starts with an atomic cross-process claim (approved -> executing) on the request row; a second
    attempt (double tap, second worker, replay) is refused. A crash leaves 'executing' -> swept to 'interrupted' and NEVER
    re-run automatically.
 5. Fail closed: any error inside the guard blocks the write and the member is told in plain words.
 6. Owner kill switch (global or per member) freezes every ad write instantly, across all workers (file read on each check).
 7. Every request / approval / refusal / execution is in the ad_spend_audit table (and the workspace audit log).
 8. Low-level writers (Graph client, Meta client, exec_hub Http, ads adapters) call require() and refuse with no live ticket.
"""
from __future__ import annotations
from . import swallowed as _sw   # audit 596beae5 item 31: swallowed exceptions on outbound paths are logged
import sys
import contextlib, contextvars, hashlib, json, os, secrets, sqlite3, threading, time
from pathlib import Path
from . import config, db
from . import live_guard as _LG

REQUEST_TTL = 2 * 3600          # an unapproved spend card lasts 2 hours, then needs asking again
EXEC_WINDOW = 5 * 60            # an approval must start executing within 5 minutes of the tap
TAP_MAX_AGE = 60                # a human tap context is valid for this long inside the request that opened it
STALE_EXEC = 15 * 60            # an 'executing' request whose worker is gone (or older than this) is interrupted
DEFAULT_CAPS = {"max_daily_budget": 50.0, "max_increase_pct": 20.0, "max_changes_per_day": 5}
CAP_LIMITS = {"max_daily_budget": (1.0, 100000.0), "max_increase_pct": (1.0, 100.0), "max_changes_per_day": (1, 200)}
RISKS = ("spend", "change", "reduce", "none")   # spend: can raise spend; change: no new spend; reduce: pause; none: paused create, no budget (practice only)

AD_EX_AREAS = {"google_ads", "tiktok_ads", "adsfix_meta", "adsfix_google", "adsfix_tiktok"}

class Blocked(Exception):
    """A refused ad write. str() is the member-facing sentence; kind is machine-readable."""
    def __init__(self, msg, kind="blocked", fix=""):
        super().__init__(msg); self.kind, self.fix = kind, fix
    def public(self): return {"message": str(self), "fix": self.fix, "kind": f"spend_guard:{self.kind}"}
class Duplicate(Blocked): pass

def _wx(*a, **kw):
    """Every spend_guard DB write: refused for a test/smoke/eval process against a live database (live_guard)."""
    _LG.check_db("spend_guard state"); return db.x(*a, **kw)

def _brand():
    try: return config.brand()
    except Exception: _sw.note("spend_guard._brand"); return "MBang AI"

MSG = {
    "frozen": "Ad changes are switched off across {brand} right now (safety freeze), so nothing was changed and nothing was spent. "
              "Your ads keep running exactly as they were; you can still pause anything yourself in your ads manager.",
    "frozen_member": "Ad changes are on a safety hold for your workspace right now, so nothing was changed and nothing was spent. "
                     "Your ads keep running exactly as they were; you can still pause anything yourself in your ads manager.",
    "not_human": "Only you can approve ad spend, with your own tap on the card. I can't approve it, and neither can a routine, "
                 "an automation or anything you paste in. Nothing was changed.",
    "not_owner": "Only the workspace owner can approve changes to ads or ad spend. Nothing was changed.",
    "expired": "That approval has run out (spend approvals only last a short time, for safety), so nothing was changed. "
               "Ask me again and I'll show you a fresh card with the exact numbers.",
    "changed": "The details changed after you saw them, so I stopped. Nothing was changed or spent. "
               "Ask me again and you'll get a fresh card with the exact numbers.",
    "used": "That approval was already used, so I didn't run it twice. Nothing extra was changed or spent.",
    "no_approval": "This needs your approval tap first, so nothing was changed or spent.",
    "closed": "That card is closed (it was stopped, turned down or ran out), so I didn't run it. Nothing was changed or spent. "
              "Ask me again and you'll get a fresh card with the exact numbers.",
    "unknown_amount": "I couldn't confirm exactly what this would spend, so I didn't do it. Nothing was changed.",
    "interrupted": "This stopped partway because the server restarted. I didn't retry it by myself in case it doubled anything. "
                   "Check your ads manager, then ask me again if it's still needed.",
    "error": "Something went wrong in the spend safety check, so I stopped. Nothing was changed or spent.",
    "no_ticket": "Blocked: ad changes can only run from an approved card. Nothing was changed or spent.",
}
def _m(k, **kw): return MSG[k].format(brand=_brand(), **kw)
def _frozen_msg():
    """hardening3: the platform-wide kill switch and a per-workspace hold each get their own message."""
    try: return _m("frozen") if config_all().get("frozen") else _m("frozen_member")
    except Exception: return _m("frozen")

# ------------------------------------------------------------------ global owner config (kill switch + caps), shared by every worker
_CFG = {"mt": None, "v": None}; _CL = threading.Lock()
def _cfg_path() -> Path: return Path(config.DATA_DIR) / "ad_safety.json"
def config_all() -> dict:
    p = _cfg_path()
    try: mt = p.stat().st_mtime_ns
    except OSError: mt = None
    with _CL:
        if mt == _CFG["mt"] and _CFG["v"] is not None: return _CFG["v"]
        v = {}
        if mt is not None:
            try: v = json.loads(p.read_text() or "{}")
            except (OSError, ValueError):
                v = {"frozen": True, "why": "ad_safety.json unreadable: frozen until fixed"}   # fail closed
        v.setdefault("frozen", False); v.setdefault("caps", {}); v.setdefault("tenants", {})
        _CFG.update(mt=mt, v=v); return v

def _save(v, via=None):
    p = _cfg_path(); _LG.check(p, "ad_safety.json", via=via, need_owner_via=True)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(f".tmp{os.getpid()}"); tmp.write_text(json.dumps(v, indent=1, sort_keys=True)); os.chmod(tmp, 0o600); os.replace(tmp, p)
    with _CL: _CFG.update(mt=None, v=None)

def _tid():
    try:
        from . import tenancy
        t = tenancy.current()
        if t and not t.get("legacy"): return str(t["id"])
    except Exception: _sw.note("spend_guard._tid")
    return "_demo" if db.is_demo_db() else "_owner"

def caps(tid=None) -> dict:
    c = config_all(); tid = tid or _tid()
    out = dict(DEFAULT_CAPS)
    if "pytest" in sys.modules and os.environ.get("OPERATOR_AD_CAPS_DEFAULT"):   # test suite only: never honoured by the live server
        try: out.update({k: v for k, v in json.loads(os.environ["OPERATOR_AD_CAPS_DEFAULT"]).items() if k in DEFAULT_CAPS})
        except ValueError: _sw.note("spend_guard.caps")
    out.update({k: v for k, v in (c.get("caps") or {}).items() if k in DEFAULT_CAPS})
    out.update({k: v for k, v in ((c.get("tenants") or {}).get(tid, {}).get("caps") or {}).items() if k in DEFAULT_CAPS})
    return out

def frozen(tid=None) -> bool:
    c = config_all(); tid = tid or _tid()
    return bool(c.get("frozen")) or bool(((c.get("tenants") or {}).get(tid) or {}).get("frozen"))

def set_config(by, *, via=None, frozen_all=None, caps_all=None, tenant=None, tenant_frozen=None, tenant_caps=None):
    """Platform owner only (called from the owner command centre route). Caps are clamped to sane limits."""
    def clean(cs):
        out = {}
        for k, val in (cs or {}).items():
            if k not in DEFAULT_CAPS or val is None: continue
            lo, hi = CAP_LIMITS[k]; val = float(val) if k != "max_changes_per_day" else int(val)
            if not (lo <= val <= hi): raise ValueError(f"{k} must be between {lo} and {hi}")
            out[k] = val
        return out
    _LG.check(_cfg_path(), "ad_safety.json", via=via, need_owner_via=True)   # kill switch/caps: owner screen or CLI only, never tests
    lk = _cfg_path().with_suffix(".lock"); lk.parent.mkdir(parents=True, exist_ok=True)
    import fcntl
    with open(lk, "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        v = json.loads(json.dumps(config_all()))
        if frozen_all is not None: v["frozen"] = bool(frozen_all); v["frozen_by"] = by; v["frozen_at"] = time.time()
        if caps_all: v["caps"] = {**v.get("caps", {}), **clean(caps_all)}
        if tenant:
            t = v["tenants"].setdefault(str(tenant), {})
            if tenant_frozen is not None: t["frozen"] = bool(tenant_frozen)
            if tenant_caps: t["caps"] = {**t.get("caps", {}), **clean(tenant_caps)}
        v.pop("why", None); _save(v, via=via)
    _global_audit(by, "config", via, json.dumps({"frozen_all": frozen_all, "caps_all": caps_all, "tenant": tenant, "tenant_frozen": tenant_frozen, "tenant_caps": tenant_caps}))
    return config_all()

def _global_audit(actor, event, ref, detail):
    try:
        p = Path(config.DATA_DIR) / "ad_safety_audit.jsonl"
        if _LG.refuse_reason(p, "ad_safety audit"): return   # a test process never appends to the live audit log
        if p.exists() and p.stat().st_size > 5_000_000: os.replace(p, p.with_suffix(".jsonl.1"))   # bounded: keep one rotated file
        with open(p, "a") as f: f.write(json.dumps({"ts": time.time(), "actor": actor, "event": event, "ref": ref, "detail": str(detail)[:500]}) + "\n")
    except OSError: _sw.note("spend_guard._global_audit")

# ------------------------------------------------------------------ tables (per workspace database)
_READY = {}
def init():
    p = str(db.path()); k = db._key(p)
    if k is not None and _READY.get(p) == k[:2]: return
    _wx("""CREATE TABLE IF NOT EXISTS spend_requests(id TEXT PRIMARY KEY, system TEXT, ref TEXT, op TEXT, risk TEXT, fp TEXT, amount_after REAL,
            delta REAL, pct REAL, currency TEXT, account TEXT, mode TEXT, preview TEXT, status TEXT, created REAL, by TEXT, qid INTEGER,
            approved_by TEXT, approved_at REAL, nonce TEXT, exec_owner TEXT, exec_at REAL, done_at REAL, error TEXT, UNIQUE(system, ref))""")
    _wx("CREATE INDEX IF NOT EXISTS spend_requests_st ON spend_requests(status, created)")
    _wx("CREATE TABLE IF NOT EXISTS ad_spend_audit(id INTEGER PRIMARY KEY, ts REAL, rid TEXT, system TEXT, ref TEXT, event TEXT, actor TEXT, detail TEXT)")
    k = db._key(p)
    if k: _READY[p] = k[:2]

def _audit(r, event, actor, detail=""):
    try:
        _wx("INSERT INTO ad_spend_audit(ts,rid,system,ref,event,actor,detail) VALUES(?,?,?,?,?,?,?)",
             (time.time(), (r or {}).get("id"), (r or {}).get("system"), (r or {}).get("ref"), event, str(actor)[:80], str(detail)[:1000]))
        db.audit(str(actor)[:80], f"ad_spend_{event}", f"{(r or {}).get('system')}:{(r or {}).get('ref')}", str(detail)[:400])
    except Exception: _sw.note("spend_guard._audit")
    if event in ("blocked", "executed", "approved", "interrupted"):
        _global_audit(actor, event, f"{_tid()}/{(r or {}).get('system')}:{(r or {}).get('ref')}", detail)

def _claim(sql, args):
    """One atomic conditional UPDATE in its own IMMEDIATE transaction (safe across worker processes). Returns rows changed."""
    for i in range(20):
        try:
            with db._lock:
                from . import storage
                c = storage.connect(db.path(), autocommit=True)
                try:
                    c.execute("BEGIN IMMEDIATE"); n = c.execute(sql, args).rowcount; c.execute("COMMIT"); return n
                except Exception:
                    try: c.execute("ROLLBACK")
                    except Exception: _sw.note("spend_guard._claim")
                    raise
                finally: c.close()
        except sqlite3.OperationalError as e:
            if "locked" not in str(e) and "busy" not in str(e): raise
            time.sleep(0.05 * (i + 1))
    raise Blocked(_m("error"), "db_busy")

def fingerprint(system, op, params, account, mode):
    return hashlib.sha256(json.dumps([system, op, params, str(account or ""), mode], sort_keys=True, default=str).encode()).hexdigest()

def get(system, ref):
    init(); return db.q("SELECT * FROM spend_requests WHERE system=? AND ref=?", (system, str(ref)), one=True)

# ------------------------------------------------------------------ caps
def _used_24h(exclude=None):
    t0 = time.time() - 86400
    rows = db.q("SELECT id, risk, delta FROM spend_requests WHERE status IN ('approved','executing','executed','interrupted') AND COALESCE(approved_at, created)>?", (t0,))
    rows = [r for r in rows if r["id"] != exclude]
    return {"changes": sum(1 for r in rows if r["risk"] in ("spend", "change")), "added": round(sum(float(r["delta"] or 0) for r in rows if r["risk"] == "spend" and (r["delta"] or 0) > 0), 2)}

def check_caps(risk, amount_after, delta, pct, currency="", exclude=None):
    """Raises Blocked when a cap would be breached. Pauses (reduce) and paused no-budget creates (none) are never capped."""
    if risk not in ("spend", "change"): return
    c = caps(); u = _used_24h(exclude); cur = f"{currency} " if currency else ""
    if u["changes"] + 1 > int(c["max_changes_per_day"]):
        raise Blocked(f"You've reached today's safety limit of {int(c['max_changes_per_day'])} ad changes, so nothing was changed. "
                      "The limit resets 24 hours after your earliest change today.", "cap_changes")
    if risk != "spend": return
    if amount_after is None or delta is None: raise Blocked(_m("unknown_amount"), "unknown_amount")
    if amount_after > c["max_daily_budget"] + 1e-9:
        raise Blocked(f"That would set a daily budget of {cur}{amount_after:,.2f}, above your safety limit of {cur}{c['max_daily_budget']:,.2f} a day, "
                      "so nothing was changed. Try a smaller amount, or ask the platform owner to raise your limit.", "cap_daily")
    if delta > 0 and u["added"] + delta > c["max_daily_budget"] + 1e-9:
        left = max(0.0, c["max_daily_budget"] - u["added"])
        raise Blocked(f"That would add {cur}{delta:,.2f}/day on top of {cur}{u['added']:,.2f}/day already added in the last 24 hours, above your "
                      f"safety limit of {cur}{c['max_daily_budget']:,.2f}/day, so nothing was changed. You can add up to {cur}{left:,.2f}/day right now.", "cap_daily")
    if pct is not None and pct > c["max_increase_pct"] + 1e-6:
        raise Blocked(f"That's a {pct:.0f}% jump in one go. Your safety limit is {c['max_increase_pct']:.0f}% per change, so nothing was changed. "
                      f"Raise it by {c['max_increase_pct']:.0f}% or less; you can go again tomorrow.", "cap_pct")

# ------------------------------------------------------------------ request (dry-run preview)
def register(system, ref, op, params, *, risk, amount_after=None, delta=None, pct=None, currency="", account="", mode="practice",
             by="", before=None, after=None, text=""):
    """Record a proposed ad write and return its before/after preview. Raises Blocked (nothing queued) if frozen or over a cap."""
    init()
    if risk not in RISKS: raise Blocked(_m("error"), "bad_risk")
    rid = "sg_" + secrets.token_hex(6)
    fp = fingerprint(system, op, params, account, mode)
    prev = {"op": op, "risk": risk, "mode": mode, "currency": currency, "before": before, "after": after, "amount_after": amount_after, "delta": delta,
            "pct": pct, "text": text, "caps": caps(), "fingerprint": fp[:12], "expires_in_s": REQUEST_TTL, "approval_valid_s": EXEC_WINDOW,
            "dry_run": True, "note": "Dry run: nothing has been changed or spent. This runs only after your tap, exactly as shown."}
    r = {"id": rid, "system": system, "ref": str(ref)}
    try:
        if frozen(): raise Blocked(_frozen_msg(), "frozen")
        check_caps(risk, amount_after, delta, pct, currency)
    except Blocked as e:
        _audit(r, "blocked", by or "system", f"at request: {e.kind}: {op} after={amount_after} delta={delta} pct={pct}"); raise
    _wx("INSERT OR REPLACE INTO spend_requests(id,system,ref,op,risk,fp,amount_after,delta,pct,currency,account,mode,preview,status,created,by) "
         "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
         (rid, system, str(ref), op, risk, fp, amount_after, delta, pct, currency, str(account or ""), mode, json.dumps(prev, default=str), "awaiting", time.time(), by))
    _audit(r, "requested", by or "system", f"{op} {mode} risk={risk} after={amount_after} delta={delta} pct={pct}")
    return prev

def link_queue(system, ref, qid):
    try: init(); _wx("UPDATE spend_requests SET qid=? WHERE system=? AND ref=?", (qid, system, str(ref)))
    except Exception: _sw.note("spend_guard.link_queue")

def preview(system, ref):
    r = get(system, ref)
    return json.loads(r["preview"]) if r and r.get("preview") else None

# ------------------------------------------------------------------ the human tap
_TAP = contextvars.ContextVar("spend_guard_tap", default=None)
@contextlib.contextmanager
def human_tap(user, via, ref):
    """Opened ONLY by the HTTP routes a person taps (card approve, approval queue). ref: 'meta:<id>' | 'ex:<id>' | 'queue:<qid>'."""
    tok = _TAP.set({"user": (user or {}).get("username") or (user or {}).get("email") or "", "role": (user or {}).get("role"),
                    "via": via, "ref": str(ref), "at": time.monotonic(), "thread": threading.get_ident()})
    try: yield
    finally: _TAP.reset(tok)

def _tap_ok(r, user):
    t = _TAP.get()
    if not t or t.get("thread") != threading.get_ident() or time.monotonic() - t["at"] > TAP_MAX_AGE: return False, "not_human"
    if t.get("role") != "owner": return False, "not_owner"
    who = (user or {}).get("username") or (user or {}).get("email") or ""
    if who and t["user"] and who != t["user"]: return False, "not_human"
    refs = {f"{r['system']}:{r['ref']}"} | ({f"queue:{r['qid']}"} if r.get("qid") else set())
    if t["ref"] not in refs: return False, "not_human"
    return True, ""

def owner_only_kind(kind) -> bool:
    """hardening3: queue cards only the workspace owner may approve: anything outgoing, spending or account-affecting
    (ad writes, every executor-hub action ex-*, external-system changes, calendar invites)."""
    k = kind or ""
    return (ad_kind(k) or k.startswith("ex-") or k.endswith("-change") or k in ("calendar-invite", "calendar-book")
            or k in ("flow-publish", "flow-activate", "flow-crm-proposal") or k.startswith("brain-"))   # OB-5: operator brain changes   # automation flows touching outside accounts

def ad_kind(kind) -> bool:
    """Queue item kinds that are ad writes (their approval tap is a spend approval)."""
    k = kind or ""
    return k.startswith("meta-") or k in ("ads-change", "brain-ads") or (k.startswith("ex-") and k[3:] in AD_EX_AREAS)   # brain-ads: OB-5

def check_queue_tap(qid):
    """db.decide calls this before it marks an ad queue card approved: no person's tap on THIS card -> PermissionError, nothing changes."""
    t = _TAP.get()
    ok = bool(t) and t.get("thread") == threading.get_ident() and time.monotonic() - t["at"] <= TAP_MAX_AGE and t["ref"] == f"queue:{qid}"
    if not ok:
        _audit({"system": "queue", "ref": qid}, "blocked", (t or {}).get("user") or "system", "approve without a person's tap on this card")
        raise PermissionError(_m("not_human"))
    if t.get("role") != "owner":
        _audit({"system": "queue", "ref": qid}, "blocked", t.get("user"), "approve by a non-owner")
        raise PermissionError(_m("not_owner"))

def approve(system, ref, user, fp_now):
    """The person's tap. Returns the approval nonce. Raises Blocked (and the caller must not run anything)."""
    init(); r = get(system, ref)
    who = (user or {}).get("username") or (user or {}).get("email") or (_TAP.get() or {}).get("user") or "?"
    try:
        if not r: raise Blocked(_m("no_approval"), "no_request")
        ok, why = _tap_ok(r, user)
        if not ok: raise Blocked(_m(why), why)
        if r["status"] != "awaiting": raise Duplicate(_m("used"), "used") if r["status"] in ("approved", "executing", "executed") else Blocked(_m("expired" if r["status"] == "expired" else "closed"), r["status"])
        if time.time() - r["created"] > REQUEST_TTL:
            _claim("UPDATE spend_requests SET status='expired' WHERE id=? AND status='awaiting'", (r["id"],)); raise Blocked(_m("expired"), "expired")
        if fp_now != r["fp"]:
            _claim("UPDATE spend_requests SET status='void', error='changed before approval' WHERE id=? AND status='awaiting'", (r["id"],)); raise Blocked(_m("changed"), "changed")
        if frozen(): raise Blocked(_frozen_msg(), "frozen")
        check_caps(r["risk"], r["amount_after"], r["delta"], r["pct"], r["currency"], exclude=r["id"])
        nonce = secrets.token_hex(12)
        if _claim("UPDATE spend_requests SET status='approved', approved_by=?, approved_at=?, nonce=? WHERE id=? AND status='awaiting'",
                  (who, time.time(), nonce, r["id"])) != 1:
            raise Duplicate(_m("used"), "used")
    except Blocked as e:
        _audit(r or {"system": system, "ref": ref}, "blocked", who, f"at approval: {e.kind}"); raise
    _audit(r, "approved", who, f"{r['op']} after={r['amount_after']} delta={r['delta']} fp={r['fp'][:12]} via={(_TAP.get() or {}).get('via')}")
    return nonce

def reject(system, ref, user, why="rejected"):
    init(); r = get(system, ref)
    if not r: return
    if _claim("UPDATE spend_requests SET status=? WHERE id=? AND status IN ('awaiting','approved')", (why, r["id"])):
        _audit(r, why, (user or {}).get("username") or "owner", r["op"])

def close(system, ref, why="expired"):
    reject(system, ref, {"username": "system"}, why)

# ------------------------------------------------------------------ execution ticket
_TICKET = contextvars.ContextVar("spend_guard_ticket", default=None)
def _me():
    from .proc_start import pstart   # /proc on Linux (unchanged); GetProcessTimes on Windows
    st = pstart(os.getpid()) or "0"
    return f"{os.getpid()}:{st}"

@contextlib.contextmanager
def execute(system, ref, fp_now, actor="approved"):
    """Wraps the actual writes for one approved request. Atomic single-use claim + every re-check; sets the ticket require() needs.
    Raises Duplicate if it already ran / is running (callers must then change nothing), Blocked for every other refusal."""
    init(); r = get(system, ref)
    try:
        if not r: raise Blocked(_m("no_approval"), "no_request")
        if r["status"] in ("executing", "executed", "interrupted"): raise Duplicate(_m("used"), "used")
        if r["status"] in ("failed", "void", "expired", "rejected"): raise Blocked(_m("closed"), "closed")
        if r["status"] != "approved" or not r.get("nonce"): raise Blocked(_m("no_approval"), "not_approved")
        if time.time() - float(r["approved_at"] or 0) > EXEC_WINDOW:
            _claim("UPDATE spend_requests SET status='expired' WHERE id=? AND status='approved'", (r["id"],)); raise Blocked(_m("expired"), "approval_expired")
        if fp_now != r["fp"]:
            _claim("UPDATE spend_requests SET status='void', error='changed after approval' WHERE id=? AND status='approved'", (r["id"],)); raise Blocked(_m("changed"), "changed")
        if frozen(): raise Blocked(_frozen_msg(), "frozen")
        check_caps(r["risk"], r["amount_after"], r["delta"], r["pct"], r["currency"], exclude=r["id"])
        if _claim("UPDATE spend_requests SET status='executing', exec_owner=?, exec_at=? WHERE id=? AND status='approved' AND nonce=?",
                  (_me(), time.time(), r["id"], r["nonce"])) != 1:
            raise Duplicate(_m("used"), "used")
    except Blocked as e:
        _audit(r or {"system": system, "ref": ref}, "blocked", actor, f"at execution: {e.kind}"); raise
    _audit(r, "executing", actor, r["op"])
    tok = _TICKET.set({"rid": r["id"], "system": system, "ref": str(ref), "op": r["op"]})
    try:
        yield r
    except BaseException as e:
        _TICKET.reset(tok)
        _claim("UPDATE spend_requests SET status='failed', done_at=?, error=? WHERE id=? AND status='executing'", (time.time(), f"{type(e).__name__}: {str(e)[:200]}", r["id"]))
        _audit(r, "failed", actor, f"{type(e).__name__}: {str(e)[:200]}"); raise
    _TICKET.reset(tok)
    _claim("UPDATE spend_requests SET status='executed', done_at=? WHERE id=? AND status='executing'", (time.time(), r["id"]))
    _audit(r, "executed", actor, f"{r['op']} after={r['amount_after']} delta={r['delta']}")

@contextlib.contextmanager
def no_spend(system, ref, op, params, account="", mode="practice", by="agent"):
    """Practice-only, no-approval writes that cannot spend (a PAUSED create with no budget on the mock account). Still audited,
    still frozen by the kill switch, still single use."""
    init()
    if mode != "practice": raise Blocked(_m("no_approval"), "no_spend_live")
    if frozen():
        _audit({"system": system, "ref": ref}, "blocked", by, "no-spend write: frozen"); raise Blocked(_frozen_msg(), "frozen")
    rid = "sg_" + secrets.token_hex(6); now = time.time()
    try:
        _wx("INSERT INTO spend_requests(id,system,ref,op,risk,fp,status,created,by,approved_by,approved_at,exec_owner,exec_at,mode,account) "
             "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (rid, system, str(ref), op, "none", fingerprint(system, op, params, account, mode), "executing", now, by,
                                                    "n/a (no spend)", now, _me(), now, mode, str(account or "")))
    except sqlite3.IntegrityError:
        raise Duplicate(_m("used"), "used")
    r = {"id": rid, "system": system, "ref": str(ref), "op": op}
    _audit(r, "executing", by, f"{op} (practice, paused, no budget)")
    tok = _TICKET.set({"rid": rid, "system": system, "ref": str(ref), "op": op, "no_spend": True})
    try: yield r
    except BaseException as e:
        _TICKET.reset(tok); _wx("UPDATE spend_requests SET status='failed', done_at=?, error=? WHERE id=?", (time.time(), type(e).__name__, rid)); raise
    _TICKET.reset(tok); _wx("UPDATE spend_requests SET status='executed', done_at=? WHERE id=?", (time.time(), rid)); _audit(r, "executed", by, op)

def require(where, *, spends=True):
    """Called by every low-level ad writer right before it writes. No ticket (or frozen) -> Blocked. A no-spend ticket can't
    cover a write that could spend."""
    t = _TICKET.get()
    if t is None:
        _audit({"system": "lowlevel", "ref": where}, "blocked", "system", f"write without an approved ticket: {where}")
        raise Blocked(_m("no_ticket"), "no_ticket")
    if t.get("no_spend") and spends:
        _audit({"system": t["system"], "ref": t["ref"]}, "blocked", "system", f"spend write under a no-spend ticket: {where}")
        raise Blocked(_m("no_ticket"), "no_ticket")
    if frozen():
        _audit({"system": t["system"], "ref": t["ref"]}, "blocked", "system", f"frozen mid-run: {where}")
        raise Blocked(_frozen_msg(), "frozen")
    return t

def active(): return _TICKET.get()

_SAFE_STATUS = {"PAUSED", "DELETED", "ARCHIVED", "DISABLE", "DISABLED", "REMOVED"}
_BUDGET_KEYS = ("daily_budget", "lifetime_budget", "budget", "bid_amount", "bid", "spend_cap", "budget_mode", "amount_micros")
def write_spends(data) -> bool:
    """Can this write raise spend? Only a pure pause / delete / archive with no budget or bid field counts as 'no'."""
    d = data or {}
    if any(k in d for k in _BUDGET_KEYS): return True
    st = str(d.get("status") or d.get("operation_status") or "").upper()
    return not (st in _SAFE_STATUS and set(d) <= {"status", "operation_status", "access_token", "appsecret_proof"})

@contextlib.contextmanager
def internal(where):
    """Rollback of a failed launch (deleting the objects it just created, in the same approved run) is already covered by the
    run's ticket; this exists only for the cleanup path when the ticket is gone (fail-safe direction only: delete/pause)."""
    t = _TICKET.get()
    if t is not None: yield t; return
    tok = _TICKET.set({"rid": None, "system": "cleanup", "ref": where, "op": "cleanup", "no_spend": True})
    try: yield None
    finally: _TICKET.reset(tok)

# ------------------------------------------------------------------ crash / stall recovery
SYSTEM_ROWS = {"meta": ("meta_actions", "running"), "ex": ("ex_actions", "running"), "actions": ("actions", "approved")}
def _alive(owner):
    try:
        pid, st = owner.split(":"); pid = int(pid)
        from .proc_start import pstart
        cur = pstart(pid)
        return cur is not None and cur == st
    except Exception: _sw.note("spend_guard._alive"); return False

def sweep(now=None):
    """Scheduler / startup: expire stale requests, mark crashed executions 'interrupted' (never re-run), and close the matching
    system rows so nothing sits 'running' forever. Returns how many rows it touched."""
    init(); now = now or time.time(); n = 0
    for r in db.q("SELECT * FROM spend_requests WHERE status='awaiting' AND created<?", (now - REQUEST_TTL,)):
        n += _claim("UPDATE spend_requests SET status='expired' WHERE id=? AND status='awaiting'", (r["id"],))
    for r in db.q("SELECT * FROM spend_requests WHERE status='approved' AND approved_at<?", (now - EXEC_WINDOW,)):
        if _claim("UPDATE spend_requests SET status='expired' WHERE id=? AND status='approved'", (r["id"],)):   # approved but never started (worker died first)
            n += 1; _audit(r, "expired", "system", "approved but never started"); _close_system_row(r["system"], r["ref"], "expired")
    for r in db.q("SELECT * FROM spend_requests WHERE status='executing'"):
        if _alive(r.get("exec_owner") or "") and now - float(r["exec_at"] or 0) < STALE_EXEC: continue
        if _claim("UPDATE spend_requests SET status='interrupted', done_at=?, error='worker stopped mid-run' WHERE id=? AND status='executing'", (now, r["id"])):
            n += 1; _audit(r, "interrupted", "system", f"{r['op']} owner={r.get('exec_owner')}"); _close_system_row(r["system"], r["ref"])
    return n

def _close_system_row(system, ref, why="interrupted"):
    err = json.dumps({"message": _m(why), "fix": "", "kind": f"spend_guard:{why}"})
    try:
        if system == "meta": _wx("UPDATE meta_actions SET status='failed', error=? WHERE id=? AND status='running'", (err, ref))
        elif system == "ex": _wx("UPDATE ex_actions SET status='failed', error=? WHERE id=? AND status='running'", (err, ref))
        elif system == "actions": _wx("UPDATE actions SET status='failed', error=? WHERE id=? AND status='approved'", (_m(why), int(ref)))
    except Exception: _sw.note("spend_guard._close_system_row")

# ------------------------------------------------------------------ views
def status():
    init(); c = caps(); u = _used_24h()
    return {"frozen": frozen(), "caps": c, "used_24h": u, "request_ttl_s": REQUEST_TTL, "approval_valid_s": EXEC_WINDOW,
            "rules": ["Every ad change waits for your own tap; nothing automatic can approve it.",
                      f"An approval is for that exact change and amount, works once, and runs within {EXEC_WINDOW // 60} minutes or not at all.",
                      f"Safety limits: up to {c['max_daily_budget']:g}/day added per 24h, at most {c['max_increase_pct']:g}% per raise, {int(c['max_changes_per_day'])} changes per 24h."]}

def recent(limit=50):
    init(); return db.q("SELECT ts,rid,system,ref,event,actor,detail FROM ad_spend_audit ORDER BY id DESC LIMIT ?", (int(limit),))


def global_audit_tail(n=100):
    p = Path(config.DATA_DIR) / "ad_safety_audit.jsonl"
    try: lines = p.read_text().splitlines()[-int(n):]
    except OSError: return []
    out = []
    for ln in reversed(lines):
        try: out.append(json.loads(ln))
        except ValueError: _sw.note("spend_guard.global_audit_tail")
    return out
