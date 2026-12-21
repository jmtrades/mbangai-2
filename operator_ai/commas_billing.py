"""Commas hosted payments for MBang. Contract: https://commasdocs.com/

Every checkout is anchored to an authenticated workspace before the network
call. Neither a browser return nor an email supplied by a buyer grants access.
"""
from contextlib import closing, contextmanager
from datetime import datetime
from decimal import Decimal, InvalidOperation
import hashlib
import hmac
import html
import json
import os
import re
import secrets
import time
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from starlette.concurrency import run_in_threadpool

from . import auth, db, price_book, tenancy

router = APIRouter()
BASES = {"sandbox": "https://api-sandbox.commas.net", "production": "https://www.fanbasis.com"}
HOSTS = {"sandbox": {"sandbox.commas.net", "api-sandbox.commas.net"},
         "production": {"www.fanbasis.com", "fanbasis.com", "commas.com", "www.commas.com"}}
MEMBERSHIPS = {"monthly": 30, "yearly": 365}
TRIAL_DAYS = 7
TRIAL_CREDITS = 5000
TRIAL_STATUSES = {"active", "trialing"}
PAYMENTS = {"payment.succeeded", "subscription.created", "subscription.renewed", "subscription.recovered"}

REQUIRED_EVENTS = PAYMENTS | {"subscription.canceled", "subscription.completed", "refund.created",
                              "dispute.created", "dispute.updated", "subscription.past_due"}
# Embedded Checkout SDK: https://apidocs.fan/#sdk-overview
EMBED_SDK = "https://cdn.embedded.fanbasis.io/embed/index.js"
EMBED_FRAMES = {"sandbox": "https://embedded-checkout.sandbox.commas.net", "production": "https://embedded.fanbasis.io"}


def _env(name):
    return (os.getenv(f"OPERATOR_{name}") or os.getenv(name) or "").strip()


def mode():
    return _env("COMMAS_MODE").lower()


def origin():
    return _env("PUBLIC_URL").rstrip("/")


def _signer():
    value = _env("COMMAS_WEBHOOK_SECRET")
    if value:
        return {"secret": value}
    if mode() == "production" and origin() == "https://mbangai.com":
        from . import commas_setup
        return commas_setup.stored() or {}
    return {}


def configured():
    host = urlparse(origin())
    if (mode() not in BASES or host.scheme != "https" or not host.hostname or
            host.username or host.password or host.path or host.query or host.fragment):
        return False
    if mode() == "sandbox" and host.hostname.rstrip(".") in ("mbangai.com", "www.mbangai.com"):
        return False
    return bool(_env("COMMAS_API_KEY") and _signer().get("secret"))


def ready():
    from . import whop_billing
    return whop_billing.provider() == "commas" and configured() and not whop_billing.checkout_paused()


def catalog():
    """Only explicit USD amounts. Never turn a Stripe test price or a Whop plan ID into a new charge."""
    items = {}
    for name, days in MEMBERSHIPS.items():
        m = price_book.MEMBERSHIP
        if m["currency"].lower() == "usd":
            items[name] = dict(title=f"MBang AI {name} membership", cents=int(Decimal(str(m[name])) * 100),
                               kind="membership", units=days)
    try:
        addons = json.loads(_env("COMMAS_ADDONS") or "{}")
    except ValueError:
        return items
    if isinstance(addons, dict):
        for code, info in addons.items():
            if code in items or not re.fullmatch("[a-z0-9_-]{1,48}", code) or not isinstance(info, dict):
                continue
            kind, units, cents = (info.get(k) for k in ("kind", "units", "amount_cents"))
            if kind not in ("credits", "video") or type(units) is not int or type(cents) is not int:
                continue
            if not (1 <= units <= (100 if kind == "video" else 10_000_000) and 100 <= cents <= 10_000_000):
                continue
            title = f"{units:,} credits" if kind == "credits" else f"{units} Video Ad credit" + ("s" if units > 1 else "")
            items[code] = dict(title=title, cents=cents, units=units, kind=kind)
        # Never replace a merchant-defined SKU or sell a second price for the same balance.
        sizes = {item["units"] for item in items.values() if item["kind"] == "credits"}
        for code, (units, cents) in price_book.COMMAS_WORKSPACE_PACKS.items():
            if units not in sizes and code not in addons:
                items[code] = dict(title=f"{units:,} credits", cents=cents, units=units, kind="credits")
    return items


def link(code):
    return "/checkout/commas?item=" + code


def view():
    opened = ready() and all(k in catalog() for k in MEMBERSHIPS)
    return {"provider": "commas", "open": opened, "yearly_open": opened,
            **{k + "_url": link(k) if opened else None for k in MEMBERSHIPS}}


def packs():
    if not ready():
        return []
    return [dict(plan_id=code, credits=p["units"], price=p["cents"] / 100, currency="usd",
                 label=p["title"], checkout_url=link(code)) for code, p in catalog().items() if p["kind"] == "credits"]


def video():
    packs = video_packs()
    if packs:
        first = packs[0]
        return {"open": True, "plan_id": first["plan_id"], "videos": first["videos"], "checkout_url": first["checkout_url"], "packs": packs}
    return {"open": False, "checkout_url": None, "videos": 0, "packs": []}


def video_packs():
    if not ready():
        return []
    return [dict(plan_id=code, videos=p["units"], price=p["cents"] / 100, currency="usd",
                 label=p["title"], checkout_url=link(code))
            for code, p in catalog().items() if p["kind"] == "video"]


@contextmanager
def _store():
    with db.use(db.DB), closing(db.conn()) as c, c:
        c.execute("BEGIN IMMEDIATE")
        c.execute("""CREATE TABLE IF NOT EXISTS commas_orders(
            ref TEXT PRIMARY KEY, tenant TEXT NOT NULL, env TEXT NOT NULL, sku TEXT NOT NULL,
            kind TEXT NOT NULL, units INTEGER NOT NULL, cents INTEGER NOT NULL, created REAL NOT NULL,
            item TEXT, session TEXT, link TEXT, last_check REAL DEFAULT 0, subscription TEXT,
            paid_until REAL DEFAULT 0, closed REAL DEFAULT 0, paid TEXT, applied INTEGER DEFAULT 0,
            trial INTEGER DEFAULT 0, trial_until REAL DEFAULT 0,
            UNIQUE(env,item), UNIQUE(env,paid))""")
        for col in ("trial INTEGER DEFAULT 0", "trial_until REAL DEFAULT 0"):
            try:
                c.execute(f"ALTER TABLE commas_orders ADD COLUMN {col}")
            except Exception:
                pass
        c.execute("CREATE INDEX IF NOT EXISTS commas_tenant ON commas_orders(tenant,kind,created)")
        c.execute("""CREATE TABLE IF NOT EXISTS commas_events(
            id TEXT PRIMARY KEY, ref TEXT, kind TEXT, payment TEXT, occurred REAL, result TEXT)""")
        c.execute("CREATE INDEX IF NOT EXISTS commas_payment ON commas_events(ref,payment,result)")
        yield c


