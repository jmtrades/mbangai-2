"""t947: PayPal partner onboarding (Partner Referrals v2). The member Connect flow when this server is an approved PayPal partner.

Log in with PayPal (oauth_connect PROV["paypal"]) only proves WHO the merchant is; PayPal refuses third-party actions (orders, refunds,
invoices made by MBang AI for that merchant) until the merchant grants MBang AI permission through partner onboarding. This module:
  start()     POST /v2/customer/partner-referrals with a one-time tracking id -> PayPal's sign-up/consent page (action_url)
  complete()  the member comes back to /oauth/paypal/onboarded. Nothing in that URL is trusted: the merchant id is looked up from
              PayPal by OUR tracking id, then its status (payments receivable, email confirmed, permissions granted to us) is read
              back with GET /v1/customer/partners/{partner}/merchant-integrations/{merchant}. Only then is the card connected.
  status()    the same read-back on demand (the card / chat can say exactly what's left for the member to finish at PayPal).
Switched on only by OPERATOR_PAYPAL_PARTNER_ID (the partner's own PayPal merchant id). Without it, Connect stays Log in with PayPal.
Sandbox unless OPERATOR_PAYPAL_MODE=live (paypal_pay.live_mode). Optional OPERATOR_PAYPAL_BN_CODE -> PayPal-Partner-Attribution-Id."""
import json, re, secrets, time
import requests
from . import connections, db, oauth_connect as oc, settings

FEATURES = ["PAYMENT", "REFUND", "ACCESS_MERCHANT_INFORMATION", "INVOICE_READ_WRITE"]   # what paypal_pay does for the merchant
TTL = 7 * 86400   # PayPal sign-up can take a while (new business account, email confirmation)
KEY = "paypal_onboard_"


class OnboardError(Exception):
    def __init__(self, msg, fix="", kind="paypal"):
        super().__init__(msg); self.fix, self.kind = fix, kind


def partner_id(): return (oc.env("OPERATOR_PAYPAL_PARTNER_ID") or "").strip()
def enabled(): return bool(re.fullmatch(r"[A-Z0-9]{8,20}", partner_id())) and not oc.missing("paypal")
def live(): return (oc.env("OPERATOR_PAYPAL_MODE") or "sandbox").strip().lower() == "live"
def api(): return "https://api-m.paypal.com" if live() else "https://api-m.sandbox.paypal.com"


def _token():
    cid, sec = oc.creds("paypal")
    r = requests.request("POST", f"{api()}/v1/oauth2/token", data={"grant_type": "client_credentials"}, auth=(cid, sec), timeout=30)
    tok = (r.json() if r.status_code == 200 else {}).get("access_token")
    if not tok: raise OnboardError("PayPal didn't issue MBang AI's platform token.", "The workspace owner checks the PayPal app keys and mode.", "setup")
    return tok


def _call(method, path, tok, body=None):
    h = {"Authorization": f"Bearer {tok}", "Content-Type": "application/json"}
    bn = (oc.env("OPERATOR_PAYPAL_BN_CODE") or "").strip()
    if bn: h["PayPal-Partner-Attribution-Id"] = bn
    r = requests.request(method, f"{api()}{path}", headers=h, json=body, timeout=30)
    try: j = r.json()
    except ValueError: j = {}
    if r.status_code in (401, 403):
        raise OnboardError("PayPal hasn't enabled partner onboarding for MBang AI's PayPal app yet.",
                           "The MBang AI team needs PayPal partner approval (sandbox: a Platform app). Nothing was changed.", "not_partner")
    if r.status_code >= 400:
        raise OnboardError(f"PayPal said: {str(j.get('message') or j.get('name') or r.status_code)[:160]}.", "Try again in a minute.", "provider")
    return j if isinstance(j, dict) else {}


