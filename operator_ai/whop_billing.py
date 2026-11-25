"""Embedded Whop checkout for the $297 a month (USD) plan (parity T1).

Rules this module keeps:
- Access is granted by a VERIFIED webhook only. The return page, the order row and the checkout element's onComplete never grant.
- Sandbox is the default. Production is refused unless the box-only owner switch `live_whop_enabled` is on AND the separate
  box-only approval record `live_whop_approval` exists. Neither can be written over HTTP (settings.BOX_ONLY).
- Every sandbox member is DEMO-labelled. Welcome, dunning and win-back mails are DRAFTS in the approval queue; nothing is sent.
- The plan is created by a person in the Whop sandbox dashboard; code never creates plans. Secrets come from env or the vault
  and are never logged or returned.

Webhook format (https://docs.whop.com/developer/guides/webhooks, read 25 Nov 2026): Standard Webhooks. Headers webhook-id,
webhook-timestamp, webhook-signature ("v1,<base64>"); HMAC-SHA256 over "{id}.{timestamp}.{raw body}"; the key is the ws_ secret
as given (prefix kept, not base64-decoded); 5 minute tolerance. Retries reuse the same webhook-id.
"""
import base64, hashlib, hmac, json, os, secrets, time
from datetime import datetime
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse
from . import db, settings

DOCS = "https://docs.whop.com/developer/guides/webhooks"
PLAN_KEY = "whop_297_month_usd"
PLAN_PRICE_USD = 297
PRICE_LABEL = "$297 / month (USD)"
TERMS = "Billed monthly in US dollars until you cancel. Cancel any time; access runs to the end of the month you paid for."
SANDBOX_BANNER = "Test mode: sandbox, no real charge"
TOLERANCE_S = 300
# Event names from the Whop webhook list on the day this was built (DOCS). There is no "membership cancelled" event: an ended or
# cancelled membership arrives as membership.updated with a status change or cancel_at_period_end set.
EV_PAID, EV_FAILED = "payment.succeeded", "payment.failed"
EV_MEMBERSHIP = ("membership.activated", "membership.updated")
ENDED_STATUSES = {"canceled", "cancelled", "expired", "completed", "deactivated", "inactive"}
HOSTS = {"sandbox": {"api": "https://sandbox-api.whop.com/api/v1", "site": "https://sandbox.whop.com"},
         "production": {"api": "https://api.whop.com/api/v1", "site": "https://whop.com"}}


class NotEnabled(Exception):
    """Checkout can't run in this configuration; the message is safe to show."""


def _env(name): return (os.environ.get(name) or "").strip()
def _live_switch(): return bool(settings.get("live_whop_enabled", False))
def _live_approval(): return settings.get("live_whop_approval") or None

def environment():
    e = (_env("WHOP_ENVIRONMENT") or "sandbox").lower()
    if e not in HOSTS: raise NotEnabled("Checkout is set to an unknown mode. It runs in sandbox or production only.")
    if e == "production" and not (_live_switch() and _live_approval()):
        raise NotEnabled("Live Whop payments are off. Checkout runs in sandbox until the owner switches live payments on and a separate approval is recorded.")
    return e

def _vault(field):
    try:
        from . import connections
        return (connections.get("whop", field) or "").strip()
    except Exception: return ""

def _webhook_secret(): return _env("WHOP_WEBHOOK_SECRET") or _vault("webhook_secret")
def plan_id(): return _env("WHOP_PLAN_ID") or _vault("plan_id")

def config():
    """What the checkout page needs. No secret is in here."""
    e = environment()
    want = _env("WHOP_PLAN_PRICE_USD")
    if want and want != str(PLAN_PRICE_USD):
        raise NotEnabled(f"The plan price in settings ({want}) doesn't match the price shown on the page ({PLAN_PRICE_USD}). Checkout is off until they match.")
    p = plan_id()
    if not p: raise NotEnabled("Checkout isn't set up yet: the Whop plan hasn't been added.")
    return {"environment": e, "plan": p, "plan_key": PLAN_KEY, "price_usd": PLAN_PRICE_USD, "currency": "USD", "interval": "month",
            "price_label": PRICE_LABEL, "terms": TERMS, "banner": SANDBOX_BANNER if e == "sandbox" else "", "sandbox": e == "sandbox"}


