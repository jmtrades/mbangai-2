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
# Flip this in code to pause checkout without an environment change. Default off.
CHECKOUT_PAUSED = False
FALLBACK_COPY = ("Checkout didn't load in this browser — try opening in Safari/Chrome, or leave your email and we'll notify you "
                 "as soon as access opens.")
# Same in-app browsers as web/src/door/Door.tsx inAppBrowser, plus Discord.
INAPP_RX = r"Instagram|FBAN|FBAV|FB_IAB|FBIOS|FB4A|Messenger|TikTok|musical_ly|BytedanceWebview|Bytedance|Snapchat|Pinterest|LinkedInApp|Discord|\bLine\/|; wv\)"
TOLERANCE_S = 300
ACTIVE = ("active", "trialing", "completed", "past_due")   # past_due is Whop's grace period: access stays until it is canceled
ENDED = ("canceled", "cancelled", "expired")
ID_RX = re.compile(r"^[A-Za-z0-9_-]{3,64}$")
# The origins Whop's Checkout element uses on the host page (measured in Chrome against the live element, 3 Dec 2026): its own CDN
# and API, Whop's conversion tracker, the card vault frames, and the wallet buttons (PayPal / Braintree, Apple Pay, Google Pay).
# Only this one page gets them; the app itself keeps script-src 'self'.
# Whop's published element CSP (docs.whop.com/elements, Apple Pay / Google Pay / PayPal / Plaid run on THIS page, not only inside the frame).
# iPhone Safari logs one violation per blocked Apple Pay gateway probe; a missing https://*.apple.com connect-src is what produced the long
# console list on /checkout/whop?video=…. The card itself is a frame from cdn.whop.com. Hosts inside that frame are the frame's own policy.
CSP_SCRIPT = ("https://cdn.whop.com", "https://*.whop.com", "https://t.whop.tw", "https://js.basistheory.com", "https://assets.braintreegateway.com",
              "https://js.braintreegateway.com", "https://www.paypal.com", "https://*.paypal.com", "https://c.paypal.com", "https://applepay.cdn-apple.com",
              "https://pay.google.com", "https://challenges.cloudflare.com", "https://cdn.plaid.com")
CSP_FRAME = ("https://*.whop.com", "https://whop.com", "https://cdn.whop.com", "https://js.basistheory.com", "https://*.basistheory.com", "https://challenges.cloudflare.com",
             "https://*.paypal.com", "https://checkout.paypal.com", "https://www.paypal.com", "https://*.braintreegateway.com", "https://assets.braintreegateway.com",
             "https://pay.google.com", "https://*.stripe.com", "https://cdn.plaid.com")
CSP_CONNECT = ("https://*.whop.com", "https://whop.com", "https://api.whop.com", "https://t.whop.tw", "wss://*.whop.com", "https://*.basistheory.com",
               "https://api.basistheory.com", "https://*.braintreegateway.com", "https://api.braintreegateway.com", "https://*.braintree-api.com",
               "https://payments.braintree-api.com", "https://*.paypal.com", "https://www.paypal.com", "https://api-m.paypal.com", "https://pay.google.com",
               "https://google.com", "https://www.google.com", "https://account.google.com", "https://applepay.cdn-apple.com", "https://*.apple.com",
               "wss://*.apple.com", "https://production.plaid.com")
CSP_FONT = ("https://*.whop.com", "https://applepay.cdn-apple.com")

def checkout_csp(nonce):
    # The long console list on an iPhone is the Whop frame's own policy (script-src 'unsafe-inline' 'unsafe-eval',
    # and a report-only connect-src 'none' for api.whop.com / segapi.whop.com), logged by the parent page. Those
    # documents are served by cdn.whop.com. This header is the page. It allows the bootstrap script and the frame.
    # script-src stays nonce-based: no 'unsafe-inline'.
    return (f"default-src 'self'; script-src 'nonce-{nonce}' {' '.join(CSP_SCRIPT)}; frame-src {' '.join(CSP_FRAME)}; "
            f"connect-src 'self' {' '.join(CSP_CONNECT)}; img-src 'self' data: https:; style-src 'self' 'unsafe-inline' https://*.whop.com; "
            f"font-src 'self' data: {' '.join(CSP_FONT)}; form-action 'self' https://*.whop.com; worker-src 'self' blob:; base-uri 'none'; object-src 'none'; frame-ancestors 'none'")


STUCK_S = 300   # a webhook row left 'processing' this long was interrupted (deploy / crash), not in flight


def provider():
    # MBang's hosted storefront must never fall back to a legacy processor,
    # including during a configuration error. Commas.ready() can close sales.
    public = (os.environ.get("OPERATOR_PUBLIC_URL") or os.environ.get("PUBLIC_URL") or "").strip().lower().rstrip("/")
    v = (os.environ.get("OPERATOR_BILLING_PROVIDER") or "whop").strip().lower()
    if v not in ("whop", "stripe", "commas"):
        return "disabled"
    if public in {"https://mbangai.com", "https://www.mbangai.com"}:
        return "commas"
    return v


def _secret():
    return (os.environ.get("WHOP_WEBHOOK_SECRET") or "").strip()


def plans():
    y = (os.environ.get("WHOP_PLAN_YEARLY") or PLAN_YEARLY_DEFAULT).strip()
    return {"monthly": PLAN_MONTHLY, "yearly": y if ID_RX.match(y or "") and y.startswith("plan_") else ""}


def checkout_paused():
    """True when checkout should show the graceful fallback. The code flag wins; CHECKOUT_PAUSED=1 is the env override."""
    if CHECKOUT_PAUSED:
        return True
    return (os.environ.get("CHECKOUT_PAUSED") or "").strip().lower() in ("1", "true", "yes", "on")


def fulfilment_ready():
    """Buttons appear only when a paid checkout can be fulfilled: Whop is the provider and the webhook secret is set."""
    return provider() == "whop" and bool(_secret())


def view(tid=None):
    if provider() == "commas":
        from . import commas_billing
        return commas_billing.view()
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
        db.x("""CREATE TABLE IF NOT EXISTS whop_credit_pack_orders(purchase_key TEXT PRIMARY KEY, event_id TEXT, payment_id TEXT,
                membership_id TEXT, plan TEXT, tenant TEXT, email TEXT, credits REAL, credited REAL DEFAULT 0,
                clawed REAL DEFAULT 0, status TEXT, created REAL)""")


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


