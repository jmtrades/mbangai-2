"""Whop embedded checkout for the MBang AI membership (Junior, 3 Dec 2026: "Embed whop instead"; yearly is $2,497 after t908s5688).

Whop is the merchant of record for the membership. The member pays inside Whop's own Checkout element, which we mount on our page
/checkout/whop. Fulfilment never trusts the browser: it comes only from Whop's signed webhook at /api/webhooks/whop.

  * payment.succeeded / membership.activated for our product -> the workspace moves to the "membership" credit plan (50,000 credits
    a month, the same each month on yearly; the monthly wallet cycle refills it). Applied once per webhook-id (idempotent).
  * membership.deactivated (or membership.updated with status canceled / expired) -> the workspace goes back to Free.
  * Which workspace: the checkout carries metadata mbang_tenant (set by the signed-in Billing button). A purchase made from the public
    pricing page has no workspace, so it is matched by the buyer's email to an MBang AI login, or kept as unclaimed and applied the
    first time a workspace whose owner login has that email reads its credits.

Stripe stays in the code behind OPERATOR_BILLING_PROVIDER=stripe (default "whop"): with "stripe" the Whop buttons are hidden.
Secrets: WHOP_WEBHOOK_SECRET (the ws_... signing secret Whop shows for the webhook) is read from the environment, never logged."""
import base64, hashlib, hmac, html, json, os, re, secrets, time
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse
from . import db

router = APIRouter()

# Whop ids (public: they appear in every checkout URL). Company Omega Marketing biz_DeYdFHsRVZ4UMY, product "AI Mbang".
COMPANY_ID = "biz_DeYdFHsRVZ4UMY"
PRODUCT_ID = "prod_tfpQBYjPXJ04W"
PLAN_MONTHLY = "plan_acmrKEv2tK69N"    # $297 / 30 days (USD), set 3 Dec 2026
# Yearly variant, set 3 Dec 2026 evening (Junior t908s5688): $2,497 USD every 365 days, under Whop's $2,500 cap.
# WHOP_PLAN_YEARLY can override this id without a code change.
PLAN_YEARLY_DEFAULT = "plan_3CWDtivV2PUYB"
ELEMENTS_JS = "https://cdn.whop.com/elements/amber/elements.js"
TOLERANCE_S = 300
ACTIVE = ("active", "trialing", "completed", "past_due")   # past_due is Whop's grace period: access stays until it is canceled
ENDED = ("canceled", "cancelled", "expired")
ID_RX = re.compile(r"^[A-Za-z0-9_-]{3,64}$")
# The origins Whop's Checkout element uses on the host page (measured in Chrome against the live element, 3 Dec 2026): its own CDN
# and API, Whop's conversion tracker, the card vault frames, and the wallet buttons (PayPal / Braintree, Apple Pay, Google Pay).
# Only this one page gets them; the app itself keeps script-src 'self'.
CSP_SCRIPT = ("https://cdn.whop.com", "https://*.whop.com", "https://t.whop.tw", "https://js.basistheory.com", "https://assets.braintreegateway.com",
              "https://js.braintreegateway.com", "https://www.paypal.com", "https://*.paypal.com", "https://applepay.cdn-apple.com",
              "https://pay.google.com", "https://challenges.cloudflare.com")
CSP_FRAME = ("https://*.whop.com", "https://whop.com", "https://js.basistheory.com", "https://*.basistheory.com", "https://challenges.cloudflare.com",
             "https://*.paypal.com", "https://*.braintreegateway.com", "https://pay.google.com", "https://*.stripe.com")
CSP_CONNECT = ("https://*.whop.com", "https://whop.com", "https://t.whop.tw", "https://*.basistheory.com", "https://*.braintreegateway.com",
               "https://*.braintree-api.com", "https://*.paypal.com", "https://pay.google.com", "https://applepay.cdn-apple.com")
CSP_FONT = ("https://*.whop.com", "https://applepay.cdn-apple.com")


def provider():
    v = (os.environ.get("OPERATOR_BILLING_PROVIDER") or "whop").strip().lower()
    return v if v in ("whop", "stripe") else "whop"


def _secret():
    return (os.environ.get("WHOP_WEBHOOK_SECRET") or "").strip()


def plans():
    y = (os.environ.get("WHOP_PLAN_YEARLY") or PLAN_YEARLY_DEFAULT).strip()
    return {"monthly": PLAN_MONTHLY, "yearly": y if ID_RX.match(y or "") and y.startswith("plan_") else ""}


