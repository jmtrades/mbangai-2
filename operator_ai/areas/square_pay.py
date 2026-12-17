"""Square through OAuth (oauth_connect PROV["square"]). SANDBOX by default: connect.squareupsandbox.com and the SANDBOX app keys;
OPERATOR_SQUARE_MODE=live switches hosts AND keys together (never sandbox keys on production hosts).
Connect stores the seller's access token, merchant_id and, when the seller has exactly one active location, location_id.
  create_payment_link  a Square checkout link for an amount (write gate; no money moves until a buyer pays)
  create_customer      add a customer to the seller's directory (write gate)
  create_invoice       order + invoice for a customer, published so Square emails it (send gate)
  refund_payment       refund a payment (spend gate, money = the amount)
Every write carries an idempotency key derived from the approval, so a retry can't create or refund twice. Practice never calls out."""
import re
from .. import connections, exec_hub as hub, oauth_connect

F = connections.F
VERSION_DEFAULT = "2025-10-16"   # Square-Version header (NEEDS-VERIFY against Square's changelog at go-live)


def live_mode(): return (oauth_connect.env("OPERATOR_SQUARE_MODE") or "sandbox").strip().lower() == "live"
def api(): return "https://connect.squareup.com" if live_mode() else "https://connect.squareupsandbox.com"
def version(): return oauth_connect.env("OPERATOR_SQUARE_VERSION") or VERSION_DEFAULT


def _H(ctx):
    if ctx["mode"] != "live": return {}
    return {"Authorization": f"Bearer {ctx['conn'].get('token')}", "Square-Version": version(), "Content-Type": "application/json"}


def _key(h, tag):
    return f"mbang-{h.action or 'x'}-{tag}"[:45]   # Square caps idempotency keys at 45 chars


def _money(p, key="amount"):
    try: v = round(float(p.get(key)), 2)
    except (TypeError, ValueError): raise hub.ExError("Give the amount as a number.", "", "invalid")
    if not 0.01 <= v <= 10000: raise hub.ExError("The amount must be between 0.01 and 10,000.", "", "invalid")
    cur = str(p.get("currency") or "USD").upper()
    if not re.fullmatch(r"[A-Z]{3}", cur): raise hub.ExError("Give a 3-letter currency code.", "", "invalid")
    return {"amount": int(round(v * 100)), "currency": cur}   # smallest unit (cents)


def _loc(ctx, p):
    l = str(p.get("location_id") or (ctx["conn"].get("location_id") if ctx["mode"] == "live" else "LPRACTICE") or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9]{6,40}", l):
        raise hub.ExError("Which Square location? This seller has more than one.", "Give the location id, or set it on the Square card.", "setup")
    return l


def _email(p, key="email"):
    e = str(p.get(key) or "").strip()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", e): raise hub.ExError("Give a valid email address.", "", "invalid")
    return e


def _t(c):
    """Bot fix on 0811935b, N-5: the test used to pass any pasted token without calling Square ("connected (sandbox)"). It now asks
    Square itself (GET /v2/locations, read-only) and passes only on a 200."""
    tok = str(c.get("token") or "").strip()
    if not tok: return (False, "No Square access token yet: press Connect, or paste one from Developer Dashboard > Credentials.")
    code, j = connections._http("GET", f"{api()}/v2/locations", {"Authorization": f"Bearer {tok}", "Square-Version": version(), "Accept": "application/json"})
    if code == 401:
        return (False, "Square rejected this token (401). Paste an access token from Developer Dashboard > Credentials, or press Connect again.")
    if code != 200: return (False, f"HTTP {code}")
    locations = j.get("locations") if isinstance(j, dict) else None
    if not isinstance(locations, list): return False, "Square did not return your locations."
    locs = [l for l in locations if isinstance(l, dict) and l.get("id") and l.get("status") == "ACTIVE"
            and (not l.get("merchant_id") or l["merchant_id"] == c.get("merchant_id"))]
    if not locs or (c.get("location_id") and not any(l["id"] == c["location_id"] for l in locs)):
        return False, "Square did not confirm an active location for this merchant. Check the selected location."
    pick = "" if c.get("location_id") or len(locs) == 1 else "; pick a location on this card"
    return (True, f"Square answered: {len(locs)} active location{'s' if len(locs) != 1 else ''} ({'live' if live_mode() else 'sandbox'}){pick}")


