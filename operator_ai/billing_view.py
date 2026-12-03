"""Billing v2 B12: what the member Billing view shows (one call), the member-set monthly spend cap, and the CSV history export.
Measured figures only; anything with no data is left out so the UI can hide it."""
import csv, io, time
from . import db

CAP_KEY = "billing_monthly_spend_cap_minor"


def _month_start(now=None):
    t = time.gmtime(now or time.time()); import calendar
    return float(calendar.timegm((t.tm_year, t.tm_mon, 1, 0, 0, 0)))


def spend_cap():
    from . import settings
    v = settings.get(CAP_KEY, None)
    try: return int(v) if v not in (None, "", 0, "0") else None
    except (TypeError, ValueError): return None


def set_spend_cap(minor, by):
    from . import settings
    v = int(minor or 0)
    if v < 0: raise ValueError("the cap can't be negative")
    settings.put(CAP_KEY, v or None, by=by); db.audit(by, "billing_spend_cap", "", str(v or "off"))
    return {"monthly_spend_cap_minor": v or None}


def spent_this_month(now=None):
    r = db.q("SELECT COALESCE(SUM(price_minor),0) s FROM credit_orders WHERE status IN ('paid','partially_refunded') AND paid>=?",
             (_month_start(now),), one=True)
    return int(r["s"] or 0)


def check_cap(price_minor, now=None):
    """Raises ValueError when a top-up or automatic top-up would take this month's pack spend over the member's own cap."""
    cap = spend_cap()
    if cap is not None and spent_this_month(now) + int(price_minor) > cap:
        raise ValueError(f"That would go over your monthly spend cap ({cap / 100:,.2f}). Change the cap in Billing if you want to.")


def summary():
    from . import credits, price_book, auto_refill
    b = credits.balance(); w = credits._wallet(); now = time.time(); book = price_book.current()
    lots = db.q("SELECT source, remaining, expires_at FROM credit_lots WHERE remaining>0 ORDER BY expires_at") if credits._v2() else []
    # Retired £79 Starter / Growth / Scale / Agency must never be offered to members. The live product is the $297 a month / $2,497 a year membership.
    RETIRED = {"starter", "growth", "scale", "agency"}
    plans = []
    for pid, p in (book.get("plans") or {}).items():
        if pid in RETIRED:
            continue
        plans.append({"id": pid, "label": p.get("label"), "credits": p.get("monthly_credits"), "prices": p.get("prices") or {},
                      "highlight": pid == "membership" or (pid == book.get("highlight_plan") and pid not in RETIRED)})
    try:
        from . import billing_state
        st = billing_state.state()["state"]
    except Exception:
        st = None
    ar = None
    try: ar = auto_refill.get()
    except Exception: pass
    # the upgrade hint: two months of top-ups cost more than the gap to the next plan
    hint = None
    order = [p["id"] for p in plans if p["id"] != "free"]
    cur = w.get("plan")
    if order and (cur in order[:-1] or cur == "free"):
        nxt = order[0] if cur == "free" else order[order.index(cur) + 1]
        two = db.q("SELECT COALESCE(SUM(price_minor),0) s FROM credit_orders WHERE status='paid' AND currency='usd' AND paid>=?",
                   (now - 61 * 86400,), one=True)["s"] / 100.0
        cur_price = float((((book["plans"].get(cur) or {}).get("prices") or {}).get("usd") or {}).get("m") or 0)
        nxt_price = float(((book["plans"][nxt].get("prices") or {}).get("usd") or {}).get("m") or 0)
        gap = nxt_price - cur_price
        if two / 2 > gap > 0:
            hint = {"plan": nxt, "label": book["plans"][nxt].get("label"), "saved_usd": round(two / 2 - gap, 2)}
    return {**b, "state": st, "frozen": bool(w.get("frozen")), "interval": w.get("interval") or "m", "term_end": w.get("term_end"),
            "founding": bool(db.q("SELECT 1 FROM audit WHERE action='credits_subscribe_started' AND detail LIKE '%founding=True%'", one=True)),
            "lots": lots, "plans": plans, "actions": credits.action_costs(book),
            "packs_book": book.get("packs") or {}, "pack_prices": {k: price_book.pack_display(k) for k in (book.get("packs") or {})},
            "member_discount_pct": (book.get("pack_member_discount") or {}).get("pct"),
            "auto_refill": dict(ar) if ar else None, "spend_cap_minor": spend_cap(), "spent_this_month_minor": spent_this_month(),
            "upgrade_hint": hint, "paused_jobs": _paused_jobs(), "roi": _roi(), "charges": _charges(book)}