def fulfilment_ready():
    """Buttons appear only when a paid checkout can be fulfilled: Whop is the provider and the webhook secret is set."""
    return provider() == "whop" and bool(_secret())


def view(tid=None):
    """What the pricing page and the Billing card show: whether each interval can be bought, and the checkout link."""
    from urllib.parse import urlencode
    ready = fulfilment_ready(); p = plans(); out = {"provider": provider(), "open": ready, "monthly_url": None, "yearly_url": None,
                                                    "yearly_open": bool(ready and p["yearly"])}
    for k in ("monthly", "yearly"):
        if ready and p[k]:
            q = {"plan": k}
            if tid: q["ws"] = tid
            out[f"{k}_url"] = "/checkout/whop?" + urlencode(q)
    return out


# ------------------------------------------------------------------ storage (main database, across workspaces)
def _init():
    with db.use(db.DB):
        db.x("CREATE TABLE IF NOT EXISTS whop_events(event_id TEXT PRIMARY KEY, type TEXT, ts REAL, result TEXT)")
        db.x("""CREATE TABLE IF NOT EXISTS whop_memberships(membership_id TEXT PRIMARY KEY, tenant TEXT, email TEXT, plan TEXT,
                status TEXT, applied TEXT, updated REAL)""")
        try: db.x("ALTER TABLE whop_memberships ADD COLUMN ev_ts REAL")   # t918u: time of the newest event applied to this membership
        except Exception: pass


def _get(d, *path):
    for k in path:
        if not isinstance(d, dict): return None
        d = d.get(k)
    return d


def _first(*vals):
    for v in vals:
        if isinstance(v, str) and v.strip(): return v.strip()
    return ""


def parse(ev):
    """The fields we act on, read defensively across Whop's payload versions (v1 dated, legacy nested objects)."""
    typ = str(ev.get("type") or ev.get("action") or "")
    d = ev.get("data") if isinstance(ev.get("data"), dict) else {}
    md = d.get("metadata") if isinstance(d.get("metadata"), dict) else {}
    is_mem = typ.startswith("membership.")
    plan = _first(d.get("variant_id"), d.get("plan_id"), _get(d, "plan", "id"), _get(d, "variant", "id"), md.get("mbang_plan"))
    if not plan:
        for li in (d.get("line_items") if isinstance(d.get("line_items"), list) else (_get(d, "line_items", "data") or [])):
            if isinstance(li, dict):
                plan = _first(li.get("variant_id"), li.get("plan_id"), _get(li, "plan", "id"), _get(li, "variant", "id"))
                if plan: break
    return {"type": typ,
            "membership": _first(d.get("id") if is_mem else "", d.get("membership_id"), _get(d, "membership", "id")),
            "plan": plan,
            "product": _first(d.get("product_id"), _get(d, "product", "id"), _get(d, "access_pass", "id")),
            "email": _first(d.get("customer_email"), d.get("email"), _get(d, "user", "email"), _get(d, "member", "email")).lower(),
            "tenant": _first(md.get("mbang_tenant")),
            "app": _first(md.get("app")),
            "status": _first(d.get("status")).lower()}


def ours(f):
    ids = {i for i in (PLAN_MONTHLY, plans()["yearly"], "plan_3CWDtivV2PUYB") if i}
    return f["product"] == PRODUCT_ID or (bool(f["plan"]) and f["plan"] in ids) or f["app"] == "mbangai"


def verify(body: bytes, headers, secret: str, now=None):
    """Standard Webhooks as Whop signs it: HMAC-SHA256 over '{id}.{timestamp}.{raw body}', keyed with the literal bytes of the ws_
    secret (whop_sdk.lib.verify_webhook). Raises PermissionError on any mismatch, a missing header or a stale timestamp."""
    h = {str(k).lower(): str(v) for k, v in dict(headers).items()}
    mid, ts, sig = h.get("webhook-id", ""), h.get("webhook-timestamp", ""), h.get("webhook-signature", "")
    if not (secret and mid and ts and sig): raise PermissionError("missing signature headers")
    try: t = int(ts)
    except ValueError: raise PermissionError("bad timestamp")
    if abs((now or time.time()) - t) > TOLERANCE_S: raise PermissionError("timestamp outside tolerance")
    want = base64.b64encode(hmac.new(secret.encode("utf-8"), f"{mid}.{ts}.".encode() + body, hashlib.sha256).digest()).decode()
    for part in sig.split():
        v, _, s = part.partition(",")
        if v == "v1" and hmac.compare_digest(s, want): return mid
    raise PermissionError("no matching signature")