def credit_packs():
    """t930s5821: Whop credit packs, dormant until WHOP_CREDIT_PACKS is set. JSON, either
    {"plan_xxx": {"credits": 10000, "price": 49, "currency": "usd", "label": "10,000 credits"}}
    or [{"plan_id": "plan_xxx", "credits": 10000, "price": 49}].
    A membership plan id is never a pack. Empty, missing or invalid JSON means no packs, and nothing changes."""
    raw = (os.environ.get("WHOP_CREDIT_PACKS") or "").strip()
    if not raw: return {}
    try: data = json.loads(raw)
    except ValueError: return {}
    items = []
    if isinstance(data, dict):
        for k, v in data.items():
            if isinstance(v, dict): items.append((k, v))
    elif isinstance(data, list):
        for v in data:
            if isinstance(v, dict): items.append((v.get("plan_id") or v.get("plan"), v))
    membership = {i for i in (PLAN_MONTHLY, plans()["yearly"], "plan_3CWDtivV2PUYB") if i}
    out = {}
    for pid, v in items:
        pid = str(pid or "").strip()
        if not (pid.startswith("plan_") and ID_RX.match(pid)) or pid in membership: continue
        try: credits_n = float(v.get("credits"))
        except (TypeError, ValueError): continue
        if not (credits_n > 0) or credits_n > 10_000_000: continue
        price = v.get("price", v.get("price_usd"))
        try: price = float(price) if price is not None and price != "" else None
        except (TypeError, ValueError): price = None
        if price is not None and not (price >= 0): price = None
        cur = str(v.get("currency") or "usd").strip().lower() or "usd"
        label = str(v.get("label") or "").strip() or f"{credits_n:,.0f} credits"
        out[pid] = {"plan_id": pid, "credits": credits_n, "price": price, "currency": cur, "label": label}
    return out


def _pack_plan(ev, f):
    """The plan a pack event is about. Refund and dispute payloads nest the payment (data.payment.plan.id)."""
    packs = credit_packs()
    if not packs: return None, packs
    if f.get("plan") in packs: return f["plan"], packs
    d = ev.get("data") if isinstance(ev, dict) and isinstance(ev.get("data"), dict) else {}
    pay = d.get("payment") if isinstance(d.get("payment"), dict) else {}
    nested = _first(pay.get("plan_id"), _get(pay, "plan", "id"), pay.get("variant_id"))
    if nested in packs: return nested, packs
    d0 = ev.get("data") if isinstance(ev, dict) and isinstance(ev.get("data"), dict) else {}
    md = d0.get("metadata") if isinstance(d0.get("metadata"), dict) else {}
    pmd = pay.get("metadata") if isinstance(pay.get("metadata"), dict) else {}
    marked = _first(md.get("mbang_pack"), pmd.get("mbang_pack"))
    if marked in packs: return marked, packs
    # A refund or chargeback may not repeat the plan. Match the stored pack purchase by payment or membership id.
    typ = str((ev or {}).get("type") or "")
    if typ in PACK_REFUND or typ in PACK_DISPUTE:
        payment, membership, _, _ = _ids(ev, f)
        order = _pack_purchase(payment, membership, "")
        if order and order["plan"] in packs: return order["plan"], packs
    return None, packs


def ours(f):
    if f.get("plan") and f["plan"] in credit_packs(): return False   # a credit pack is never the membership, even on the same product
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


def _set(tid, active, why, mid=None, *, source="whop"):
    from .membership_access import set_membership
    return set_membership(tid, active, why, mid, source=source)


PACK_BUY = ("payment.succeeded",)
PACK_REFUND = ("refund.created", "refund.updated", "payment.refunded")
PACK_DISPUTE = ("dispute.created", "dispute.updated")


def _ids(ev, f):
    d = ev.get("data") if isinstance(ev, dict) and isinstance(ev.get("data"), dict) else {}
    pay = d.get("payment") if isinstance(d.get("payment"), dict) else {}
    typ = f["type"]
    payment = _first(d.get("id") if typ.startswith("payment.") else "", d.get("payment_id"), pay.get("id"))
    membership = f["membership"] or _first(_get(pay, "membership", "id"), pay.get("membership_id"))
    email = f["email"] or _first(pay.get("customer_email"), _get(pay, "user", "email"), _get(pay, "member", "email")).lower()
    tenant = f["tenant"]
    if not tenant:
        md = pay.get("metadata") if isinstance(pay.get("metadata"), dict) else {}
        tenant = _first(md.get("mbang_tenant"))
    return payment, membership, email, tenant


def _tenant_for_pack(membership, tenant, email):
    from . import tenancy
    if membership:
        with db.use(db.DB):
            r = db.q("SELECT tenant FROM whop_credit_pack_orders WHERE membership_id=? AND tenant IS NOT NULL AND tenant<>'' LIMIT 1", (membership,), one=True)
        if r: return r["tenant"]
    t = tenancy.get(tenant) if tenant else None
    if t and t.get("kind") == "client": return t["id"]
    if email:
        t = tenancy.login_tenant(email)
        if t and t.get("kind") == "client": return t["id"]
    return None


def _add_topup(tid, amount, ref, detail):
    """Add credits to this workspace's top-up balance, the same bucket credits.fulfil uses. Never changes the plan."""
    from . import credits, tenancy
    t = tenancy.get(tid)
    if not t or t.get("kind") != "client" or t.get("status") != "active": return False
    with tenancy.use(t):
        credits._init(); credits._wallet()
        if credits._v2():
            from . import credit_lots as L, price_book
            days = int(price_book.current().get("topup_expiry_days", 365))
            now = time.time()
            with L.txn() as c:
                L.grant(c, "topup", float(amount), now + 86400 * days, "whop-pack:" + str(ref), kind="topup", now=now,
                        actor="whop", reason=detail)
                L.settle_overdraft(c, now)
        else:
            db.x("UPDATE credit_wallet SET topup_left=topup_left+?, updated=? WHERE id=1", (amount, time.time()))
            credits._ledger("topup", amount, "topup", ref, detail, "whop")
    return True


def _claw_topup(tid, amount, ref):
    """Take back up to `amount` from top-up credits, never below zero. Returns the amount actually removed."""
    from . import credits, tenancy
    t = tenancy.get(tid)
    if not t or t.get("kind") != "client" or t.get("status") != "active": return 0.0
    with tenancy.use(t):
        credits._init(); w = credits._wallet()
        if credits._v2():
            from . import credit_lots as L
            now = time.time()
            with L.txn() as c:
                res = L.consume(c, float(amount), "whop-pack-refund:" + str(ref), kind="refund", cap=True, now=now,
                                sources=("topup",), reason="Whop credit pack refunded")
                L.refresh_cache(c, now)
            return float((res or {}).get("taken") or 0)
        have = max(0.0, float(w["topup_left"] or 0))
        take = round(min(float(amount), have), 4)
        if take <= 0: return 0.0
        db.x("UPDATE credit_wallet SET topup_left=topup_left-?, updated=? WHERE id=1", (take, time.time()))
        credits._ledger("refund", -take, "topup", ref, "Whop credit pack refunded", "whop")
    return take


def _pack_purchase(payment, membership, event_id):
    with db.use(db.DB):
        if payment:
            r = db.q("SELECT * FROM whop_credit_pack_orders WHERE payment_id=? ORDER BY created LIMIT 1", (payment,), one=True)
            if r: return r
        if membership:
            r = db.q("SELECT * FROM whop_credit_pack_orders WHERE membership_id=? ORDER BY created LIMIT 1", (membership,), one=True)
            if r: return r
        if event_id:
            return db.q("SELECT * FROM whop_credit_pack_orders WHERE event_id=?", (event_id,), one=True)
    return None


