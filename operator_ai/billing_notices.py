"""Billing v2 B11: member billing notices, behind the existing gates. Each notice is queued ONCE per trigger (a once-key in the
workspace DB): an in-app notification (notifications.add) for the workspace owner/admins, plus an email DRAFT through db.enqueue
(kind "email (draft)"), so the guardrail runs and a person approves it in the queue. Nothing is ever sent from here.

Owner pre-approval: the box-only setting billing_mail_preapproved (settings.BOX_ONLY, scripts/tenant_admin.py, off by default) may list
template categories. A listed category's draft is marked meta.preapproved_category=True; it still goes through the guardrail and the
queue (Decisions taken: pre-approval never bypasses the queue here).
"""
import time
from . import db

CATEGORIES = ("low_balance", "out_of_credits", "auto_refill_receipt", "sca_needed", "payment_failed", "plan_status", "renewal_reminder",
              "cooling_off", "price_change", "credits_expiring")
B = "MBang AI"
_lock = db.PathLock(reentrant=True)


def _init():
    db.x("CREATE TABLE IF NOT EXISTS billing_notices(once_key TEXT PRIMARY KEY, category TEXT, title TEXT, ts REAL, queue_id INTEGER)")


def _preapproved(category):
    try:
        from . import settings
        v = settings.get("billing_mail_preapproved", None)
        return bool(v) and (v is True or category in (v if isinstance(v, (list, tuple)) else str(v).split(",")))
    except Exception:
        return False


NOTICE_ONLY = ("low_balance",)   # AG-17: in a member workspace these are in-app notices only (no draft email in their approval queue)


def _member_workspace():
    try:
        from . import tenancy
        t = tenancy.current()
        return bool(t) and t.get("kind") == "client"
    except Exception:
        return False


def _people():
    rows = db.q("SELECT username FROM users WHERE role IN ('owner','admin') ORDER BY rowid") or []
    return [r["username"] for r in rows] or ["owner"]


def notice(category, once_key, title, body, href="/credits"):
    """Queue one billing notice. Returns the queue id, or None when this trigger was already handled."""
    if category not in CATEGORIES: raise ValueError(category)
    _init(); key = f"{category}|{once_key}"
    with _lock:
        if db.q("SELECT 1 FROM billing_notices WHERE once_key=?", (key,), one=True): return None
        db.x("INSERT INTO billing_notices(once_key,category,title,ts) VALUES(?,?,?,?)", (key, category, title, time.time()))
    people = _people()
    try:
        from . import notifications
        for u in people: notifications.add(u, title, href, "warning" if category in ("low_balance", "out_of_credits", "payment_failed",
                                                                                     "sca_needed", "credits_expiring") else "info", body)
    except Exception:
        pass
    if category in NOTICE_ONLY and _member_workspace():   # AG-17 / P-06: a warning is an in-app notice, never an approval card
        db.audit("billing", "billing_notice", category, str(once_key)[:120])
        return None
    qid = db.enqueue(f"billing-{category}-{once_key}"[:120], "billing", "email (draft)", "email", people[0], f"{B}: {title}", body,
                     meta={"category": category, "transactional": True, "preapproved_category": _preapproved(category)})
    db.x("UPDATE billing_notices SET queue_id=? WHERE once_key=?", (qid, key))
    db.audit("billing", "billing_notice", category, str(once_key)[:120])
    return qid


