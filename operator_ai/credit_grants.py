"""LAUNCH_TODAY L-41 (sweep E-11 / NEW-35), option B: owner-set launch credit grants.

The free plan gives 500 credits a month while a funnel build costs 1,100 and a webinar build 1,650, and paid plans aren't open, so
no member could build either at launch. Whether to open Stripe live (option A) is Junior's decision; this is option B, built so he
can choose it with no env flip:

- A grant is data in the platform registry (credit_grants), created only by the platform owner. Default: no grant exists.
- Each member gets a grant at most once: credit_grant_applications has PRIMARY KEY(grant_id, tenant_id) and the insert is the
  idempotency key (20 concurrent sign-ups can't apply it twice).
- Billing v2: the credits land as a "launch" lot with the grant's expiry, spent before paid (top-up) credits. Billing v1 (legacy
  wallet): added to the balance; v1 has no lot expiry, so expiry is enforced only on v2 (said in HANDOFF).
- Applied at sign-up and lazily when the member reads their credits; pausing a grant (active=0) stops new applications.
- The member's Credits page text comes from price_book prices, never hard-coded numbers.

MASTER_FINAL PART 4 (section 4.2): a grant can recur monthly. A monthly grant has no end date of its own; each member gets one lot per
allowance cycle (credit_grant_cycles PRIMARY KEY(grant_id, tenant_id, cycle_start) is the idempotency key), it expires at that cycle's
end and never rolls over. applies_to "programme_members" limits it to MBang programme members. TEMPLATES holds the owner screen's
"Free monthly allowance" (6,500 a month, programme members); nothing is created by default.
"""
import json
import time

APPLIES = ("new_members", "all_members", "list", "programme_members")
RECUR = ("none", "monthly")
TEMPLATES = {"free_monthly_allowance": {"name": "Free monthly allowance", "amount": 6500, "applies_to": "programme_members", "recurrence": "monthly",
                                        "reason": "MASTER_FINAL 4.2: with the plan's 500, programme members get 7,000 credits a month"}}
DAY = 86400


def _reg(sql, args=(), one=False, write=False):
    from . import tenancy
    if not write:
        return tenancy.registry_read(sql, args, one=one)
    return tenancy.reg_exec(sql, args, one=one, write=write)


def init():
    # Both grant application and display run on the Credits page. Check
    # the actual registry (also after restores) before taking DDL locks.
    if _reg("""SELECT 1 AS ready FROM pragma_table_info('credit_grants')
               WHERE name='recurrence' AND 3=(
                   SELECT count(*) FROM sqlite_master WHERE type='table'
                   AND name IN ('credit_grants','credit_grant_applications','credit_grant_cycles')
               )""", one=True):
        return
    _reg("CREATE TABLE IF NOT EXISTS credit_grants(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, amount REAL, applies_to TEXT, "
         "members TEXT, starts_at REAL, expires_at REAL, per_member_once INTEGER DEFAULT 1, reason TEXT, created_by TEXT, "
         "created_at REAL, active INTEGER DEFAULT 1)", write=True)
    _reg("CREATE TABLE IF NOT EXISTS credit_grant_applications(grant_id INTEGER, tenant_id TEXT, amount REAL, applied_at REAL, "
         "expires_at REAL, PRIMARY KEY(grant_id, tenant_id))", write=True)
    _reg("CREATE TABLE IF NOT EXISTS credit_grant_cycles(grant_id INTEGER, tenant_id TEXT, cycle_start REAL, amount REAL, applied_at REAL, "
         "expires_at REAL, PRIMARY KEY(grant_id, tenant_id, cycle_start))", write=True)
    try: _reg("ALTER TABLE credit_grants ADD COLUMN recurrence TEXT DEFAULT 'none'", write=True)
    except Exception: pass   # already there


def _row(g):
    if not g: return None
    g = dict(g); g["members"] = json.loads(g.get("members") or "[]"); g["active"] = bool(g.get("active"))
    g["recurrence"] = g.get("recurrence") or "none"; return g