class _MerchantError(HTTPException):
    """Fixed diagnostics for the operator. Buyers receive the same generic 502."""
    def __init__(self, reason):
        super().__init__(502, "Commas could not confirm this request. Check your payment status before trying again.")
        self.reason = reason


def _api(method, path, **kwargs):
    import requests
    try:
        r = requests.request(method, BASES[mode()] + "/public-api/" + path,
                             headers={"x-api-key": _env("COMMAS_API_KEY"), "Accept": "application/json"},
                             timeout=(4, 12), allow_redirects=False, **kwargs)
    except requests.Timeout:
        raise _MerchantError("provider_timeout") from None
    except requests.RequestException:
        raise _MerchantError("network_unavailable") from None
    if 300 <= r.status_code < 400:
        raise _MerchantError("redirect_refused")
    if not 200 <= r.status_code < 300:
        states = {401: "invalid_credentials", 403: "forbidden", 429: "rate_limited"}
        raise _MerchantError(states.get(r.status_code, "provider_error" if r.status_code >= 500 else "request_rejected"))
    try:
        j = r.json()
    except ValueError:
        raise _MerchantError("unexpected_response") from None
    shape = list if method == "GET" and path == "webhook-subscriptions" else dict
    if method == "DELETE" and path.startswith("checkout-sessions/") and isinstance(j, dict) and j.get("status") == "success" and j.get("data") == []:
        return {}
    if isinstance(j, dict) and j.get("status") == "success" and isinstance(j.get("data"), shape):
        return j["data"]
    raise _MerchantError("unexpected_response")


def connection_check():
    """Check the merchant wiring without opening checkout or making a charge."""
    expected = REQUIRED_EVENTS
    if mode() not in BASES or not _env("COMMAS_API_KEY"):
        return {"ok": False, "state": "needs_api_key_or_mode"}
    try:
        hooks = _api("GET", "webhook-subscriptions")
    except _MerchantError as exc:
        return {"ok": False, "state": exc.reason}
    except HTTPException:
        return {"ok": False, "state": "provider_unverified"}
    # One signing secret serves this endpoint. A second subscription can have
    # a different key and must not silently count toward event coverage.
    active_hooks = [h for h in hooks if isinstance(h, dict) and h.get("is_active") is True
                    and h.get("webhook_url") == origin() + "/api/webhooks/commas"]
    if len(active_hooks) != 1:
        return {"ok": False, "state": "check_webhook_subscription"}
    bound = _signer().get("id")
    if bound and str(active_hooks[0].get("id")) != bound:
        return {"ok": False, "state": "check_webhook_subscription"}
    events = active_hooks[0].get("event_types")
    missing = sorted(expected.difference(v for v in events if isinstance(v, str))) if isinstance(events, list) else sorted(expected)
    ok = configured() and not missing
    return {"ok": ok, "state": "registered" if ok else "configuration_incomplete", "missing_events": missing}


def _valid_link(url, item):
    try:
        p = urlparse(url)
        if p.scheme != "https" or p.netloc not in HOSTS[mode()] or p.fragment:
            return False
        if p.path.startswith("/agency-checkout/") and p.path.rstrip("/").endswith("/" + item):
            return True
        # Commas also issues https://commas.com/checkout/<token>, where the token begins with the session id.
        token = re.fullmatch("/checkout/([A-Za-z0-9]{1,96})", p.path)
        return bool(token and item and token.group(1).startswith(item) and p.netloc in ("commas.com", "www.commas.com")
                    and not p.params and not p.query)
    except (ValueError, TypeError):
        return False


def session_body(p, ref, trial=False):
    member = p["kind"] == "membership"
    body = {"type": "subscription" if member else "onetime_non_reusable",
            "product": {"title": p["title"]}, "amount_cents": p["cents"],
            "metadata": {"mbang_order": ref}, "success_url": origin() + "/checkout/commas/return?order=" + ref}
    if member:
        body["subscription"] = {"frequency_days": p["units"]}
        if trial:
            body["subscription"]["free_trial_days"] = TRIAL_DAYS
    return body


def _related_tenants(tid):
    """This workspace plus any other workspace signed up by the same member."""
    tids = {tid}
    try:
        from . import tenancy
        users = [r["username"] for r in tenancy.reg_exec("SELECT username FROM signups WHERE tid=?", (tid,)) if r.get("username")]
        emails = [r["email_lower"] for r in tenancy.reg_exec(
            "SELECT email_lower FROM pending_signups WHERE tid=? AND email_lower IS NOT NULL", (tid,)) if r.get("email_lower")]
        for username in users:
            emails.append(str(username).strip().lower())
            for row in tenancy.reg_exec("SELECT tid FROM signups WHERE username=?", (username,)):
                if row.get("tid"):
                    tids.add(row["tid"])
        for email in {e for e in emails if e}:
            for row in tenancy.reg_exec("SELECT tid FROM pending_signups WHERE email_lower=? AND tid IS NOT NULL", (email,)):
                if row.get("tid"):
                    tids.add(row["tid"])
            for row in tenancy.reg_exec("SELECT tid FROM signups WHERE lower(username)=?", (email,)):
                if row.get("tid"):
                    tids.add(row["tid"])
    except Exception:
        pass
    return tids


def _had_membership(tid):
    with db.use(db.DB):
        if not db.q("SELECT 1 FROM sqlite_master WHERE type='table' AND name='commas_orders'", one=True):
            return False
        return bool(db.q("""SELECT 1 FROM commas_orders WHERE tenant=? AND env=? AND kind='membership' AND paid IS NOT NULL LIMIT 1""",
                         (tid, mode()), one=True))


def trial_eligible(tid):
    """One free trial per workspace or member. A prior trial or paid membership bills immediately."""
    from . import credits
    if not tid:
        return False
    for other in _related_tenants(tid):
        if _had_membership(other):
            return False
        try:
            t = tenancy.get(other)
            if t:
                with tenancy.use(t):
                    if (credits._wallet() or {}).get("plan") not in ("free", "", None):
                        return False
        except Exception:
            return False
        try:
            with db.use(db.DB):
                if db.q("SELECT 1 FROM sqlite_master WHERE type='table' AND name='whop_memberships'", one=True) and db.q(
                        "SELECT 1 FROM whop_memberships WHERE tenant=? AND status IN ('active','trialing','completed','past_due') LIMIT 1",
                        (other,), one=True):
                    return False
        except Exception:
            pass
    return True


def _trial_flag(row):
    try:
        return int(row["trial"] or 0) == 1
    except (KeyError, IndexError, TypeError, ValueError):
        return False


def _trialing(row):
    paid = ""
    try:
        paid = str(row["paid"] or "")
    except (KeyError, IndexError, TypeError):
        paid = ""
    return paid.startswith("trial:")


def valid_session(result):
    if not isinstance(result, dict):
        return False
    url, item = result.get("payment_link"), result.get("id")
    return bool(isinstance(item, str) and re.fullmatch("[A-Za-z0-9_-]{1,96}", item) and
                isinstance(url, str) and _valid_link(url, item) and result.get("checkout_session_id"))


