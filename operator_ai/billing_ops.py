"""Billing v2 B9: owner refunds (with the refund policy), comps, internal credit codes. Stripe calls run in TEST mode only; with no
key an order made in setup mode is refunded as a labelled TEST claw-back. Nothing here ever refunds, charges or pays out live.

Refund policy (owner-initiated): an unused pack within 14 days is refunded in full; used credits are not refundable; the owner may
override either rule with a logged reason. Comps need a reason and are capped per admin per month. Credit codes have an expiry,
a total and a per-workspace limit, are rate limited, and can't be stacked with the welcome grant on the same day.
"""
import json, secrets, time
from . import db, credits, credit_lots as L, tenancy

REFUND_DAYS = 14
COMP_MONTHLY_LIMIT = 50000
REDEEM_TRIES_PER_HOUR = 5


class PolicyRefused(ValueError):
    pass


def _owner_tables():
    with db.use(db.DB):
        db.x("CREATE TABLE IF NOT EXISTS credit_codes(code TEXT PRIMARY KEY, credits REAL, expires_at REAL, max_redemptions INTEGER, "
             "per_tenant_limit INTEGER, created_by TEXT, created REAL, lot_days INTEGER DEFAULT 90)")
        db.x("CREATE TABLE IF NOT EXISTS credit_redemptions(id INTEGER PRIMARY KEY, code TEXT, tenant TEXT, username TEXT, ts REAL)")
        db.x("CREATE TABLE IF NOT EXISTS credit_code_attempts(id INTEGER PRIMARY KEY, tenant TEXT, ts REAL, ok INTEGER)")
        db.x("CREATE TABLE IF NOT EXISTS credit_comps(id INTEGER PRIMARY KEY, by TEXT, tenant TEXT, credits REAL, reason TEXT, ts REAL)")


def _client(tid):
    t = tenancy.get(tid)
    if not t or t.get("kind") != "client": raise KeyError("no such client workspace")
    return t


def _setting(name, default):
    try:
        from . import settings
        v = settings.get(name, default); return float(v) if v not in (None, "") else default
    except Exception: return default


# ---------------------------------------------------------------- owner refunds
def refund_order(tid, order_id, by, reason="", override=False, transport=None, now=None):
    now = now or time.time()
    with tenancy.use(_client(tid)):
        credits._wallet()
        o = db.q("SELECT * FROM credit_orders WHERE id=?", (order_id,), one=True)
        if not o or o["status"] not in ("paid", "partially_refunded"): raise KeyError("no paid order with that id")
        lot = db.q("SELECT * FROM credit_lots WHERE order_id=? AND source='topup'", (order_id,), one=True)
        used = float(lot["granted"] - lot["remaining"]) if lot else float(o["credits"])
        why = []
        if now - float(o["paid"] or o["created"] or 0) > REFUND_DAYS * 86400: why.append(f"bought more than {REFUND_DAYS} days ago")
        if used > 0.0001: why.append(f"{used:g} of its credits were already used")
        if why and not override: raise PolicyRefused("Not refundable under the policy: " + "; ".join(why) + ". Override with a reason to refund anyway.")
        if why and not str(reason).strip(): raise PolicyRefused("An override needs a reason.")
        m = credits.stripe_mode()
        if m in ("live", "blocked"): raise PermissionError("Refunds from here run in Stripe TEST mode only. Refund live payments in the Stripe dashboard.")
        db.audit(by, "credits_refund_requested", order_id, json.dumps({"override": bool(why), "reason": str(reason)[:200], "policy": why})[:500])
        if m == "test" and o.get("payment_intent"):
            r = credits._stripe("POST", "/refunds", {"payment_intent": o["payment_intent"], "metadata[credit_order]": order_id,
                                                     "metadata[reason]": str(reason)[:200]}, transport, idem="opai-refund-" + order_id)
            return {"order": order_id, "refund": r.get("id"), "mode": "test", "note": "The credits come back off when Stripe confirms (charge.refunded)."}
        res = credits.claw_back({"payment_intent": o.get("payment_intent") or ("setup:" + order_id), "amount": o["price_minor"],
                                 "amount_refunded": o["price_minor"], "id": "setup-refund-" + order_id}) \
            if o.get("payment_intent") else _claw_setup(o)
        return {"order": order_id, "mode": m, "test": True, **{k: res.get(k) for k in ("clawed",)}}


