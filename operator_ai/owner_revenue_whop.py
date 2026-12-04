"""OAB-57 P4 (t932u): Whop revenue for the owner view, from the Whop records already stored. Read-only.

What is stored today:
  whop_events               one row per signed webhook delivery (event_id, type, ts = arrival, result JSON). The raw payload is NOT stored,
                            so a payment's own amount is not on record.
  whop_memberships          one row per Whop membership (tenant, email, plan, status).
  whop_credit_pack_orders   one row per credit-pack purchase (plan, tenant, credits, clawed credits, status).

So every Whop figure here is an ESTIMATE from list prices, never a settled payout:
  * membership: each payment.succeeded for our membership that was applied (not ignored, not stale, not a pack) counts one period at the
    plan's list price: $297 monthly, $2,497 yearly (price_book.MEMBERSHIP). A membership whose plan id is not on record is counted at the
    monthly price and listed as "assumed monthly".
  * credit packs: each pack order at its configured price (WHOP_CREDIT_PACKS), minus the clawed share (refunds / lost disputes).
  * Whop refunds and disputes on memberships are not on record as amounts, so they cannot be subtracted; the output says so."""
from __future__ import annotations

import json

PAID_TYPES = ("payment.succeeded",)


def _minor(x):
    try: return int(round(float(x) * 100))
    except (TypeError, ValueError): return None



def _rows(sql, args=()):
    from . import db
    try:
        with db.use(db.DB):
            return db.q(sql, args) or []
    except Exception:
        return []


def plan_prices():
    """{plan_id: (label, price_minor)} for the membership plans, from the code's own plan ids and price book."""
    from . import whop_billing as WB, price_book
    p = WB.plans(); m = price_book.MEMBERSHIP
    out = {}
    if p.get("monthly"): out[p["monthly"]] = ("monthly", _minor(m.get("monthly")))
    for y in {p.get("yearly"), getattr(WB, "PLAN_YEARLY_DEFAULT", "")} - {None, ""}:
        out[y] = ("yearly", _minor(m.get("yearly")))
    return out, ("monthly", _minor(m.get("monthly")))


def _result(s):
    try: r = json.loads(s or "{}"); return r if isinstance(r, dict) else {}
    except ValueError: return {}


def whop_rows():
    """[{tenant, source: 'whop', kind, net_minor, gross_minor, currency, ts, estimated: True, note}]"""
    from . import db, whop_billing as WB
    try: WB._init()
    except Exception: pass
    prices, monthly = plan_prices()
    mem = {}; mem_rows = _rows("SELECT membership_id, tenant, plan FROM whop_memberships")
    for r in mem_rows:
        if r.get("tenant"): mem.setdefault(r["tenant"], r.get("plan") or "")
    out = []
    for e in _rows("SELECT event_id, type, ts, result FROM whop_events WHERE type IN ({})".format(",".join("?" * len(PAID_TYPES))), PAID_TYPES):
        res = _result(e.get("result"))
        if res.get("pack") or res.get("ignored") or res.get("stale") or res.get("duplicate"): continue
        tid = res.get("tenant") or ""
        if not tid:
            # a public-page purchase kept as unclaimed: it counts once the membership has been claimed by a workspace
            continue
        label, price = prices.get(mem.get(tid) or "", (None, None))
        assumed = False
        if price is None:
            label, price = monthly; assumed = True
        out.append({"tenant": tid, "source": "whop", "kind": f"whop_membership_{label}", "net_minor": price or 0, "gross_minor": price or 0,
                    "currency": "usd", "ts": e.get("ts"), "estimated": True,
                    "note": "plan not on record: assumed monthly" if assumed else ""})
    packs = {}
    try: packs = WB.credit_packs() or {}
    except Exception: packs = {}
    for o in _rows("SELECT purchase_key, plan, tenant, credits, credited, clawed, status, created FROM whop_credit_pack_orders"):
        p = packs.get(o.get("plan") or "") or {}
        price = _minor(p.get("price")) if p.get("price") is not None else None
        credits_n = float(o.get("credits") or 0); clawed = float(o.get("clawed") or 0)
        if price is None:
            out.append({"tenant": o.get("tenant") or "", "source": "whop", "kind": "whop_credit_pack", "net_minor": 0, "gross_minor": 0,
                        "currency": "usd", "ts": o.get("created"), "estimated": True, "note": "pack price not configured"})
            continue
        keep = 1.0 - (min(clawed, credits_n) / credits_n if credits_n else 0.0)
        net = int(round(price * keep))
        out.append({"tenant": o.get("tenant") or "", "source": "whop", "kind": "whop_credit_pack", "net_minor": net, "gross_minor": price,
                    "currency": (p.get("currency") or "usd").lower(), "ts": o.get("created"), "estimated": True,
                    "note": "refunded" if keep <= 0 else ("partly refunded" if keep < 1 else "")})
    out += late_claims()
    return out


def late_claims():
    """Unclaimed memberships that were later claimed by a workspace never produce a second payment event: count one payment for a claimed
    membership with no payment event attributed to it."""
    prices, monthly = plan_prices()
    paid = set()
    for e in _rows("SELECT result FROM whop_events WHERE type IN ({})".format(",".join("?" * len(PAID_TYPES))), PAID_TYPES):
        t = _result(e.get("result")).get("tenant")
        if t: paid.add(t)
    out = []
    for r in _rows("SELECT membership_id, tenant, plan, status FROM whop_memberships"):
        tid = r.get("tenant") or ""
        if not tid or tid in paid: continue
        label, price = prices.get(r.get("plan") or "", (None, None))
        assumed = price is None
        if assumed: label, price = monthly
        out.append({"tenant": tid, "source": "whop", "kind": f"whop_membership_{label}", "net_minor": price or 0, "gross_minor": price or 0,
                    "currency": "usd", "ts": None, "estimated": True, "note": ("plan not on record: assumed monthly" if assumed else "claimed later")})
        paid.add(tid)
    return out


WHOP_NOTE = ("Whop figures are estimated from list prices: $297 monthly / $2,497 yearly per successful membership payment, and each credit pack at its "
             "configured price minus refunds. The stored Whop webhooks don't keep the amount paid, and membership refunds aren't on record as amounts, "
             "so check Whop's own payouts for settled totals.")
