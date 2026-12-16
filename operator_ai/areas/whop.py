"""Whop through OAuth 2.1 + PKCE (oauth_connect PROV["whop"]; docs.whop.com/developer/guides/oauth, checked 10 Nov 2026).
The token acts as the member who approved MBang AI, bounded by what that member can do in their Whop company. After sign-in MBang AI
finds the member's business itself (oauth_connect.whop_companies; the member only picks when they manage several); the old "paste your
company id" field stays as a hidden fallback. OPERATOR_WHOP_MODE=sandbox points login and API at sandbox-api.whop.com.
API versions (t947u / t967u): memberships, checkout and cancel still call Whop's default version (2025-01-01, `company_id`).
The read ops (businesses, products, payments) and product create pin Api-Version-Date 2026-12-04-3 (`account_id`).
Product create also sends visibility (default hidden, so a new product is not listed on the store until the member asks for visible).
  list_businesses     the business accounts this login owns or manages (read)
  list_products       the company's products: titles and visibility, no customer data (read)
  payments            recent payments: counts and totals only, no customer data (read)
  list_memberships    memberships in the company (read)
  create_product      a product in the company (tap: customers can see a product)
  create_checkout     a checkout link for a one-time or recurring plan (write gate; no money moves until a buyer pays)
  cancel_membership   cancel a membership, now or at period end (change gate: it removes a customer's access)
Not done here: charging a customer's saved card. Whop's public API has no member-approved "charge now" call for an app, so
money only moves when a buyer completes a checkout. Every write carries an Idempotency-Key from the approval. Practice never calls out."""
import re
from decimal import Decimal, InvalidOperation
from .. import connections, exec_hub as hub, oauth_connect

F = connections.F


def api(): return ("https://sandbox-api.whop.com" if oauth_connect.whop_sandbox() else "https://api.whop.com") + "/api/v1"


def _H(h, ctx, write=False):
    if ctx["mode"] != "live": return {}
    hd = {"Authorization": f"Bearer {ctx['conn'].get('token')}", "Content-Type": "application/json"}
    if write: hd["Idempotency-Key"] = f"mbang-{h.action or 'x'}-{len(h.calls)}"
    return hd


def _co(ctx):
    c = str(ctx["conn"].get("company_id") or "").strip() if ctx["mode"] == "live" else "biz_practice00001"
    if not re.fullmatch(r"biz_[A-Za-z0-9]{6,40}", c): raise hub.ExError("MBang AI hasn't found your Whop business yet.", oauth_connect.setup_note("whop") or "Press Connect on the Whop card.", "setup")
    return c


def _t(c):
    co = str(c.get("company_id") or "")
    if not re.fullmatch(r"biz_[A-Za-z0-9]{6,40}", co): return (False, oauth_connect.setup_note("whop") or "Connect Whop first, so MBang AI can find your business.")
    j = hub.Http("whop", "live").req("GET", f"{api()}/memberships", headers={"Authorization": f"Bearer {c['token']}"}, params={"company_id": co, "first": 1}) or {}
    return (True, f"Whop company {co} connected") if isinstance(j.get("data"), list) else (False, "Whop didn't let this account read that company")


connections.CONN.setdefault("whop", dict(label="Whop", rows=[], login="Your Whop account (an owner or admin of the company)",
    how="Press Connect and approve MBang AI in Whop. MBang AI then finds your business by itself (if you manage several, you pick one).",
    fields=[F("token", "Access token (filled in by Connect)"), {**F("company_id", "Business id (biz_...), only if the automatic lookup can't find it", secret=False), "hidden": True}], test=_t))


def _price(p, key):
    try: v = round(float(p.get(key)), 2)
    except (TypeError, ValueError): raise hub.ExError("Give the price as a number.", "", "invalid")
    if not 0.5 <= v <= 50000: raise hub.ExError("The price must be between 0.50 and 50,000.", "", "invalid")
    return v


def _clean(v):
    """A value as plain text; None / 'none' / 'null' (what an empty field turns into) is '' so it never reaches a title or a sentence."""
    t = "" if v is None else str(v).strip()
    return "" if t.lower() in ("none", "null", "undefined", "nan") else t


def run_memberships(h, p, ctx):
    j = h.req("GET", f"{api()}/memberships", headers=_H(h, ctx), params={"company_id": _co(ctx), "first": 50}) or {}
    rows = [{"id": m.get("id"), "status": m.get("status"), "product": (m.get("product") or {}).get("title"),
             "email": (m.get("user") or {}).get("email")} for m in (j.get("data") or [])][:50]
    active = sum(1 for r in rows if r["status"] in ("active", "trialing"))
    more = len(rows) >= 50
    return {"memberships": rows, "count": len(rows), "active": active, "capped": more,
            "say": f"You have {len(rows)}{'+' if more else ''} Whop membership{'' if len(rows) == 1 and not more else 's'}"
                   f"{f', {active} active' if rows else ''}."}