def _claw_setup(o):
    """An order completed in setup/TEST mode has no payment intent: claw back by order id (labelled TEST)."""
    pi = "setup:" + o["id"]
    db.x("UPDATE credit_orders SET payment_intent=? WHERE id=?", (pi, o["id"]))
    return credits.claw_back({"payment_intent": pi, "amount": o["price_minor"], "amount_refunded": o["price_minor"], "id": "setup-refund-" + o["id"]})


# ---------------------------------------------------------------- B13 admin actions (each needs a reason; each is audited)
ADMIN_ACTIONS = ("change_plan", "extend_grace", "unfreeze", "welcome_override")


def admin_action(tid, action, by, reason, plan=None, days=7, username=None, now=None):
    if action not in ADMIN_ACTIONS: raise ValueError("unknown action")
    if not str(reason or "").strip(): raise ValueError("a reason is required")
    now = now or time.time(); res = {}
    with tenancy.use(_client(tid)):
        credits._wallet()
        if action == "change_plan":
            if not plan: raise ValueError("which plan?")
            credits.set_plan(plan, by=f"{by} (owner: {reason})"[:80]); res = {"plan": plan}
        elif action == "extend_grace":
            from . import billing_state as BS
            st = BS.state()
            if st["state"] not in ("past_due", "grace"): raise PolicyRefused("Only a workspace that is past due or in grace can get more time.")
            d = max(1, min(30, int(days or 7)))
            db.x("UPDATE credit_wallet SET state_since=? WHERE id=1", (float(st["since"] or now) + d * 86400,)); res = {"state": st["state"], "extended_days": d}
        elif action == "unfreeze":
            db.x("UPDATE credit_wallet SET frozen=0, updated=? WHERE id=1", (now,)); res = {"frozen": False}
        elif action == "welcome_override":
            from . import abuse
            owner = username or (db.q("SELECT username FROM users WHERE role='owner' ORDER BY rowid LIMIT 1", one=True) or {}).get("username", "owner")
            with db.use(db.DB):
                if db.q("SELECT 1 FROM welcome_decisions WHERE tenant=? AND decision='grant'", (tid,), one=True):
                    raise PolicyRefused("This workspace already had its welcome credits.")
            res = abuse._grant(tid, owner, now=now, actor=by)
            with db.use(db.DB):
                db.x("INSERT INTO welcome_decisions(tenant,username,decision,reasons,ts) VALUES(?,?,?,?,?)",
                     (tid, owner, "grant", json.dumps([f"owner override: {reason}"])[:1000], now))
        db.audit(by, "billing_admin_" + action, tid, str(reason)[:200])
    with db.use(db.DB): db.audit(by, "billing_admin_" + action, tid, str(reason)[:200])
    return {"tenant": tid, "action": action, **res}


# ---------------------------------------------------------------- comps
def comp(tid, amount, reason, by, expires_days=365, now=None):
    amount = float(amount); now = now or time.time()
    if amount <= 0: raise ValueError("credits must be more than 0")
    if not str(reason or "").strip(): raise ValueError("a reason is required")
    _owner_tables(); month = time.strftime("%Y-%m", time.gmtime(now))
    with db.use(db.DB):
        given = db.q("SELECT COALESCE(SUM(credits),0) s FROM credit_comps WHERE by=? AND strftime('%Y-%m', ts, 'unixepoch')=?", (by, month), one=True)["s"]
    lim = _setting("billing_comp_monthly_limit", COMP_MONTHLY_LIMIT)
    if given + amount > lim: raise PolicyRefused(f"That would take you past your comp limit of {lim:,.0f} credits this month ({given:,.0f} given).")
    with tenancy.use(_client(tid)):
        b = credits._v2_grant(amount, by, f"comp: {reason}"[:200], source="comp", expires_days=int(expires_days or 365))
    with db.use(db.DB):
        db.x("INSERT INTO credit_comps(by,tenant,credits,reason,ts) VALUES(?,?,?,?,?)", (by, tid, amount, str(reason)[:300], now))
        db.audit(by, "credits_comp", tid, f"{amount:g} credits: {reason}"[:200])
    return {"tenant": tid, "comped": amount, "balance": b.get("balance")}


