"""Billing v2 B4 + B13: owner billing metrics and the MBang revenue-share statement. Read-only reporting; nothing here charges, pays
out or sends anything.

Collected money (platform DB, billing_revenue): one row per Stripe event that moved money, written by credits.on_stripe_event once the
event applied: subscription invoices (amount_paid less tax), pack checkouts (amount_total less tax), auto-refill payments, refunds
(negative, the new part of amount_refunded) and lost disputes (negative). Amounts are minor units in the payment's currency.

Revenue recognised for a credit = credits x the effective per-credit price of the lot it came from:
  top-up lot  -> the order's price / its credits;
  allowance / rollover lot -> the workspace's last collected subscription net amount / that cycle's allowance (founding prices are
                 honoured because the collected amount is used); with nothing collected yet, the price book's monthly price;
  welcome / promo / comp / Free allowance -> 0.
"""
import calendar, json, time
from collections import defaultdict
from . import db

DAY = 86400.0
MARGIN_ALERT = 0.80
TENANT_DAILY_COST_ALERT = 25.0
CONSUME_EXCLUDE = ("expire", "overdraft", "overdraft_paid", "refund", "migrate", "grant", "topup", "plan", "welcome", "promo", "comp",
                   "dispute_won", "rollover")


def _init():
    with db.use(db.DB):
        db.x("CREATE TABLE IF NOT EXISTS billing_revenue(event_id TEXT PRIMARY KEY, tenant TEXT, kind TEXT, gross_minor INTEGER, "
             "tax_minor INTEGER, net_minor INTEGER, currency TEXT, ts REAL, ref TEXT, dfy INTEGER DEFAULT 0)")
        db.x("CREATE INDEX IF NOT EXISTS billing_revenue_t ON billing_revenue(tenant, ts)")


def record(event_id, tenant, kind, gross, tax, currency, ts=None, ref="", dfy=False):
    _init(); gross, tax = int(gross or 0), int(tax or 0)
    with db.use(db.DB):
        db.x("INSERT OR IGNORE INTO billing_revenue(event_id,tenant,kind,gross_minor,tax_minor,net_minor,currency,ts,ref,dfy) VALUES(?,?,?,?,?,?,?,?,?,?)",
             (str(event_id), tenant, kind, gross, tax, gross - tax, str(currency or "usd").lower(), float(ts or time.time()), str(ref or "")[:120], int(bool(dfy))))


def _tax_of(obj):
    if obj.get("tax") is not None: return int(obj.get("tax") or 0)
    tt = obj.get("total_taxes") or obj.get("total_tax_amounts") or []
    if tt: return sum(int(t.get("amount") or 0) for t in tt)
    return int(((obj.get("total_details") or {}).get("amount_tax")) or 0)


def record_event(ev, what, tid, obj):
    """Called by credits.on_stripe_event after an event applied. Never raises into the webhook."""
    try:
        eid, ts = ev.get("id") or "", ev.get("created") or time.time()
        if what == "renewal" and obj.get("amount_paid"):
            record(eid, tid, "subscription", obj["amount_paid"], _tax_of(obj), obj.get("currency"), ts, obj.get("id"))
        elif what == "topup" and obj.get("amount_total") and obj.get("payment_status", "paid") == "paid":
            record(eid, tid, "pack", obj["amount_total"], _tax_of(obj), obj.get("currency"), ts, obj.get("id"))
        elif what in ("refund", "sub_refund"):
            ch = str(obj.get("id")); _init()
            with db.use(db.DB):
                done = -int(db.q("SELECT COALESCE(SUM(gross_minor),0) s FROM billing_revenue WHERE kind='refund' AND ref=?", (ch,), one=True)["s"])
            new = int(obj.get("amount_refunded") or 0) - done
            if new > 0:   # tax share of a refund follows the original charge's tax ratio when Stripe reports it
                paid = max(1, int(obj.get("amount") or new)); tax = int(round(_tax_of(obj) * new / paid))
                record(eid, tid, "refund", -new, -tax, obj.get("currency"), ts, ch)
        elif what == "dispute" and str(ev.get("type", "")).endswith("closed") and obj.get("status") == "lost":
            record(eid, tid, "dispute", -int(obj.get("amount") or 0), 0, obj.get("currency"), ts, obj.get("id"))
    except Exception:
        pass