connections.CONN.setdefault("square_pay", dict(label="Square", rows=[], login="Your Square seller account",
    how="Press Connect and approve MBang AI in Square.",
    fields=[F("token", "Access token (filled in by Connect)"), F("merchant_id", "Merchant id (filled in by Connect)", secret=False),
            F("location_id", "Location id (filled in when you have one location)", secret=False, required=False)], test=_t))


def run_link(h, p, ctx):
    m = _money(p)
    body = {"idempotency_key": _key(h, "link"), "quick_pay": {"name": str(p.get("name") or "Payment")[:255], "price_money": m, "location_id": _loc(ctx, p)}}
    j = h.req("POST", f"{api()}/v2/online-checkout/payment-links", headers=_H(ctx), json_body=body) or {}
    pl = j.get("payment_link") or {}
    if not pl.get("url"): raise hub.ExError("Square didn't return a payment link.", "", "provider")
    return {"payment_link_id": pl.get("id"), "url": pl.get("url"), "order_id": pl.get("order_id")}


def run_customer(h, p, ctx):
    body = {"idempotency_key": _key(h, "cust"), "email_address": _email(p),
            "given_name": str(p.get("first_name") or "")[:100] or None, "family_name": str(p.get("last_name") or "")[:100] or None}
    j = h.req("POST", f"{api()}/v2/customers", headers=_H(ctx), json_body={k: v for k, v in body.items() if v}) or {}
    return {"customer_id": (j.get("customer") or {}).get("id")}