# ---------------------------------------------------------------- internal credit codes
def create_code(code, amount, by, expires_at=None, max_redemptions=100, per_tenant_limit=1, lot_days=90):
    code = str(code or "").strip().upper()
    if not code or len(code) > 40 or not code.replace("-", "").replace("_", "").isalnum(): raise ValueError("code must be letters, digits, - or _")
    if float(amount) <= 0: raise ValueError("credits must be more than 0")
    _owner_tables()
    with db.use(db.DB):
        if db.q("SELECT 1 FROM credit_codes WHERE code=?", (code,), one=True): raise ValueError("that code already exists")
        db.x("INSERT INTO credit_codes(code,credits,expires_at,max_redemptions,per_tenant_limit,created_by,created,lot_days) VALUES(?,?,?,?,?,?,?,?)",
             (code, float(amount), expires_at, int(max_redemptions), int(per_tenant_limit), by, time.time(), int(lot_days)))
        db.audit(by, "credit_code_created", code, f"{float(amount):g} credits")
    return {"code": code}


def redeem(code, username, now=None):
    now = now or time.time(); code = str(code or "").strip().upper(); t = tenancy.current()
    if not t or t.get("kind") != "client": raise ValueError("This workspace isn't charged credits.")
    _owner_tables()
    with db.use(db.DB):
        tries = db.q("SELECT COUNT(*) n FROM credit_code_attempts WHERE tenant=? AND ts>? AND ok=0", (t["id"], now - 3600), one=True)["n"]
        if tries >= REDEEM_TRIES_PER_HOUR: raise PolicyRefused("Too many code attempts. Try again in an hour.")
        db.x("INSERT INTO credit_code_attempts(tenant,ts,ok) VALUES(?,?,0)", (t["id"], now))
        c = db.q("SELECT * FROM credit_codes WHERE code=?", (code,), one=True)
        if not c or (c["expires_at"] and now >= float(c["expires_at"])): raise PolicyRefused("That code isn't valid.")
        total = db.q("SELECT COUNT(*) n FROM credit_redemptions WHERE code=?", (code,), one=True)["n"]
        mine = db.q("SELECT COUNT(*) n FROM credit_redemptions WHERE code=? AND tenant=?", (code, t["id"]), one=True)["n"]
        if total >= c["max_redemptions"]: raise PolicyRefused("That code has been used up.")
        if mine >= c["per_tenant_limit"]: raise PolicyRefused("This workspace has already used that code.")
    from . import abuse
    abuse.check_redeem(t["id"], now)   # B10: 5 redemptions a day
    credits._wallet()
    day0 = now - (now % 86400)
    if db.q("SELECT 1 FROM credit_lots WHERE source='welcome' AND created>=?", (day0,), one=True):
        raise PolicyRefused("Codes can't be used on the same day as the welcome credits. Try again tomorrow.")
    with credits._lock:
        with L.txn() as cx:
            L.grant(cx, "promo", float(c["credits"]), now + 86400 * int(c["lot_days"] or 90), L.entry_id(t["id"], "promo", code, mine + 1),
                    kind="promo", now=now, actor=username, reason=f"code {code}")
            L.settle_overdraft(cx, now)
    with db.use(db.DB):
        db.x("INSERT INTO credit_redemptions(code,tenant,username,ts) VALUES(?,?,?,?)", (code, t["id"], username, now))
        db.x("UPDATE credit_code_attempts SET ok=1 WHERE id=(SELECT MAX(id) FROM credit_code_attempts WHERE tenant=?)", (t["id"],))
        db.audit(username, "credit_code_redeemed", code, t["id"])
    return {"code": code, "credits": c["credits"], **credits.balance()}