# ---------------------------------------------------------------- per-credit price of a lot (inside the tenant DB)
def _plan_price_minor(plan, interval="m"):
    from . import price_book
    p = (price_book.current().get("plans") or {}).get(plan) or {}
    usd = ((p.get("prices") or {}).get("usd") or {}).get("y" if interval == "y" else "m") or 0
    return float(usd) * 100 / (12 if interval == "y" else 1)


def usd_per(cur, pack=None):
    """F-004: packs and plans are now charged in pounds. Margins compare with provider costs in USD, so revenue is turned into USD with
    the price book's own prices (the same pack's usd / gbp price; else the average over every pack priced in both), never a live rate."""
    cur = str(cur or "usd").lower()
    if cur == "usd": return 1.0
    try:
        import os
        env = os.environ.get(f"OPERATOR_FX_{cur.upper()}_USD")
        if env: return float(env)
        from . import price_book
        packs = price_book.current().get("packs") or {}
        def r(p):
            pr = (p or {}).get("prices") or {}
            return float(pr["usd"]) / float(pr[cur]) if pr.get("usd") and pr.get(cur) else None
        if pack and r(packs.get(pack)): return r(packs.get(pack))
        rs = [x for x in (r(p) for p in packs.values()) if x]
        if rs: return sum(rs) / len(rs)
    except Exception: pass
    return 1.27 if cur == "gbp" else 1.0


def _lot_price(lot, tid, w, cache):
    """Minor units per credit for this lot."""
    k = lot["lot_id"]
    if k in cache: return cache[k]
    src = lot["source"]; v = 0.0
    if src == "topup" and lot.get("order_id"):
        o = db.q("SELECT price_minor, credits, currency, pack FROM credit_orders WHERE id=?", (lot["order_id"],), one=True)
        if o and o["credits"]: v = float(o["price_minor"]) * usd_per(o["currency"], o["pack"]) / float(o["credits"])
    elif src in ("allowance", "rollover") and w.get("plan") != "free":
        allow = float(w.get("allowance") or 0) or 1.0; _init()
        with db.use(db.DB):
            r = db.q("SELECT net_minor, currency FROM billing_revenue WHERE tenant=? AND kind='subscription' AND ts<=? ORDER BY ts DESC LIMIT 1",
                     (tid, float(lot.get("created") or time.time()) + DAY), one=True)
        months = 12 if (w.get("interval") or "m") == "y" else 1
        v = (float(r["net_minor"]) * usd_per(r["currency"]) / months / allow) if r else _plan_price_minor(w.get("plan"), "m") / allow
    cache[k] = v
    return v


def tenant_rows(tid, frm, to):
    """[{day, action, credits, revenue_minor, provider_cost_usd}] for one client workspace."""
    from . import tenancy, credits
    t = tenancy.get(tid)
    if not t or t.get("kind") != "client": return []
    out = []
    with tenancy.use(t):
        credits._init()
        try: from . import credit_lots as L; L.init()
        except Exception: pass
        w = db.q("SELECT * FROM credit_wallet WHERE id=1", one=True) or {}
        lots = {l["lot_id"]: l for l in db.q("SELECT * FROM credit_lots")}
        cache = {}
        q = ("SELECT ts, kind, amount, lot_id, action, provider_cost_usd FROM credit_ledger WHERE ts>=? AND ts<? AND action IS NOT NULL "
             f"AND kind NOT IN ({','.join('?' * len(CONSUME_EXCLUDE))})")
        for r in db.q(q, (frm, to, *CONSUME_EXCLUDE)):
            cr = -float(r["amount"] or 0)
            lot = lots.get(r["lot_id"])
            price = _lot_price(lot, tid, w, cache) if lot else 0.0
            out.append({"day": time.strftime("%Y-%m-%d", time.gmtime(r["ts"])), "action": r["action"], "credits": cr,
                        "revenue_minor": cr * price, "provider_cost_usd": float(r["provider_cost_usd"] or 0)})
    return out