def run_invoice(h, p, ctx):
    cust = str(p.get("customer_id") or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{6,60}", cust): raise hub.ExError("Give the Square customer id.", "Create the customer first.", "invalid")
    due = str(p.get("due_date") or "").strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", due): raise hub.ExError("Give the due date as YYYY-MM-DD.", "", "invalid")
    m, loc, hd = _money(p), _loc(ctx, p), _H(ctx)
    o = h.req("POST", f"{api()}/v2/orders", headers=hd, json_body={"idempotency_key": _key(h, "order"), "order": {
        "location_id": loc, "customer_id": cust, "line_items": [{"name": str(p.get("item") or "Services")[:200], "quantity": "1", "base_price_money": m}]}}) or {}
    oid = (o.get("order") or {}).get("id")
    if not oid: raise hub.ExError("Square didn't create the order for the invoice.", "", "provider")
    inv = h.req("POST", f"{api()}/v2/invoices", headers=hd, json_body={"idempotency_key": _key(h, "inv"), "invoice": {
        "location_id": loc, "order_id": oid, "primary_recipient": {"customer_id": cust}, "delivery_method": "EMAIL",
        "payment_requests": [{"request_type": "BALANCE", "due_date": due}], "accepted_payment_methods": {"card": True}}}) or {}
    iv = inv.get("invoice") or {}
    if not iv.get("id"): raise hub.ExError("Square didn't create the invoice.", "", "provider")
    pub = h.req("POST", f"{api()}/v2/invoices/{iv['id']}/publish", headers=hd, json_body={"version": iv.get("version", 0), "idempotency_key": _key(h, "pub")}) or {}
    pi = pub.get("invoice") or {}
    return {"invoice_id": iv["id"], "status": pi.get("status"), "public_url": pi.get("public_url")}


def run_refund(h, p, ctx):
    pid = str(p.get("payment_id") or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9]{10,60}", pid): raise hub.ExError("Give the Square payment id.", "", "invalid")
    body = {"idempotency_key": _key(h, "refund"), "payment_id": pid, "amount_money": _money(p), "reason": str(p.get("reason") or "")[:192] or None}
    j = h.req("POST", f"{api()}/v2/refunds", headers=_H(ctx), json_body={k: v for k, v in body.items() if v}) or {}
    r = j.get("refund") or {}
    return {"refund_id": r.get("id"), "status": r.get("status")}


def _shown(h, ctx, path, key, oid, what):
    """Phase H read-back: one GET by id; Square wraps the object under `key`."""
    oid = str(oid or "")
    o = ((h.req("GET", f"{api()}{path}/{oid}", headers=_H(ctx)) or {}).get(key) or {}) if oid else {}
    if not oid or str(o.get("id") or "") != oid: raise hub.ExError(f"Square doesn't show that {what}.", "Check it in your Square dashboard.", "not_found")
    return o


def verify_link(h, p, res, ctx):
    """Phase H: read the payment link back from Square before chat says it was created."""
    return {"link": _shown(h, ctx, "/v2/online-checkout/payment-links", "payment_link", res.get("payment_link_id"), "payment link").get("url") or res.get("url")}


def verify_customer(h, p, res, ctx):
    """Phase H: read the customer back from Square before chat says it was added."""
    _shown(h, ctx, "/v2/customers", "customer", res.get("customer_id"), "customer"); return {}


def verify_invoice(h, p, res, ctx):
    """Phase H: read the invoice back from Square before chat says it was sent; a draft was never published."""
    iv = _shown(h, ctx, "/v2/invoices", "invoice", res.get("invoice_id"), "invoice")
    if iv.get("status") == "DRAFT": raise hub.ExError("Square still shows that invoice as a draft.", "Check it in your Square dashboard.", "not_found")
    return {"link": iv.get("public_url") or res.get("public_url")}


def verify_refund(h, p, res, ctx):
    """Phase H: read the refund back from Square before chat says it was made."""
    _shown(h, ctx, "/v2/refunds", "refund", res.get("refund_id"), "refund"); return {}


def run_payments(h, p, ctx):
    """K-8 weekly report: completed payments since p['since'] (RFC 3339), read only. Amounts in the smallest unit -> major units."""
    j = h.req("GET", f"{api()}/v2/payments", headers=_H(ctx), params={"begin_time": str(p.get("since") or ""), "limit": 100, "sort_order": "DESC"}) or {}
    rows = [{"amount": round(int((x.get("amount_money") or {}).get("amount") or 0) / 100, 2), "currency": (x.get("amount_money") or {}).get("currency") or "",
             "status": x.get("status"), "when": x.get("created_at")} for x in j.get("payments") or []]
    return {"payments": rows}


def practice(method, url, body):
    if url.endswith("/v2/payments"): return {"payments": []}   # the simulator never invents takings
    if url.endswith("/payment-links"): return {"payment_link": {"id": "PRACTICELINK", "url": "https://sandbox.square.link/u/PRACTICE", "order_id": "PRACTICEORDER"}}
    if url.endswith("/customers"): return {"customer": {"id": "PRACTICECUST01"}}
    if url.endswith("/orders"): return {"order": {"id": "PRACTICEORDER01"}}
    if url.endswith("/invoices"): return {"invoice": {"id": "inv:practice", "version": 0}}
    if url.endswith("/publish"): return {"invoice": {"id": "inv:practice", "status": "UNPAID", "public_url": "https://sandbox.squareup.com/pay-invoice/practice"}}
    if url.endswith("/refunds"): return {"refund": {"id": "PRACTICEREFUND", "status": "PENDING"}}
    return {}


def _amt(p):
    try: return float(p.get("amount") or 0)
    except (TypeError, ValueError): return 0.0


hub.area("square_pay", "Square", "square_pay", {
    "create_payment_link": {"gate": "write", "run": run_link, "verify": verify_link, "describe": lambda p: f"Create a Square payment link for {p.get('currency') or 'USD'} {p.get('amount')} (nothing is charged until someone pays)"},
    "create_customer": {"gate": "write", "run": run_customer, "verify": verify_customer, "describe": lambda p: f"Add {p.get('email')} as a Square customer"},
    "create_invoice": {"gate": "send", "run": run_invoice, "verify": verify_invoice, "describe": lambda p: f"Email a Square invoice for {p.get('currency') or 'USD'} {p.get('amount')} to customer {p.get('customer_id')}, due {p.get('due_date')}"},
    "payments": {"gate": None, "run": run_payments,"describe": lambda p: "Read your Square payments this week (read only)"},
    "refund_payment": {"gate": "spend", "run": run_refund, "verify": verify_refund, "money": _amt, "describe": lambda p: f"Refund {p.get('currency') or 'USD'} {p.get('amount')} on Square payment {p.get('payment_id')}"},
}, practice, spend=True, live_note="Sandbox until the owner switches Square to live. Refunds wait for your approval at the exact amount.", test=_t,
   live_needs_test=True)   # N-5: live only after a test passed against Square itself