def start(tid, sku):
    from . import credits
    if not ready():
        raise HTTPException(503, "Commas checkout is not available yet.")
    p = catalog().get(sku)
    if not p:
        raise HTTPException(404, "This product is unavailable.")
    member = p["kind"] == "membership"
    paid_plan = (credits._wallet() or {}).get("plan") not in ("free", "", None)
    if member and paid_plan:
        raise HTTPException(409, "This workspace already has a plan.")
    if not member and not paid_plan:
        raise HTTPException(403, "Activate your membership before adding extras.")
    ref, now = secrets.token_hex(16), time.time()
    offer_trial = bool(member and trial_eligible(tid))
    with _store() as c:
        # Two tabs or a repeated tap must not issue two concurrent checkout requests.
        old = c.execute("""SELECT * FROM commas_orders WHERE tenant=? AND env=? AND
            (sku=? OR (kind='membership' AND ?)) AND paid IS NULL AND created>? ORDER BY created DESC LIMIT 1""",
                        (tid, mode(), sku, member, now - 900)).fetchone()
        if old and old["sku"] != sku:
            raise HTTPException(409, "Another membership checkout was started recently. Finish it or wait 15 minutes before switching plans.")
        if old and not old["item"] and now - old["created"] < 30:
            raise HTTPException(409, "Checkout is already being prepared. Please wait a moment.")
        if old and old["link"] and old["sku"] == sku and all(old[k] == p[k] for k in ("kind", "cents", "units")):
            if not _valid_link(old["link"], old["item"]):
                raise HTTPException(502, "Please contact billing support.")
            return {"checkout_url": old["link"]}
        c.execute("""INSERT INTO commas_orders(ref,tenant,env,sku,kind,units,cents,created,trial)
                     VALUES(?,?,?,?,?,?,?,?,?)""", (ref, tid, mode(), sku, p["kind"], p["units"], p["cents"], now, int(offer_trial)))
    body = session_body(p, ref, trial=offer_trial)
    if not connection_check()["ok"]:
        with _store() as c:
            c.execute("DELETE FROM commas_orders WHERE ref=? AND item IS NULL", (ref,))
        raise HTTPException(503, "Payment confirmation is not connected yet. Nothing was charged.")
    result = _api("POST", "checkout-sessions", json=body)
    if not valid_session(result):
        raise HTTPException(502, "Commas returned an unexpected checkout. Please contact support.")
    url, item = result["payment_link"], result["id"]
    with _store() as c:
        c.execute("UPDATE commas_orders SET item=?,session=?,link=? WHERE ref=?",
                  (item, str(result["checkout_session_id"]), url, ref))
    return {"checkout_url": url}


def embed_enabled():
    """Off unless OPERATOR_COMMAS_EMBED is exactly 1. Off means the hosted checkout only."""
    return os.getenv("OPERATOR_COMMAS_EMBED", "").strip() == "1"


def embed(tid, url):
    """In-page form for an order start() has already recorded. Any doubt returns None and the buyer pays on the hosted page.

    The form is only another way to pay the same Commas product. Access still comes from the signed event or the order check.
    """
    if not embed_enabled():
        return None
    try:
        with db.use(db.DB):
            row = db.q("SELECT ref,item FROM commas_orders WHERE tenant=? AND env=? AND link=? AND paid IS NULL",
                       (tid, mode(), url), one=True)
        if not row or not _valid_link(url, row["item"]):
            return None
        # /agency-checkout/{creator handle}/{product id} names the creator. A /checkout/{token} link does not,
        # so the handle comes from OPERATOR_COMMAS_CREATOR_SLUG.
        parts = urlparse(url).path.strip("/").split("/")
        if parts[0] == "agency-checkout":
            if len(parts) != 3:
                return None
            creator = parts[1]
        else:
            creator = os.getenv("OPERATOR_COMMAS_CREATOR_SLUG", "").strip()
        if not re.fullmatch("[A-Za-z0-9_.-]{1,64}", creator):
            return None
        result = _api("POST", "checkout-sessions/embedded", json={
            "creator_id": creator, "product_id": row["item"], "metadata": {"mbang_order": row["ref"]}})
        secret = result.get("checkout_session_secret")
        if not isinstance(secret, str) or not re.fullmatch("[0-9a-fA-F-]{36}", secret):
            return None
        # Hex, because the member name net rewrites "mbang" in JSON responses. The page decodes it.
        return {"creator": creator.encode().hex(), "product": row["item"], "secret": secret, "environment": mode(),
                "return_url": origin() + "/checkout/commas/return?order=" + row["ref"]}
    except Exception:
        return None


def _time(value):
    if not isinstance(value, str):
        return 0
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return stamp.timestamp() if stamp.tzinfo else 0
    except (ValueError, OverflowError, OSError):
        return 0


def _paid_through(order, sub, paid_at, *, checkout=False):
    """Only a verified payment can supply a fallback date. Reject malformed dates."""
    days = order["units"]
    end = sub.get("end_date")
    if checkout and end in (None, ""):
        end = sub.get("next_renewal_date")
    if end in (None, ""):
        if checkout and order["sku"] != "yearly":
            return 0  # monthly checkout still requires the provider renewal date
        return paid_at + days * 86400
    stamp = _time(end)
    return stamp if paid_at < stamp <= paid_at + (days + 4) * 86400 else 0


def _amount_ok(value, cents):
    try:
        return Decimal(str(value)) == Decimal(cents) / 100
    except (ValueError, InvalidOperation):
        return False


def _zero_amount(value):
    if value in (None, ""):
        return True
    try:
        return Decimal(str(value)) == 0
    except (ValueError, InvalidOperation):
        return False


def _trial_through(order, sub, started):
    """Trial access ends with the provider trial window, never a paid 30- or 365-day term."""
    cap = started + (TRIAL_DAYS + 1) * 86400
    end = sub.get("end_date")
    if end in (None, ""):
        end = sub.get("next_renewal_date")
    stamp = _time(end) if end not in (None, "") else 0
    if not stamp:
        stamp = started + TRIAL_DAYS * 86400
    if stamp > cap:
        stamp = started + TRIAL_DAYS * 86400
    return stamp if started - 300 < stamp <= cap else 0


def _trial_signal(data, sub):
    status = str(sub.get("status") or sub.get("subscription_status") or "").lower()
    return bool(sub.get("is_free_trial") is True or status == "trialing" or _zero_amount(data.get("amount")))