def event_time(ev):
    """When Whop sent the event: the envelope's ISO-8601 `timestamp` (signed, part of the body; retries keep the same body). None when
    absent or unreadable, and then the event is applied in arrival order, as before."""
    import datetime as _dt
    v = ev.get("timestamp") if isinstance(ev, dict) else None
    if isinstance(v, (int, float)) and not isinstance(v, bool): return float(v) / (1000.0 if v > 1e11 else 1.0)
    if not isinstance(v, str) or not v.strip(): return None
    try: return _dt.datetime.fromisoformat(v.strip().replace("Z", "+00:00")).timestamp()
    except ValueError: return None


# ------------------------------------------------------------------ applying a membership to a workspace
def _tenant_for(f):
    from . import tenancy
    _init()
    if f["membership"]:
        with db.use(db.DB):
            r = db.q("SELECT tenant FROM whop_memberships WHERE membership_id=? AND tenant IS NOT NULL AND tenant<>''", (f["membership"],), one=True)
        if r: return r["tenant"]   # an existing link wins, so a later event can't move a membership onto another workspace
    t = tenancy.get(f["tenant"]) if f["tenant"] else None
    if t and t.get("kind") == "client": return t["id"]
    if f["email"]:
        t = tenancy.login_tenant(f["email"])
        if t and t.get("kind") == "client": return t["id"]
    return None


def _set(tid, active, why):
    """Move one workspace onto the membership plan (active) or back to Free. A no-op when it is already there."""
    from . import tenancy, credits
    t = tenancy.get(tid)
    if not t or t.get("kind") != "client" or t.get("status") != "active": return {"skipped": "unknown workspace"}
    want = "membership" if active else "free"
    with tenancy.use(t):
        cur = (credits._wallet() or {}).get("plan")
        if cur == want: return {"plan": want, "changed": False}
        if not active and cur != "membership": return {"plan": cur, "changed": False}   # never downgrade a plan Whop didn't give
        credits.set_plan(want, by=f"whop ({why})")
        db.audit("whop", "membership_" + ("granted" if active else "revoked"), tid, why[:200])
    return {"plan": want, "changed": True}


def handle(ev, event_id):
    f = parse(ev)
    if not ours(f): return {"ignored": f["type"] or "unknown", "reason": "not the MBang AI product"}
    typ = f["type"]
    if typ in ("payment.succeeded", "membership.activated", "membership.went_valid"): active = True
    elif typ in ("membership.deactivated", "membership.went_invalid"): active = False
    elif typ == "membership.updated" and f["status"] in ENDED: active = False
    elif typ == "membership.updated" and f["status"] in ("active", "trialing"): active = True
    else: return {"ignored": typ}
    tid = _tenant_for(f)
    now = time.time()
    ev_ts = event_time(ev)
    if f["membership"] and ev_ts is not None:
        # t918u: Whop retries a failed delivery later, so an OLDER event can arrive after a newer one (a late payment.succeeded after
        # membership.deactivated would reopen access for a cancelled member; a late cancel would lock a member who rejoined). The newest
        # event in time wins: an event older than the newest one already applied to this membership changes nothing.
        _init()
        with db.use(db.DB):
            r = db.q("SELECT ev_ts, status, tenant FROM whop_memberships WHERE membership_id=?", (f["membership"],), one=True)
        if r and r["ev_ts"] is not None and ev_ts < r["ev_ts"]:
            # The newer state wins. This older event may still be the first to name the workspace (a membership event without metadata
            # arrived first and was kept unclaimed): link it and apply the NEWER stored state, never this event's own.
            if tid and not r["tenant"]:
                with db.use(db.DB): db.x("UPDATE whop_memberships SET tenant=? WHERE membership_id=? AND (tenant IS NULL OR tenant='')", (tid, f["membership"]))
                res = _set(tid, r["status"] == "active", f"newest state {r['status']} {f['membership']}")
                with db.use(db.DB): db.x("UPDATE whop_memberships SET applied=? WHERE membership_id=?", (r["status"], f["membership"]))
                return {"stale": True, "tenant": tid, "active": r["status"] == "active", **res}
            return {"stale": True, "ignored": typ, "tenant": tid}
    with db.use(db.DB):
        if f["membership"]:
            db.x("""INSERT INTO whop_memberships(membership_id,tenant,email,plan,status,applied,updated,ev_ts) VALUES(?,?,?,?,?,?,?,?)
                    ON CONFLICT(membership_id) DO UPDATE SET tenant=COALESCE(NULLIF(whop_memberships.tenant,''),excluded.tenant),
                    email=COALESCE(NULLIF(excluded.email,''),whop_memberships.email), plan=COALESCE(NULLIF(excluded.plan,''),whop_memberships.plan),
                    status=excluded.status, updated=excluded.updated, ev_ts=COALESCE(excluded.ev_ts, whop_memberships.ev_ts)""",
                 (f["membership"], tid or "", f["email"], f["plan"], "active" if active else "ended", "", now, ev_ts))
    if not tid: return {"unclaimed": True, "active": active}
    res = _set(tid, active, f"{typ} {f['membership'] or event_id}")
    if f["membership"]:
        with db.use(db.DB): db.x("UPDATE whop_memberships SET applied=? WHERE membership_id=?", ("active" if active else "ended", f["membership"]))
    return {"tenant": tid, "active": active, **res}