# ---- signature ---------------------------------------------------------------------------------------------------------------
def verify(body: bytes, headers, secret: str, now=None):
    """Standard Webhooks check. Raises PermissionError with a reason that never contains the secret or a signature."""
    h = {str(k).lower(): v for k, v in dict(headers or {}).items()}
    mid, ts, sig = h.get("webhook-id") or "", h.get("webhook-timestamp") or "", h.get("webhook-signature") or ""
    if not secret: raise PermissionError("webhook secret not set")
    if not (mid and ts and sig): raise PermissionError("missing signature headers")
    try: t = int(ts)
    except ValueError: raise PermissionError("bad timestamp")
    if abs((now or time.time()) - t) > TOLERANCE_S: raise PermissionError("timestamp outside the 5 minute window")
    want = base64.b64encode(hmac.new(secret.encode(), f"{mid}.{ts}.".encode() + body, hashlib.sha256).digest()).decode()
    given = [p.split(",", 1)[1] for p in sig.split() if p.startswith("v1,")]
    if not any(hmac.compare_digest(want, g) for g in given): raise PermissionError("bad signature")
    return mid


# ---- storage -----------------------------------------------------------------------------------------------------------------
def _root_tables():
    db.x("CREATE TABLE IF NOT EXISTS payment_events(id INTEGER PRIMARY KEY, event_id TEXT UNIQUE, type TEXT, email TEXT, product TEXT, amount INTEGER, created REAL, result TEXT)")
    if "provider" not in {r["name"] for r in db.q("PRAGMA table_info(payment_events)")}:
        db.x("ALTER TABLE payment_events ADD COLUMN provider TEXT")
    db.x("CREATE TABLE IF NOT EXISTS whop_orders(id TEXT PRIMARY KEY, tenant TEXT, status TEXT, payment TEXT, created REAL, updated REAL)")
    db.x("CREATE TABLE IF NOT EXISTS whop_member_index(email TEXT PRIMARY KEY, tenant TEXT)")

def _billing_table():
    db.x("CREATE TABLE IF NOT EXISTS member_billing(email TEXT PRIMARY KEY, provider TEXT, plan TEXT, status TEXT, membership TEXT, renews_at REAL, "
         "ends_at REAL, winback_at REAL, demo INTEGER, updated REAL)")

def billing(email):
    _billing_table(); return db.q("SELECT * FROM member_billing WHERE email=?", ((email or "").strip().lower(),), one=True)

def _set_billing(email, **kw):
    _billing_table()
    if not billing(email): db.x("INSERT INTO member_billing(email,provider,plan,status,demo,updated) VALUES(?,?,?,?,?,?)", (email, "whop", PLAN_KEY, "", 1, time.time()))
    kw["updated"] = time.time()
    db.x(f"UPDATE member_billing SET {', '.join(k + '=?' for k in kw)} WHERE email=?", (*kw.values(), email))

def new_order(tenant=None):
    """An internal order id for the checkout metadata. An order is a note of intent only; it never grants anything."""
    _root_tables(); now = time.time()
    db.x("DELETE FROM whop_orders WHERE status='created' AND created<?", (now - 7 * 86400,))
    oid = "ord_" + secrets.token_hex(10)
    db.x("INSERT INTO whop_orders(id,tenant,status,created,updated) VALUES(?,?,?,?,?)", (oid, tenant or "", "created", now, now))
    return {"order": oid}

def order(oid):
    _root_tables(); return db.q("SELECT * FROM whop_orders WHERE id=?", (oid or "",), one=True)


# ---- event handling ----------------------------------------------------------------------------------------------------------
def _email(d):
    for v in ((d.get("user") or {}).get("email"), (d.get("member") or {}).get("email"), d.get("email"), d.get("user_email"), d.get("customer_email")):
        if isinstance(v, str) and "@" in v: return v.strip().lower()
    return ""