def create(name, amount, applies_to="new_members", members=None, starts_at=None, expires_at=None, expires_days=None, reason="", by="owner",
           recurrence="none"):
    init()
    amount = float(amount)
    if not (0 < amount <= 100000): raise ValueError("amount must be between 1 and 100,000 credits")
    if applies_to not in APPLIES: raise ValueError("applies_to must be new_members, all_members, programme_members or list")
    recurrence = str(recurrence or "none")
    if recurrence not in RECUR: raise ValueError("recurrence must be none or monthly")
    if recurrence == "monthly" and (expires_at is not None or expires_days): raise ValueError("a monthly grant ends each cycle; pause it to stop it")
    members = [str(m) for m in (members or [])][:500]
    if applies_to == "list" and not members: raise ValueError("list the member workspaces this grant is for")
    now = time.time(); starts_at = float(starts_at or now)
    if expires_at is None and expires_days: expires_at = starts_at + float(expires_days) * DAY
    if expires_at is not None and float(expires_at) <= starts_at: raise ValueError("the grant must end after it starts")
    gid = _reg("INSERT INTO credit_grants(name, amount, applies_to, members, starts_at, expires_at, per_member_once, reason, created_by, created_at, active, recurrence) "
               "VALUES(?,?,?,?,?,?,1,?,?,?,1,?)", (str(name or "Launch credits")[:80], amount, applies_to, json.dumps(members), starts_at,
                                                    float(expires_at) if expires_at is not None else None, str(reason or "")[:300], by, now, recurrence), write=True)
    _audit(by, "credit_grant_created", gid, f"{amount:g} credits, {applies_to}, {recurrence}")
    return get(gid)


def get(gid):
    init(); return _row(_reg("SELECT * FROM credit_grants WHERE id=?", (int(gid),), one=True))


def set_active(gid, active, by="owner"):
    init()
    if not get(gid): raise LookupError("no such grant")
    _reg("UPDATE credit_grants SET active=? WHERE id=?", (int(bool(active)), int(gid)), write=True)
    _audit(by, "credit_grant_" + ("resumed" if active else "paused"), gid, "")
    return get(gid)


def _audit(by, what, gid, detail):
    try:
        from . import db
        db.audit(by, what, f"credit_grant:{gid}", detail)
    except Exception: pass


def _eligible(g, t, now):
    if not g["active"] or now < (g["starts_at"] or 0) or (g["expires_at"] and now >= g["expires_at"]): return False
    if not t or t.get("kind") != "client" or t.get("status") != "active" or t.get("legacy"): return False
    if g["applies_to"] == "new_members": return (t.get("created") or 0) >= (g["starts_at"] or 0)
    if g["applies_to"] == "list": return t["id"] in g["members"]
    if g["applies_to"] == "programme_members":
        from . import tenancy
        with tenancy.use(t): return tenancy.is_programme()
    return True


def eligible_count(g, now=None):
    from . import tenancy
    now = now or time.time()
    return sum(1 for t in tenancy.all_tenants() if _eligible(g, t, now))


def exposure(g, now=None):
    """What the grant could cost: amount x members eligible now (+ per future sign-up for a new-members grant)."""
    n = eligible_count(g, now)
    try:
        from . import price_book
        wc = price_book.worst_credit_usd()
    except Exception: wc = 0.0
    return {"eligible_now": n, "credits_now": round(g["amount"] * n, 2), "per": "month" if g.get("recurrence") == "monthly" else "once",
            "worst_case_usd": round(g["amount"] * n * wc, 2),   # 4.5: eligible members x amount x worst-case AI cost per credit
            "per_new_member": g["amount"] if g["applies_to"] in ("new_members", "all_members", "programme_members") else 0}


def listing():
    init(); out = []
    for g in (_row(r) for r in _reg("SELECT * FROM credit_grants ORDER BY id DESC")):
        a = _reg("SELECT COUNT(*) n, COALESCE(SUM(amount),0) s FROM credit_grant_applications WHERE grant_id=?", (g["id"],), one=True)
        out.append({**g, "applied_to": a["n"], "credits_given": a["s"], "exposure": exposure(g)})
    return out