def _record_trial(c, row, kind, data, occurred):
    """A signed Commas free-trial start. Never accepts a paid amount or a checkout we did not offer as a trial."""
    ref = row["ref"]
    sub = data.get("subscription") or {}
    subid = str(sub.get("id") or "")
    payment = str(data.get("payment_id") or "")
    metadata = (data.get("api_metadata") or {}).get("data") or {}
    if metadata.get("mbang_order", ref) != ref or (row["subscription"] and subid and row["subscription"] != subid):
        return "review"
    if not _trial_flag(row) or row["kind"] != "membership" or kind not in ("subscription.created", "payment.succeeded"):
        return "review"
    if not subid or str(sub.get("status") or "active").lower() not in TRIAL_STATUSES:
        return "review"
    if row["closed"] and occurred > row["closed"]:
        return "review"
    if data.get("currency") not in (None, "", "USD"):
        return "review"
    if data.get("status") not in (None, "", "succeeded", "success"):
        return "review"
    if data.get("quantity", 1) != 1:
        return "review"
    if not _zero_amount(data.get("amount")):
        return "review"
    if occurred < row["created"] - 300 or occurred > time.time() + 300:
        return "review"
    started = _time(data["paid_at"]) if data.get("paid_at") else (_time(sub.get("start_date")) or occurred)
    if not row["created"] - 300 <= started <= occurred + 300:
        return "review"
    end = _trial_through(row, sub, started)
    if not end or end <= time.time():
        return "review"
    marker = payment or ("trial:" + subid)
    if not marker.startswith("trial:"):
        marker = "trial:" + marker
    if row["paid"] and not _trialing(row):
        return "duplicate"
    if row["paid"] and _trialing(row):
        return "duplicate"
    if c.execute("SELECT 1 FROM commas_orders WHERE env=? AND paid=? AND ref<>?", (row["env"], marker, ref)).fetchone():
        return "review"
    c.execute("""UPDATE commas_orders SET subscription=?, paid_until=?, trial_until=?,
                 paid=?, applied=0 WHERE ref=?""", (subid, end, end, marker, ref))
    return "trial"


def _record(c, row, kind, data, occurred):
    ref = row["ref"]
    sub = data.get("subscription") or {}
    subid = str(sub.get("id") or "")
    payment = str(data.get("payment_id") or "")
    metadata = (data.get("api_metadata") or {}).get("data") or {}
    if metadata.get("mbang_order", ref) != ref or (row["subscription"] and subid and row["subscription"] != subid):
        return "review"
    if kind in ("subscription.completed", "subscription.canceled"):
        if row["kind"] != "membership" or not subid:
            return "review"
        # A cancellation ends automatic renewal. Honor the period already paid for.
        c.execute("UPDATE commas_orders SET closed=max(closed,?),subscription=? WHERE ref=?", (occurred, subid, ref))
        return "closed"
    if kind in ("refund.created", "dispute.created", "dispute.updated"):
        # Commas refund payloads include data.item.id, which handle() already
        # used to load this order. A full successful refund or a new dispute
        # revokes the access that payment granted. Partial refunds, pending
        # refunds, and dispute updates stay in review so we never guess.
        if not row["paid"]:
            return "review"
        status = str(data.get("status") or "").lower()
        refund_type = str(data.get("refund_type") or "").lower()
        if kind == "dispute.updated":
            return "review"
        if kind == "refund.created":
            if status and status not in ("success", "succeeded", "completed"):
                return "review"
            if refund_type and refund_type != "full":
                return "review"
            if data.get("amount") is not None and not _amount_ok(data.get("amount"), row["cents"]):
                return "review"
        if kind == "dispute.created" and status and status in ("won", "cancelled", "canceled"):
            return "review"
        c.execute("UPDATE commas_orders SET paid_until=?, applied=0 WHERE ref=?", (min(row["paid_until"] or 0, occurred or time.time()), ref))
        return "refunded"
    if c.execute("SELECT 1 FROM commas_events WHERE ref=? AND kind IN ('refund.created','dispute.created','dispute.updated')", (ref,)).fetchone():
        return "review"
    if kind == "subscription.past_due":
        if _trialing(row) and (row["paid_until"] or 0) <= (occurred or time.time()):
            c.execute("UPDATE commas_orders SET paid_until=?, applied=0 WHERE ref=?", (0, ref))
            return "expired"
        return "past_due"
    if kind == "subscription.recovered" and not payment:
        # The recovery notice alone has no currency or charge ID. Recheck
        # the merchant's ledger, just as we would for a lost delivery.
        return "reconcile"
    if kind not in PAYMENTS:
        return "review"
    if _trial_flag(row) and _trial_signal(data, sub) and _zero_amount(data.get("amount")) and not (
            data.get("amount") is not None and _amount_ok(data.get("amount"), row["cents"])):
        return _record_trial(c, row, kind, data, occurred)
    if (not payment or data.get("status") != "succeeded" or data.get("currency") != "USD"
            or not _amount_ok(data.get("amount"), row["cents"]) or data.get("quantity", 1) != 1
            or sub.get("is_free_trial") or occurred < row["created"] - 300 or occurred > time.time() + 300):
        return "review"
    if c.execute("SELECT 1 FROM commas_events WHERE payment=? AND result='paid'", (payment,)).fetchone():
        return "duplicate"
    if row["kind"] == "membership":
        status = str(sub.get("status") or "").lower()
        if not subid or status not in TRIAL_STATUSES or (row["closed"] and occurred > row["closed"]):
            return "review"
        if data.get("payment_type", "subscription") != "subscription":
            return "review"
        paid_at = _time(data["paid_at"]) if "paid_at" in data else occurred
        if not row["created"] - 300 <= paid_at <= occurred + 300:
            return "review"
        end = _paid_through(row, sub, paid_at)
        if not end:
            return "review"
        c.execute("""UPDATE commas_orders SET subscription=?, paid_until=max(paid_until,?),
                     paid=CASE WHEN paid IS NULL OR paid LIKE 'trial:%' THEN ? ELSE paid END, applied=0 WHERE ref=?""",
                  (subid, end, payment, ref))
    else:
        if kind != "payment.succeeded" or data.get("payment_type") != "onetime" or subid:
            return "review"
        if row["paid"]:
            return "duplicate" if row["paid"].startswith("txn:") else "review"
        c.execute("UPDATE commas_orders SET paid=? WHERE ref=?", (payment, ref))
    return "paid"


def handle(ev):
    eid, kind, data = ev.get("id"), ev.get("type"), ev.get("data")
    if not isinstance(data, dict) or not isinstance(eid, str) or not eid or not isinstance(kind, str):
        raise HTTPException(400, "Incomplete event.")
    item = (data.get("item") or {}).get("id")
    if not isinstance(item, str) or not item:
        return "ignored"
    occurred = _time(ev.get("created_at"))
    with _store() as c:
        row = c.execute("SELECT * FROM commas_orders WHERE env=? AND item=?", (mode(), item)).fetchone()
        if not row:
            return "ignored"
        if c.execute("SELECT 1 FROM commas_events WHERE id=?", (eid,)).fetchone():
            result = "duplicate"
        else:
            result = _record(c, row, kind, data, occurred) if occurred else "review"
            c.execute("INSERT INTO commas_events VALUES(?,?,?,?,?,?)",
                      (eid, row["ref"], kind, str(data.get("payment_id") or ""), occurred, result))
    if result in ("paid", "duplicate", "closed", "trial"):
        apply(row["ref"])
    elif result in ("refunded", "expired"):
        revoke(row["ref"])
    elif result == "past_due" and row["kind"] == "membership":
        sync(row["tenant"])
    return result