def claim_for(t):
    """At a credits read: apply an unclaimed public-page purchase whose email is this workspace's owner login."""
    if not t or t.get("kind") != "client" or provider() != "whop": return None
    from . import tenancy
    try:
        _init()
        logins = [r["username"] for r in tenancy.reg_exec("SELECT username FROM logins WHERE tid=?", (t["id"],))]
        if not logins: return None
        with db.use(db.DB):
            rows = db.q(f"SELECT * FROM whop_memberships WHERE (tenant IS NULL OR tenant='') AND email IN ({','.join('?' * len(logins))})", tuple(logins))
        out = None
        for r in rows:
            with db.use(db.DB): db.x("UPDATE whop_memberships SET tenant=? WHERE membership_id=? AND (tenant IS NULL OR tenant='')", (t["id"], r["membership_id"]))
            out = _set(t["id"], r["status"] == "active", f"claimed {r['membership_id']}")
            with db.use(db.DB): db.x("UPDATE whop_memberships SET applied=? WHERE membership_id=?", (r["status"], r["membership_id"]))
        return out
    except Exception as e:
        from . import ops_alerts; ops_alerts.report("whop.claim", e); return None


@router.post("/api/webhooks/whop", include_in_schema=False)
async def whop_webhook(request: Request):
    body = await request.body()
    sec = _secret()
    if not sec: raise HTTPException(503, "Whop webhook isn't configured")
    try: mid = verify(body, request.headers, sec)
    except PermissionError: raise HTTPException(400, "bad signature")
    try: ev = json.loads(body)
    except ValueError: raise HTTPException(400, "bad json")
    if not isinstance(ev, dict): raise HTTPException(400, "bad json")
    _init()
    with db.use(db.DB):
        if not db.xn("INSERT OR IGNORE INTO whop_events(event_id,type,ts,result) VALUES(?,?,?,?)", (mid, str(ev.get("type") or "")[:60], time.time(), "processing")):
            return {"received": True, "duplicate": True}
    try: res = handle(ev, mid)
    except BaseException:
        with db.use(db.DB): db.x("DELETE FROM whop_events WHERE event_id=? AND result='processing'", (mid,))   # let Whop's retry apply it
        raise
    with db.use(db.DB): db.x("UPDATE whop_events SET result=? WHERE event_id=?", (json.dumps(res, default=str)[:500], mid))
    return {"received": True, **res}


@router.get("/api/billing/whop/config")
def whop_config():
    from . import price_book
    m = price_book.MEMBERSHIP
    return {**view(None), "monthly": m["monthly"], "yearly": m["yearly"], "currency": m["currency"]}


def _base():
    return (os.environ.get("OPERATOR_PUBLIC_URL") or "https://mbangai.com").rstrip("/")