# ---------------------------------------------------------------- triggers
def after_debit(before, after, w):
    """Low balance at 25% and 10% of the allowance (Free: 150 and 50), once per cycle each; out of credits once per cycle."""
    try:
        from . import price_book
        pcts = price_book.current().get("low_balance_pcts") or [25, 10]
    except Exception:
        pcts = [25, 10]
    cyc = int(float(w.get("cycle_start") or 0)); allow = float(w.get("allowance") or 0)
    marks = [(150.0, 25), (50.0, 10)] if (w.get("plan") == "free") else [(allow * p / 100.0, p) for p in pcts]
    for level, p in marks:
        if level > 0 and before >= level > after and after > 0:
            notice("low_balance", f"{cyc}|{p}", "Credits running low",
                   f"You have {max(0, after):,.0f} credits left this cycle ({p}% or less of your allowance). Top up or turn on automatic "
                   "top-up in Billing to keep things running.")
    if before > 0 >= after:
        notice("out_of_credits", str(cyc), "You're out of credits",
               "You've used all your credits for now. Anything that needs credits will wait, and nothing is lost: top up in Billing "
               "and paused work picks up where it stopped.")


def auto_refill_receipt(order_id, label, price):
    notice("auto_refill_receipt", order_id, "Automatic top-up done",
           f"We added {label} to your credits using your saved card ({price}). You can change or turn off automatic top-up in Billing.")


def sca_needed(order_id, label):
    notice("sca_needed", order_id, "Your card needs a quick check",
           f"Your bank asked to confirm an automatic top-up of {label}. Open Billing to confirm it. Nothing was charged yet.")


def payment_failed(invoice_id, attempt):
    notice("payment_failed", f"{invoice_id}|{attempt}", "Card payment didn't go through",
           "Your last card payment didn't go through. Your credits still work. Stripe will try the card again; you can update it any "
           "time in Billing.")


def plan_status(state, body, once):
    notice("plan_status", f"{state}|{once}", "Plan status", body)


def cooling_off(sub_id):
    notice("cooling_off", sub_id, "Your 14-day cooling-off period",
           "If you bought your plan as a consumer, you can cancel within 14 days of starting it for a refund of the plan price, less "
           "any credits you've used. Ask in Billing or reply to this message.")


def renewal_reminder(term_end):
    notice("renewal_reminder", str(int(term_end)), "Your annual plan renews soon",
           f"Your annual {B} plan renews on {time.strftime('%d %b %Y', time.gmtime(term_end))}. You can change or cancel it in Billing "
           "before then.")


def price_change(version, effective_at, summary):
    """Owner-initiated, at least 30 days ahead (grandfathering per section 1.10)."""
    if effective_at - time.time() < 30 * 86400 - 60: raise ValueError("price changes need at least 30 days' notice")
    notice("price_change", version, "Upcoming price change",
           f"From {time.strftime('%d %b %Y', time.gmtime(effective_at))}: {summary} Your current price stays until then. You can "
           "change or cancel your plan in Billing.")


def tick(now=None):
    """Time-based notices (run from billing_state.tick): credits expiring within 7 days (500 or more), annual renewal in 14 days."""
    now = now or time.time(); out = {}
    w = db.q("SELECT * FROM credit_wallet WHERE id=1", one=True)
    if not w: return out
    # Legacy wallets have no lot table but still qualify for annual reminders.
    soon = []
    if db.q("SELECT 1 FROM sqlite_master WHERE type='table' AND name='credit_lots'", one=True):
        soon = db.q("SELECT lot_id, remaining, expires_at FROM credit_lots WHERE remaining>0 AND expires_at>? AND expires_at<=? "
                    "AND source IN ('topup','welcome','promo','comp','rollover') ORDER BY expires_at", (now, now + 7 * 86400))
    tot = sum(float(r["remaining"]) for r in soon)
    if tot >= 500:
        first = soon[0]
        out["expiring"] = notice("credits_expiring", f"{first['lot_id']}", "Credits expiring soon",
                                 f"{tot:,.0f} of your credits expire on or before "
                                 f"{time.strftime('%d %b %Y', time.gmtime(soon[-1]['expires_at']))}. Use them before then.")
    if (w.get("interval") or "m") == "y" and w.get("term_end") and 0 < float(w["term_end"]) - now <= 14 * 86400:
        out["renewal"] = renewal_reminder(float(w["term_end"]))
    return out