@router.post("/api/webhooks/commas", include_in_schema=False)
async def webhook(request: Request):
    sig = request.headers.get("x-webhook-signature", "")
    if not re.fullmatch("[0-9a-fA-F]{64}", sig):
        raise HTTPException(401, "Invalid Commas signature.")
    key = _signer().get("secret")
    if not key or mode() not in BASES or (mode() == "sandbox" and not configured()):
        raise HTTPException(503, "Commas webhook is not configured.")
    raw = await request.body()
    if len(raw) > 512_000:
        raise HTTPException(413, "Event too large.")
    if not hmac.compare_digest(
            hmac.new(key.encode(), raw, hashlib.sha256).hexdigest(), sig.lower()):
        raise HTTPException(401, "Invalid Commas signature.")
    try:
        event = json.loads(raw, parse_float=Decimal)
        # The documented provider test is flat. A signed payload without an
        # event envelope cannot identify a real order or grant account access.
        if isinstance(event, dict) and "data" not in event and "type" not in event and event:
            return {"ok": True, "result": "ignored"}
        result = await run_in_threadpool(handle, event)
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(400, "Invalid payment event.") from None
    return {"ok": True, "result": result}


def _credit(row):
    from . import credits, credit_lots
    ref = "commas:" + row["ref"]
    amount, now = row["units"], time.time()
    with tenancy.use(row["tenant"]):
        credits._init()
        credits._wallet()
        if credits._v2():
            days = int(price_book.current().get("topup_expiry_days", 365))
            with credit_lots.txn() as c:
                credit_lots.grant(c, "topup", amount, now + 86400 * days, ref, kind="topup",
                                  now=now, actor="commas", reason="Commas purchase", order_id=ref)
                credit_lots.settle_overdraft(c, now)
        else:
            with closing(db.conn()) as c, c:
                c.execute("BEGIN IMMEDIATE")
                if c.execute("SELECT 1 FROM credit_ledger WHERE ref=? AND kind='topup'", (ref,)).fetchone():
                    return
                c.execute("UPDATE credit_wallet SET topup_left=topup_left+?, updated=? WHERE id=1", (amount, now))
                c.execute("INSERT INTO credit_ledger(ts,kind,amount,bucket,username,ref,detail) VALUES(?,?,?,?,?,?,?)",
                          (now, "topup", amount, "topup", "commas", ref, "Commas purchase"))


def _video(row):
    from . import studio_video
    with db.use(db.DB):
        studio_video._ensure()
        with closing(db.conn()) as c, c:
            c.execute("BEGIN IMMEDIATE")
            now = time.time()
            if c.execute("INSERT OR IGNORE INTO studio_video_grants(ref,tenant,n,created) VALUES(?,?,?,?)",
                         ("commas:" + row["ref"], row["tenant"], row["units"], now)).rowcount:
                c.execute("""INSERT INTO studio_video_ledger(tenant,period,purchased,updated) VALUES(?,?,?,?)
                          ON CONFLICT(tenant) DO UPDATE SET purchased=purchased+excluded.purchased,updated=excluded.updated""",
                          (row["tenant"], studio_video.period(), row["units"], now))


def _access(tid):
    with db.use(db.DB):
        if not db.q("SELECT 1 FROM sqlite_master WHERE type='table' AND name='commas_orders'", one=True):
            return None
        # Pick the SKU and end from the same order. A newer active switch
        # wins, but an expired or refunded order cannot cancel a paid term.
        return db.q("""SELECT sku, paid_until AS expires, closed, paid, trial FROM commas_orders
                       WHERE tenant=? AND env=? AND kind='membership' AND paid IS NOT NULL
                       ORDER BY (paid_until>?) DESC, created DESC, paid_until DESC, rowid DESC LIMIT 1""",
                    (tid, mode(), time.time()), one=True)


def active(tid):
    row = _access(tid)
    return bool(row and row["expires"] > time.time())


def sync(tid):
    """A missed cancellation cannot leave an indefinite paid plan. Honor other providers and owner grants."""
    from .membership_access import set_membership
    row = _access(tid)
    if row:
        current = row["expires"] > time.time()
        trialing = current and _trialing(row)
        period = ("y", row["expires"]) if current and row["sku"] == "yearly" and not trialing else ("m", None)
        set_membership(tid, current, "trial period" if trialing else "paid period", source="commas", period=period)
        if current:
            from . import credits
            with tenancy.use(tid):
                credits.align_membership_allowance(TRIAL_CREDITS if trialing else int(price_book.MEMBERSHIP["included_credits"]),
                                                   by="commas", ref=("trial:" if trialing else "paid:") + str(row.get("sku") or ""))
            return row


def apply(ref):
    with db.use(db.DB):
        row = db.q("SELECT * FROM commas_orders WHERE ref=?", (ref,), one=True)
    if not row or not row["paid"]:
        return
    if row["applied"] and not (row["kind"] == "membership" and _trialing(row)):
        if row["kind"] == "membership":
            sync(row["tenant"])
        return
    if row["kind"] == "membership":
        sync(row["tenant"])
    elif row["kind"] == "credits":
        _credit(row)
    else:
        _video(row)
    # A crash before this marker is safe. The grant itself has a durable, unique reference.
    with db.use(db.DB):
        db.x("UPDATE commas_orders SET applied=1 WHERE ref=? AND paid_until=?", (ref, row["paid_until"]))


def revoke(ref):
    """A signed full refund or dispute takes back the access that this order granted. Unrelated balances stay untouched."""
    with db.use(db.DB):
        row = db.q("SELECT * FROM commas_orders WHERE ref=?", (ref,), one=True)
    if not row or not row["paid"]:
        return
    if row["kind"] == "membership":
        with db.use(db.DB):
            db.x("UPDATE commas_orders SET paid_until=? WHERE ref=?", (0, ref))
        sync(row["tenant"])
    elif row["kind"] == "credits":
        _claw_credits(row)
    else:
        _claw_video(row)
    with db.use(db.DB):
        db.x("UPDATE commas_orders SET applied=1, paid_until=? WHERE ref=?", (0, ref))