def _refund_share(ev, order):
    """Full claw-back unless the refund names a smaller amount and the pack has a price."""
    d = ev.get("data") if isinstance(ev.get("data"), dict) else {}
    typ = str(ev.get("type") or "")
    if typ.startswith("dispute."):
        status = str(d.get("status") or "").lower()
        if typ == "dispute.updated" and status not in ("lost", "closed_lost"):
            return 0.0
        if typ == "dispute.created":
            return float(order["credits"])   # a chargeback opened: take the pack back; it is not restored automatically
    status = str(d.get("status") or "").lower()
    if typ in ("refund.created", "refund.updated") and status in ("failed", "canceled", "cancelled", "pending"):
        return 0.0
    packs = credit_packs()
    price = (packs.get(order["plan"]) or {}).get("price")
    try: amt = float(d.get("amount"))
    except (TypeError, ValueError): amt = None
    if amt is not None and price:
        return round(float(order["credits"]) * min(amt, float(price)) / float(price), 4)
    return float(order["credits"])


def handle_pack(ev, event_id, f, plan, packs):
    """Credit-pack path. Never calls _set and never writes whop_memberships."""
    _init()
    typ = f["type"]
    pack = packs[plan]
    payment, membership, email, tenant_hint = _ids(ev, f)
    if typ in PACK_BUY:
        key = payment or membership or event_id
        with db.use(db.DB):
            existing = db.q("SELECT * FROM whop_credit_pack_orders WHERE purchase_key=? OR event_id=?", (key, event_id), one=True)
        if existing and float(existing["credited"] or 0) > 0:
            return {"pack": True, "duplicate": True, "tenant": existing["tenant"] or None}
        # t972u: claim the purchase atomically before crediting. Two deliveries of one payment under different message ids at the same
        # moment (two webhook endpoints configured, or a retry racing the original) both passed the check above and credited the pack
        # twice or three times under billing v1. credited=-1 marks a delivery in flight; a claim older than 5 minutes (process died) is taken over.
        now = time.time()
        with db.use(db.DB):
            db.x("""INSERT OR IGNORE INTO whop_credit_pack_orders(purchase_key,event_id,payment_id,membership_id,plan,tenant,email,credits,credited,clawed,status,created)
                    VALUES(?,?,?,?,?,'',?,?,0,0,'unclaimed',?)""", (key, event_id, payment or "", membership or "", plan, email or "", pack["credits"], now))
            mine = db.xn("""UPDATE whop_credit_pack_orders SET credited=-1, status=? WHERE purchase_key=? AND (credited=0 OR (credited<0 AND status<?))""",
                         (f"crediting@{int(now)}", key, f"crediting@{int(now - 300)}"))
            existing = db.q("SELECT * FROM whop_credit_pack_orders WHERE purchase_key=?", (key,), one=True) or existing
        if mine != 1:
            return {"pack": True, "duplicate": True, "tenant": (existing or {}).get("tenant") or None}
        try:
            tid = _tenant_for_pack(membership, tenant_hint, email)
            if existing and not tid and existing["tenant"]:
                tid = existing["tenant"]
            credited = 0.0
            already_clawed = float(existing["clawed"] or 0) if existing else 0.0
            give = round(float(pack["credits"]) - already_clawed, 4)
            if tid and give > 0 and _add_topup(tid, give, key, f"Whop credit pack {plan}"):
                credited = give
        except BaseException:
            with db.use(db.DB): db.x("UPDATE whop_credit_pack_orders SET credited=0, status='unclaimed' WHERE purchase_key=? AND credited<0", (key,))   # Whop's retry applies it
            raise
        with db.use(db.DB):
            db.x("""INSERT INTO whop_credit_pack_orders(purchase_key,event_id,payment_id,membership_id,plan,tenant,email,credits,credited,clawed,status,created)
                    VALUES(?,?,?,?,?,?,?,?,?,0,?,?)
                    ON CONFLICT(purchase_key) DO UPDATE SET
                      tenant=COALESCE(NULLIF(whop_credit_pack_orders.tenant,''),excluded.tenant),
                      email=COALESCE(NULLIF(excluded.email,''),whop_credit_pack_orders.email),
                      credited=CASE WHEN whop_credit_pack_orders.credited>0 THEN whop_credit_pack_orders.credited ELSE excluded.credited END,
                      status=excluded.status""",
                 (key, event_id, payment or "", membership or "", plan, tid or "", email or "", pack["credits"], credited,
                  "refunded" if already_clawed > 0 else "credited" if credited else "unclaimed", time.time()))
        if not tid: return {"pack": True, "unclaimed": True, "plan": plan}
        return {"pack": True, "tenant": tid, "credited": credited, "plan": plan}
    if typ in PACK_REFUND or typ in PACK_DISPUTE:
        order = _pack_purchase(payment, membership, "")
        if not order:
            # t972u: Whop retries a failed delivery later, so a refund / chargeback can arrive BEFORE the purchase it undoes. Ignoring it
            # left the late purchase crediting the full pack. Record the claw-back now on the purchase's key; the purchase path already
            # credits (pack - clawed), so the late purchase then credits nothing.
            key = payment or membership
            share = _refund_share(ev, {"credits": pack["credits"], "plan": plan}) if key else 0.0
            if not key or share <= 0:
                return {"pack": True, "ignored": typ, "reason": "no matching pack purchase"}
            with db.use(db.DB):
                db.x("""INSERT OR IGNORE INTO whop_credit_pack_orders(purchase_key,event_id,payment_id,membership_id,plan,tenant,email,credits,credited,clawed,status,created)
                        VALUES(?,?,?,?,?,?,?,?,0,?,'refunded',?)""", (key, "", payment or "", membership or "", plan, "", email or "", pack["credits"], share, time.time()))
            return {"pack": True, "refund_before_purchase": True, "clawed": 0, "plan": plan}
        target = _refund_share(ev, order)
        already = float(order["clawed"] or 0)
        delta = round(target - already, 4)
        if delta <= 0:
            return {"pack": True, "duplicate": True, "clawed": 0, "tenant": order["tenant"] or None}
        tid = order["tenant"] or _tenant_for_pack(order["membership_id"], "", order["email"])
        taken = _claw_topup(tid, delta, order["purchase_key"]) if tid else 0.0
        # Record the intended claw-back so a replay does not try again, even if the balance was already zero.
        with db.use(db.DB):
            db.x("UPDATE whop_credit_pack_orders SET clawed=?, status=? WHERE purchase_key=?",
                 (already + delta, "refunded", order["purchase_key"]))
        return {"pack": True, "tenant": tid, "clawed": taken, "plan": order["plan"]}
    return {"pack": True, "ignored": typ}


