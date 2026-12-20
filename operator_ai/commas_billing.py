"""Commas hosted payments for MBang. Contract: https://commasdocs.com/

Every checkout is anchored to an authenticated workspace before the network
call. Neither a browser return nor an email supplied by a buyer grants access.
"""
from contextlib import closing, contextmanager
from datetime import date, datetime, timezone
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

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from starlette.concurrency import run_in_threadpool

from . import auth, db, price_book, tenancy

router = APIRouter()
BASES = {"sandbox": "https://api-sandbox.commas.net", "production": "https://www.fanbasis.com"}
HOSTS = {"sandbox": {"sandbox.commas.net", "api-sandbox.commas.net"},
         "production": {"www.fanbasis.com", "fanbasis.com", "commas.com", "www.commas.com"}}
MEMBERSHIPS = {"monthly": 30, "yearly": 365}
PLAN_HINT = "mbang_plan_hint"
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
            UNIQUE(env,item), UNIQUE(env,paid))""")
        c.execute("CREATE INDEX IF NOT EXISTS commas_tenant ON commas_orders(tenant,kind,created)")
        c.execute("""CREATE TABLE IF NOT EXISTS commas_events(
            id TEXT PRIMARY KEY, ref TEXT, kind TEXT, payment TEXT, occurred REAL, result TEXT)""")
        c.execute("CREATE INDEX IF NOT EXISTS commas_payment ON commas_events(ref,payment,result)")
        c.execute("CREATE INDEX IF NOT EXISTS commas_subscription ON commas_orders(env,subscription)")
        c.execute("CREATE INDEX IF NOT EXISTS commas_paid_event ON commas_events(payment,result)")
        # Renewals keep the first transaction in orders.paid. Claim every subsequent
        # readback as well so concurrent recovery workers cannot reuse a receipt.
        c.execute("""CREATE TABLE IF NOT EXISTS commas_recovered_transactions(
            env TEXT NOT NULL, txn TEXT NOT NULL, ref TEXT NOT NULL, PRIMARY KEY(env,txn))""")
        yield c


class _MerchantError(HTTPException):
    """Fixed diagnostics for the operator. Buyers receive the same generic 502."""
    def __init__(self, reason):
        super().__init__(502, "Commas could not confirm this request. Check your payment status before trying again.")
        self.reason = reason


def _api(method, path, **kwargs):
    return _merchant_request(mode(), method, path, **kwargs)


def _merchant_request(environment, method, path, **kwargs):
    import requests
    try:
        r = requests.request(method, BASES[environment] + "/public-api/" + path,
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
    return _registration()[0]


def _registration():
    """Keep merchant IDs separate from the public connection state."""
    if mode() not in BASES or not _env("COMMAS_API_KEY"):
        return {"ok": False, "state": "needs_api_key_or_mode"}, None
    try:
        hooks = _api("GET", "webhook-subscriptions")
    except _MerchantError as exc:
        return {"ok": False, "state": exc.reason}, None
    except HTTPException:
        return {"ok": False, "state": "provider_unverified"}, None
    check, hook = registration_for(hooks, origin(), _signer().get("id"))
    if check["ok"] and not configured():
        check.update(ok=False, state="configuration_incomplete")
    return check, hook


def registration_for(hooks, endpoint_origin, bound=None):
    """One active destination and all required event types, without exposing its ID."""
    if not isinstance(hooks, list):
        return {"ok": False, "state": "provider_unverified"}, None
    active_hooks = [h for h in hooks if isinstance(h, dict) and h.get("is_active") is True
                    and h.get("webhook_url") == endpoint_origin + "/api/webhooks/commas"]
    if len(active_hooks) != 1 or (bound and str(active_hooks[0].get("id")) != str(bound)):
        return {"ok": False, "state": "check_webhook_subscription"}, None
    events = active_hooks[0].get("event_types")
    missing = sorted(REQUIRED_EVENTS.difference(v for v in events if isinstance(v, str))) if isinstance(events, list) else sorted(REQUIRED_EVENTS)
    ok = not missing
    return {"ok": ok, "state": "registered" if ok else "configuration_incomplete", "missing_events": missing}, active_hooks[0]


def verify_delivery():
    """The only write is a synthetic provider test to the exact registered endpoint."""
    if mode() != "production" or origin() != "https://mbangai.com":
        return "not_ready"
    check, hook = _registration()
    if not check["ok"] or not hook:
        return check["state"]
    return delivery_test(hook, _api)


def delivery_test(hook, request):
    """Only a static test event to MBang. No new subscription or checkout."""
    if not registration_for([hook], "https://mbangai.com")[0]["ok"]:
        return "check_webhook_subscription"
    ident = str(hook.get("id", ""))
    if not re.fullmatch(r"[0-9]{1,40}", ident):
        return "no_subscription"
    test = request("POST", "webhook-subscriptions/" + ident + "/test",
                json={"event_type": "payment.succeeded"})
    if not isinstance(test, dict):
        return "unconfirmed"
    reply = test.get("response_body")
    if isinstance(reply, str):
        try:
            reply = json.loads(reply)
        except ValueError:
            return "body_unverified"
    if (test.get("event_sent") is True and str(test.get("response_status")) == "200"
            and isinstance(reply, dict) and reply.get("ok") is True
            and reply == {"ok": True, "result": "ignored"}):
        return "signed_test_verified"
    return "unconfirmed"


def _complete_collection(payload, name):
    """A partial first page cannot establish that a payment is unique or absent."""
    if not isinstance(payload, dict) or not isinstance(payload.get(name), list):
        return False
    rows = payload[name]
    if not all(isinstance(row, dict) for row in rows):
        return False
    if payload.get("next_page_url") or payload.get("has_more"):
        return False
    if "pagination" not in payload:
        return True
    paging = payload["pagination"]
    return (isinstance(paging, dict) and paging.get("has_more") is False
            and str(paging.get("current_page", 1)) == "1"
            and str(paging.get("total_pages", 1)) in ("0", "1")
            and str(paging.get("total_items", len(rows))) == str(len(rows))
            and not paging.get("next_page_url"))


def empty_collection(payload, name):
    return _complete_collection(payload, name) and payload[name] == []


def _valid_link(url, item):
    try:
        if (not isinstance(url, str) or not isinstance(item, str)
                or not re.fullmatch(r"[A-Za-z0-9_-]{1,96}", item)
                or any(ord(ch) <= 32 or ch == chr(92) for ch in url)):
            return False
        p = urlparse(url)
        if p.scheme != "https" or p.netloc not in HOSTS.get(mode(), ()) or p.fragment or p.params:
            return False
        if p.path.startswith("/checkout/"):
            token = re.fullmatch(r"/checkout/([A-Za-z0-9]{1,96})", p.path)
            return bool(token and token.group(1).startswith(item) and not p.query
                        and p.netloc in ("commas.com", "www.commas.com"))
        parts = p.path.rstrip("/").split("/")
        return (len(parts) == 4 and parts[:2] == ["", "agency-checkout"]
                and bool(re.fullmatch(r"[a-zA-Z0-9_@-][a-zA-Z0-9_.@-]{0,127}", parts[2]))
                and parts[3] == item)
    except (ValueError, TypeError):
        return False


def session_body(p, ref):
    member = p["kind"] == "membership"
    body = {"type": "subscription" if member else "onetime_non_reusable",
            "product": {"title": p["title"]}, "amount_cents": p["cents"],
            "metadata": {"mbang_order": ref}, "success_url": origin() + "/checkout/commas/return?order=" + ref}
    if member:
        body["subscription"] = {"frequency_days": p["units"]}
    return body


def session_code(result):
    item = result.get("id") if isinstance(result, dict) else None
    if isinstance(item, (str, int)) and not isinstance(item, bool) and re.fullmatch("[A-Za-z0-9_-]{1,96}", str(item)):
        return str(item)
    return None


def session_issue(result):
    """Only categorical diagnostics. Never log the link, session identifiers or response."""
    item = session_code(result)
    if not item:
        return "invalid_item"
    url = result.get("payment_link")
    if not isinstance(url, str) or not url:
        return "missing_link"
    if not _valid_link(url, item):
        try:
            return "unexpected_path" if urlparse(url).netloc in HOSTS[mode()] else "unexpected_host"
        except (TypeError, ValueError):
            return "invalid_link"
    session = result.get("checkout_session_id")
    if session is None or session == "":
        return "missing_session"
    if type(session) not in (int, str) or not re.fullmatch(r"[1-9][0-9]{0,39}", str(session)):
        return "invalid_session"
    return None


def valid_session(result):
    return session_issue(result) is None


def _matches_order(result, ref, body):
    """Creation can omit fields. Never continue past a contradictory merchant response."""
    if not isinstance(result, dict):
        return False
    if "amount_cents" in result and str(result["amount_cents"]) != str(body["amount_cents"]):
        return False
    if (result.get("currency", "USD") != "USD" or result.get("is_active", True) is not True
            or ("success_url" in result and result["success_url"] != body.get("success_url"))):
        return False
    if result.get("expiration_date") is not None:
        try:
            if date.fromisoformat(result["expiration_date"]) <= datetime.now(timezone.utc).date():
                return False
        except (TypeError, ValueError):
            return False
    if "type" in result and result["type"] != body["type"]:
        return False
    if "metadata" in result:
        meta = result["metadata"]
        if not isinstance(meta, dict) or meta.get("mbang_order", ref) != ref:
            return False
    sub = result.get("subscription")
    if sub is not None:
        if not isinstance(sub, dict):
            return False
        if any(sub.get(k) for k in ("free_trial_days", "initial_fee", "initial_fee_days")):
            return False
        if "frequency_days" in sub and sub["frequency_days"] != (body.get("subscription") or {}).get("frequency_days"):
            return False
    return True


def confirm_session(result, ref, body):
    """Recover incomplete creation metadata only from a matching provider readback."""
    if not _matches_order(result, ref, body):
        return None
    item = session_code(result)
    if not item or session_issue(result) not in ("missing_session", "missing_link"):
        return result
    sale = _api("GET", "checkout-sessions/" + item)
    if (not _matches_order(sale, ref, body) or session_code(sale) != item
            or not isinstance(sale.get("metadata"), dict)
            or not isinstance(sale.get("subscription") or {}, dict)
            or (result.get("checkout_session_id") is not None and
                str(result["checkout_session_id"]) != str(sale.get("checkout_session_id")))
            or (sale.get("metadata") or {}).get("mbang_order") != ref
            or str(sale.get("amount_cents")) != str(body["amount_cents"])
            or sale.get("type") != body["type"]
            or (sale.get("subscription") or {}).get("frequency_days") != (body.get("subscription") or {}).get("frequency_days")):
        return result
    # Never construct a URL, follow a redirect, or allow a hostname supplied by a caller.
    if valid_session(sale):
        return sale
    return result


def start(tid, sku):
    from . import credits
    if not ready():
        raise HTTPException(503, "Commas checkout is not available yet.")
    p = catalog().get(sku)
    if not p:
        raise HTTPException(404, "This product is unavailable.")
    member = p["kind"] == "membership"
    def has_plan():
        # An incoming payment may be recorded before its wallet update completes.
        return (credits._wallet() or {}).get("plan") not in ("free", "", None) or active(tid)

    paid_plan = has_plan()
    if member and paid_plan:
        raise HTTPException(409, "This workspace already has a plan.")
    if not member and not paid_plan:
        raise HTTPException(403, "Activate your membership before adding extras.")
    ref, now = secrets.token_hex(16), time.time()
    with _store() as c:
        # Two tabs or a repeated tap must not issue two concurrent checkout requests.
        old = c.execute("""SELECT * FROM commas_orders WHERE tenant=? AND env=? AND
            (sku=? OR (kind='membership' AND ?)) AND paid IS NULL AND created>? ORDER BY created DESC LIMIT 1""",
                        (tid, mode(), sku, member, now - 900)).fetchone()
        if old and old["sku"] != sku:
            raise HTTPException(409, "Another membership checkout was started recently. Finish it or wait 15 minutes before switching plans.")
        if old and (old["closed"] or _under_review(c, old["ref"])):
            raise HTTPException(409, "This checkout is closed or needs review. Check your payment status before trying again.")
        if old and not old["item"]:
            # The server might have issued a link even if our connection timed out.
            # Never turn a double tap or an ambiguous response into another checkout.
            raise HTTPException(409, "A checkout is already being prepared. If it does not appear, wait 15 minutes before trying again.")
        if old:
            if not old["link"] or any(old[k] != p[k] for k in ("kind", "cents", "units")):
                raise HTTPException(409, "This offer changed while checkout was open. Check your order before starting another payment.")
            if not _valid_link(old["link"], old["item"]):
                raise HTTPException(502, "Please contact billing support.")
            return {"checkout_url": old["link"]}
        c.execute("""INSERT INTO commas_orders(ref,tenant,env,sku,kind,units,cents,created)
                     VALUES(?,?,?,?,?,?,?,?)""", (ref, tid, mode(), sku, p["kind"], p["units"], p["cents"], now))
    body = session_body(p, ref)
    if not connection_check()["ok"]:
        with _store() as c:
            c.execute("DELETE FROM commas_orders WHERE ref=? AND item IS NULL", (ref,))
        raise HTTPException(503, "Payment confirmation is not connected yet. Nothing was charged.")
    stage = "create"
    try:
        created = _api("POST", "checkout-sessions", json=body)
        stage = "readback"
        result = confirm_session(created, ref, body)
    except _MerchantError as exc:
        # A refusal of the creation request is definitive. Failure of a
        # subsequent read is ambiguous and must keep the reservation.
        print(f"commas-checkout {stage}={exc.reason}", flush=True)
        if stage == "create" and exc.reason in ("invalid_credentials", "forbidden", "rate_limited"):
            with _store() as c:
                c.execute("DELETE FROM commas_orders WHERE ref=? AND item IS NULL", (ref,))
        raise
    problem = session_issue(result)
    if problem:
        # Only a fixed classification goes to the operator. Never log a link or an order reference.
        print(f"commas-checkout validation={problem}", flush=True)
        db.audit("system", "commas_checkout_held", "order", problem)
        raise HTTPException(502, "We could not confirm the payment link. Please contact support before trying again.")
    url, item = result["payment_link"], session_code(result)
    # If a grant or payment landed during the network call, retain the
    # reference for reconciliation but never issue or reuse the stale link.
    changed = paid_plan != has_plan()
    with _store() as c:
        if c.execute("SELECT 1 FROM commas_orders WHERE env=? AND item=?", (mode(), item)).fetchone():
            raise HTTPException(502, "This payment link is already assigned. Please contact support.")
        if changed:
            c.execute("UPDATE commas_orders SET item=?,session=?,closed=? WHERE ref=?",
                      (item, str(result["checkout_session_id"]), time.time(), ref))
        else:
            c.execute("UPDATE commas_orders SET item=?,session=?,link=? WHERE ref=?",
                      (item, str(result["checkout_session_id"]), url, ref))
    if changed:
        raise HTTPException(409, "Your membership changed during checkout. Check your plan before paying.")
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


def _amount_ok(value, cents):
    try:
        return Decimal(str(value)) == Decimal(cents) / 100
    except (ValueError, InvalidOperation):
        return False


def _provider_id(value):
    """Opaque identifier from a signed notification or session-scoped read."""
    if type(value) is int and value > 0:
        return str(value)
    if (isinstance(value, str) and 0 < len(value) <= 200 and value != "0"
            and value.isprintable() and not any(ch.isspace() for ch in value)):
        return value
    return ""


def _under_review(c, ref):
    return c.execute("""SELECT 1 FROM commas_events WHERE ref=?
        AND kind IN ('refund.created','dispute.created','dispute.updated') LIMIT 1""", (ref,)).fetchone()


def _subscription_matches(c, row, subid):
    if row["subscription"] and row["subscription"] != subid:
        return False
    return not c.execute("""SELECT 1 FROM commas_orders
        WHERE env=? AND subscription=? AND ref<>? LIMIT 1""",
        (row["env"], subid, row["ref"])).fetchone()


def _record(c, row, kind, data, occurred):
    ref = row["ref"]
    for field in ("subscription", "api_metadata"):
        if data.get(field) is not None and not isinstance(data[field], dict):
            return "review"
    if data.get("event_type", kind) != kind:
        return "review"
    sub = data.get("subscription") or {}
    subid = _provider_id(sub.get("id"))
    payment = str(data.get("payment_id") or "")
    metadata = (data.get("api_metadata") or {}).get("data", {})
    if not isinstance(metadata, dict):
        return "review"
    if kind in PAYMENTS and payment and (not isinstance(data.get("payment_id"), str)
            or len(payment) > 200 or not payment.strip()):
        return "review"
    if (metadata.get("mbang_order", ref) != ref or (sub.get("id") is not None and not subid)
            or (subid and not _subscription_matches(c, row, subid))):
        return "review"
    if occurred < row["created"] - 300 or occurred > time.time() + 300:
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
        if (not row["paid"] or not row["applied"] or not _amount_ok(data.get("amount"), row["cents"])
                or data.get("currency", "USD") != "USD" or (payment and payment != row["paid"])):
            return "review"
        status = str(data.get("status") or "").lower()
        refund_type = str(data.get("refund_type") or "").lower()
        if kind == "dispute.updated":
            return "review"
        if kind == "refund.created":
            if status not in ("success", "succeeded", "completed"):
                return "review"
            if refund_type != "full" or not _provider_id(data.get("refund_id")):
                return "review"
        if kind == "dispute.created" and (not _provider_id(data.get("dispute_id")) or status not in ("created", "open", "pending", "lost")):
            return "review"
        c.execute("UPDATE commas_orders SET paid_until=?, applied=0 WHERE ref=?", (min(row["paid_until"] or 0, occurred or time.time()), ref))
        return "refunded"
    if _under_review(c, ref):
        return "review"
    if kind == "subscription.past_due":
        return "past_due"
    if kind == "subscription.recovered" and not payment:
        # The recovery notice alone has no currency or charge ID. Recheck
        # the merchant's ledger, just as we would for a lost delivery.
        return "reconcile" if row["kind"] == "membership" and not row["closed"] else "review"
    if kind not in PAYMENTS:
        return "review"
    # The merchant contract describes one unit, no trial, fee or order bump.
    # A matching top-line amount cannot override a conflicting main item.
    expected_type = "subscription" if row["kind"] == "membership" else "onetime"
    if (data["item"].get("type", expected_type) != expected_type
            or data.get("order_bumps")
            or any(k in data and not _amount_ok(data[k], row["cents"])
                   for k in ("unit_price", "total_price"))
            or ("frequency_days" in sub and sub["frequency_days"] != row["units"])):
        return "review"
    if (not payment or data.get("status") != "succeeded" or data.get("currency") != "USD"
            or not _amount_ok(data.get("amount"), row["cents"]) or data.get("quantity", 1) != 1
            or type(data.get("quantity", 1)) is not int or sub.get("is_free_trial")):
        return "review"
    if c.execute("SELECT 1 FROM commas_events WHERE payment=? AND result='paid'", (payment,)).fetchone():
        return "duplicate"
    if row["kind"] == "membership":
        if not subid or sub.get("status") != "active" or (row["closed"] and occurred > row["closed"]):
            return "review"
        if data.get("payment_type", "subscription") != "subscription":
            return "review"
        # A missing period can be derived from the paid SKU. A supplied but
        # invalid date must never turn into a full new billing period.
        end = _time(sub["end_date"]) if "end_date" in sub else occurred + row["units"] * 86400
        if end <= occurred or end > occurred + (row["units"] + 4) * 86400:
            return "review"
        c.execute("""UPDATE commas_orders SET subscription=?, paid_until=max(paid_until,?),
                     paid=coalesce(paid,?),applied=0 WHERE ref=?""", (subid, end, payment, ref))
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
    if not isinstance(data.get("item"), dict):
        return "ignored"
    item = data["item"].get("id")
    if not isinstance(item, str) or not item:
        return "ignored"
    occurred = _time(ev.get("created_at"))
    with _store() as c:
        row = c.execute("SELECT * FROM commas_orders WHERE env=? AND item=?", (mode(), item)).fetchone()
        if not row:
            return "ignored"
        seen = c.execute("SELECT ref,kind,payment,result FROM commas_events WHERE id=?", (eid,)).fetchone()
        if seen:
            if (seen["ref"] != row["ref"] or seen["kind"] != kind
                    or seen["payment"] != str(data.get("payment_id") or "")):
                return "review"
            result = "duplicate"
        else:
            result = _record(c, row, kind, data, occurred) if occurred else "review"
            c.execute("INSERT INTO commas_events VALUES(?,?,?,?,?,?)",
                      (eid, row["ref"], kind, str(data.get("payment_id") or ""), occurred, result))
    if result == "refunded" or (seen and seen["result"] == "refunded" and not row["applied"]):
        revoke(row["ref"])
    elif result in ("paid", "duplicate", "closed"):
        apply(row["ref"])
    return result


@router.post("/api/webhooks/commas", include_in_schema=False)
async def webhook(request: Request):
    sig = request.headers.get("x-webhook-signature", "")
    if not re.fullmatch("[0-9a-fA-F]{64}", sig):
        raise HTTPException(401, "Invalid Commas signature.")
    key = _signer().get("secret")
    if not key or mode() not in BASES or (mode() == "sandbox" and not configured()):
        raise HTTPException(503, "Commas webhook is not configured.")
    # Bound allocation even for chunked requests without a Content-Length.
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > 512_000:
            raise HTTPException(413, "Event too large.")
        raw.extend(chunk)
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
    except (ValueError, TypeError, AttributeError, RecursionError, InvalidOperation):
        raise HTTPException(400, "Invalid payment event.") from None
    # Keep delivery evidence distinct from HTTP success. Never log the order,
    # customer, provider content, headers or any identifier.
    if result in ("ignored", "review", "duplicate", "paid", "closed", "past_due", "reconcile"):
        print(f"commas-delivery result={result}", flush=True)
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
        return db.q("""SELECT max(paid_until) AS expires FROM commas_orders
                       WHERE tenant=? AND env=? AND kind='membership' AND paid IS NOT NULL
                       AND (applied=1 OR EXISTS (
                           SELECT 1 FROM commas_events e WHERE e.ref=commas_orders.ref AND e.result='refunded'
                       ) OR NOT EXISTS (
                           SELECT 1 FROM commas_events e WHERE e.ref=commas_orders.ref
                           AND e.kind IN ('refund.created','dispute.created','dispute.updated')))
                       GROUP BY tenant""", (tid,mode()), one=True)


def active(tid):
    row = _access(tid)
    return bool(row and row["expires"] > time.time())


def sync(tid):
    """A missed cancellation cannot leave an indefinite paid plan. Honor other providers and owner grants."""
    from . import whop_billing
    row = _access(tid)
    if row:
        whop_billing._set(tid, row["expires"] > time.time(), "paid period", source="commas")


def apply(ref):
    # Re-read on *every* path, including a duplicate notification after a
    # crash. Keep the control DB lock out of the workspace grant transaction.
    with _store() as c:
        row = c.execute("SELECT * FROM commas_orders WHERE ref=? AND env=?", (ref, mode())).fetchone()
        if not row or not row["paid"] or row["applied"] or _under_review(c, ref):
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
                if not granted:
                    return
                take = float(granted["amount"])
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
        if _under_review(c, ref):
            raise HTTPException(409, "This payment needs review. Please contact support.")
        lookup = not order["paid"] or (order["kind"] == "membership" and order["paid_until"] <= time.time())
        if lookup and time.time() - order["last_check"] < 12:
            return {"confirmed": False}
        c.execute("UPDATE commas_orders SET last_check=? WHERE ref=?", (time.time(), ref))
    if lookup:
        path = "checkout-sessions/" + order["item"]
        transactions = _api("GET", path + "/transactions", params={"per_page": 100})
        if not _complete_collection(transactions, "transactions"):
            return {"confirmed": False}
        rows = transactions["transactions"]
        if any(not isinstance(r.get("fan") or {}, dict) or
               not isinstance(r.get("product"), dict) for r in rows):
            return {"confirmed": False}
        # Ambiguous, reversed or multi-buyer payments require support review.
        if not rows or len(rows) != 1 and order["kind"] != "membership":
            return {"confirmed": False}
        if len(rows) > 1:
            buyers = [(r.get("fan") or {}).get("id") for r in rows]
            if not all(type(b) in (str, int) and b for b in buyers) or len(set(buyers)) != 1:
                return {"confirmed": False}
        sale = max(rows, key=lambda x: _time(x.get("transaction_date")))
        when = _time(sale.get("transaction_date"))
        txn = _provider_id(sale.get("id"))
        if (not txn or sale.get("refunds") != [] or not _amount_ok(sale.get("amount"), order["cents"])
                or (sale.get("product") or {}).get("id") != order["item"]
                or sale.get("currency", "USD") != "USD" or sale.get("status", "succeeded") not in ("success", "succeeded")
                or not order["created"] - 300 <= when <= time.time() + 300):
            return {"confirmed": False}
        end, reported_sub = 0, None
        if order["kind"] == "membership":
            subscription_list = _api("GET", path + "/subscriptions")
            if not _complete_collection(subscription_list, "subscriptions"):
                return {"confirmed": False}
            subs = subscription_list["subscriptions"]
            if len(subs) != 1 or subs[0].get("subscription_status") != "active":
                return {"confirmed": False}
            if subs[0].get("user_id") and subs[0]["user_id"] != (sale.get("fan") or {}).get("id"):
                return {"confirmed": False}
            reported_sub = subs[0].get("subscription_id")
            if reported_sub is not None and not _provider_id(reported_sub):
                return {"confirmed": False}
            end = _time(subs[0].get("next_renewal_date"))
            if not time.time() < end <= when + (order["units"] + 4) * 86400:
                return {"confirmed": False}
        with _store() as c:
            # A cancellation, reversal or a successful callback may have
            # arrived while both merchant reads were in flight.
            current = c.execute("""SELECT * FROM commas_orders
                WHERE ref=? AND tenant=? AND env=? AND item=?""",
                (ref, tid, mode(), order["item"])).fetchone()
            if (not current or _under_review(c, ref)
                    or (current["closed"] and when > current["closed"])):
                return {"confirmed": False}
            subid = _provider_id(reported_sub)
            if subid and not _subscription_matches(c, current, subid):
                return {"confirmed": False}
            if not current["paid"] or current["paid_until"] < end:
                receipt = "txn:" + txn
                taken = c.execute("SELECT 1 FROM commas_orders WHERE env=? AND paid=?",
                                  (mode(), receipt)).fetchone()
                if taken or not c.execute("""INSERT OR IGNORE INTO commas_recovered_transactions
                        (env,txn,ref) VALUES(?,?,?)""", (mode(), txn, ref)).rowcount:
                    return {"confirmed": False}
                c.execute("""UPDATE commas_orders SET paid=coalesce(paid,?),
                          subscription=coalesce(subscription,?),paid_until=max(paid_until,?),applied=0
                          WHERE ref=? AND tenant=? AND env=?""",
                          (receipt, subid or None, end, ref, tid, mode()))
    apply(ref)
    with _store() as c:
        # A reversal can arrive between the merchant reads, grant and status response.
        if _under_review(c, ref):
            raise HTTPException(409, "This payment needs review. Please contact support.")
        result = c.execute("SELECT applied,kind,paid_until FROM commas_orders WHERE ref=? AND tenant=? AND env=?",
                           (ref, tid, mode())).fetchone()
        if not result:
            return {"confirmed": False}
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
              OR (kind='membership' AND closed=0 AND paid_until<=? AND
                  (paid_until>=? OR EXISTS (SELECT 1 FROM commas_events notice
                      WHERE notice.ref=o.ref AND notice.kind='subscription.recovered'
                      AND notice.result='reconcile' AND notice.occurred>=? AND notice.occurred>=o.paid_until))))
             AND NOT EXISTS (SELECT 1 FROM commas_events e WHERE e.ref=o.ref
                  AND e.kind IN ('refund.created','dispute.created','dispute.updated'))
            ORDER BY last_check, created LIMIT 12""",
            (mode(),now-150,now-86400,now-60,now,now-2*86400,now-2*86400)).fetchall()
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