def _charges(book):
    """fix-all P0-9: the price list Billing shows is the rule each action is really charged by (usage.charge_rule), not a list price."""
    from . import usage
    try: return usage.charge_rules(book)
    except Exception: return {}


def _paused_jobs():
    try:
        from . import creative_jobs
        return [{"id": j.get("id"), "kind": j.get("kind"), "status": j.get("status"), "need_credits": j.get("need_credits"), "message": j.get("message")}
                for j in creative_jobs.paused()] + _paused_builds()
    except Exception: return []


def _paused_builds():
    try:
        from . import paused_builds
        return [{"id": b["id"], "kind": b["kind"], "title": b.get("title") or b["kind"], "status": b["status"], "need_credits": b["need_credits"], "message": b["message"]}
                for b in paused_builds.awaiting() + paused_builds.paused()]
    except Exception: return []


def _roi():
    """Measured only. Anything that can't be counted is omitted; with nothing measured the UI hides the panel."""
    out = {}
    for key, sql in (("leads_captured", "SELECT COUNT(*) n FROM leads"), ("follow_ups_sent", "SELECT COUNT(*) n FROM queue WHERE status='sent'"),
                     ("booked_calls", "SELECT COUNT(*) n FROM bookings")):
        try:
            n = db.q(sql, one=True)["n"]
            if n: out[key] = n
        except Exception:
            pass
    return out


def history_csv(limit=5000, action=""):
    # P0-03 / AG-26: in billing v2 the hold row IS the debit (append-only ledger). The export shows what each hold became, the same way
    # credits._history_rows does: a charge once the work finished, "(given back)" when released, "(in progress)" while it runs.
    try:
        rows = db.q("SELECT l.ts, CASE WHEN l.kind='hold' AND h.status='committed' THEN 'debit' ELSE l.kind END AS kind, l.amount, l.action, "
                    "l.detail || CASE WHEN l.kind='hold' AND h.status='held' THEN ' (in progress)' WHEN l.kind='hold' AND h.status='released' "
                    "THEN ' (given back)' ELSE '' END AS detail, l.reason FROM credit_ledger l LEFT JOIN credit_holds h ON h.id=l.hold_id "
                    + ("WHERE l.action=? " if action else "") + "ORDER BY l.id DESC LIMIT ?", ((action, int(limit)) if action else (int(limit),)))
    except Exception:   # a workspace without the holds table (billing v1): the plain ledger
        rows = db.q("SELECT ts, kind, amount, action, detail, reason FROM credit_ledger " + ("WHERE action=? " if action else "") +
                    "ORDER BY id DESC LIMIT ?", ((action, int(limit)) if action else (int(limit),)))
    f = io.StringIO(); wr = csv.writer(f); wr.writerow(["date_utc", "what", "credits", "action", "detail"])
    from . import credits
    for r in rows:   # fix-all P0-9: the export carries the member-readable detail, never over-cap or token diagnostics
        det = (r["detail"] or r["reason"] or "").replace("\n", " ")
        lab = credits.row_label({"ref": r["action"] or "", "kind": r["kind"], "amount": r["amount"], "detail": det}) if r["action"] else ""
        wr.writerow([time.strftime("%Y-%m-%d %H:%M", time.gmtime(r["ts"])), r["kind"], r["amount"], lab, credits.member_detail(det) or lab])
    return f.getvalue()