def video_plans():
    """Studio Video Ad plans. WHOP_VIDEO_AD_PLAN_ID credits 1 (or WHOP_VIDEO_AD_COUNT). WHOP_VIDEO_AD_PACKS is JSON
    {plan_id: {videos: N}} or {plan_id: N}. A credit-pack entry that sets "videos" is the same purchase, credited as
    Studio Video Ads instead of chat credits."""
    out = {}

    def add(pid, n):
        pid = str(pid or "").strip()
        if not (pid.startswith("plan_") and ID_RX.match(pid)): return
        if pid in {i for i in (PLAN_MONTHLY, plans().get("yearly"), "plan_3CWDtivV2PUYB") if i}: return
        try: n = int(float(n))
        except (TypeError, ValueError): return
        if 1 <= n <= 100: out[pid] = n

    one = (os.environ.get("WHOP_VIDEO_AD_PLAN_ID") or "").strip()
    if one: add(one, os.environ.get("WHOP_VIDEO_AD_COUNT") or 1)

    def walk(raw, only_videos):
        raw = (raw or "").strip()
        if not raw: return
        try: data = json.loads(raw)
        except ValueError: return
        items = []
        if isinstance(data, dict):
            items = list(data.items())
        elif isinstance(data, list):
            items = [(v.get("plan_id") or v.get("plan"), v) for v in data if isinstance(v, dict)]
        for pid, v in items:
            if isinstance(v, dict):
                if v.get("videos"): add(pid, v.get("videos"))
                elif not only_videos and str(v.get("kind") or "") == "video": add(pid, v.get("count") or v.get("credits") or 1)
            elif not only_videos:
                add(pid, v)
    walk(os.environ.get("WHOP_VIDEO_AD_PACKS"), False)
    walk(os.environ.get("WHOP_CREDIT_PACKS"), True)
    return out


def _video_plan(ev, f):
    vids = video_plans()
    if not vids: return None, 0, vids
    if f.get("plan") in vids: return f["plan"], vids[f["plan"]], vids
    d = ev.get("data") if isinstance(ev, dict) and isinstance(ev.get("data"), dict) else {}
    md = d.get("metadata") if isinstance(d.get("metadata"), dict) else {}
    marked = _first(md.get("mbang_video"))
    if marked in vids: return marked, vids[marked], vids
    return None, 0, vids


def handle_video_ad(ev, event_id, f, plan, n):
    """A paid Studio Video Ad purchase credits +N on the workspace. Unclaimed rows wait for the email claim."""
    from . import studio_video as SV
    _init()
    with db.use(db.DB):
        db.x("""CREATE TABLE IF NOT EXISTS whop_video_ad_orders(purchase_key TEXT PRIMARY KEY, event_id TEXT, plan TEXT,
                tenant TEXT, email TEXT, videos INTEGER, credited INTEGER DEFAULT 0, status TEXT, created REAL)""")
    payment, membership, email, tenant_hint = _ids(ev, f)
    if f["type"] not in PACK_BUY:
        return {"video_ad": True, "ignored": f["type"]}
    key = payment or membership or event_id
    tid = _tenant_for_pack(membership, tenant_hint, email)
    with db.use(db.DB):
        if not db.xn("""INSERT OR IGNORE INTO whop_video_ad_orders(purchase_key,event_id,plan,tenant,email,videos,credited,status,created)
                        VALUES(?,?,?,?,?,?,0,'unclaimed',?)""",
                     (key, event_id, plan, tid or "", email or "", int(n), time.time())):
            return {"video_ad": True, "duplicate": True, "plan": plan}
    if tid and SV.grant(tid, n, "whop:" + key):
        with db.use(db.DB):
            db.x("UPDATE whop_video_ad_orders SET tenant=?, credited=?, status='credited' WHERE purchase_key=?", (tid, int(n), key))
        return {"video_ad": True, "tenant": tid, "credited": int(n), "plan": plan}
    return {"video_ad": True, "unclaimed": True, "plan": plan, "videos": int(n)}


def handle(ev, event_id):
    f = parse(ev)
    vplan, vn, _vids = _video_plan(ev, f)
    if vplan:
        return handle_video_ad(ev, event_id, f, vplan, vn)
    plan, packs = _pack_plan(ev, f)
    if plan:
        return handle_pack(ev, event_id, f, plan, packs)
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
                res = _set(tid, r["status"] == "active", f"newest state {r['status']} {f['membership']}", mid=f["membership"])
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
    res = _set(tid, active, f"{typ} {f['membership'] or event_id}", mid=f["membership"])
    if f["membership"]:
        with db.use(db.DB): db.x("UPDATE whop_memberships SET applied=? WHERE membership_id=?", ("active" if active else "ended", f["membership"]))
    return {"tenant": tid, "active": active, **res}


def claim_packs_for(t):
    """Apply unclaimed Whop credit-pack purchases whose email is this workspace's owner login. Never changes the plan."""
    if not t or t.get("kind") != "client" or not credit_packs(): return None
    from . import tenancy
    try:
        _init()
        logins = [r["username"].lower() for r in tenancy.reg_exec("SELECT username FROM logins WHERE tid=?", (t["id"],))]
        if not logins: return None
        with db.use(db.DB):
            rows = db.q(f"SELECT * FROM whop_credit_pack_orders WHERE credited=0 AND ((tenant IS NULL OR tenant='') AND lower(email) IN ({','.join('?' * len(logins))}) OR tenant=?)", tuple(logins) + (t["id"],))
        n = 0
        for r in rows:
            give = round(float(r["credits"]) - float(r["clawed"] or 0), 4)
            if give <= 0:
                with db.use(db.DB):
                    db.x("UPDATE whop_credit_pack_orders SET tenant=? WHERE purchase_key=? AND (tenant IS NULL OR tenant='')", (t["id"], r["purchase_key"]))
                continue
            with db.use(db.DB):   # t972u: claim first (two credits reads at once both credited the pack under billing v1)
                if db.xn("UPDATE whop_credit_pack_orders SET credited=-1, status=? WHERE purchase_key=? AND credited=0 AND (tenant IS NULL OR tenant='' OR tenant=?)",
                         (f"crediting@{int(time.time())}", r["purchase_key"], t["id"])) != 1: continue
            ok = False
            try: ok = _add_topup(t["id"], give, r["purchase_key"], f"Whop credit pack {r['plan']} (claimed)")
            finally:
                with db.use(db.DB):
                    if ok: db.x("UPDATE whop_credit_pack_orders SET tenant=?, credited=?, status='credited' WHERE purchase_key=? AND credited<0", (t["id"], give, r["purchase_key"]))
                    else: db.x("UPDATE whop_credit_pack_orders SET credited=0, status='unclaimed' WHERE purchase_key=? AND credited<0", (r["purchase_key"],))
            if ok: n += 1
        return n
    except Exception as e:
        from . import ops_alerts; ops_alerts.report("whop.pack_claim", e); return None


