"""Billing v2 B8: the plan state machine and dunning timeline for a client workspace.

States: free, active, past_due, grace, downgraded, paused, canceled_pending (active until the period ends).
  invoice.payment_failed            -> past_due  (credits keep working; no new allowance: a subscribed wallet only gets one on invoice.paid)
  tick: 14 days past_due, no word   -> grace     (Stripe's 4 Smart Retries span 14 days; we wait GRACE_DAYS more for its final event)
  subscription unpaid/canceled      -> downgraded (plan Free, Free allowance from today; the subscription link is dropped)
  tick: end of grace                -> downgraded (the same, if Stripe's final event never arrived)
  tick: 30 days downgraded          -> paused    (live funnels show a "paused" page; nothing is deleted)
  tick: 90 days downgraded/paused   -> an owner review notice that data retention is due. Nothing is ever deleted automatically.
  invoice.paid                      -> active    (paying restores everything: funnels come back, the plan returns with the invoice)
Every transition writes an audit row and queues a member notice as a DRAFT through db.enqueue (the approval path). Nothing is sent.
The owner workspace is never billed, so it never enters this machine.
"""
import time
from . import db

STATES = ("free", "active", "past_due", "grace", "downgraded", "paused", "canceled_pending")
PAST_DUE_DAYS = 14
GRACE_DAYS = 7
FUNNELS_LIVE_DAYS = 30
DATA_KEEP_DAYS = 90
DAY = 86400.0

NOTICE = {
    "past_due": "Your last card payment for MBang AI didn't go through. Your credits still work. Stripe will retry the card over the next "
                "14 days; you can update it any time in Billing.",
    "grace": "We still couldn't take payment for your MBang AI plan. Update your card in Billing within 7 days to keep your plan.",
    "downgraded": "Your MBang AI plan has moved to Free because payment didn't go through. Your data is kept for 90 days and your live funnels "
                  "stay up for 30 days. Paying restores everything.",
    "paused": "Your live funnels now show a 'paused' page because the MBang AI plan is unpaid. Pay in Billing to bring them straight back.",
    "active": "Thanks, your payment went through. Your MBang AI plan is active again.",
    "canceled_pending": "Your MBang AI plan is set to end at the close of this billing period. You can keep it in Billing.",
    "free": "Your MBang AI subscription has ended and the workspace is on the Free plan.",
}


def _init():
    from . import credits, credit_lots as L
    credits._init(); L.init()
    for col in ("state_since REAL", "downgraded_at REAL", "retention_flagged REAL"):
        try: db.x(f"ALTER TABLE credit_wallet ADD COLUMN {col}")
        except Exception: pass


def _client():
    from . import tenancy
    t = tenancy.current()
    return bool(t and t.get("kind") == "client")


def state():
    _init(); w = db.q("SELECT * FROM credit_wallet WHERE id=1", one=True) or {}
    return {"state": w.get("billing_state") or ("active" if w.get("sub_id") else "free"), "since": w.get("state_since"),
            "downgraded_at": w.get("downgraded_at")}


def _notice(st, why, now=None):
    """B11: through billing_notices (in-app + an email draft for approval), once per state change."""
    body = NOTICE.get(st)
    if not body: return
    try:
        from . import billing_notices
        billing_notices.plan_status(st, body, int(now or time.time()))
    except Exception:
        pass


def transition(new, why, by="billing", now=None):
    """Move to `new` (no-op when already there). Audit + a draft notice on every real change."""
    if new not in STATES: raise ValueError(new)
    _init(); now = now or time.time(); cur = state()["state"]
    if cur == new: return {"state": new, "changed": False}
    db.x("UPDATE credit_wallet SET billing_state=?, state_since=?, updated=? WHERE id=1", (new, now, now))
    db.audit(by, "billing_state", f"{cur}->{new}", str(why)[:200])
    _notice(new, why, now)
    return {"state": new, "from": cur, "changed": True}