def _workspace():
    if not tenancy.is_client():
        raise HTTPException(403, "Open your member workspace first.")
    return tenancy.current()["id"]


@router.post("/api/billing/commas/checkout")
def create(p: dict, response: Response, u=Depends(auth.require("usage_admin"))):
    response.headers["Cache-Control"] = "no-store"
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
    return reconcile(_workspace(), order)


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
            f"<meta name='viewport' content='width=device-width,initial-scale=1'><style>{public_style.PAYWALL_CSS}"
            "main{overflow-wrap:anywhere}#go{min-height:44px}#go:disabled{cursor:wait}"
            "#go[hidden],#resume[hidden]{display:none}#resume{display:inline-flex;min-height:44px;align-items:center}"
            "#msg:not(:empty){border-left:2px solid var(--sig);padding-left:12px}"
            "@media(max-width:520px){#go{width:100%}}</style>"
            f"<main><p class='muted'>MBang AI · Commas</p><h1>{title}</h1>{content}"
            f"<p class='muted'>{html.escape(legal.OPERATED_BY)}</p></main>{sdk}<script nonce='{nonce}'>{script}</script></html>")
    return HTMLResponse(body, headers={"Content-Security-Policy": csp, "Cache-Control": "no-store",
                                      "Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex"})


_CHECKOUT_FLOW = """
const action = document.querySelector('#go'), msg = document.querySelector('#msg');
let retries = 0, timer;

function hold(text, signin = false) {
  action.hidden = true;
  action.disabled = true;
  const resume = document.querySelector('#resume');
  if (signin) {
    resume.href = '/#/signin';
    resume.textContent = 'Sign in';
  }
  resume.hidden = false;
  msg.textContent = text;
  msg.focus();
}

async function go() {
  if (action.disabled) return;
  clearTimeout(timer);
  action.disabled = true;
  const checking = action.dataset.mode === 'status';
  msg.textContent = checking ? 'Checking your payment…' : 'Preparing your secure checkout…';
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), timeoutMs);
  const uncertain = 'We couldn’t confirm checkout. Check your account or contact support before trying to pay again.';
  try {
    const token = document.cookie.split('; ').find(x=>x.startsWith('opai_csrf='))?.split('=')[1] || '';
    const r = await fetch('/api/billing/commas/' + action.dataset.mode, {
      signal:controller.signal,
      redirect:'error',
      method:'POST', headers:{'Content-Type':'application/json','X-CSRF-Token':decodeURIComponent(token)},
      body:JSON.stringify(checking ? {order:action.dataset.id} : {item:action.dataset.id})
    });
    if (r.status === 401) return hold('Sign in again to review your payment.', true);
    if (r.status === 403) return hold('Check that you’re signed in to the right workspace and have permission to manage billing.');
    if (!checking && r.status === 409) return hold('Check your account before starting another checkout. If you opened checkout in another tab, finish there.');
    if (!checking && !r.ok) return hold(uncertain);
    const data = await r.json();
    if (!r.ok) {
      msg.textContent = 'We couldn’t verify this order. Check again or contact support before paying again.';
      action.disabled = false;
      return;
    }
    if (checking) {
      if (data.confirmed === true) {msg.textContent='Payment confirmed. Opening your workspace…'; location.replace('/#/credits'); return;}
      msg.textContent = 'We’re checking your payment. Please don’t pay twice.';
      if (retries++ < 4) timer = setTimeout(go, 15000);
      else msg.textContent = 'Confirmation is taking longer than usual. Check again or contact support before retrying payment.';
    } else {
      if (typeof data.checkout_url !== 'string' || !data.checkout_url.startsWith('https://')) return hold(uncertain);
      const target = new URL(data.checkout_url);
      const agency = /^[/]agency-checkout[/][a-zA-Z0-9_@-][a-zA-Z0-9_.@-]{0,127}[/][a-zA-Z0-9_-]{1,96}[/]?$/.test(target.pathname);
      const token = ['commas.com', 'www.commas.com'].includes(target.host) &&
        /^[/]checkout[/][a-zA-Z0-9]{1,96}$/.test(target.pathname) && !target.search;
      if (!allowed.includes(target.host) || target.username || target.password || target.hash ||
          !(agency || token)) return hold(uncertain);
      handoff(target.href, data);
      return;
    }
  } catch {
    if (!checking) return hold(uncertain);
    msg.textContent = 'Unable to check payment status. If you paid, contact support before retrying.';
  } finally {
    clearTimeout(timeout);
  }
  action.disabled = false;
}
action.addEventListener('click',go);
if (action.dataset.mode === 'status') go();
"""