def claim_for(t):
    """At a credits read: apply an unclaimed public-page purchase whose email is this workspace's owner login."""
    if not t or t.get("kind") != "client" or provider() != "whop": return None
    claim_packs_for(t)
    from . import tenancy
    try:
        _init()
        logins = [r["username"].lower() for r in tenancy.reg_exec("SELECT username FROM logins WHERE tid=?", (t["id"],)) if r["username"]]
        if not logins: return None
        with db.use(db.DB):
            rows = db.q(f"SELECT * FROM whop_memberships WHERE (tenant IS NULL OR tenant='') AND lower(email) IN ({','.join('?' * len(logins))})", tuple(logins))
        out = None
        for r in rows:
            with db.use(db.DB): db.x("UPDATE whop_memberships SET tenant=? WHERE membership_id=? AND (tenant IS NULL OR tenant='')", (t["id"], r["membership_id"]))
            out = _set(t["id"], r["status"] == "active", f"claimed {r['membership_id']}", mid=r["membership_id"])
            with db.use(db.DB): db.x("UPDATE whop_memberships SET applied=? WHERE membership_id=?", (r["status"], r["membership_id"]))
        return out
    except Exception as e:
        from . import ops_alerts; ops_alerts.report("whop.claim", e); return None


_RL = {}


def _limited(key, n=8, window=3600):
    now = time.time()
    q = [t for t in _RL.get(key, []) if now - t < window]
    if len(q) >= n:
        _RL[key] = q
        return True
    q.append(now)
    _RL[key] = q[-40:]
    return False


def claim_by_email(tid, email):
    """Link an unclaimed paid membership or Studio Video Ad purchase to this workspace. Case-insensitive. Never steals a row another workspace already holds."""
    email = (email or "").strip().lower()
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email) or len(email) > 200:
        raise ValueError("Enter the email you paid with.")
    _init()
    linked = packs = videos = 0
    with db.use(db.DB):
        rows = db.q("SELECT * FROM whop_memberships WHERE lower(email)=? AND (tenant IS NULL OR tenant='' OR tenant=?)", (email, tid))
    for r in rows:
        if r["tenant"] and r["tenant"] != tid:
            continue
        fresh = False
        if not r["tenant"]:
            with db.use(db.DB):
                if db.xn("UPDATE whop_memberships SET tenant=? WHERE membership_id=? AND (tenant IS NULL OR tenant='')", (tid, r["membership_id"])) != 1:
                    continue
            fresh = True
        elif (r.get("applied") or "") == "active":
            continue
        if r["status"] == "active" and (fresh or (r.get("applied") or "") != "active"):
            _set(tid, True, f"email claim {r['membership_id']}", mid=r["membership_id"])
            with db.use(db.DB):
                db.x("UPDATE whop_memberships SET applied='active' WHERE membership_id=?", (r["membership_id"],))
            linked += 1
    with db.use(db.DB):
        prows = db.q("SELECT * FROM whop_credit_pack_orders WHERE lower(email)=? AND credited=0 AND (tenant IS NULL OR tenant='')", (email,))
    for r in prows:
        give = round(float(r["credits"]) - float(r["clawed"] or 0), 4)
        with db.use(db.DB):
            if db.xn("UPDATE whop_credit_pack_orders SET credited=-1 WHERE purchase_key=? AND credited=0 AND (tenant IS NULL OR tenant='')", (r["purchase_key"],)) != 1:
                continue
        ok = False
        try:
            ok = bool(give > 0 and _add_topup(tid, give, r["purchase_key"], f"Whop credit pack {r['plan']} (email claim)"))
        finally:
            with db.use(db.DB):
                if ok:
                    db.x("UPDATE whop_credit_pack_orders SET tenant=?, credited=?, status='credited' WHERE purchase_key=?", (tid, give, r["purchase_key"]))
                else:
                    db.x("UPDATE whop_credit_pack_orders SET credited=0, status='unclaimed' WHERE purchase_key=? AND credited<0", (r["purchase_key"],))
        if ok: packs += 1
    from . import studio_video as SV
    with db.use(db.DB):
        try:
            vrows = db.q("SELECT * FROM whop_video_ad_orders WHERE lower(email)=? AND credited=0 AND (tenant IS NULL OR tenant='')", (email,))
        except Exception:
            vrows = []
    for r in vrows:
        if SV.grant(tid, int(r["videos"] or 0), "whop:" + r["purchase_key"]):
            with db.use(db.DB):
                db.x("UPDATE whop_video_ad_orders SET tenant=?, credited=?, status='credited' WHERE purchase_key=? AND credited=0",
                     (tid, int(r["videos"] or 0), r["purchase_key"]))
            videos += 1
    return {"linked": linked, "packs": packs, "videos": videos}


def video_offer(tid=None):
    if provider() == "commas":
        from . import commas_billing
        return commas_billing.video()
    from urllib.parse import urlencode
    vids = video_plans()
    if not vids or not fulfilment_ready() or checkout_paused():
        return {"open": False, "checkout_url": None, "videos": 0}
    pid, n = next(iter(vids.items()))
    q = {"video": pid}
    if tid: q["ws"] = tid
    return {"open": True, "plan_id": pid, "videos": n, "checkout_url": "/checkout/whop?" + urlencode(q)}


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
            # sweep t981u: a row still 'processing' after 5 minutes is a delivery whose worker died mid-way; Whop's retry takes it over
            if not db.xn("UPDATE whop_events SET ts=? WHERE event_id=? AND result='processing' AND ts<?", (time.time(), mid, time.time() - STUCK_S)):
                return {"received": True, "duplicate": True}
    try: res = handle(ev, mid)
    except BaseException:
        with db.use(db.DB): db.x("DELETE FROM whop_events WHERE event_id=? AND result='processing'", (mid,))   # let Whop's retry apply it
        raise
    with db.use(db.DB): db.x("UPDATE whop_events SET result=? WHERE event_id=?", (json.dumps(res, default=str)[:500], mid))
    return {"received": True, **res}


@router.post("/api/checkout/notify", include_in_schema=False)
async def checkout_notify(request: Request):
    from . import buyer as _buyer
    ip = _buyer.client_ip(request)
    if _limited("notify:" + ip, 8, 3600):
        raise HTTPException(429, "Too many tries. Wait a little and try again.")
    try:
        body = await request.json()
    except Exception:
        body = {}
    from . import studio_video as SV
    if not SV.notify_save(str((body or {}).get("email") or ""), ip):
        raise HTTPException(400, "Enter a valid email.")
    return {"ok": True, "message": "Saved. We'll email you when access opens."}


def _send_claim_code(email, code):
    from . import signup_mail as mail, config
    status = mail.provider_status()
    if mail.transport() != "provider" or not status.get("configured") or mail.suppressed(email):
        return False
    send = mail._send_sendgrid if status["provider"] == "sendgrid" else mail._send_smtp
    return bool(send(email, {"subject":"Verify your payment email", "from_name":config.PRODUCT_BRAND,
        "text":f"Use {code} to link your payment to your workspace within ten minutes. Never share this code. If you did not request this, ignore this message."}).get("accepted"))