def _clients():
    from . import tenancy
    # D3 / P9 addendum O5: test and QA workspaces never count in the owner's billing metrics or alerts
    return [r["id"] for r in (tenancy.reg_exec("SELECT id FROM tenants WHERE kind='client'", ()) or []) if not tenancy.is_test(tenancy.get(r["id"]))]


def _agg(rows, key):
    g = defaultdict(lambda: {"credits": 0.0, "revenue": 0.0, "provider_cost": 0.0})
    for r in rows:
        a = g[key(r)]; a["credits"] += r["credits"]; a["revenue"] += r["revenue_minor"] / 100; a["provider_cost"] += r["provider_cost_usd"]
    for a in g.values():
        a["margin"] = round(a["revenue"] - a["provider_cost"], 4)
        a["margin_pct"] = round(100 * a["margin"] / a["revenue"], 2) if a["revenue"] > 0 else None
        for k in ("credits", "revenue", "provider_cost"): a[k] = round(a[k], 4)
    return dict(g)


def actions(frm, to, tenants=None):
    rows = [r for tid in (tenants or _clients()) for r in tenant_rows(tid, frm, to)]
    return _agg(rows, lambda r: r["action"])


def tenant(tid, frm, to):
    rows = tenant_rows(tid, frm, to)
    return {"tenant": tid, "by_action": _agg(rows, lambda r: r["action"]), "by_day": _agg(rows, lambda r: r["day"]),
            "collected": _collected(frm, to, tid)}


def _collected(frm, to, tid=None):
    _init()
    with db.use(db.DB):
        q = "SELECT kind, currency, SUM(net_minor) s, COUNT(*) n FROM billing_revenue WHERE ts>=? AND ts<?" + (" AND tenant=?" if tid else "") + \
            " GROUP BY kind, currency"
        return [dict(r) for r in db.q(q, (frm, to, tid) if tid else (frm, to))]


