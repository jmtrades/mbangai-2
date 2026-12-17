"""PayPal (parallel to stripe_pay). SANDBOX by default; live hosts only when OPERATOR_PAYPAL_MODE=live.
Connect = Log in with PayPal (oauth_connect PROV["paypal"]): it proves which PayPal merchant the member is (payer_id). It does
NOT by itself let anyone move that merchant's money. Actions use PayPal's documented third-party pattern: the PLATFORM app's
client-credentials token plus a PayPal-Auth-Assertion naming the member's merchant id. PayPal only honours that after the
merchant granted MBang AI third-party permissions (Partner Referrals onboarding); until then PayPal answers PERMISSION_DENIED and
the action fails with that reason. Nothing here claims a payment happened unless PayPal said so.
  create_order    create a checkout order (write gate; no money moves until a buyer approves and it is captured)
  capture_order   capture an approved order (spend gate, money = the amount)
  create_payout   send a payout to an email (spend gate, money = the amount)
  create_invoice  create and send an invoice to a customer (send gate)
Practice never calls out."""
import base64, json, re
from .. import connections, exec_hub as hub, oauth_connect

F = connections.F


def live_mode(): return (oauth_connect.env("OPERATOR_PAYPAL_MODE") or "sandbox").strip().lower() == "live"
def api(): return "https://api-m.paypal.com" if live_mode() else "https://api-m.sandbox.paypal.com"


def _amount(p, key="amount"):
    try: v = round(float(p.get(key)), 2)
    except (TypeError, ValueError): raise hub.ExError("Give the amount as a number.", "", "invalid")
    if not 0.01 <= v <= 10000: raise hub.ExError("The amount must be between 0.01 and 10,000.", "", "invalid")
    cur = str(p.get("currency") or "USD").upper()
    if not re.fullmatch(r"[A-Z]{3}", cur): raise hub.ExError("Give a 3-letter currency code.", "", "invalid")
    return {"currency_code": cur, "value": f"{v:.2f}"}


def _merchant(ctx):
    m = str(ctx["conn"].get("merchant_id") or "").strip() if ctx["mode"] == "live" else "PRACTICE123"
    if not re.fullmatch(r"[A-Z0-9]{8,20}", m): raise hub.ExError("PayPal didn't say which merchant account this is.", "Press Connect again.", "setup")
    return m


ONBOARD_FIX = ("Press Connect on the PayPal card and finish every step PayPal shows: that grants MBang AI permission to act on your account. "
               "Nothing was charged or sent.")

def _pp(h, ctx, method, url, **kw):
    """t945: every write is on the member's own merchant (the assertion names it); a 401/403 there means the merchant hasn't granted
    MBang AI third-party permission yet, so say exactly that instead of a generic 'not allowed'."""
    try: return h.req(method, url, headers=_H(h, ctx), **kw) or {}
    except hub.ExError as e:
        if ctx["mode"] == "live" and (e.kind in ("permission", "auth") or any(x in str(e) for x in ("PERMISSION_DENIED", "NOT_AUTHORIZED", "AUTHORIZATION_ERROR"))):
            raise hub.ExError("PayPal hasn't given MBang AI permission to do this on your PayPal account yet.", ONBOARD_FIX, "permission", 403) from None
        raise

def _H(h, ctx):
    """Platform app token (client credentials) + the auth assertion for the member's merchant id."""
    if ctx["mode"] != "live": return {}
    was = (oauth_connect.oauth_meta("paypal_pay") or {}).get("mode")
    if was and was != ("live" if live_mode() else "sandbox"):   # a sandbox merchant id must never be asserted against live PayPal (or the reverse)
        raise hub.ExError(f"Your PayPal was connected in {was} mode, but this server now uses {'live' if live_mode() else 'sandbox'} PayPal.",
                          "Press Connect on the PayPal card again.", "reconnect")
    cid, sec = oauth_connect.creds("paypal")
    if not (cid and sec): raise hub.ExError("PayPal isn't set up on this platform yet.", "The owner adds the PayPal app keys.", "setup")
    tok = (h.req("POST", f"{api()}/v1/oauth2/token", data={"grant_type": "client_credentials"}, auth=(cid, sec)) or {}).get("access_token")
    if not tok: raise hub.ExError("PayPal didn't issue the platform token.", "Check the PayPal app keys and mode.", "auth")
    b = lambda d: base64.urlsafe_b64encode(json.dumps(d, separators=(",", ":")).encode()).rstrip(b"=").decode()
    assertion = b({"alg": "none"}) + "." + b({"iss": cid, "payer_id": _merchant(ctx)}) + "."
    return {"Authorization": f"Bearer {tok}", "PayPal-Auth-Assertion": assertion, "Content-Type": "application/json"}


def _t(c):
    m = str(c.get("merchant_id") or "")
    if not re.fullmatch(r"[A-Z0-9]{8,20}", m): return (False, "PayPal didn't return a merchant id: press Connect again")
    if c.get("token") == "partner_onboarded":
        from .. import paypal_onboard
        state = paypal_onboard.status()
        if state.get("merchant_id") != m or not state.get("ready"):
            return False, "PayPal did not confirm merchant permissions. Check your partner onboarding."
        return True, "PayPal confirmed the connected merchant and onboarding."
    # Ordinary PayPal sign-in proves identity only. Never submit an order as a test.
    user = hub.Http("paypal_pay", "live").req("GET", f"{api()}/v1/identity/oauth2/userinfo?schema=paypalv1.1",
        headers={"Authorization": f"Bearer {c['token']}"})
    if not isinstance(user, dict) or user.get("payer_id") != m:
        return False, "PayPal did not confirm the selected merchant. Reconnect this account."
    return True, "PayPal identity confirmed. Payments require partner onboarding."