def apply_for(tid, now=None):
    """Give this member workspace every active grant it's eligible for and hasn't had. Idempotent. Returns credits given now."""
    from . import tenancy
    init(); now = now or time.time()
    t = tenancy.get(tid)
    if not t: return 0
    given = 0
    for g in (_row(r) for r in _reg("SELECT * FROM credit_grants WHERE active=1")):
        if not _eligible(g, t, now): continue
        if g["recurrence"] == "monthly":
            given += _apply_monthly(g, t, tid, now); continue
        if not _reg("INSERT OR IGNORE INTO credit_grant_applications(grant_id, tenant_id, amount, applied_at, expires_at) VALUES(?,?,?,?,?)",
                    (g["id"], tid, g["amount"], now, g["expires_at"]), write="rowcount"): continue   # already had it
        try:
            with tenancy.use(t): _credit(g, tid, now)
            given += g["amount"]
        except Exception as e:   # nothing was credited: take the claim back so a later read retries
            _reg("DELETE FROM credit_grant_applications WHERE grant_id=? AND tenant_id=?", (g["id"], tid), write=True)
            _audit("system", "credit_grant_apply_error", g["id"], f"{tid}: {type(e).__name__}")
    return given


def cycle(tid, now=None):
    """(start, end) of this member's allowance cycle containing `now`, stepped from their wallet's cycle (never moves the wallet)."""
    from . import credits, tenancy
    now = now or time.time(); t = tenancy.get(tid)
    with tenancy.use(t):
        w = credits._wallet()
    cs, ce, day = float(w["cycle_start"]), float(w["cycle_end"]), int(w.get("anchor_day") or time.gmtime(w["cycle_start"]).tm_mday)
    while now >= ce: cs, ce = ce, credits._add_month(ce, day)
    return cs, ce


def _apply_monthly(g, t, tid, now):
    from . import tenancy
    cs, ce = cycle(tid, now)
    if not _reg("INSERT OR IGNORE INTO credit_grant_cycles(grant_id, tenant_id, cycle_start, amount, applied_at, expires_at) VALUES(?,?,?,?,?,?)",
                (g["id"], tid, cs, g["amount"], now, ce), write="rowcount"): return 0   # already had it this cycle
    try:
        with tenancy.use(t): _credit(g, tid, now, expires_at=ce, eid=f"grant:{g['id']}:{tid}:{int(cs)}")
        return g["amount"]
    except Exception as e:
        _reg("DELETE FROM credit_grant_cycles WHERE grant_id=? AND tenant_id=? AND cycle_start=?", (g["id"], tid, cs), write=True)
        _audit("system", "credit_grant_apply_error", g["id"], f"{tid}: {type(e).__name__}")
        return 0


def _credit(g, tid, now, expires_at=None, eid=None):
    from . import credits
    why = f"Launch credits from MBang ({g['name']})"
    expires_at = expires_at if expires_at is not None else g["expires_at"]
    if credits._v2():
        days = max(1 / 24, (expires_at - time.time()) / DAY) if expires_at else None   # _v2_grant counts from the real clock
        credits._v2_grant(g["amount"], by="grant", why=why, source="launch", expires_days=days, eid=eid or f"grant:{g['id']}:{tid}")
    else:
        credits.grant(g["amount"], by="grant", why=why)
    _audit("grant", "credit_grant_applied", g["id"], f"{tid}: {g['amount']:g}")