def platform(frm, to, now=None):
    """MRR, ARR, ARPU, refunds, chargebacks, breakage, deferred revenue, auto-refill, conversion, churn, cohort NRR."""
    from . import tenancy, credits
    now = now or time.time(); paid, mrr_minor, deferred, breakage, refill_on, refills = [], 0.0, 0.0, 0.0, 0, 0
    clients = _clients(); signups = {}
    for tid in clients:
        t = tenancy.get(tid)
        with tenancy.use(t):
            credits._init()
            try: from . import credit_lots as L; L.init()
            except Exception: pass
            w = db.q("SELECT * FROM credit_wallet WHERE id=1", one=True) or {}
            if w.get("plan") and w["plan"] != "free" and w.get("sub_id"):
                paid.append(tid); mrr_minor += _plan_price_minor(w["plan"], w.get("interval") or "m") if (w.get("interval") or "m") == "y" \
                    else _last_sub_net(tid) or _plan_price_minor(w["plan"])
            cache = {}
            for l in db.q("SELECT * FROM credit_lots WHERE remaining>0"):
                deferred += float(l["remaining"]) * _lot_price(l, tid, w, cache)
            breakage += -float(db.q("SELECT COALESCE(SUM(amount),0) s FROM credit_ledger WHERE kind='expire' AND ts>=? AND ts<?", (frm, to), one=True)["s"] or 0)
            try:
                a = db.q("SELECT enabled FROM auto_refill WHERE tenant=?", (tid,), one=True)
                refill_on += int(bool(a and a["enabled"]))
                refills += db.q("SELECT COUNT(*) n FROM credit_orders WHERE username='auto-refill' AND status='paid' AND created>=? AND created<?",
                                (frm, to), one=True)["n"]
            except Exception: pass
        s = tenancy.reg_exec("SELECT created FROM tenants WHERE id=?", (tid,), one=True) or {}
        signups[tid] = float(s.get("created") or 0)
    col = _collected(frm, to)
    tot = lambda kind: sum(r["s"] or 0 for r in col if r["kind"] == kind) / 100
    churned = 0
    with db.use(db.DB):
        try: churned = db.q("SELECT COUNT(DISTINCT target) n FROM audit WHERE action='billing_state' AND target LIKE '%->downgraded' AND ts>=? AND ts<?",
                            (frm, to), one=True)["n"]
        except Exception: churned = 0
    new60 = [t for t, c in signups.items() if now - 60 * DAY <= c <= now]
    conv = round(100 * sum(1 for t in new60 if t in paid) / len(new60), 2) if new60 else None
    return {"from": frm, "to": to, "mrr": round(mrr_minor / 100, 2), "arr": round(12 * mrr_minor / 100, 2), "paying": len(paid),
            "arpu": round(mrr_minor / 100 / len(paid), 2) if paid else 0.0, "collected_subscriptions": tot("subscription"),
            "collected_packs": tot("pack"), "refunds": -tot("refund"), "chargebacks": -tot("dispute"),
            "breakage_credits": round(breakage, 2), "deferred_revenue": round(deferred / 100, 2),
            "auto_refill_opted_in": refill_on, "auto_refill_rate_pct": round(100 * refill_on / len(clients), 2) if clients else 0.0,
            "auto_refills": refills, "free_to_paid_60d_pct": conv, "churned": churned, "nrr_cohorts": nrr(now)}


def _last_sub_net(tid):
    _init()
    with db.use(db.DB):
        r = db.q("SELECT net_minor FROM billing_revenue WHERE tenant=? AND kind='subscription' ORDER BY ts DESC LIMIT 1", (tid,), one=True)
    return float(r["net_minor"]) if r else 0.0


def _month(ts): return time.strftime("%Y-%m", time.gmtime(ts))


def nrr(now=None, months=6):
    """Net revenue retention by signup-month cohort: this month's net collected / the cohort's first paying month's net (percent)."""
    _init(); now = now or time.time()
    with db.use(db.DB):
        rows = db.q("SELECT tenant, ts, net_minor FROM billing_revenue")
    first, by = {}, defaultdict(lambda: defaultdict(float))
    for r in rows:
        m = _month(r["ts"]); by[r["tenant"]][m] += r["net_minor"]
        first[r["tenant"]] = min(first.get(r["tenant"], m), m)
    cur = _month(now); cohorts = defaultdict(lambda: [0.0, 0.0])
    for t, m0 in first.items():
        cohorts[m0][0] += by[t][m0]; cohorts[m0][1] += by[t].get(cur, 0.0)
    return {m: round(100 * b / a, 2) if a else None for m, (a, b) in sorted(cohorts.items())[-months:]}