def _name(d):
    for v in ((d.get("user") or {}).get("name"), (d.get("member") or {}).get("name"), (d.get("user") or {}).get("username")):
        if isinstance(v, str) and v.strip(): return v.strip()[:120]
    return ""

def _plan(d):
    p = d.get("plan")
    return (p.get("id") if isinstance(p, dict) else p if isinstance(p, str) else d.get("plan_id")) or ""

def _when(v):
    if isinstance(v, (int, float)) and not isinstance(v, bool): return float(v) / (1000 if v > 1e11 else 1)
    if isinstance(v, str) and v.strip():
        try: return float(v)
        except ValueError: pass
        try: return datetime.fromisoformat(v.replace("Z", "+00:00")).timestamp()
        except ValueError: return None
    return None

def _period_end(d):
    for k in ("renewal_period_end", "current_period_end", "expires_at", "renews_at"):
        t = _when(d.get(k))
        if t: return t
    return None

def _draft(kind, email, subject, body, demo):
    return db.enqueue(None, "members", kind, "email (draft)", email, subject, body, {"prospect_facing": False}, demo)

def _first(email): return (email.split("@")[0].split(".")[0] or "there").title()

def _in_workspace(tenant, fn):
    if not tenant: return fn()
    from . import tenancy
    if not tenancy.get(tenant): raise ValueError("unknown workspace in the payment metadata")
    with tenancy.use(tenant): return fn()

def _paid(d, demo):
    email = _email(d); md = d.get("metadata") or {}
    if not email: raise ValueError("event has no member email")
    oid = md.get("order") or md.get("order_id") or ""; o = order(oid) if oid else None
    p = _plan(d)
    if (p and p != plan_id()) or (not p and not o): return {"ignored": "not the membership plan"}, email
    tenant = md.get("tenant") or (o or {}).get("tenant") or ""
    def go():
        from . import members
        res = members.grant(email, PLAN_KEY, "whop", demo, name=_name(d))
        _set_billing(email, provider="whop", plan=PLAN_KEY, status="active", demo=int(demo), ends_at=None, **({"renews_at": _period_end(d)} if _period_end(d) else {}))
        db.audit("whop", "whop_payment.succeeded", "member", json.dumps({"plan": PLAN_KEY, "order": oid, "demo": demo, "already": bool(res.get("already"))}))
        return res
    res = _in_workspace(tenant, go)
    db.x("INSERT OR REPLACE INTO whop_member_index(email,tenant) VALUES(?,?)", (email, tenant))
    if oid:
        now = time.time()
        if o: db.x("UPDATE whop_orders SET status='paid', payment=?, updated=? WHERE id=?", (str(d.get("id") or ""), now, oid))
        else: db.x("INSERT INTO whop_orders(id,tenant,status,payment,created,updated) VALUES(?,?,?,?,?,?)", (oid, tenant, "paid", str(d.get("id") or ""), now, now))
    return {**res, "plan": PLAN_KEY, "provider": "whop", "demo": demo}, email

def _tenant_of(email, d):
    md = d.get("metadata") or {}
    if md.get("tenant"): return md["tenant"]
    r = db.q("SELECT tenant FROM whop_member_index WHERE email=?", (email,), one=True)
    return (r or {}).get("tenant") or ""

def _failed(d, demo):
    email = _email(d)
    if not email: raise ValueError("event has no member email")
    def go():
        if billing(email): _set_billing(email, status="past_due")
        _draft("dunning", email, "Your payment didn't go through",
               f"Hi {_first(email)},\n\nYour last payment for your membership didn't go through, so nothing was charged. "
               "You can update your card from your billing page and it will be tried again.\n\nReply here if you'd like a hand.", demo)
        db.audit("whop", "whop_payment.failed", "member", json.dumps({"demo": demo}))
        return {"member": email, "dunning": "drafted (not sent)"}
    return _in_workspace(_tenant_of(email, d), go), email