def member_view(tid, now=None):
    """The Credits page line for this member: their grant (amount, end date) and what it covers, from the price book. None if none."""
    init(); now = now or time.time()
    monthly = _reg("SELECT c.amount, c.expires_at, g.name FROM credit_grant_cycles c JOIN credit_grants g ON g.id=c.grant_id "
                   "WHERE c.tenant_id=? AND c.cycle_start<=? AND c.expires_at>? ORDER BY c.applied_at", (tid, now, now))
    rows = _reg("SELECT a.amount, a.expires_at, g.name FROM credit_grant_applications a JOIN credit_grants g ON g.id=a.grant_id "
                "WHERE a.tenant_id=? AND (a.expires_at IS NULL OR a.expires_at>?) ORDER BY a.applied_at", (tid, now))
    if monthly and not rows:
        amount = sum(r["amount"] for r in monthly); ends = min(r["expires_at"] for r in monthly)
        until = time.strftime('%d %b %Y', time.gmtime(ends)).lstrip('0')
        return {"amount": amount, "expires_at": ends, "monthly": True, "covers": covers(amount),
                "label": f"{monthly[0]['name']}: {amount:,.0f} this month (renews {until})"}
    if not rows: return None
    amount = sum(r["amount"] for r in rows); ends = min((r["expires_at"] for r in rows if r["expires_at"]), default=None)
    until = f" (until {time.strftime('%d %b %Y', time.gmtime(ends)).lstrip('0')})" if ends else ""
    return {"amount": amount, "expires_at": ends, "label": f"Launch credits: {amount:,.0f}{until}", "covers": covers(amount)}


def health(now=None):
    """C-01: can a brand-new member (signed up now, free plan) afford one funnel build and one webinar build today? Counts the free
    plan's monthly credits plus every active grant that reaches a new self-serve member (new_members / all_members). Owner only."""
    from . import credits, price_book
    init(); now = now or time.time()
    need = price_book.action_credits("funnel_build") + price_book.action_credits("webinar_build")
    try: plan = float((credits.config()["plans"].get("free") or {}).get("monthly_credits") or 0)
    except Exception: plan = 0.0
    gs = [g for g in (_row(r) for r in _reg("SELECT * FROM credit_grants WHERE active=1"))
          if g["applies_to"] in ("new_members", "all_members") and now >= (g["starts_at"] or 0) and not (g["expires_at"] and now >= g["expires_at"])]
    have = plan + sum(float(g["amount"] or 0) for g in gs)
    ok = have >= need
    if not gs: line = (f"No active grant reaches new members: a new member has {have:,.0f} credits, a funnel and a webinar build need {need:,.0f}. "
                       "Create one on Credits > Launch credits (docs/launch/RUNBOOK.md).")
    elif ok: line = f"New members get {have:,.0f} credits: covers one funnel and one webinar build ({need:,.0f})."
    else: line = f"New members get {have:,.0f} credits: {need - have:,.0f} short of one funnel and one webinar build ({need:,.0f})."
    return {"new_member_covered": ok, "new_member_credits": have, "needed": need, "plan_credits": plan,
            "grants": [{"id": g["id"], "name": g["name"], "amount": g["amount"], "applies_to": g["applies_to"], "recurrence": g["recurrence"]} for g in gs],
            "line": line}


def covers(amount):
    """'enough for one funnel build and one webinar build', from the real prices."""
    try:
        from . import price_book
        f, w = price_book.action_credits("funnel_build"), price_book.action_credits("webinar_build")
    except Exception: f = w = None
    if f and w and amount >= f + w: return "Enough for one funnel build and one webinar build."
    if f and w and amount >= max(f, w): return "Enough for one funnel build or one webinar build."
    if f and amount >= f: return "Enough for one funnel build."
    return ""


def needs_line(kind, cost, balance, *, plan=None):
    """No grant and not enough credits: the plain sentence, never a dead button."""
    if balance >= cost: return None
    tail = "Paid plans open soon."
    try:   # sweep t981u: a paying member is not told paid plans "open soon"
        from . import credits, whop_billing
        membership_checkout = whop_billing.provider() in ("whop", "commas")
        if membership_checkout and plan is None:
            plan = (credits._wallet() or {}).get("plan")
        if membership_checkout and plan == "membership": tail = "Your allowance refreshes each month; the Credits page shows the date."
    except Exception: pass
    return f"This build needs {cost:,.0f} credits; you have {max(0, balance):,.0f}. {tail}"