@router.get("/checkout/whop", include_in_schema=False)
def checkout_page(plan: str = "monthly", ws: str = "", preview: str = ""):
    """Our page with Whop's Checkout element mounted on it. Shown to buyers only when fulfilment is ready (webhook secret set);
    ?preview=1 renders the element anyway so the owner can check it before then (a payment there would still be recorded by Whop)."""
    from . import price_book, tenancy, public_style
    e = html.escape; m = price_book.MEMBERSHIP; p = plans()
    interval = "yearly" if plan == "yearly" else "monthly"
    plan_id = p[interval]
    ws = ws if (ws and tenancy.get(ws) and (tenancy.get(ws) or {}).get("kind") == "client") else ""
    price = f"${m[interval]:,} a {'year' if interval == 'yearly' else 'month'}"
    credits_line = price_book.membership_credits_line(m)
    nonce = secrets.token_urlsafe(16)
    can = bool(plan_id) and (fulfilment_ready() or preview == "1")
    head = (f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<meta name='robots' content='noindex'><title>Join MBang AI ({e(interval)})</title>"
            "<meta name='theme-color' content='#030303'><style>" + public_style.CHECKOUT_CSS + "</style>")   # v5 design system
    intro = (f"<main><p class='muted'><a href='/'>MBang AI</a> · <a href='/pricing'>Pricing</a></p><h1>MBang AI membership</h1>"
             f"<p id='price'><b>{e(price)}</b>{(' · ' + e(credits_line)) if credits_line else ''}.</p>"
             "<p class='muted'>Secure checkout by Whop. Use the same email as your MBang AI account so your membership lands in the right "
             "workspace. You can cancel any time and keep access to the end of the period you paid for.</p>")
    if not can:
        msg = ("Yearly checkout opens shortly. You can join monthly today." if interval == "yearly" and not plan_id else
               "Card payments open shortly. Nothing is charged until then.")
        alt = "<p><a href='/checkout/whop?plan=monthly'>Join monthly</a></p>" if interval == "yearly" and fulfilment_ready() else ""
        body = head + "</head><body>" + intro + f"<div class='card' id='not-open'><p>{e(msg)}</p>{alt}</div></main></body></html>"
        return HTMLResponse(body, headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex",
                                           "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src 'self'; frame-ancestors 'none'"})
    ret = _base() + "/checkout/whop/return?" + ("ws=" + ws + "&" if ws else "") + "plan=" + interval
    opts = {"plan": plan_id, "returnUrl": ret, "metadata": {"app": "mbangai", "mbang_plan": plan_id, "mbang_interval": interval,
                                                           **({"mbang_tenant": ws} if ws else {})}}
    js = (f"const o={json.dumps(opts)};"
          "function go(){try{const c=window.WhopElements().checkout.create(o);c.create('checkout').mount('#checkout');}"
          "catch(err){document.getElementById('checkout').textContent='The checkout could not load. Refresh the page, or email hello@mbangai.com.';}}"
          "if(window.WhopElements)go();else document.getElementById('whop-js').addEventListener('load',go);")
    body = (head + f"<script id='whop-js' src='{ELEMENTS_JS}' data-whop-elements nonce='{nonce}'></script></head><body>" + intro +
            f"<div class='card'><div id='checkout' data-whop-plan='{e(plan_id)}'></div></div></main>"
            f"<script nonce='{nonce}'>{js}</script></body></html>")
    csp = (f"default-src 'self'; script-src 'nonce-{nonce}' {' '.join(CSP_SCRIPT)}; frame-src {' '.join(CSP_FRAME)}; "
           f"connect-src 'self' {' '.join(CSP_CONNECT)}; img-src 'self' data: https:; style-src 'self' 'unsafe-inline' https://*.whop.com; "
           f"font-src 'self' data: {' '.join(CSP_FONT)}; form-action 'self' https://*.whop.com; worker-src 'self' blob:; base-uri 'none'; object-src 'none'; frame-ancestors 'none'")
    return HTMLResponse(body, headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex", "Content-Security-Policy": csp})


@router.get("/checkout/whop/return", include_in_schema=False)
def checkout_return(status: str = "", plan: str = "monthly", ws: str = ""):
    """Where Whop sends the buyer back. The membership itself is applied by the webhook, never by this page."""
    from . import public_style as _ps
    ok = status == "succeeded"
    msg = ("<h1>Thanks, you're in</h1><p>Your payment went through. Your MBang AI membership and 50,000 credits a month are added to "
           "your workspace within a minute. <a href='/#/credits'>Open Credits</a>.</p>") if ok else (
          "<h1>Your payment did not go through</h1><p>No money was taken. <a href='/checkout/whop?plan=" + ("yearly" if plan == "yearly" else "monthly") +
          "'>Try again</a>.</p>" if status in ("failed", "canceled") else
          "<h1>Confirming your payment</h1><p>This usually takes a few seconds. Your membership appears under <a href='/#/credits'>Credits</a> as soon as Whop confirms it.</p>")
    body = ("<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            "<meta name='robots' content='noindex'><title>MBang AI checkout</title><style>" + _ps.REFUSAL_CSS + "</style></head><body>" + msg + "</body></html>")
    return HTMLResponse(body, headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex",
                                       "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'"})