def _membership(typ, d, demo):
    email = _email(d)
    if not email: raise ValueError("event has no member email")
    status = str(d.get("status") or "").lower(); end = _period_end(d); now = time.time()
    def go():
        b = billing(email)
        if not b: return {"member": email, "unknown": True}
        if d.get("id"): _set_billing(email, membership=str(d["id"]))
        if status in ENDED_STATUSES or (d.get("cancel_at_period_end") and end and end <= now):
            from . import members
            members.revoke(email); _set_billing(email, status="ended", ends_at=now); res = {"member": email, "access": "revoked"}
        elif d.get("cancel_at_period_end"):
            _set_billing(email, status="cancelling", ends_at=end or now, renews_at=None); res = {"member": email, "access": "ends at period end"}
        else:
            _set_billing(email, status=status or "active", ends_at=None, **({"renews_at": end} if end else {}))
            return {"member": email, "status": status or "active"}
        if not (billing(email) or {}).get("winback_at"):
            _draft("win-back", email, "Before you go",
                   f"Hi {_first(email)},\n\nYour membership is set to end. If something wasn't working for you, reply and tell me what; "
                   "I read every reply. You can restart any time from your billing page.", demo)
            _set_billing(email, winback_at=now)
        db.audit("whop", f"whop_{typ}", "member", json.dumps({"access": res["access"], "demo": demo}))
        return res
    return _in_workspace(_tenant_of(email, d), go), email

def handle(body: bytes, headers, secret=None, now=None, simulated=False):
    """Verify, dedupe on webhook-id, apply. Returns the result dict; {"duplicate": True} for a replay."""
    env = "sandbox" if simulated else environment()
    mid = verify(body, headers, secret or _webhook_secret(), now)
    demo = env != "production"
    _root_tables()
    if db.q("SELECT id FROM payment_events WHERE event_id=? AND provider='whop'", (mid,), one=True): return {"duplicate": True}
    ev = json.loads(body); typ = str(ev.get("type") or ""); d = ev.get("data") or {}
    if not isinstance(d, dict): raise ValueError("event has no data")
    if typ == EV_PAID: res, email = _paid(d, demo)
    elif typ == EV_FAILED: res, email = _failed(d, demo)
    elif typ in EV_MEMBERSHIP: res, email = _membership(typ, d, demo)
    else: res, email = {"ignored": typ}, _email(d)
    db.x("INSERT INTO payment_events(event_id,type,email,product,amount,created,result,provider) VALUES(?,?,?,?,?,?,?,'whop')",
         (mid, typ, email, PLAN_KEY, PLAN_PRICE_USD * 100 if typ == EV_PAID and not res.get("ignored") else None, time.time(), json.dumps(res, default=str)))
    return res

def sweep(now=None):
    """Revoke the members of this workspace whose paid period has ended. Runs from the ops worker."""
    _billing_table(); now = now or time.time(); n = 0
    from . import members
    for r in db.q("SELECT email FROM member_billing WHERE ends_at IS NOT NULL AND ends_at<=? AND status!='ended'", (now,)):
        members.revoke(r["email"]); _set_billing(r["email"], status="ended"); n += 1
        db.audit("whop", "whop_access_ended", "member", "period end reached")
    return {"revoked": n}

def simulate(email, name, typ=EV_PAID):
    """Owner demo button: a locally signed event. Sandbox only, DEMO members only, never a real charge."""
    if (_env("WHOP_ENVIRONMENT") or "sandbox").lower() != "sandbox": raise PermissionError("Simulated payments are for sandbox only.")
    sec = settings.get("whop_sim_secret")
    if not sec: sec = "ws_test_sim_" + secrets.token_hex(16); settings.put("whop_sim_secret", sec, "system")
    body = json.dumps({"id": "msg_sim", "type": typ, "data": {"id": "pay_sim_" + secrets.token_hex(5), "status": "paid", "metadata": {},
                                                               "user": {"email": email, "name": name}, "plan": {"id": plan_id() or "plan_sim_demo"}}}).encode()
    if not plan_id(): os.environ.setdefault("WHOP_PLAN_ID", "plan_sim_demo")
    mid, ts = "msg_sim_" + secrets.token_hex(8), str(int(time.time()))
    sig = base64.b64encode(hmac.new(sec.encode(), f"{mid}.{ts}.".encode() + body, hashlib.sha256).digest()).decode()
    return handle(body, {"webhook-id": mid, "webhook-timestamp": ts, "webhook-signature": "v1," + sig}, secret=sec, simulated=True)