connections.CONN.setdefault("paypal_pay", dict(label="PayPal", rows=[], login="Your PayPal business account",
    how="Press Connect and log in with PayPal. To take payments, also finish PayPal's partner onboarding when asked.",
    fields=[F("token", "Access token (filled in by Connect)"), F("merchant_id", "Merchant id (filled in by Connect)", secret=False),
            F("email", "PayPal email", secret=False, required=False)], test=_t))


def run_order(h, p, ctx):
    body = {"intent": "CAPTURE", "purchase_units": [{"amount": _amount(p), "description": str(p.get("description") or "")[:127]}]}
    j = _pp(h, ctx, "POST", f"{api()}/v2/checkout/orders", json_body=body)
    link = next((l.get("href") for l in (j.get("links") or []) if l.get("rel") in ("approve", "payer-action")), None)
    return {"order_id": j.get("id"), "status": j.get("status"), "approve_url": link}


def run_capture(h, p, ctx):
    oid = str(p.get("order_id") or "").strip()
    if not re.fullmatch(r"[A-Z0-9]{10,30}", oid): raise hub.ExError("Give the PayPal order id.", "", "invalid")
    j = _pp(h, ctx, "POST", f"{api()}/v2/checkout/orders/{oid}/capture", json_body={})
    return {"order_id": oid, "status": j.get("status")}


def run_payout(h, p, ctx):
    to = str(p.get("email") or "").strip()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", to): raise hub.ExError("Give the recipient's PayPal email.", "", "invalid")
    batch = f"mbang-{getattr(h, 'action', None) or ctx.get('action') or 'payout'}"[:30]   # keyed on the action: a retry can't pay twice
    body = {"sender_batch_header": {"sender_batch_id": batch, "email_subject": "You have a payout"},
            "items": [{"recipient_type": "EMAIL", "receiver": to, "amount": {"value": _amount(p)["value"], "currency": _amount(p)["currency_code"]}, "note": str(p.get("note") or "")[:4000]}]}
    j = _pp(h, ctx, "POST", f"{api()}/v1/payments/payouts", json_body=body)
    return {"payout_batch_id": (j.get("batch_header") or {}).get("payout_batch_id"), "status": (j.get("batch_header") or {}).get("batch_status")}


def run_invoice(h, p, ctx):
    to = str(p.get("email") or "").strip()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", to): raise hub.ExError("Give the customer's email.", "", "invalid")
    amt = _amount(p)
    body = {"detail": {"currency_code": amt["currency_code"]}, "primary_recipients": [{"billing_info": {"email_address": to}}],
            "items": [{"name": str(p.get("item") or "Services")[:200], "quantity": "1", "unit_amount": amt}]}
    j = _pp(h, ctx, "POST", f"{api()}/v2/invoicing/invoices", json_body=body)
    iid = j.get("id") or str(j.get("href") or "").rsplit("/", 1)[-1] or None
    if not iid: raise hub.ExError("PayPal didn't create the invoice.", "", "provider")
    _pp(h, ctx, "POST", f"{api()}/v2/invoicing/invoices/{iid}/send", json_body={"send_to_recipient": True})
    return {"invoice_id": iid, "sent_to": to}


def practice(method, url, body):
    if url.endswith("/oauth2/token"): return {"access_token": "practice"}
    if url.endswith("/checkout/orders"): return {"id": "PRACTICEORDER01", "status": "CREATED", "links": [{"rel": "approve", "href": "https://www.sandbox.paypal.com/checkoutnow?token=PRACTICE"}]}
    if url.endswith("/capture"): return {"status": "COMPLETED"}
    if url.endswith("/payouts"): return {"batch_header": {"payout_batch_id": "PRACTICEBATCH", "batch_status": "PENDING"}}
    if url.endswith("/invoices"): return {"id": "INV2-PRACTICE"}
    return {}


def _money(p):
    try: return float(p.get("amount") or 0)
    except (TypeError, ValueError): return 0.0


# Phase H: every PayPal call here first POSTs for a platform token (client credentials); a read-back may only send GETs, so none can be made.
NO_VERIFY = "PayPal needs a fresh platform token for every call, which is a POST, and a read-back may only send GETs."
hub.area("paypal_pay", "PayPal", "paypal_pay", {
    "create_order": {"gate": "write", "run": run_order, "no_verify": NO_VERIFY, "describe": lambda p: f"Create a PayPal order for {p.get('currency') or 'USD'} {p.get('amount')} (nothing is charged until captured)"},
    "capture_order": {"gate": "spend", "run": run_capture, "no_verify": NO_VERIFY, "money": _money, "describe": lambda p: f"Capture PayPal order {p.get('order_id')} ({p.get('currency') or 'USD'} {p.get('amount')})"},
    "create_payout": {"gate": "spend", "run": run_payout, "no_verify": NO_VERIFY, "money": _money, "describe": lambda p: f"Pay out {p.get('currency') or 'USD'} {p.get('amount')} to {p.get('email')} via PayPal"},
    "create_invoice": {"gate": "send", "run": run_invoice, "no_verify": NO_VERIFY, "describe": lambda p: f"Send a PayPal invoice for {p.get('currency') or 'USD'} {p.get('amount')} to {p.get('email')}"},
}, practice, spend=True, live_note="Sandbox until the owner switches PayPal to live. Captures and payouts wait for your approval at the exact amount.", test=_t)
