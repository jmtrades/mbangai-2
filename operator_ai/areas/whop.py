"""Whop through OAuth 2.1 + PKCE (oauth_connect PROV["whop"]; docs.whop.com/developer/guides/oauth, checked 10 Nov 2026).
The token acts as the member who approved MBang AI, bounded by what that member can do in their Whop company. The member pastes
their company id (biz_...) on the card. OPERATOR_WHOP_MODE=sandbox points login and API at sandbox-api.whop.com.
  list_memberships    memberships in the company (read)
  create_product      a product in the company (write gate)
  create_checkout     a checkout link for a one-time or recurring plan (write gate; no money moves until a buyer pays)
  cancel_membership   cancel a membership, now or at period end (change gate: it removes a customer's access)
Not done here: charging a customer's saved card. Whop's public API has no member-approved "charge now" call for an app, so
money only moves when a buyer completes a checkout. Every write carries an Idempotency-Key from the approval. Practice never calls out."""
import re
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
    if not re.fullmatch(r"biz_[A-Za-z0-9]{6,40}", c): raise hub.ExError("The Whop company id isn't set.", "Paste it (it starts with biz_) on the Whop card.", "setup")
    return c


def _t(c):
    co = str(c.get("company_id") or "")
    if not re.fullmatch(r"biz_[A-Za-z0-9]{6,40}", co): return (False, "Add your Whop company id (starts with biz_)")
    j = hub.Http("whop", "live").req("GET", f"{api()}/memberships", headers={"Authorization": f"Bearer {c['token']}"}, params={"company_id": co, "first": 1}) or {}
    return (True, f"Whop company {co} connected") if isinstance(j.get("data"), list) else (False, "Whop didn't let this account read that company")


connections.CONN.setdefault("whop", dict(label="Whop", rows=[], login="Your Whop account (an owner or admin of the company)",
    how="Press Connect and approve MBang AI in Whop, then paste your company id (starts with biz_).",
    fields=[F("token", "Access token (filled in by Connect)"), F("company_id", "Company id (biz_...)", secret=False)], test=_t))


def _price(p, key):
    try: v = round(float(p.get(key)), 2)
    except (TypeError, ValueError): raise hub.ExError("Give the price as a number.", "", "invalid")
    if not 0.5 <= v <= 50000: raise hub.ExError("The price must be between 0.50 and 50,000.", "", "invalid")
    return v


def run_memberships(h, p, ctx):
    j = h.req("GET", f"{api()}/memberships", headers=_H(h, ctx), params={"company_id": _co(ctx), "first": 50}) or {}
    return {"memberships": [{"id": m.get("id"), "status": m.get("status"), "product": (m.get("product") or {}).get("title"),
                             "email": (m.get("user") or {}).get("email")} for m in (j.get("data") or [])][:50]}


def run_product(h, p, ctx):
    title = str(p.get("title") or "").strip()
    if not title: raise hub.ExError("Give the product a title.", "", "invalid")
    body = {"company_id": _co(ctx), "title": title[:80], "description": str(p.get("description") or "")[:1000] or None}
    j = h.req("POST", f"{api()}/products", headers=_H(h, ctx, True), json_body={k: v for k, v in body.items() if v}) or {}
    return {"product_id": j.get("id"), "title": j.get("title") or title}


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


def practice(method, url, body):
    if url.endswith("/memberships"): return {"data": [{"id": "mem_practice0001", "status": "active", "product": {"title": "Practice course"}}]}
    if url.endswith("/products"): return {"id": "prod_practice0001", "title": body.get("title")}
    if url.endswith("/checkout_configurations"): return {"id": "ch_practice0001", "purchase_url": "https://whop.com/checkout/ch_practice0001/", "plan": {"id": "plan_practice01"}}
    if url.endswith("/cancel"): return {"status": "active", "cancel_at_period_end": body.get("cancel_at_period_end")}
    return {}


hub.area("whop", "Whop", "whop", {
    "list_memberships": {"gate": None, "run": run_memberships, "describe": lambda p: "Read your Whop memberships (read only)"},
    "create_product": {"gate": "write", "run": run_product, "describe": lambda p: f"Create the Whop product \"{p.get('title')}\""},
    "create_checkout": {"gate": "write", "run": run_checkout,
                        "describe": lambda p: f"Create a Whop checkout link for {p.get('product_id')} at {str(p.get('currency') or 'usd').upper()} {p.get('price')}"
                                              + (f" every {p.get('billing_period_days')} days" if p.get('billing_period_days') else "")},
    "cancel_membership": {"gate": "change", "run": run_cancel,
                          "describe": lambda p: f"Cancel Whop membership {p.get('membership_id')} " + ("at the end of the period" if p.get("at_period_end", True) else "now (access ends immediately)")},
}, practice, live_note="Every change waits for your approval. Money only moves when a buyer completes a checkout.", test=_t)