def status_line():
    """One honest line for the owner console."""
    try: e = environment()
    except NotEnabled as x: return f"Whop: {x}"
    ready = bool(plan_id() and _webhook_secret())
    if e == "sandbox": return "Whop sandbox (test mode, no real charges)" + ("" if ready else ": plan id or webhook secret not added yet")
    return "Whop production" + ("" if ready else ": plan id or webhook secret not added yet")

def member_rows(rows):
    """Add provider, plan, billing status and next renewal to the owner's member list."""
    _billing_table(); by = {r["email"]: r for r in db.q("SELECT * FROM member_billing")}
    for r in rows:
        b = by.get(r.get("username")) or {}
        r.update(provider=b.get("provider") or "", plan=b.get("plan") or "", billing_status=b.get("status") or "", renews_at=b.get("renews_at"), ends_at=b.get("ends_at"))
    return rows


# ---- routes ------------------------------------------------------------------------------------------------------------------
router = APIRouter()

@router.post("/api/payments/whop/webhook")
async def whop_webhook(request: Request):
    body = await request.body()
    try: return handle(body, request.headers)
    except NotEnabled as e: raise HTTPException(409, str(e))
    except PermissionError: raise HTTPException(401, "bad signature")
    except (ValueError, KeyError): raise HTTPException(400, "event not understood")

@router.get("/api/billing/whop/config")
def whop_config():
    try: return config()
    except NotEnabled as e: raise HTTPException(409, str(e))

@router.post("/api/billing/whop/order")
def whop_order():
    from . import tenancy
    t = tenancy.current()
    return new_order((t or {}).get("id") if isinstance(t, dict) else None)

@router.get("/api/billing/whop/return")
def whop_return(order: str = "", status: str = "", payment: str = ""):
    """Display only. `status` in the address is typed by anyone, so the answer comes from the order row a verified webhook wrote."""
    o = globals()["order"](order[:64])
    paid = bool(o and o["status"] == "paid")
    shown = "succeeded" if paid else ("failed" if status in ("failed", "canceled") else "pending")
    return {"status": shown, "access": False, "paid": paid,
            "message": {"succeeded": "Payment received. Your sign-in details are on their way by email.",
                        "failed": "The payment didn't go through. Nothing was charged.",
                        "pending": "We're waiting for the payment to be confirmed. This page doesn't give access by itself."}[shown]}

@router.post("/api/billing/whop/analytics")
def whop_analytics(): return {"ok": True}   # onComplete lands here: a count only, never a grant

def _page(title, inner):
    return HTMLResponse(f"<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
                        f"<title>{title}</title><style>body{{font:16px/1.5 system-ui,sans-serif;max-width:34rem;margin:3rem auto;padding:0 1rem;color:#111}}"
                        f".banner{{background:#fff4d6;border:1px solid #e0b84a;padding:.5rem .75rem;border-radius:6px;margin:0 0 1rem}}.price{{font-size:1.6rem;font-weight:600}}"
                        f".muted{{color:#555}}</style></head><body>{inner}</body></html>")

@router.get("/billing/checkout")
def checkout_page():
    try: c = config()
    except NotEnabled as e:
        return _page("Membership", f"<h1>Membership</h1><p class=\"price\">{PRICE_LABEL}</p><p class=\"muted\">{TERMS}</p><p>{e}</p>")
    banner = f"<p class=\"banner\" role=\"status\">{c['banner']}</p>" if c["banner"] else ""
    return _page("Membership", f"{banner}<h1>Membership</h1><p class=\"price\">{c['price_label']}</p><p class=\"muted\">{c['terms']}</p>"
                               "<div id=\"whop-checkout\" data-plan-ready=\"1\"></div>"
                               "<p class=\"muted\">Card entry opens here once the checkout element is installed. Paying is confirmed by the payment provider, not by this page.</p>")

@router.get("/billing/return")
def return_page(order: str = "", status: str = "", payment: str = ""):
    r = whop_return(order, status, payment)
    return _page("Payment", f"<h1>Payment</h1><p>{r['message']}</p>")