# ---- t947u: read ops on the pinned 2026-12-04-3 API (`account_id`). No customer data leaves these: product titles, counts, totals.
def _HV(h, ctx):
    if ctx["mode"] != "live": return {}
    return oauth_connect.whop_headers(ctx["conn"].get("token"))


def _HW(h, ctx):
    """Pinned current API plus a write Idempotency-Key. Used by product create so the product lands on the chosen business."""
    hd = dict(_HV(h, ctx))
    if not hd: return {}
    hd["Content-Type"] = "application/json"
    hd["Idempotency-Key"] = f"mbang-{h.action or 'x'}-{len(h.calls)}"
    return hd


_VIS = {"visible", "hidden", "archived", "quick_link"}
_VIS_ALIAS = {"unlisted": "hidden", "private": "hidden", "draft": "hidden", "unpublished": "hidden",
              "public": "visible", "published": "visible", "listed": "visible"}


def _visibility(p, default="hidden"):
    v = _clean(p.get("visibility")).lower()
    v = _VIS_ALIAS.get(v, v)
    if not v: return default
    if v not in _VIS: raise hub.ExError("Visibility must be hidden or visible.", "Say hidden (not on the store) or visible.", "invalid")
    return v


def _pages(h, ctx, path, params, limit=200):
    """Up to `limit` rows of a pinned-version list, following the cursor. -> (rows, total or None, more)"""
    rows, after, total, more = [], "", None, False
    while len(rows) < limit:
        q = {**params, "first": 50, "include_total_count": "true"}
        if after: q["after"] = after
        j = h.req("GET", f"{api()}{path}", headers=_HV(h, ctx), params=q) or {}
        rows += [x for x in (j.get("data") or []) if isinstance(x, dict)]
        pi = j.get("page_info") or {}
        if isinstance(pi.get("total_count"), int): total = pi["total_count"]
        more = bool(pi.get("has_next_page") and pi.get("end_cursor"))
        if not more: break
        after = str(pi["end_cursor"])
    return rows[:limit], total, more or len(rows) > limit


def run_businesses(h, p, ctx):
    rows, _t_, _m = _pages(h, ctx, "/accounts", {}, 50)
    biz = [{"id": r.get("id"), "title": _clean(r.get("title") or r.get("route")) or r.get("id")} for r in rows if str(r.get("id") or "").startswith("biz_")]
    return {"businesses": biz, "count": len(biz), "say": f"Your Whop login manages {len(biz)} business{'' if len(biz) == 1 else 'es'}"
                                                           f"{': ' + ', '.join(b['title'] for b in biz[:8]) if biz else ''}."}


def run_products(h, p, ctx):
    rows, total, more = _pages(h, ctx, "/products", {"account_id": _co(ctx)})
    items = [{"id": r.get("id"), "title": _clean(r.get("title")) or r.get("id"), "visibility": _clean(r.get("visibility"))} for r in rows]
    n = total if total is not None else len(items)
    plus = "+" if more and total is None else ""
    if not n: say = "You have no Whop products yet. Ask me to create one and I'll show it for your approval first."
    else:
        names = ", ".join(i["title"] for i in items[:8])
        say = f"You have {n}{plus} Whop product{'' if n == 1 and not plus else 's'}: {names}{' and more' if n > 8 else ''}."
    return {"products": items, "count": n, "capped": bool(plus), "say": say}


def _money(m):
    """Whop sends money as {"amount": "49.00", "currency": "usd"}. -> (Decimal or None, 'USD')"""
    if not isinstance(m, dict): return None, ""
    try: return Decimal(str(m.get("amount"))), str(m.get("currency") or "").upper()
    except (InvalidOperation, ValueError): return None, str(m.get("currency") or "").upper()