_SCRIPT = """
const timeoutMs = 35000;
function handoff(url) { location.assign(url); }
""" + _CHECKOUT_FLOW

# OPERATOR_COMMAS_EMBED only. The hosted checkout is the way out of every failure before the form is ready.
_EMBED_SCRIPT = """
const timeoutMs = 50000;
const box = document.querySelector('#embed'), other = document.querySelector('#hosted');
let watchdog;

function handoff(url, data) {
  const form = data.embed;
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
    checkout.on('form:ready', () => {if (left) return; ready = true; clearTimeout(watchdog); msg.textContent = '';});
    checkout.on('checkout:success', () => {
      if (left) return;
      left = true; clearTimeout(watchdog); msg.textContent = 'Payment received. Confirming your order…'; location.assign(form.return_url);
    });
    checkout.on('checkout:error', () => {
      if (left) return;
      if (!ready) return hosted();
      other.hidden = true;
      msg.textContent = 'The payment did not complete. Check your payment status before trying again.';
    });
    checkout.on('form:submission_error', () => {
      if (left) return;
      ready = true; clearTimeout(watchdog); other.hidden = true;
      msg.textContent = 'Please check your payment status before trying again.';
    });
    other.href = url; other.hidden = false; box.hidden = false; action.hidden = true;
    watchdog = setTimeout(hosted, 15000);
    Promise.resolve(checkout.init()).catch(hosted);
  } catch {hosted();}
}

""" + _CHECKOUT_FLOW