@router.post("/api/billing/whop/claim-email", include_in_schema=False)
async def claim_email_route(request: Request):
    from . import auth, tenancy
    u = auth.current(request)
    if not u:
        raise HTTPException(401, "Sign in first.")
    if not tenancy.is_client():
        raise HTTPException(400, "Open your workspace first.")
    try:
        body = await request.json()
    except Exception:
        body = {}
    from . import abuse, buyer
    name = u["username"]
    tid = tenancy.current()["id"]
    ip_limit = _limited("claim_ip:" + buyer.client_ip(request), 24, 3600)
    if _limited("claim:" + name, 6, 3600) or ip_limit:
        raise HTTPException(429, "Too many tries. Wait a little and try again.")
    email = str(body.get("email") or "").strip().lower() if isinstance(body, dict) else ""
    if not re.fullmatch(r"[^@<>,;\s]+@[^@<>,;\s]+\.[^@<>,;\s]+", email) or len(email)>200:
        raise HTTPException(400, "Enter a valid email.")
    own = str(u.get("email") or name).strip().lower()
    abuse._init()
    with db.use(db.DB):
        verified = email == own and db.q(
            "SELECT 1 FROM abuse_verify v JOIN abuse_ids a ON a.tenant=v.tenant AND a.username=v.username "
            "WHERE v.tenant=? AND v.username=? AND v.email_at>0 AND a.kind='seen_email' AND a.h=?",
            (tid, name, abuse.H("email", email)), one=True)
        if not verified:
            code = str(body.get("code") or "").strip()
            if not code and not body.get("request_code"):
                raise HTTPException(403, "Verify the payment email first.")
            scope = abuse.H("claim", json.dumps([tid, name, email]))
            db.x("CREATE TABLE IF NOT EXISTS claim_challenges(scope TEXT PRIMARY KEY, proof TEXT, expires REAL)")
            if not code:
                code = f"{secrets.randbelow(1000000):06d}"
                if not _send_claim_code(email, code):
                    raise HTTPException(503, "Verification is unavailable. Try again later.")
                db.x("INSERT OR REPLACE INTO claim_challenges VALUES(?,?,?)",
                     (scope, abuse.H("claim_code", scope + code), time.time()+600))
                return {"verification_required":True, "message":"Enter the six-digit code sent to the payment email."}
            from contextlib import closing
            with closing(db.conn()) as con, con:
                if con.execute("DELETE FROM claim_challenges WHERE scope=? AND proof=? AND expires>?",
                               (scope, abuse.H("claim_code", scope + code), time.time())).rowcount != 1:
                    raise HTTPException(403, "Invalid or expired verification code.")
    try:
        res = claim_by_email(tid, email)
    except ValueError as e:
        raise HTTPException(400, str(e))
    if not (res["linked"] or res["packs"] or res["videos"]):
        raise HTTPException(404, "No unclaimed payment found for that email.")
    return {"ok": True, "message": "Linked to this workspace.", **res}


@router.get("/api/billing/whop/config")
def whop_config():
    from . import price_book
    m = price_book.MEMBERSHIP
    return {**view(None), "monthly": m["monthly"], "yearly": m["yearly"], "currency": m["currency"]}


def _base():
    return (os.environ.get("OPERATOR_PUBLIC_URL") or "https://mbangai.com").rstrip("/")



def pack_view(tid=None):
    """Packs the Credits page can sell. Empty until WHOP_CREDIT_PACKS is set and the webhook secret is configured."""
    if provider() == "commas":
        from . import commas_billing
        return commas_billing.packs()
    from urllib.parse import urlencode
    packs = credit_packs()
    if not packs or not fulfilment_ready(): return []
    out = []
    vids = set(video_plans())
    for pid, p in packs.items():
        if pid in vids: continue
        q = {"pack": pid}
        if tid: q["ws"] = tid
        price = p["price"]
        out.append({"plan_id": pid, "credits": p["credits"], "price": price, "currency": p["currency"], "label": p["label"],
                    "checkout_url": "/checkout/whop?" + urlencode(q)})
    return out


_FALLBACK_HTML = (
    "<p>" + FALLBACK_COPY + "</p>"
    "<p>Open in Safari for the smoothest checkout. Tap the menu (··· or the share icon) and choose Open in Safari or Open in browser.</p>"
    "<p><label>Email <input id='notify-email' type='email' autocomplete='email'></label> "
    "<button type='button' id='notify-go'>Email me when access opens</button></p><p id='notify-note'></p>")


def _mount_js(opts):
    """Mount Whop checkout, with onerror plus a 10s check so a blocked iframe is replaced by the email fallback."""
    return (
        f"const o={json.dumps(opts)};var mounted=false;"
        "function fallback(){var box=document.getElementById('checkout');if(!box||box.getAttribute('data-fallback'))return;"
        "box.setAttribute('data-fallback','1');box.innerHTML=" + json.dumps(_FALLBACK_HTML) + ";}"
        "document.addEventListener('click',function(ev){var t=ev.target;if(!t||t.id!=='notify-go')return;"
        "var em=(document.getElementById('notify-email')||{}).value||'';"
        "fetch('/api/checkout/notify',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({email:em})})"
        ".then(function(r){var n=document.getElementById('notify-note');if(n)n.textContent=r.ok?'Saved. We will email you when access opens.':'Enter a valid email.';}).catch(function(){});});"
        "function arm(){setTimeout(function(){var n=document.getElementById('checkout');if(n&&n.querySelector('iframe'))mounted=true;if(!mounted)fallback();},10000);}"
        "function go(){try{var c=window.WhopElements().checkout.create(o);c.create('checkout').mount('#checkout');arm();}catch(e){fallback();}}"
        "var s=document.getElementById('whop-js');if(s)s.onerror=function(){fallback();};"
        "if(window.__whopErr)fallback();else if(window.WhopElements)go();else if(s)s.addEventListener('load',go);else fallback();"
        "setTimeout(function(){if(!mounted&&!window.WhopElements)fallback();},10000);"
        f"try{{if(/{INAPP_RX}/.test(navigator.userAgent||'')){{var b=document.getElementById('inapp');if(b)b.hidden=false;}}}}catch(e){{}}")