def start(user, request=None):
    """The PayPal page the member opens to sign up / log in and grant MBang AI permission. Returns its URL."""
    if not enabled(): raise OnboardError("PayPal partner onboarding isn't switched on for this server.", "Use Connect with PayPal.", "off")
    tid = f"mb{secrets.token_hex(10)}"
    ru = oc.public_base(request) + "/oauth/paypal/onboarded?" + "state=" + tid
    body = {"tracking_id": tid, "products": ["EXPRESS_CHECKOUT"], "legal_consents": [{"type": "SHARE_DATA_CONSENT", "granted": True}],
            "operations": [{"operation": "API_INTEGRATION", "api_integration_preference": {"rest_api_integration": {
                "integration_method": "PAYPAL", "integration_type": "THIRD_PARTY", "third_party_details": {"features": FEATURES}}}}],
            "partner_config_override": {"return_url": ru, "return_url_description": "Back to MBang AI"}}
    j = _call("POST", "/v2/customer/partner-referrals", _token(), body)
    url = next((l.get("href") for l in j.get("links") or [] if l.get("rel") == "action_url"), None)
    if not url or not url.startswith(("https://www.paypal.com/", "https://www.sandbox.paypal.com/")):
        raise OnboardError("PayPal didn't return a sign-up link.", "Try again in a minute.", "provider")
    settings.put(KEY + tid, json.dumps({"by": user["username"], "at": time.time(), "mode": "live" if live() else "sandbox"}), "paypal_onboard")
    db.audit(user["username"], "paypal_onboard_started", "paypal_pay", tid)
    return url


def _integration(tok, mid):
    return _call("GET", f"/v1/customer/partners/{partner_id()}/merchant-integrations/{mid}", tok)


def read_status(j):
    """What PayPal says about the merchant: can it take payments, is the email confirmed, did it grant MBang AI the permissions."""
    cid, _ = oc.creds("paypal")
    granted = set()
    for oi in j.get("oauth_integrations") or []:
        if oi.get("integration_type") not in (None, "OAUTH_THIRD_PARTY"): continue
        for t in oi.get("oauth_third_party") or []:
            if not t.get("partner_client_id") or t.get("partner_client_id") == cid: granted |= {str(s).rsplit("/", 1)[-1] for s in t.get("scopes") or []}
    out = {"merchant_id": j.get("merchant_id"), "email": j.get("primary_email"),
           "payments_receivable": bool(j.get("payments_receivable")), "email_confirmed": bool(j.get("primary_email_confirmed")),
           "permissions": bool(granted), "scopes": sorted(granted)[:20]}
    todo = []
    if not out["permissions"]: todo.append("grant MBang AI permission at PayPal (press Connect again and finish every step)")
    if not out["email_confirmed"]: todo.append("confirm your email address with PayPal")
    if not out["payments_receivable"]: todo.append("finish setting up your PayPal business account so it can receive payments")
    out["ready"] = not todo; out["todo"] = todo
    return out


def complete(state, user):
    """The member is back from PayPal. Look the merchant up by OUR tracking id and read its status; connect only on a real answer."""
    if not re.fullmatch(r"mb[0-9a-f]{20}", str(state or "")): raise OnboardError("That PayPal link isn't valid.", "Press Connect on the PayPal card again.", "state")
    raw = settings.get(KEY + state)
    rec = json.loads(raw) if raw else None
    if not rec or time.time() - float(rec.get("at") or 0) > TTL: raise OnboardError("That PayPal link has expired.", "Press Connect on the PayPal card again.", "state")
    if rec.get("by") != user.get("username"): raise OnboardError("That PayPal link was started by someone else.", "Press Connect on the PayPal card yourself.", "state")
    if rec.get("mode") != ("live" if live() else "sandbox"): raise OnboardError("PayPal's mode changed since you started.", "Press Connect on the PayPal card again.", "state")
    tok = _token()
    j = _call("GET", f"/v1/customer/partners/{partner_id()}/merchant-integrations?tracking_id={state}", tok)
    mid = str(j.get("merchant_id") or "")
    if not re.fullmatch(r"[A-Z0-9]{8,20}", mid): raise OnboardError("PayPal hasn't finished setting up your account yet.", "Finish the steps at PayPal, then press Connect again.", "pending")
    st = read_status(_integration(tok, mid))
    connections.save("paypal_pay", {"token": "partner_onboarded", "merchant_id": mid, "email": str(st.get("email") or "")[:200]}, user["username"])
    oc._meta("paypal_pay", provider="paypal", account=st.get("email") or mid, at=time.time(), mode="live" if live() else "sandbox", onboarding="partner", ready=st["ready"])
    connections.set_identity("paypal_pay", "paypal", st.get("email") or mid, True, FEATURES, st["scopes"])
    settings.put(KEY + state, "", "paypal_onboard")   # one use
    db.audit(user["username"], "paypal_onboard_completed", "paypal_pay", f"{mid} ready={st['ready']}")
    return st


def status(user=None):
    """Read-back for the connected merchant (no cache): what's left for the member to finish at PayPal."""
    if not enabled(): return {"enabled": False}
    mid = str(connections.get("paypal_pay", "merchant_id") or "")
    if not mid: return {"enabled": True, "connected": False}
    return {"enabled": True, "connected": True, **read_status(_integration(_token(), mid))}