def _claw_credits(row):
    from . import credits, credit_lots
    ref = "commas:" + row["ref"]
    with tenancy.use(row["tenant"]):
        credits._init()
        credits._wallet()
        if credits._v2():
            now = time.time()
            with credit_lots.txn() as c:
                lot = c.execute("SELECT * FROM credit_lots WHERE order_id=? AND source='topup'", (ref,)).fetchone()
                if not lot:
                    lot = c.execute("SELECT * FROM credit_lots WHERE order_id=? AND source='topup'", (row["ref"],)).fetchone()
                if lot and lot["remaining"] > 0:
                    take = round(float(lot["remaining"]), 4)
                    c.execute("UPDATE credit_lots SET remaining=0 WHERE lot_id=?", (lot["lot_id"],))
                    credit_lots._row(c, "refund:" + ref, "refund", -take, dict(lot), ref=ref,
                                     detail="Commas refund: unspent credits taken back", now=now, actor="commas", reason="refund")
                    credit_lots.refresh_cache(c, now)
        else:
            with closing(db.conn()) as c, c:
                c.execute("BEGIN IMMEDIATE")
                if c.execute("SELECT 1 FROM credit_ledger WHERE ref=? AND kind='refund'", (ref,)).fetchone():
                    return
                granted = c.execute("SELECT amount FROM credit_ledger WHERE ref=? AND kind='topup'", (ref,)).fetchone()
                take = float(granted["amount"] if granted else row["units"])
                c.execute("UPDATE credit_wallet SET topup_left=max(0, topup_left-?), updated=? WHERE id=1", (take, time.time()))
                c.execute("INSERT INTO credit_ledger(ts,kind,amount,bucket,username,ref,detail) VALUES(?,?,?,?,?,?,?)",
                          (time.time(), "refund", -take, "topup", "commas", ref, "Commas refund"))


def _claw_video(row):
    from . import studio_video
    grant_ref = "commas:" + row["ref"]
    with db.use(db.DB):
        studio_video._ensure()
        with closing(db.conn()) as c, c:
            c.execute("BEGIN IMMEDIATE")
            got = c.execute("SELECT n FROM studio_video_grants WHERE ref=?", (grant_ref,)).fetchone()
            if not got:
                return
            n = int(got["n"] if not isinstance(got, tuple) else got[0])
            c.execute("DELETE FROM studio_video_grants WHERE ref=?", (grant_ref,))
            c.execute("UPDATE studio_video_ledger SET purchased=max(0, purchased-?), updated=? WHERE tenant=?",
                      (n, time.time(), row["tenant"]))


def reconcile(tid, ref):
    """Check only the caller's order, using the provider's session-scoped transaction list."""
    with _store() as c:
        order = c.execute("SELECT * FROM commas_orders WHERE tenant=? AND ref=? AND env=? AND item IS NOT NULL",
                          (tid, ref, mode())).fetchone()
        if not order:
            raise HTTPException(404, "Order not found.")
        if c.execute("SELECT 1 FROM commas_events WHERE ref=? AND kind IN ('refund.created','dispute.created','dispute.updated')", (ref,)).fetchone():
            raise HTTPException(409, "This payment needs review. Please contact support.")
        lookup = not order["paid"] or (order["kind"] == "membership" and order["paid_until"] <= time.time())
        if lookup and time.time() - order["last_check"] < 12:
            return {"confirmed": False}
        c.execute("UPDATE commas_orders SET last_check=? WHERE ref=?", (time.time(), ref))
    if lookup:
        path = "checkout-sessions/" + order["item"]
        transactions = _api("GET", path + "/transactions", params={"per_page": 100})
        rows = transactions.get("transactions") or []
        paid_rows = [r for r in rows if _amount_ok(r.get("amount"), order["cents"])]
        trial_rows = [r for r in rows if _zero_amount(r.get("amount"))]
        # A trial checkout may have no captured payment yet. Paid charges still need a verified amount.
        if order["kind"] == "membership" and _trial_flag(order) and not paid_rows:
            if rows and not trial_rows:
                return {"confirmed": False}
            if len(rows) > 1:
                buyers = {(r.get("fan") or {}).get("id") for r in rows}
                if buyers != {None} and (len(buyers) != 1 or not all(buyers)):
                    return {"confirmed": False}
            subs = _api("GET", path + "/subscriptions").get("subscriptions") or []
            if len(subs) != 1 or str(subs[0].get("subscription_status") or "").lower() not in TRIAL_STATUSES:
                if _trialing(order) and (order["paid_until"] or 0) <= time.time():
                    with db.use(db.DB):
                        db.x("UPDATE commas_orders SET paid_until=0, applied=0 WHERE ref=?", (ref,))
                    sync(tid)
                return {"confirmed": False}
            started = _time(subs[0].get("created_at")) or order["created"]
            end = _trial_through(order, subs[0], started if started else time.time())
            if not end or end <= time.time():
                if _trialing(order):
                    with db.use(db.DB):
                        db.x("UPDATE commas_orders SET paid_until=0, applied=0 WHERE ref=?", (ref,))
                    sync(tid)
                return {"confirmed": False}
            marker = "trial:" + str(subs[0].get("id") or order["item"])
            with _store() as c:
                if c.execute("SELECT 1 FROM commas_events WHERE ref=? AND kind IN ('refund.created','dispute.created','dispute.updated')", (ref,)).fetchone():
                    return {"confirmed": False}
                if c.execute("SELECT 1 FROM commas_orders WHERE env=? AND paid=? AND ref<>?",
                             (order["env"], marker, ref)).fetchone():
                    return {"confirmed": False}
                c.execute("""UPDATE commas_orders SET subscription=?, paid=?, paid_until=?, trial_until=?, applied=0
                          WHERE ref=? AND (paid IS NULL OR paid LIKE 'trial:%')""",
                          (str(subs[0].get("id") or ""), marker, end, end, ref))
        else:
            # Ambiguous, reversed or multi-buyer payments require support review.
            if not rows or len(rows) != 1 and order["kind"] != "membership":
                return {"confirmed": False}
            if len(rows) > 1:
                buyers = {(r.get("fan") or {}).get("id") for r in rows}
                if len(buyers) != 1 or not all(buyers):
                    return {"confirmed": False}
            sale = max(paid_rows or rows, key=lambda x: _time(x.get("transaction_date") or x.get("paid_at")))
            when = _time(sale.get("transaction_date") or sale.get("paid_at"))
            if (not sale.get("id") or sale.get("refunds") != [] or not _amount_ok(sale.get("amount"), order["cents"])
                    or (sale.get("product") or {}).get("id") != order["item"]
                    or sale.get("currency", "USD") != "USD" or sale.get("status", "succeeded") not in ("success", "succeeded")
                    or not order["created"] - 300 <= when <= time.time() + 300):
                return {"confirmed": False}
            end = 0
            if order["kind"] == "membership":
                subs = _api("GET", path + "/subscriptions").get("subscriptions") or []
                status = str((subs[0] if subs else {}).get("subscription_status") or "").lower()
                if len(subs) != 1 or status not in TRIAL_STATUSES | {"active"}:
                    return {"confirmed": False}
                if subs[0].get("user_id") and sale.get("fan") and subs[0]["user_id"] != (sale.get("fan") or {}).get("id"):
                    return {"confirmed": False}
                paid_at = _time(sale["paid_at"]) if "paid_at" in sale else when
                if not order["created"] - 300 <= paid_at <= time.time() + 300:
                    return {"confirmed": False}
                end = _paid_through(order, subs[0], paid_at, checkout=True)
                if end <= time.time():
                    return {"confirmed": False}
            with _store() as c:
                if c.execute("SELECT 1 FROM commas_events WHERE ref=? AND kind IN ('refund.created','dispute.created','dispute.updated')", (ref,)).fetchone():
                    return {"confirmed": False}
                transaction = "txn:" + str(sale["id"])
                if c.execute("SELECT 1 FROM commas_orders WHERE env=? AND paid=? AND ref<>?",
                             (order["env"], transaction, ref)).fetchone():
                    return {"confirmed": False}
                c.execute("""UPDATE commas_orders SET paid=CASE WHEN paid IS NULL OR paid LIKE 'trial:%' THEN ? ELSE paid END,
                          paid_until=max(paid_until,?), applied=0
                          WHERE ref=? AND (paid IS NULL OR paid LIKE 'trial:%' OR paid_until<?)""",
                          (transaction, end, ref, end))
    if order["kind"] == "membership" and order["applied"] and not lookup:
        sync(tid)  # repair a pre-upgrade wallet on a previously confirmed return
    else:
        apply(ref)
    with db.use(db.DB):
        result = db.q("SELECT applied,kind,paid_until FROM commas_orders WHERE ref=?", (ref,), one=True)
    return {"confirmed": bool(result["applied"] and (result["kind"] != "membership" or result["paid_until"] > time.time()))}