def _paused_page(title, intro):
    """Checkout is paused in code: no Whop script, a clear fallback and the email capture."""
    e = html.escape
    body = ("<!doctype html><html lang='en'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1,viewport-fit=cover'>"
            f"<meta name='robots' content='noindex'><title>{e(title)}</title>"
            "<meta name='theme-color' content='#030303'><style>" + __import__('operator_ai.public_style', fromlist=['x']).CHECKOUT_CSS + "</style></head><body>"
            + intro + "<div class='card' id='checkout-paused'>" + _FALLBACK_HTML + "</div></main>"
            "<script>document.addEventListener('click',function(ev){var t=ev.target;if(!t||t.id!=='notify-go')return;"
            "var em=(document.getElementById('notify-email')||{}).value||'';"
            "fetch('/api/checkout/notify',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({email:em})})"
            ".then(function(r){var n=document.getElementById('notify-note');if(n)n.textContent=r.ok?'Saved. We will email you when access opens.':'Enter a valid email.';});});</script>"
            "</body></html>")
    nonce_free = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; img-src 'self'; frame-ancestors 'none'"
    return HTMLResponse(body, headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex", "Content-Security-Policy": nonce_free})


def _pack_checkout(pack, ws, preview):
    from . import tenancy, public_style
    e = html.escape
    packs = {**credit_packs(), **{k: {"label": f"{n} Studio Video Ad" + ("" if n == 1 else "s"), "price": None, "currency": "usd", "credits": n, "videos": n} for k, n in video_plans().items()}}
    p = packs.get(pack)
    is_video = pack in video_plans()
    ws = ws if (ws and tenancy.get(ws) and (tenancy.get(ws) or {}).get("kind") == "client") else ""
    nonce = secrets.token_urlsafe(16)
    can = bool(p) and (fulfilment_ready() or preview == "1")
    head = ("<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            "<meta name='robots' content='noindex'><title>Buy more credits</title>"
            "<meta name='theme-color' content='#030303'><style>" + public_style.CHECKOUT_CSS + "</style>")
    if can and checkout_paused():
        return _paused_page("Buy more credits", "<main><h1>Buy more credits</h1>")
    if not can:
        body = head + "</head><body><main><p class='muted'><a href='/#/credits'>Credits</a></p><h1>Credit packs aren't on sale yet</h1>" \
               "<p>Nothing is charged.</p></main></body></html>"
        return HTMLResponse(body, headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex",
                                           "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'"})
    price = ""
    if p["price"] is not None:
        sym = "$" if p["currency"] == "usd" else p["currency"].upper() + " "
        price = f"{sym}{p['price']:,.2f}".replace(".00", "")
    intro = (f"<main><p class='muted'><a href='/#/credits'>Credits</a></p><h1>{'Buy a Studio Video Ad' if is_video else 'Buy more credits'}</h1>"
             f"<p id='price'><b>{e(p['label'])}</b>{(' · ' + e(price)) if price else ''}</p>"
             "<p id='inapp' hidden>Open in Safari for the smoothest checkout.</p>"
             "<p class='muted'>Secure checkout by Whop. Use the same email you'll sign in with on MBang AI so this lands in the right workspace.</p>")
    ret = _base() + "/checkout/whop/return?" + ("video=1" if is_video else "pack=1") + ("&ws=" + ws if ws else "")
    meta = {"app": "mbangai", **({"mbang_video": pack} if is_video else {"mbang_pack": pack}), **({"mbang_tenant": ws} if ws else {})}
    opts = {"plan": pack, "returnUrl": ret, "metadata": meta}
    js = _mount_js(opts)
    body = (head + f"<script nonce='{nonce}'>window.addEventListener('error',function(ev){{var t=ev&&ev.target;if(t&&t.id==='whop-js')window.__whopErr=1;}},true);</script><script id='whop-js' src='{ELEMENTS_JS}' data-whop-elements nonce='{nonce}'></script></head><body>" + intro +
            f"<div class='card'><div id='checkout' data-whop-plan='{e(pack)}'></div></div></main>"
            f"<script nonce='{nonce}'>{js}</script></body></html>")
    return HTMLResponse(body, headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex", "Content-Security-Policy": checkout_csp(nonce)})


@router.get("/checkout/whop", include_in_schema=False)
def checkout_page(plan: str = "monthly", ws: str = "", preview: str = "", pack: str = "", video: str = ""):
    """Our page with Whop's Checkout element mounted on it. Shown to buyers only when fulfilment is ready (webhook secret set);
    ?preview=1 renders the element anyway so the owner can check it before then (a payment there would still be recorded by Whop)."""
    from . import legal as _legal   # the operator line on every public page (legal.OPERATED_BY)
    from . import price_book, tenancy, public_style
    if provider() in ("commas", "disabled"):
        from fastapi.responses import RedirectResponse
        return RedirectResponse("/#/credits" if (pack or video) else "/membership", status_code=303)
    if video:
        vids = video_plans()
        pid = video if video in vids else (next(iter(vids), "") if video in ("1", "true", "yes") else "")
        if pid:
            return _pack_checkout(pid, ws, preview)
        return _paused_page("Studio Video Ad", "<main><h1>Studio Video Ad</h1><p>Extra Studio Video Ads aren't on sale yet. Nothing is charged.</p>")
    if pack:
        return _pack_checkout(pack, ws, preview)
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
             "<p id='inapp' hidden>Open in Safari for the smoothest checkout.</p>"
             "<p class='muted'>Secure checkout by Whop. Use the same email you'll sign in with on MBang AI so your membership lands in the right "
             "workspace. You can cancel any time and keep access to the end of the period you paid for.</p>")
    if can and checkout_paused():
        return _paused_page(f"Join MBang AI ({interval})", intro)
    if not can:
        msg = ("Yearly checkout opens shortly. You can join monthly today." if interval == "yearly" and not plan_id else
               "Card payments open shortly. Nothing is charged until then.")
        alt = "<p><a href='/checkout/whop?plan=monthly'>Join monthly</a></p>" if interval == "yearly" and fulfilment_ready() else ""
        body = head + "</head><body>" + intro + f"<div class='card' id='not-open'><p>{e(msg)}</p>{alt}</div><p class='muted' data-operated-by>{e(_legal.OPERATED_BY)}</p></main></body></html>"
        return HTMLResponse(body, headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex",
                                           "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src 'self'; frame-ancestors 'none'"})
    ret = _base() + "/checkout/whop/return?" + ("ws=" + ws + "&" if ws else "") + "plan=" + interval
    opts = {"plan": plan_id, "returnUrl": ret, "metadata": {"app": "mbangai", "mbang_plan": plan_id, "mbang_interval": interval,
                                                           **({"mbang_tenant": ws} if ws else {})}}
    js = _mount_js(opts)
    body = (head + f"<script nonce='{nonce}'>window.addEventListener('error',function(ev){{var t=ev&&ev.target;if(t&&t.id==='whop-js')window.__whopErr=1;}},true);</script><script id='whop-js' src='{ELEMENTS_JS}' data-whop-elements nonce='{nonce}'></script></head><body>" + intro +
            f"<div class='card'><div id='checkout' data-whop-plan='{e(plan_id)}'></div></div><p class='muted' data-operated-by>{e(_legal.OPERATED_BY)}</p></main>"
            f"<script nonce='{nonce}'>{js}</script></body></html>")
    return HTMLResponse(body, headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex", "Content-Security-Policy": checkout_csp(nonce)})


# The "Confirming your payment" page polls /api/credits so a buyer sees the webhook land (the page itself never applies anything).
# Membership: plan becomes "membership". Pack: topup_left rises above the first reading, or a Whop pack ledger row is newer than the page.
_POLL_JS = r"""(function(){
var PACK=__PACK__,STARTED=__STARTED__,el=document.getElementById('pay-state'),t0=Date.now(),base=null,done=false;
function view(h,p,href,label){el.innerHTML='<h1>'+h+'</h1><p>'+p+'</p><p><a style="display:inline-block;padding:10px 18px;border:1px solid currentColor;border-radius:8px;text-decoration:none" href="'+href+'">'+label+'</a></p>';}
function go(h){try{location.replace(h);}catch(e){}}
function ok(){done=true;var h=PACK?'/#/credits':'/#/agent';view("Thanks, you're in",PACK?'Your credits have been added. Taking you back to MBang AI...':'Your membership is active. Taking you to your setup...',h,'Continue');setTimeout(function(){go(h);},1200);}
function signin(){done=true;el.innerHTML="<h1>Payment received. Create your account</h1><p>Use the email you paid with and your membership unlocks the moment you are in, then setup starts.</p><p><a style=\"display:inline-block;padding:10px 18px;border:1px solid currentColor;border-radius:8px;text-decoration:none\" href=\"/#/signup\">Create my account</a> &nbsp; <a href=\"/#/signin\">I already have one: sign in</a></p>";}
function late(){if(done)return;done=true;el.innerHTML="<h1>Still confirming</h1><p>Still confirming. Check your email for the Whop receipt, then open Credits. If it's not there in 5 minutes, email hello@mbangai.com.</p>";}
function confirmed(j){
if(!PACK)return j.charged===true&&j.plan==='membership';
var t=Number(j.topup_left)||0;if(base===null)base=t;if(t>base+0.0001)return true;
var h=j.history||[];for(var i=0;i<h.length;i++){var r=h[i]||{};if(Number(r.ts)>=STARTED-300&&Number(r.amount)>0&&/whop credit pack/i.test(String(r.detail||'')))return true;}
return false;}
function tick(){if(done)return;
var ck=document.cookie;if(typeof ck==='string'&&!/(?:^|; )opai_session=/.test(ck)){signin();return;}
fetch('/api/credits',{credentials:'same-origin',cache:'no-store',headers:{'Accept':'application/json'}}).then(function(r){
if(r.status===401){if(!done)signin();return null;}return r.ok?r.json():null;}).then(function(j){
if(!done&&j&&confirmed(j))ok();}).catch(function(){}).then(function(){if(!done)setTimeout(tick,3000);});}
setTimeout(late,60000);tick();
var cb=document.getElementById('claim-go');
if(cb)cb.addEventListener('click',function(){var em=(document.getElementById('claim-email')||{}).value||'';
var m=document.cookie.match(/(?:^|; )opai_csrf=([^;]*)/);
fetch('/api/billing/whop/claim-email',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json','X-CSRF-Token':m?decodeURIComponent(m[1]):''},body:JSON.stringify({email:em,request_code:true,code:document.getElementById("claim-code").value})})
.then(function(r){return r.json().then(function(j){return{ok:r.ok,j:j};});}).then(function(x){var n=document.getElementById('claim-note');
if(n)n.textContent=(x.j&& (x.j.message||x.j.detail))||(x.ok?'Linked.':'Check that email and try again.');if(x.j&&x.j.verification_required){document.getElementById('claim-code').hidden=false;}else if(x.ok)setTimeout(function(){location.reload();},700);}).catch(function(){});});
})();"""


def _confirming_page(msg, pack, ps):
    """Confirming state only: same text as before, plus a nonce-guarded poller. default-src stays 'none'; only this script (by nonce) and
    same-origin fetches (connect-src 'self') are allowed. No 'unsafe-inline' for scripts."""
    nonce = secrets.token_urlsafe(16)
    js = _POLL_JS.replace("__PACK__", "true" if pack else "false").replace("__STARTED__", str(int(time.time())))
    body = ("<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            "<meta name='robots' content='noindex'><title>MBang AI checkout</title><style>" + ps.REFUSAL_CSS + "</style></head><body>"
            "<div id='pay-state'>" + msg + "</div>"
            "<div id='claim-box'><h2>Paid with a different email?</h2><p>Enter the email you paid with. We'll link that unclaimed membership or Studio Video Ad to this account.</p>"
            "<p><input id='claim-email' type='email' autocomplete='email'> <input hidden id='claim-code' inputmode='numeric' autocomplete='one-time-code' aria-label='Verification code'><button type='button' id='claim-go'>Link it</button></p><p id='claim-note'></p></div>"
            "<script nonce='" + nonce + "'>" + js + "</script></body></html>")
    return HTMLResponse(body, headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex",
                                       "Content-Security-Policy": "default-src 'none'; script-src 'nonce-" + nonce + "'; connect-src 'self'; style-src 'unsafe-inline'; frame-ancestors 'none'"})