def downgrade(why, now=None, final="downgraded"):
    """Plan -> Free. The paid allowance closes under the old plan's rules; the Free allowance starts today. The subscription link is
    dropped (sub_customer is kept so a later payment still finds the workspace)."""
    from . import credits, credit_lots as L
    _init(); now = now or time.time(); credits._wallet()
    with credits._lock:
        with L.txn() as c:
            w = dict(c.execute("SELECT * FROM credit_wallet WHERE id=1").fetchone())
            if w.get("downgraded_at") or (w.get("plan") == "free" and not w.get("sub_id")): return transition(final, why, now=now)
            t = time.gmtime(now); import calendar
            start = float(calendar.timegm((t.tm_year, t.tm_mon, t.tm_mday, 0, 0, 0))); end = credits._add_month(start, t.tm_mday)
            credits._v2_close_and_grant(c, w, now, start, end, "free", f"downgrade|{w.get('sub_id')}|{int(start)}")
            c.execute("UPDATE credit_wallet SET plan='free', sub_id=NULL, sub_status='canceled', interval='m', term_end=NULL, cycle_start=?, "
                      "cycle_end=?, anchor_day=?, allowance=?, downgraded_at=?, updated=? WHERE id=1",
                      (start, end, t.tm_mday, credits._plan_allow("free"), now if final == "downgraded" else None, now))
    return transition(final, why, now=now)


def restore(why, now=None):
    """A payment arrived: back to active, funnels come back, the retention clock stops."""
    _init(); db.x("UPDATE credit_wallet SET downgraded_at=NULL, retention_flagged=NULL WHERE id=1")
    return transition("active", why, now=now)


def funnels_paused():
    """True when this workspace's public funnels should show the paused page (only client workspaces are ever paused)."""
    try:
        if not _client(): return False
        _init(); w = db.q("SELECT billing_state FROM credit_wallet WHERE id=1", one=True)
        return bool(w and w["billing_state"] == "paused")
    except Exception:
        return False


PAUSED_HTML = ("<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
               "<meta name=\"robots\" content=\"noindex\"><title>This page is paused</title><style>body{font-family:system-ui,sans-serif;"
               "max-width:520px;margin:15vh auto;padding:0 16px;color:#222;text-align:center}h1{font-size:24px}</style></head><body>"
               "<h1>This page is paused</h1><p>The owner of this page has paused it for now. Please check back soon.</p></body></html>")


def tick(now=None):
    """The scheduled step (ops_worker, every workspace). Only time-based moves happen here; Stripe events drive the rest."""
    if not _client(): return {"skipped": "not a client workspace"}
    _init(); now = now or time.time()
    try:
        from . import billing_notices, commas_billing, tenancy, whop_billing
        # An already-paid account may not visit Billing again before renewal.
        # Reconcile only from the local signed payment records, with no API call.
        if whop_billing.provider() == "commas":
            commas_billing.sync(tenancy.current()["id"])
        billing_notices.tick(now)   # B11: credits expiring in 7 days, annual renewal in 14 days
    except Exception:
        pass
    w = db.q("SELECT * FROM credit_wallet WHERE id=1", one=True)
    if not w: return {"skipped": "no wallet"}
    st = w.get("billing_state") or ""; since = float(w.get("state_since") or now); down = w.get("downgraded_at")
    if st == "past_due" and now - since >= PAST_DUE_DAYS * DAY:
        return transition("grace", f"{PAST_DUE_DAYS} days past due", now=now)
    if st == "grace" and now - since >= GRACE_DAYS * DAY:
        return downgrade("grace ended without payment", now=now)
    if st == "downgraded" and down and now - float(down) >= FUNNELS_LIVE_DAYS * DAY:
        return transition("paused", f"{FUNNELS_LIVE_DAYS} days after the downgrade", now=now)
    if st in ("downgraded", "paused") and down and now - float(down) >= DATA_KEEP_DAYS * DAY and not w.get("retention_flagged"):
        db.x("UPDATE credit_wallet SET retention_flagged=? WHERE id=1", (now,))
        db.audit("billing", "billing_retention_due", "", f"{DATA_KEEP_DAYS} days after the downgrade: owner review (nothing deleted)")
        return {"state": st, "retention_due": True}
    return {"state": st or "free", "changed": False}