def run_payments(h, p, ctx):
    try: days = max(1, min(int(p.get("days") or 30), 90))
    except (TypeError, ValueError): days = 30
    import datetime
    since = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows, total, more = _pages(h, ctx, "/payments", {"account_id": _co(ctx), "created_after": since})
    paid, others, sums = 0, 0, {}
    items = []
    for r in rows:
        st = _clean(r.get("status")) or "unknown"
        amt, cur = _money(r.get("total") if r.get("total") is not None else r.get("amount"))
        if st == "paid":
            paid += 1
            if amt is not None: sums[cur or "?"] = sums.get(cur or "?", Decimal(0)) + amt
        else: others += 1
        items.append({"id": r.get("id"), "when": _clean(r.get("paid_at") or r.get("created_at")), "status": st,
                      "amount": f"{amt:.2f}" if amt is not None else "", "currency": cur})
    n = total if total is not None else len(rows)
    capped = more and total is None
    money = ", ".join(f"{c} {v:,.2f}" for c, v in sorted(sums.items()))
    say = (f"In the last {days} days: {n}{'+' if capped else ''} Whop payment{'' if n == 1 and not capped else 's'}"
           f"{f', {paid} paid' + (f' ({money})' if money else '') + (f', {others} not paid' if others else '') if rows else ''}."
           if rows or n else f"No Whop payments in the last {days} days.")
    return {"payments": items[:25], "days": days, "count": n, "paid": paid, "not_paid": others, "totals": {c: f"{v:.2f}" for c, v in sums.items()}, "capped": capped, "say": say}


def run_product(h, p, ctx):
    title = _clean(p.get("title"))
    if not title: raise hub.ExError("Give the product a title.", "Tell me what to call it, e.g. 'create a product called Coaching Starter'.", "invalid")
    vis = _visibility(p)
    body = {"account_id": _co(ctx), "title": title[:80], "visibility": vis}
    desc = _clean(p.get("description"))[:1000]
    if desc: body["description"] = desc
    j = h.req("POST", f"{api()}/products", headers=_HW(h, ctx), json_body=body) or {}
    pid = str(j.get("id") or "")
    if not pid.startswith("prod_"):
        raise hub.ExError("Whop didn't confirm the product was created.", "Check Whop before asking again, so a second product isn't created.", "provider")
    return {"product_id": pid, "title": j.get("title") or title, "visibility": _clean(j.get("visibility")) or vis}


def run_checkout(h, p, ctx):
    pid = str(p.get("product_id") or "").strip()
    if not re.fullmatch(r"prod_[A-Za-z0-9]{6,40}", pid): raise hub.ExError("Give the Whop product id (prod_...).", "Create the product first.", "invalid")
    cur = str(p.get("currency") or "usd").lower()
    if not re.fullmatch(r"[a-z]{3}", cur): raise hub.ExError("Give a 3-letter currency code.", "", "invalid")
    plan = {"company_id": _co(ctx), "currency": cur, "product_id": pid}
    period = p.get("billing_period_days")
    if period:
        try: days = int(period)
        except (TypeError, ValueError): raise hub.ExError("Give the billing period in days.", "", "invalid")
        if not 1 <= days <= 730: raise hub.ExError("The billing period must be 1 to 730 days.", "", "invalid")
        plan.update(plan_type="renewal", renewal_price=_price(p, "price"), billing_period=days, initial_price=0)
    else: plan.update(plan_type="one_time", initial_price=_price(p, "price"))
    body = {"mode": "payment", "plan": plan}
    ru = str(p.get("redirect_url") or "").strip()
    if ru:
        if not ru.startswith("https://"): raise hub.ExError("The return link must start with https://.", "", "invalid")
        body["redirect_url"] = ru
    j = h.req("POST", f"{api()}/checkout_configurations", headers=_H(h, ctx, True), json_body=body) or {}
    if not j.get("purchase_url"): raise hub.ExError("Whop didn't return a checkout link.", "", "provider")
    return {"checkout_id": j.get("id"), "purchase_url": j.get("purchase_url"), "plan_id": (j.get("plan") or {}).get("id")}


def run_cancel(h, p, ctx):
    mid = str(p.get("membership_id") or "").strip()
    if not re.fullmatch(r"mem_[A-Za-z0-9]{6,40}", mid): raise hub.ExError("Give the Whop membership id (mem_...).", "", "invalid")
    at_end = bool(p.get("at_period_end", True))
    j = h.req("POST", f"{api()}/memberships/{mid}/cancel", headers=_H(h, ctx, True),
              json_body={"cancel_at_period_end": at_end, "reason": str(p.get("reason") or "")[:500] or None}) or {}
    return {"membership_id": mid, "status": j.get("status"), "cancel_at_period_end": j.get("cancel_at_period_end", at_end)}


# ---- Phase H, part 2: read a write back from Whop (one GET by id) before chat says it was done.
def verify_product(h, p, res, ctx):
    pid = str(res.get("product_id") or "")
    j = (h.req("GET", f"{api()}/products/{pid}", headers=_HV(h, ctx)) or {}) if pid else {}
    if not pid or str(j.get("id") or "") != pid: raise hub.ExError("Whop doesn't show that product.", "Check your products in Whop.", "not_found")
    return {}