def alerts(now=None, notify=True, tenants=None):
    """Action margin under 80% over 7 days; a tenant's provider cost over $25 in a day. Owner in-app notification only."""
    now = now or time.time(); out = []
    for a, v in actions(now - 7 * DAY, now, tenants).items():
        if v["revenue"] > 0 and v["margin"] / v["revenue"] < MARGIN_ALERT:
            out.append({"kind": "margin", "action": a, "margin_pct": v["margin_pct"], "text": f"{a}: margin {v['margin_pct']}% over 7 days (under 80%)"})
        elif v["revenue"] <= 0 and v["provider_cost"] > 0:
            out.append({"kind": "margin", "action": a, "margin_pct": None, "text": f"{a}: provider cost with no recognised revenue over 7 days"})
    for tid in (tenants or _clients()):
        for day, v in _agg(tenant_rows(tid, now - DAY, now), lambda r: "d").items():
            if v["provider_cost"] > TENANT_DAILY_COST_ALERT:
                out.append({"kind": "tenant_cost", "tenant": tid, "cost": v["provider_cost"],
                            "text": f"{tid}: provider cost ${v['provider_cost']:.2f} in the last day (over $25)"})
    if notify and out:
        try:
            from . import notifications
            with db.use(db.DB):
                for u in db.q("SELECT username FROM users WHERE role='owner'") or [{"username": "owner"}]:
                    notifications.add(u["username"], f"Billing alerts: {len(out)}", "/owner/credits", "warning",
                                      "; ".join(x["text"] for x in out)[:300])
        except Exception:
            pass
    return out


# ---------------------------------------------------------------- B13: MBang revenue-share statement (reporting only)
def period_bounds(period):
    y, m = (int(x) for x in str(period).split("-"))
    start = calendar.timegm((y, m, 1, 0, 0, 0)); end = calendar.timegm((y + (m == 12), 1 if m == 12 else m + 1, 1, 0, 0, 0))
    return float(start), float(end)


def revshare(period):
    """30% of net member revenue to MBang (done-for-you: MBang 80% / platform 20%). Built on rev_share.Terms/settle; the statement keeps
    owner_approval_required=True and executed=False. Refunds and lost disputes landing in this period are netted here."""
    from . import price_book, rev_share
    rs = price_book.current().get("revshare") or {}
    frm, to = period_bounds(period); _init()
    with db.use(db.DB):
        rows = db.q("SELECT * FROM billing_revenue WHERE ts>=? AND ts<? ORDER BY ts", (frm, to))
    out = {"period": period, "partner": "MBang", "owner_approval_required": True, "executed": False, "statements": {}}
    for dfy, pct in ((0, rs.get("mbang_pct_of_net", 30)), (1, rs.get("dfy_mbang_pct", 80))):
        part = [r for r in rows if int(r["dfy"] or 0) == dfy]
        if not part and dfy: continue
        terms = rev_share.new_terms("MBang", basis="net", percentage=pct, currency="USD",
                                    net_definition="amounts collected from member workspaces excluding VAT/sales tax, less refunds and chargebacks",
                                    attributable_revenue="all member billing collected by the platform in the period")
        receipts = [{"id": r["event_id"], "amount": r["net_minor"] / 100, "date": time.strftime("%Y-%m-%d", time.gmtime(r["ts"])),
                     "received": time.strftime("%Y-%m-%d", time.gmtime(r["ts"])), "attributed_at": time.strftime("%Y-%m-%d", time.gmtime(r["ts"])),
                     "attribution": "yes"} for r in part if r["net_minor"] > 0]
        refunds = [{"receipt_id": r["event_id"], "amount": -r["net_minor"] / 100, "kind": "chargeback" if r["kind"] == "dispute" else "refund"}
                   for r in part if r["net_minor"] < 0]
        st = rev_share.settle(terms, {"period": period, "receipts": receipts, "refunds": refunds, "net_deductions": {}})
        st = {**st, "owner_approval_required": True, "executed": False}
        net = sum(r["net_minor"] for r in part) / 100
        out["statements"]["dfy" if dfy else "member_net"] = {"partner_pct": pct, "net_revenue": round(net, 2),
                                                             "partner_share": round(net * pct / 100, 2), "statement": st}
    out["partner_total"] = round(sum(s["partner_share"] for s in out["statements"].values()), 2)
    return out


def revshare_csv(period):
    r = revshare(period); lines = ["period,stream,net_revenue,partner_pct,partner_share,executed"]
    for k, s in r["statements"].items(): lines.append(f"{period},{k},{s['net_revenue']:.2f},{s['partner_pct']},{s['partner_share']:.2f},false")
    return "\n".join(lines) + "\n"