def _return_status(status):
    """Whop's return URL uses both spellings. Everything after this point says canceled (one L)."""
    s = (status or "").strip().lower()
    return "canceled" if s == "cancelled" else s


@router.api_route("/checkout/whop/return", methods=["GET", "HEAD"], include_in_schema=False)
def checkout_return(status: str = "", plan: str = "monthly", ws: str = "", pack: str = ""):
    """Where Whop sends the buyer back. The membership itself is applied by the webhook, never by this page.
    HEAD is the same page with an empty body (link checkers). canceled and cancelled are the same outcome."""
    if provider() in ("commas", "disabled"):
        from fastapi.responses import RedirectResponse
        return RedirectResponse("/#/credits" if pack else "/membership", status_code=303)
    from . import public_style as _ps
    status = _return_status(status)
    if pack:
        ok = status == "succeeded"
        msg = ("<h1>Thanks</h1><p>Your payment went through. The credits are added to your workspace within a minute. <a href='/#/credits'>Open Credits</a>.</p>") if ok else (
              "<h1>Your payment did not go through</h1><p>No money was taken. <a href='/#/credits'>Back to Credits</a>.</p>" if status in ("failed", "canceled") else
              "<h1>Confirming your payment</h1><p>This usually takes a few seconds. The credits appear under <a href='/#/credits'>Credits</a> as soon as Whop confirms it.</p>")
        if status not in ("failed", "canceled"): return _confirming_page("<h1>Payment received</h1><p>Adding your credits...</p>" if ok else msg, True, _ps)   # succeeded polls too, then auto-continues
        body = ("<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
                "<meta name='robots' content='noindex'><title>MBang AI checkout</title><style>" + _ps.REFUSAL_CSS + "</style></head><body>" + msg + "</body></html>")
        return HTMLResponse(body, headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex",
                                           "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'"})
    ok = status == "succeeded"
    msg = ("<h1>Thanks, you're in</h1><p>Your payment went through. Your MBang AI membership and 50,000 credits a month are added to "
           "your workspace within a minute. <a href='/#/credits'>Open Credits</a>.</p>") if ok else (
          "<h1>Your payment did not go through</h1><p>No money was taken. <a href='/checkout/whop?plan=" + ("yearly" if plan == "yearly" else "monthly") +
          "'>Try again</a>.</p>" if status in ("failed", "canceled") else
          "<h1>Confirming your payment</h1><p>This usually takes a few seconds. Your membership appears under <a href='/#/credits'>Credits</a> as soon as Whop confirms it.</p>")
    if status not in ("failed", "canceled"): return _confirming_page("<h1>Payment received</h1><p>Unlocking your workspace...</p>" if ok else msg, False, _ps)   # succeeded polls too, then auto-continues to /#/agent (onboarding)
    body = ("<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            "<meta name='robots' content='noindex'><title>MBang AI checkout</title><style>" + _ps.REFUSAL_CSS + "</style></head><body>" + msg + "</body></html>")
    return HTMLResponse(body, headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex",
                                       "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'"})