def verify_checkout(h, p, res, ctx):
    cid = str(res.get("checkout_id") or "")
    j = (h.req("GET", f"{api()}/checkout_configurations/{cid}", headers=_H(h, ctx)) or {}) if cid else {}
    if not cid or str(j.get("id") or "") != cid: raise hub.ExError("Whop doesn't show that checkout link.", "Check your checkout links in Whop.", "not_found")
    return {"link": j.get("purchase_url") or res.get("purchase_url")}


def verify_cancel(h, p, res, ctx):
    mid = str(res.get("membership_id") or "")
    j = (h.req("GET", f"{api()}/memberships/{mid}", headers=_H(h, ctx)) or {}) if mid else {}
    if not mid or str(j.get("id") or "") != mid: raise hub.ExError("Whop doesn't show that membership.", "Check the membership in Whop.", "not_found")
    if not (j.get("cancel_at_period_end") is True or str(j.get("status") or "").lower() in ("canceled", "cancelled", "canceling", "expired")):
        raise hub.ExError("Whop doesn't show that membership as cancelled.", "Check the membership in Whop before cancelling again.", "not_found")
    return {}


def practice(method, url, body):
    if method.upper() == "GET" and url.endswith("/accounts"): return {"data": [{"id": "biz_practice00001", "title": "Practice business"}], "page_info": {"has_next_page": False}}
    if method.upper() == "GET" and url.endswith("/products"):
        return {"data": [{"id": "prod_practice0001", "title": "Practice course", "visibility": "visible"}], "page_info": {"has_next_page": False, "total_count": 1}}
    if method.upper() == "GET" and url.endswith("/payments"):
        return {"data": [{"id": "pay_practice00001", "status": "paid", "total": {"amount": "49.00", "currency": "usd"}, "created_at": "2026-01-01T00:00:00Z"}],
                "page_info": {"has_next_page": False, "total_count": 1}}
    if url.endswith("/memberships"): return {"data": [{"id": "mem_practice0001", "status": "active", "product": {"title": "Practice course"}}]}
    if url.endswith("/products"): return {"id": "prod_practice0001", "title": body.get("title"), "visibility": body.get("visibility") or "hidden"}
    if url.endswith("/checkout_configurations"): return {"id": "ch_practice0001", "purchase_url": "https://whop.com/checkout/ch_practice0001/", "plan": {"id": "plan_practice01"}}
    if url.endswith("/cancel"): return {"status": "active", "cancel_at_period_end": body.get("cancel_at_period_end")}
    return {}


def _d_product(p):
    t = _clean(p.get("title"))
    vis = _visibility(p)
    base = f'Create the Whop product "{t}"' if t else "Create a Whop product"
    if vis == "hidden": return base + " (hidden, not listed on the store)"
    if vis == "visible": return base + " (visible on the store)"
    return base + f" ({vis})"


def _d_checkout(p):
    pid, price = _clean(p.get("product_id")), _clean(p.get("price"))
    return ("Create a Whop checkout link" + (f" for {pid}" if pid else "") + (f" at {(_clean(p.get('currency')) or 'usd').upper()} {price}" if price else "")
            + (f" every {_clean(p.get('billing_period_days'))} days" if _clean(p.get("billing_period_days")) else ""))


def _d_cancel(p):
    mid = _clean(p.get("membership_id"))
    return ("Cancel Whop membership " + mid if mid else "Cancel a Whop membership") + (" at the end of the period" if p.get("at_period_end", True) else " now (access ends immediately)")


hub.area("whop", "Whop", "whop", {
    "list_businesses": {"gate": None, "run": run_businesses, "scopes": ["company:basic:read"], "describe": lambda p: "List the Whop businesses you manage (read only)"},
    "list_products": {"gate": None, "run": run_products, "scopes": ["access_pass:basic:read"], "describe": lambda p: "Read your Whop products (read only)"},
    "payments": {"gate": None, "run": run_payments, "scopes": ["payment:basic:read"], "describe": lambda p: "Read your recent Whop payments (counts and totals, read only)"},
    "list_memberships": {"gate": None, "run": run_memberships, "describe": lambda p: "Read your Whop memberships (read only)"},
    "create_product": {"gate": "write", "run": run_product, "verify": verify_product, "describe": _d_product},
    "create_checkout": {"gate": "write", "run": run_checkout, "verify": verify_checkout, "describe": _d_checkout},
    "cancel_membership": {"gate": "change", "run": run_cancel, "verify": verify_cancel, "describe": _d_cancel},
}, practice, live_note="Every change waits for your approval. Money only moves when a buyer completes a checkout.", test=_t)