def recover_pending(now=None):
    """Repair interrupted fulfilment or a lost at-most-once delivery. Only read existing orders."""
    from . import shutdown
    if not configured():
        return 0
    now = now or time.time()
    with _store() as c:
        rows = c.execute("""SELECT tenant,ref FROM commas_orders o
            WHERE env=? AND item IS NOT NULL AND last_check<? AND
             ((paid IS NULL AND created>? AND created<?)
              OR (paid IS NOT NULL AND applied=0)
              OR (kind='membership' AND closed=0 AND paid_until BETWEEN ? AND ?))
             AND NOT EXISTS (SELECT 1 FROM commas_events e WHERE e.ref=o.ref
                  AND e.kind IN ('refund.created','dispute.created','dispute.updated'))
            ORDER BY last_check, created LIMIT 12""",
            (mode(),now-150,now-86400,now-60,now-2*86400,now)).fetchall()
    n = 0
    for row in rows:
        if shutdown.requested(): break
        try:
            if reconcile(row["tenant"],row["ref"])["confirmed"]:
                n += 1
        except _MerchantError as exc:
            if exc.reason in ("rate_limited","invalid_credentials","forbidden"): break
        except Exception as exc:
            db.audit("system","commas_recovery_held","order",type(exc).__name__)
    return n


def start_recovery():
    import threading
    from . import shutdown
    if not configured() or os.getenv("PYTEST_CURRENT_TEST"): return
    def poll():
        while not shutdown.wait(180):
            try: recover_pending()
            except Exception as exc: print("commas recovery held",type(exc).__name__,flush=True)
    threading.Thread(target=poll,name="commas-recovery",daemon=True).start()


def recent_order(tid, kind):
    if not configured():
        return None
    with db.use(db.DB):
        if not db.q("SELECT 1 FROM sqlite_master WHERE type='table' AND name='commas_orders'", one=True):
            return None
        r = db.q("""SELECT ref FROM commas_orders WHERE tenant=? AND env=? AND kind=? AND item IS NOT NULL
                 AND ((paid IS NULL AND created>?) OR (paid IS NOT NULL AND (applied=0 OR (kind='membership' AND paid_until<=?))))
                 ORDER BY created DESC LIMIT 1""", (tid, mode(), kind, time.time() - 7*86400, time.time()), one=True)
    return "/checkout/commas/return?order=" + r["ref"] if r else None


def next_url(kind):
    """Where a confirmed order sends the buyer. Membership opens setup; extras return to Credits."""
    return "/#/agent" if kind == "membership" else "/#/credits"


def order_next_url(tid, ref):
    """Look up this workspace's order and return its post-payment path. Unknown or foreign orders stay on Credits."""
    if not isinstance(ref, str) or not re.fullmatch("[0-9a-f]{32}", ref):
        return "/#/credits"
    try:
        with db.use(db.DB):
            if not db.q("SELECT 1 FROM sqlite_master WHERE type='table' AND name='commas_orders'", one=True):
                return "/#/credits"
            row = db.q("SELECT kind FROM commas_orders WHERE ref=? AND tenant=? AND env=?",
                       (ref, tid, mode()), one=True)
        return next_url(row["kind"]) if row else "/#/credits"
    except Exception:
        return "/#/credits"


def _workspace():
    if not tenancy.is_client():
        raise HTTPException(403, "Open your member workspace first.")
    return tenancy.current()["id"]


@router.post("/api/billing/commas/checkout")
def create(p: dict, u=Depends(auth.require("usage_admin"))):
    sku = p.get("item")
    if not isinstance(sku, str) or not re.fullmatch("[a-z0-9_-]{1,48}", sku):
        raise HTTPException(422, "Choose a product to continue.")
    tid = _workspace()
    result = start(tid, sku)
    form = embed(tid, result["checkout_url"])
    return {**result, "embed": form} if form else result


@router.post("/api/billing/commas/status")
def check(p: dict, u=Depends(auth.require("usage_admin"))):
    order = p.get("order")
    if not isinstance(order, str) or not re.fullmatch("[0-9a-f]{32}", order):
        raise HTTPException(422, "Check the order link and try again.")
    if not configured():
        raise HTTPException(503, "Payment verification is unavailable.")
    tid = _workspace()
    return {**reconcile(tid, order), "next_url": order_next_url(tid, order)}