def _button(mode, ident, label):
    resume = ("<a id='resume' hidden href='/membership'>Check my membership</a>"
              if mode == "checkout" and ident in MEMBERSHIPS
              else "<a id='resume' hidden href='/#/credits'>Check my account</a>")
    return (f"<button class='btn' type='button' id='go' data-mode='{mode}' data-id='{html.escape(ident, quote=True)}'>{label}</button>"
            f"<p role='status' tabindex='-1' id='msg'></p>{resume}<p><a href='/support'>Contact support</a></p>")


@router.get("/checkout/commas", include_in_schema=False)
def page(request: Request, item: str):
    p = catalog().get(item)
    if not ready() or not p:
        return _page("Checkout unavailable", "<p>Nothing was charged. <a href='/support'>Contact support</a></p>")
    terms = f"every {p['units']} days until canceled" if p["kind"] == "membership" else "one time"
    if not auth.current(request) or not tenancy.is_client():
        response = _page("Choose your workspace",
                         f"<p><strong>{html.escape(p['title'])}</strong><br>USD ${p['cents'] / 100:,.2f} {terms}</p>"
                         "<p>Sign in or create an account to review your order. You’ll confirm the plan before paying.</p>"
                         "<p><a class='btn' href='/#/signin'>Sign in</a></p><p><a href='/#/signup'>Create an account</a></p>")
        if item in MEMBERSHIPS:
            # Informational only. No account, return URL or order ID crosses the sign-in boundary.
            response.set_cookie(PLAN_HINT, item, max_age=1200, path="/membership",
                                secure=True, httponly=True, samesite="lax")
        return response
    name = html.escape(tenancy.current().get("name") or "your workspace")
    hosts = json.dumps(sorted(HOSTS.get(mode(), ())))
    policy = f"const allowed = {hosts};"
    summary = (f"<p>For {name}</p><p>USD ${p['cents'] / 100:,.2f} {terms}</p>"
               "<p>Commas processes your payment. <a href='/terms'>Terms</a> · <a href='/refunds'>Refunds</a></p>"
               + _button("checkout", item, "Continue to Commas"))
    if embed_enabled():
        return _page(html.escape(p["title"]), summary + "<div id='embed' hidden></div>"
                     "<p><a id='hosted' hidden>Pay on the Commas page instead</a></p>", policy + _EMBED_SCRIPT, embedded=True)
    return _page(html.escape(p["title"]), summary, policy + _SCRIPT)



@router.get("/checkout/commas/return", include_in_schema=False)
def result_page(request: Request, order: str):
    if not auth.current(request) or not tenancy.is_client():
        return _page("Sign in to check your order", "<p><a class='btn' href='/#/signin'>Sign in</a></p>")
    return _page("Check your payment", _button("status", order, "Check again") + "<a href='/#/credits'>Open workspace</a>", _SCRIPT)