def _page(title, content, script="", embedded=False):
    from . import public_style, legal
    nonce = secrets.token_urlsafe(18)
    csp = f"default-src 'self'; script-src 'nonce-{nonce}'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'"
    sdk = ""
    if embedded:
        # Only this page may load the Commas form, and only from the selected environment.
        csp = (f"default-src 'self'; script-src 'nonce-{nonce}' {EMBED_SDK}; frame-src {EMBED_FRAMES[mode()]}; "
               "style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
        sdk = f"<script nonce='{nonce}' src='{EMBED_SDK}' async></script>"
    body = (f"<!doctype html><html lang='en'><meta charset='utf-8'><title>{title} · MBang AI</title>"
            f"<meta name='viewport' content='width=device-width,initial-scale=1'><style>{public_style.PAYWALL_CSS}</style>"
            f"<main><p class='muted'>MBang AI · Commas</p><h1>{title}</h1>{content}"
            f"<p class='muted'>{html.escape(legal.OPERATED_BY)}</p></main>{sdk}<script nonce='{nonce}'>{script}</script></html>")
    return HTMLResponse(body, headers={"Content-Security-Policy": csp, "Cache-Control": "no-store",
                                      "Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex"})


_SCRIPT = """
const action = document.querySelector('#go'), msg = document.querySelector('#msg');
let retries = 0, timer;

async function go() {
  if (action.disabled) return;
  clearTimeout(timer);
  action.disabled = true;
  const checking = action.dataset.mode === 'status';
  msg.textContent = checking ? 'Checking your payment…' : 'Preparing your secure checkout…';
  try {
    const token = document.cookie.split('; ').find(x=>x.startsWith('opai_csrf='))?.split('=')[1] || '';
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 35000);
    const r = await fetch('/api/billing/commas/' + action.dataset.mode, {
      signal:controller.signal,
      method:'POST', headers:{'Content-Type':'application/json','X-CSRF-Token':decodeURIComponent(token)},
      body:JSON.stringify(checking ? {order:action.dataset.id} : {item:action.dataset.id})
    });
    clearTimeout(timeout);
    const data = await r.json();
    if (!r.ok) {msg.textContent = data.detail || 'Please sign in again.'; action.disabled=false; return;}
    if (checking) {
      if (data.confirmed) {msg.textContent='Payment confirmed. Opening your workspace…'; const next=data.next_url; location.replace(typeof next==='string'&&/^\\/#\\/[A-Za-z0-9][A-Za-z0-9_/?=&%-]*$/.test(next)?next:'/#/credits'); return;}
      msg.textContent = 'We’re checking your payment. Please don’t pay twice.';
      if (retries++ < 4) timer = setTimeout(go, 15000);
      else msg.textContent = 'Confirmation is taking longer than usual. Check again or contact support before retrying payment.';
    } else if (data.checkout_url) {location.assign(data.checkout_url); return;}
  } catch {msg.textContent = 'Unable to check payment status. If you paid, contact support before retrying.';}
  action.disabled = false;
}
action.addEventListener('click',go);
if (action.dataset.mode === 'status') go();
"""

# OPERATOR_COMMAS_EMBED only. The hosted checkout is the way out of every failure before the form is ready.
_EMBED_SCRIPT = """
const action = document.querySelector('#go'), msg = document.querySelector('#msg');
const box = document.querySelector('#embed'), other = document.querySelector('#hosted');
let watchdog;

function mount(data) {
  const form = data.embed, url = data.checkout_url;
  let ready = false, left = false;
  const hosted = () => {if (ready || left) return; left = true; clearTimeout(watchdog); location.assign(url);};
  if (!form || !window.PaymentCheckout) return hosted();
  try {
    const creator = form.creator.replace(/../g, h => String.fromCharCode(parseInt(h, 16)));
    const checkout = window.PaymentCheckout.create({
      creatorId:creator, productId:form.product, checkoutSessionSecret:form.secret, environment:form.environment,
      redirectSettings:{success_redirect_url:form.return_url, always_redirect:true},
      containerOptions:{width:'100%', height:'900px'}
    });
    checkout.attachToElement(box);
    checkout.on('form:ready', () => {ready = true; clearTimeout(watchdog); msg.textContent = '';});
    checkout.on('checkout:success', () => {
      left = true; msg.textContent = 'Payment received. Confirming your order…'; location.assign(form.return_url);
    });
    checkout.on('checkout:error', () => {
      if (!ready) return hosted();
      msg.textContent = 'The payment did not complete. Check your payment status before trying again.';
    });
    checkout.on('form:submission_error', d => {
      msg.textContent = d?.data?.errorMessage || 'The payment did not go through. Try again or use the Commas page.';
    });
    other.href = url; other.hidden = false; box.hidden = false; action.hidden = true;
    watchdog = setTimeout(hosted, 15000);
    Promise.resolve(checkout.init()).catch(hosted);
  } catch {hosted();}
}

async function go() {
  if (action.disabled) return;
  action.disabled = true;
  msg.textContent = 'Preparing your secure checkout…';
  try {
    const token = document.cookie.split('; ').find(x=>x.startsWith('opai_csrf='))?.split('=')[1] || '';
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 50000);
    const r = await fetch('/api/billing/commas/checkout', {
      signal:controller.signal,
      method:'POST', headers:{'Content-Type':'application/json','X-CSRF-Token':decodeURIComponent(token)},
      body:JSON.stringify({item:action.dataset.id})
    });
    clearTimeout(timeout);
    const data = await r.json();
    if (!r.ok) {msg.textContent = data.detail || 'Please sign in again.'; action.disabled=false; return;}
    if (data.checkout_url) {mount(data); return;}
  } catch {msg.textContent = 'Unable to check payment status. If you paid, contact support before retrying.';}
  action.disabled = false;
}
action.addEventListener('click',go);
"""


def _button(mode, ident, label):
    return (f"<button class='btn' type='button' id='go' data-mode='{mode}' data-id='{html.escape(ident, quote=True)}'>{label}</button>"
            "<p role='status' id='msg'></p><p><a href='/support'>Contact support</a></p>")


@router.get("/checkout/commas", include_in_schema=False)
def page(request: Request, item: str):
    p = catalog().get(item)
    if not ready() or not p:
        return _page("Checkout unavailable", "<p>Nothing was charged. <a href='/support'>Contact support</a></p>")
    if not auth.current(request) or not tenancy.is_client():
        return _page("Choose your workspace", "<p>Sign in or create an account before paying so we can apply the purchase to the right workspace.</p>"
                     "<p><a class='btn' href='/#/signin'>Sign in</a></p><p><a href='/#/signup'>Create an account</a></p>")
    name = html.escape(tenancy.current().get("name") or "your workspace")
    if p["kind"] == "membership" and trial_eligible(tenancy.current()["id"]):
        renew = "$297/mo" if p["units"] == 30 else "$2,497/yr"
        terms = (f"<p>7-day free trial, then {renew}. Card required. Auto-renews after 7 days unless canceled before the trial ends.</p>"
                 f"<p>USD ${p['cents'] / 100:,.2f} every {p['units']} days after the trial, until canceled.</p>"
                 "<p>5,000 credits during the free trial, unlocking 50,000 a month once billed.</p>")
    elif p["kind"] == "membership":
        terms = f"<p>USD ${p['cents'] / 100:,.2f} every {p['units']} days until canceled</p>"
    else:
        terms = f"<p>USD ${p['cents'] / 100:,.2f} one time</p>"
    summary = (f"<p>For {name}</p>{terms}"
               "<p>Commas processes your payment. <a href='/terms'>Terms</a> · <a href='/refunds'>Refunds</a></p>"
               + _button("checkout", item, "Continue to Commas"))
    if embed_enabled():
        return _page(html.escape(p["title"]), summary + "<div id='embed' hidden></div>"
                     "<p><a id='hosted' hidden>Pay on the Commas page instead</a></p>", _EMBED_SCRIPT, embedded=True)
    return _page(html.escape(p["title"]), summary, _SCRIPT)


@router.get("/checkout/commas/return", include_in_schema=False)
def result_page(request: Request, order: str):
    if not auth.current(request) or not tenancy.is_client():
        return _page("Sign in to check your order", "<p><a class='btn' href='/#/signin'>Sign in</a></p>")
    href = order_next_url(tenancy.current()["id"], order)
    return _page("Check your payment", _button("status", order, "Check again") + f"<a href='{href}'>Open workspace</a>", _SCRIPT)
