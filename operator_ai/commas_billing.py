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
PAYMENTS = {"payment.succeeded", "subscription.created", "subscription.renewed", "subscription.recovered"}

REQUIRED_EVENTS = PAYMENTS | {"subscription.canceled", "subscription.completed", "refund.created",
                              "dispute.created", "dispute.updated", "subscription.past_due"}
# Embedded Checkout SDK: https://apidocs.fan/#sdk-overview
EMBED_SDK = "https://cdn.embedded.fanbasis.io/embed/index.js"
EMBED_FRAMES = {"sandbox": "https://embedded-checkout.sandbox.commas.net", "production": "https://embedded.fanbasis.io"}


# Free trial on the monthly membership. Contract: https://commasdocs.com/#create-checkout (subscription.free_trial_days)
# and the "Free trial handling" note under subscription.created (subscription.is_free_trial).
TRIAL_GRACE = 6 * 3600  # room after the last trial day for the provider's first charge to be reported
TRIAL_REPEAT = ("A free trial has already been used with this payment account, so this one was not started "
                "and nothing was charged. You can join from the membership page.")


def trial_days():
    """OPERATOR_COMMAS_TRIAL_DAYS: whole days free before the first monthly charge. Unset, 0 or anything else means no trial."""
    raw = os.getenv("OPERATOR_COMMAS_TRIAL_DAYS", "").strip()
    return int(raw) if re.fullmatch("[0-9]{1,2}", raw) and 1 <= int(raw) <= 30 else 0


def public_offer():
    from . import whop_billing
    days = trial_days() if whop_billing.provider() == "commas" else 0
    return {"trial_days":days, "trial_line":trial_line(days)}


def trial_allowance():
    """OPERATOR_COMMAS_TRIAL_CREDITS: the credit allowance of a workspace on trial. 3,000 unless set."""
    raw = os.getenv("OPERATOR_COMMAS_TRIAL_CREDITS", "").strip()
    return int(raw) if re.fullmatch("[0-9]{1,6}", raw) else 3000


def trial_line(days=None):
    """'7 days free, then $297/month. Cancel anytime.' Empty while the setting is off."""
    days = trial_days() if days is None else days
    m = price_book.MEMBERSHIP
    return f"{days} days free, then {m['symbol']}{m['monthly']:,}/month. Cancel anytime." if days else ""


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
            UNIQUE(env,item), UNIQUE(env,paid))""")
        # One row per checkout that was opened with a free trial. started is set by the signed trial event.
        c.execute("""CREATE TABLE IF NOT EXISTS commas_trials(
            ref TEXT PRIMARY KEY, tenant TEXT NOT NULL, env TEXT NOT NULL, days INTEGER NOT NULL,
            credits INTEGER NOT NULL, created REAL NOT NULL, started REAL DEFAULT 0, until REAL DEFAULT 0,
            ended REAL DEFAULT 0, why TEXT, subscription TEXT, buyer TEXT, email TEXT, converted REAL DEFAULT 0)""")
        c.execute("CREATE INDEX IF NOT EXISTS commas_trial_tenant ON commas_trials(tenant,env,started)")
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


def session_body(p, ref, trial=0):
    member = p["kind"] == "membership"
    body = {"type": "subscription" if member else "onetime_non_reusable",
            "product": {"title": p["title"]}, "amount_cents": p["cents"],
            "metadata": {"mbang_order": ref}, "success_url": origin() + "/checkout/commas/return?order=" + ref}
    if member:
        body["subscription"] = {"frequency_days": p["units"]}
        if trial:
            body["subscription"]["free_trial_days"] = trial
    return body


def _trial_offer(c, tid, sku):
    """Days of free trial this workspace may open now. One trial per workspace, and never after a paid membership."""
    days = trial_days()
    if not days or sku != "monthly":
        return 0
    if c.execute("SELECT 1 FROM commas_trials WHERE tenant=? AND env=? AND (started>0 OR why='repeat') LIMIT 1",
                 (tid, mode())).fetchone():
        return 0
    if c.execute("SELECT 1 FROM commas_orders WHERE tenant=? AND env=? AND kind='membership' AND paid IS NOT NULL LIMIT 1",
                 (tid, mode())).fetchone():
        return 0
    return days


def trial_offer(tid, sku="monthly"):
    """What the pages show. start() decides again inside its own transaction."""
    if not trial_days() or sku != "monthly":
        return 0
    try:
        with _store() as c:
            return _trial_offer(c, tid, sku)
    except Exception:
        return 0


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
    with _store() as c:
        # Two tabs or a repeated tap must not issue two concurrent checkout requests.
        old = c.execute("""SELECT * FROM commas_orders WHERE tenant=? AND env=? AND
            (sku=? OR (kind='membership' AND ?)) AND paid IS NULL AND created>? ORDER BY created DESC LIMIT 1""",
                        (tid, mode(), sku, member, now - 900)).fetchone()
        if old and old["sku"] != sku:
            raise HTTPException(409, "Another membership checkout was started recently. Finish it or wait 15 minutes before switching plans.")
        if old and not old["item"] and now - old["created"] < 30:
            raise HTTPException(409, "Checkout is already being prepared. Please wait a moment.")
        offer = _trial_offer(c, tid, sku)
        opened = old and c.execute("SELECT days FROM commas_trials WHERE ref=?", (old["ref"],)).fetchone()
        # A link opened with a trial is only reused while this workspace may still start that trial, and the reverse.
        if (old and old["link"] and old["sku"] == sku and all(old[k] == p[k] for k in ("kind", "cents", "units"))
                and (opened["days"] if opened else 0) == offer):
            if not _valid_link(old["link"], old["item"]):
                raise HTTPException(502, "Please contact billing support.")
            return {"checkout_url": old["link"]}
        c.execute("""INSERT INTO commas_orders(ref,tenant,env,sku,kind,units,cents,created)
                     VALUES(?,?,?,?,?,?,?,?)""", (ref, tid, mode(), sku, p["kind"], p["units"], p["cents"], now))
        if offer:
            c.execute("INSERT INTO commas_trials(ref,tenant,env,days,credits,created) VALUES(?,?,?,?,?,?)",
                      (ref, tid, mode(), offer, trial_allowance(), now))
    body = session_body(p, ref, offer)
    if not connection_check()["ok"]:
        with _store() as c:
            if c.execute("DELETE FROM commas_orders WHERE ref=? AND item IS NULL", (ref,)).rowcount:
                c.execute("DELETE FROM commas_trials WHERE ref=?", (ref,))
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


_TRIAL_DEAD = ("cancelled", "canceled", "past_due", "completed", "expired")


def _buyer(who):
    """The provider's buyer ID and a digest of the buyer's email. Neither names a card: Commas events carry no card identity."""
    who = who if isinstance(who, dict) else {}
    mail = who.get("email")
    mail = mail.strip().lower() if isinstance(mail, str) else ""
    return str(who.get("id") or ""), hashlib.sha256(mail.encode()).hexdigest() if mail else ""


def _trial_begin(c, row, trial, started, subid, buyer):
    """Start the trial once. A workspace or a Commas buyer that already had one is refused."""
    if trial["started"]:
        return "duplicate"
    if trial["ended"]:
        return "review"
    bid, mail = buyer
    used = c.execute("""SELECT 1 FROM commas_trials WHERE env=? AND ref<>? AND started>0 AND
                        (tenant=? OR (?<>'' AND buyer=?) OR (?<>'' AND email=?)) LIMIT 1""",
                     (row["env"], row["ref"], row["tenant"], bid, bid, mail, mail)).fetchone()
    if used:
        c.execute("UPDATE commas_trials SET ended=?,why='repeat',subscription=?,buyer=?,email=? WHERE ref=?",
                  (started, subid, bid, mail, row["ref"]))
        return "trial_refused"
    c.execute("UPDATE commas_trials SET started=?,until=?,subscription=?,buyer=?,email=? WHERE ref=?",
              (started, started + trial["days"] * 86400, subid, bid, mail, row["ref"]))
    return "trial"


def _trial_flag(value):
    """Normalize Commas flags without treating arbitrary truthy values as trials."""
    if value is None or type(value) is bool:
        return bool(value)
    if type(value) in (int, str) and value in (0, 1, "0", "1"):
        return value in (1, "1")
    return None  # Unknown encoding requires review, even for an otherwise valid payment.


def _trial_start(c, row, data, sub, subid, occurred):
    """Card on file and nothing charged yet: subscription.created with subscription.is_free_trial true."""
    trial = c.execute("SELECT * FROM commas_trials WHERE ref=?", (row["ref"],)).fetchone()
    if (not trial or row["kind"] != "membership" or row["sku"] != "monthly" or not subid or row["paid"] or row["closed"]
            or str(sub.get("status") or "").lower() in _TRIAL_DEAD or data.get("quantity", 1) != 1
            or data.get("currency") not in (None, "USD") or ("payment_method" in data and not data["payment_method"])
            or occurred < row["created"] - 300 or occurred > time.time() + 300):
        return "review"
    result = _trial_begin(c, row, trial, occurred, subid, _buyer(data.get("buyer")))
    if result in ("trial", "trial_refused"):
        c.execute("UPDATE commas_orders SET subscription=? WHERE ref=?", (subid, row["ref"]))
    return result


def _trial_end(c, row, occurred, why):
    """A trial that stops before its first payment ends at once. A paid order keeps its paid period."""
    if row["paid"]:
        return False
    return bool(c.execute("UPDATE commas_trials SET ended=?,why=? WHERE ref=? AND started>0 AND ended=0",
                          (occurred, why, row["ref"])).rowcount)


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
        return "trial_ended" if _trial_end(c, row, occurred, kind.split(".")[1]) else "closed"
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
        # The first charge after a trial failed. Access returns when a later charge succeeds.
        return "trial_ended" if _trial_end(c, row, occurred, "charge failed") else "past_due"
    if kind == "subscription.recovered" and not payment:
        # The recovery notice alone has no currency or charge ID. Recheck
        # the merchant's ledger, just as we would for a lost delivery.
        return "reconcile"
    if kind not in PAYMENTS:
        return "review"
    trial_flag = _trial_flag(sub.get("is_free_trial"))
    if kind == "subscription.created" and trial_flag is True:
        return _trial_start(c, row, data, sub, subid, occurred)
    opened = c.execute("SELECT days,started FROM commas_trials WHERE ref=?", (ref,)).fetchone()
    if opened and occurred < (opened["started"] or row["created"]) + (opened["days"] - 1) * 86400:
        # No charge is due while the trial runs. The provider ledger settles a genuine early charge.
        return "review"
    if (not payment or data.get("status") != "succeeded" or data.get("currency") != "USD"
            or not _amount_ok(data.get("amount"), row["cents"]) or data.get("quantity", 1) != 1
            or trial_flag is not False or occurred < row["created"] - 300 or occurred > time.time() + 300):
        return "review"
    if c.execute("SELECT 1 FROM commas_events WHERE payment=? AND result='paid'", (payment,)).fetchone():
        return "duplicate"
    if row["kind"] == "membership":
        if not subid or sub.get("status") != "active" or (row["closed"] and occurred > row["closed"]):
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
    if result in ("paid", "duplicate", "closed"):
        apply(row["ref"])
    elif result == "refunded":
        revoke(row["ref"])
    elif result in ("trial", "trial_ended"):
        sync(row["tenant"])
    elif result == "trial_refused":
        _later(_cancel_refused, row["ref"])
    return result


def _later(work, *args):
    """Provider calls that follow an event run after the acknowledgement. Tests run them in line."""
    if os.getenv("PYTEST_CURRENT_TEST"):
        return work(*args)
    import threading
    threading.Thread(target=work, args=args, name="commas-followup", daemon=True).start()


def _cancel_refused(ref):
    """A refused repeat trial must not turn into a charge: stop that subscription before its first payment."""
    tenant = "order"
    try:
        with db.use(db.DB):
            order = db.q("SELECT item,tenant FROM commas_orders WHERE ref=?", (ref,), one=True)
        tenant = order["tenant"]
        path = "checkout-sessions/" + order["item"] + "/subscriptions"
        subs = _api("GET", path).get("subscriptions") or []
        if len(subs) != 1 or type(subs[0].get("id")) is not int:
            raise ValueError("subscription")
        _api("DELETE", f"{path}/{subs[0]['id']}")
        db.audit("commas", "commas_trial_refused", tenant, "repeat trial refused, subscription canceled")
    except Exception as exc:
        db.audit("commas", "commas_trial_refused", tenant, "repeat trial refused, cancel needs review: " + type(exc).__name__)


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
        return db.q("""SELECT sku, paid_until AS expires, closed FROM commas_orders
                       WHERE tenant=? AND env=? AND kind='membership' AND paid IS NOT NULL
                       ORDER BY (paid_until>?) DESC, created DESC, paid_until DESC, rowid DESC LIMIT 1""",
                    (tid, mode(), time.time()), one=True)


def _trial_state(tid):
    """This workspace's latest started trial whose order has no payment yet."""
    with db.use(db.DB):
        if not db.q("SELECT 1 FROM sqlite_master WHERE type='table' AND name='commas_trials'", one=True):
            return None
        return db.q("""SELECT t.ref,t.days,t.credits,t.started,t.until,t.ended,t.why FROM commas_trials t
                       JOIN commas_orders o ON o.ref=t.ref
                       WHERE t.tenant=? AND t.env=? AND t.started>0 AND o.paid IS NULL
                       ORDER BY t.started DESC LIMIT 1""", (tid, mode()), one=True)


def trial(tid):
    """The free trial this workspace is on now, or None. until is the last trial day; the first charge follows it."""
    row = _trial_state(tid)
    return row if row and not row["ended"] and row["until"] + TRIAL_GRACE > time.time() else None


_TRIAL_CREDITS = {}


def _trial_forget(tid):
    _TRIAL_CREDITS.pop((str(db.DB), mode(), tid), None)


def trial_credits(tid):
    """The monthly allowance while this workspace is on trial, else None. credits.config() asks on every wallet read."""
    if mode() not in BASES:
        return None
    key, now = (str(db.DB), mode(), tid), time.time()
    hit = _TRIAL_CREDITS.get(key)
    if hit and hit[0] > now:
        return hit[1]
    row = _trial_state(tid)
    # An hour past the grace covers the gap before the next sync() moves a lapsed trial back to Free.
    value = int(row["credits"]) if row and not row["ended"] and row["until"] + TRIAL_GRACE + 3600 > now else None
    if value is not None:
        paid = _access(tid)
        if paid and paid["expires"] > now:
            value = None
    if len(_TRIAL_CREDITS) > 20000:
        _TRIAL_CREDITS.clear()
    _TRIAL_CREDITS[key] = (now + 10, value)
    return value


def active(tid):
    row = _access(tid)
    return bool(row and row["expires"] > time.time()) or bool(trial(tid))


def sync(tid):
    """A missed cancellation cannot leave an indefinite paid plan. Honor other providers and owner grants."""
    from .membership_access import set_membership
    row = _access(tid)
    lapsed = None
    if not (row and row["expires"] > time.time()):
        lapsed = _trial_state(tid)
        if lapsed:
            _trial_forget(tid)
        if lapsed and not lapsed["ended"] and lapsed["until"] + TRIAL_GRACE > time.time():
            set_membership(tid, True, "free trial", source="commas", period=("m", None))
            return {"sku": "monthly", "expires": lapsed["until"], "closed": 0, "trial": True}
        if lapsed and not row:
            set_membership(tid, False, "trial ended", source="commas")
    if row:
        current = row["expires"] > time.time()
        period = ("y", row["expires"]) if current and row["sku"] == "yearly" else ("m", None)
        set_membership(tid, current, "paid period", source="commas", period=period)
        if current:
            return row


def apply(ref):
    with db.use(db.DB):
        row = db.q("SELECT * FROM commas_orders WHERE ref=?", (ref,), one=True)
    if not row or not row["paid"] or row["applied"]:
        return
    if row["kind"] == "membership":
        sync(row["tenant"])
        _trial_convert(row)
    elif row["kind"] == "credits":
        _credit(row)
    else:
        _video(row)
    # A crash before this marker is safe. The grant itself has a durable, unique reference.
    with db.use(db.DB):
        db.x("UPDATE commas_orders SET applied=1 WHERE ref=? AND paid_until=?", (ref, row["paid_until"]))


def _trial_convert(row):
    """First real charge on an order that began as a trial: the wallet moves from the trial allowance to the normal one."""
    from . import credits
    with db.use(db.DB):
        if not db.q("SELECT 1 FROM sqlite_master WHERE type='table' AND name='commas_trials'", one=True):
            return
        began = db.q("SELECT started,converted FROM commas_trials WHERE ref=?", (row["ref"],), one=True)
    if not began or not began["started"] or began["converted"]:
        return
    _trial_forget(row["tenant"])
    with tenancy.use(row["tenant"]):
        wallet = credits._wallet() or {}
        full = float(credits.config()["plans"]["membership"]["monthly_credits"])
        if wallet.get("plan") == "membership" and float(wallet.get("allowance") or 0) < full:
            # The same plan grant a paid checkout makes: the difference is added and this cycle's usage carries over.
            credits.set_plan("membership", by="commas (trial converted)", expected_plan="membership")
    with db.use(db.DB):
        db.x("UPDATE commas_trials SET converted=? WHERE ref=?", (time.time(), row["ref"]))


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
        opened = c.execute("SELECT * FROM commas_trials WHERE ref=?", (ref,)).fetchone()
        if opened and opened["why"] == "repeat" and not order["paid"]:
            raise HTTPException(409, TRIAL_REPEAT)
        # A running trial is a fulfilled order. There is no charge to look up before its last day.
        trialing = bool(opened and opened["started"] and not opened["ended"] and not order["paid"]
                        and time.time() < opened["until"])
        lookup = not trialing and (not order["paid"] or (order["kind"] == "membership" and order["paid_until"] <= time.time()))
        if lookup and time.time() - order["last_check"] < 12:
            return {"confirmed": False}
        c.execute("UPDATE commas_orders SET last_check=? WHERE ref=?", (time.time(), ref))
    if trialing:
        sync(tid)
        return {"confirmed": active(tid)}
    if lookup:
        path = "checkout-sessions/" + order["item"]
        transactions = _api("GET", path + "/transactions", params={"per_page": 100})
        rows = transactions.get("transactions") or []
        if opened and not opened["started"] and not opened["ended"] and not order["paid"]:
            if not rows:
                return _trial_recover(tid, order, path)
            # A zero-dollar card verification is not a sale. Require independent subscription proof.
            if len(rows) == 1 and _amount_ok(rows[0].get("amount"), 0):
                verification = rows[0]
                if (verification.get("refunds") or verification.get("currency", "USD") != "USD"
                        or verification.get("status", "succeeded") not in ("success", "succeeded")
                        or (verification.get("product") or {}).get("id", order["item"]) != order["item"]):
                    return {"confirmed": False}
                return _trial_recover(tid, order, path, buyer_id=(verification.get("fan") or {}).get("id"))
        # Ambiguous, reversed or multi-buyer payments require support review.
        if not rows or len(rows) != 1 and order["kind"] != "membership":
            return {"confirmed": False}
        if len(rows) > 1:
            buyers = {(r.get("fan") or {}).get("id") for r in rows}
            if len(buyers) != 1 or not all(buyers):
                return {"confirmed": False}
        sale = max(rows, key=lambda x: _time(x.get("transaction_date") or x.get("paid_at")))
        when = _time(sale.get("transaction_date") or sale.get("paid_at"))
        if (not sale.get("id") or sale.get("refunds") != [] or not _amount_ok(sale.get("amount"), order["cents"])
                or (sale.get("product") or {}).get("id") != order["item"]
                or sale.get("currency", "USD") != "USD" or sale.get("status", "succeeded") not in ("success", "succeeded")
                or not order["created"] - 300 <= when <= time.time() + 300):
            return {"confirmed": False}
        end = 0
        if order["kind"] == "membership":
            subs = _api("GET", path + "/subscriptions").get("subscriptions") or []
            if len(subs) != 1 or subs[0].get("subscription_status") != "active":
                return {"confirmed": False}
            if subs[0].get("user_id") and subs[0]["user_id"] != (sale.get("fan") or {}).get("id"):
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
            c.execute("""UPDATE commas_orders SET paid=coalesce(paid,?),paid_until=max(paid_until,?),applied=0
                      WHERE ref=? AND (paid IS NULL OR paid_until<?)""",
                      (transaction, end, ref, end))
    if order["kind"] == "membership" and order["applied"] and not lookup:
        sync(tid)  # repair a pre-upgrade wallet on a previously confirmed return
    else:
        apply(ref)
    with db.use(db.DB):
        result = db.q("SELECT applied,kind,paid_until FROM commas_orders WHERE ref=?", (ref,), one=True)
    return {"confirmed": bool(result["applied"] and (result["kind"] != "membership" or result["paid_until"] > time.time()))}


def _trial_recover(tid, order, path, *, buyer_id=None):
    """The trial event was lost (delivery is at-most-once). Start the trial from the provider's own subscription list.

    Only a single active subscription, created for this checkout, with its first renewal due when the trial ends, counts.
    """
    subs = _api("GET", path + "/subscriptions").get("subscriptions") or []
    if len(subs) != 1 or subs[0].get("subscription_status") != "active":
        return {"confirmed": False}
    if buyer_id and buyer_id != subs[0].get("user_id"):
        return {"confirmed": False}
    began, first = _time(subs[0].get("created_at")), _time(subs[0].get("next_renewal_date"))
    with _store() as c:
        opened = c.execute("SELECT * FROM commas_trials WHERE ref=?", (order["ref"],)).fetchone()
        row = c.execute("SELECT * FROM commas_orders WHERE ref=?", (order["ref"],)).fetchone()
        if (not opened or row["paid"] or row["closed"] or not order["created"] - 300 <= began <= time.time() + 300
                or not began + (opened["days"] - 1) * 86400 <= first <= began + (opened["days"] + 1) * 86400
                or first <= time.time()):
            return {"confirmed": False}
        if c.execute("SELECT 1 FROM commas_events WHERE ref=? AND kind IN ('refund.created','dispute.created','dispute.updated')",
                     (order["ref"],)).fetchone():
            return {"confirmed": False}
        result = _trial_begin(c, row, opened, began, "", _buyer({"id": subs[0].get("user_id"), "email": subs[0].get("email")}))
    if result == "trial_refused":
        _later(_cancel_refused, order["ref"])
        raise HTTPException(409, TRIAL_REPEAT)
    sync(tid)
    return {"confirmed": result in ("trial", "duplicate") and active(tid)}


def recover_pending(now=None):
    """Repair interrupted fulfilment or a lost at-most-once delivery. Only read existing orders."""
    from . import shutdown
    if not configured():
        return 0
    now = now or time.time()
    with _store() as c:
        rows = c.execute("""SELECT tenant,ref FROM commas_orders o
            WHERE env=? AND item IS NOT NULL AND last_check<? AND
             ((paid IS NULL AND created>? AND created<?
               AND NOT EXISTS (SELECT 1 FROM commas_trials t WHERE t.ref=o.ref AND t.why='repeat'))
              OR (paid IS NOT NULL AND applied=0)
              OR (kind='membership' AND closed=0 AND paid_until BETWEEN ? AND ?)
              OR (paid IS NULL AND closed=0 AND EXISTS (SELECT 1 FROM commas_trials t WHERE t.ref=o.ref
                  AND t.started>0 AND t.ended=0 AND t.until BETWEEN ? AND ?)))
             AND NOT EXISTS (SELECT 1 FROM commas_events e WHERE e.ref=o.ref
                  AND e.kind IN ('refund.created','dispute.created','dispute.updated'))
            ORDER BY last_check, created LIMIT 12""",
            (mode(),now-150,now-86400,now-60,now-2*86400,now,now-2*86400,now)).fetchall()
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
    terms = f"every {p['units']} days until canceled" if p["kind"] == "membership" else "one time"
    name = html.escape(tenancy.current().get("name") or "your workspace")
    free = trial_offer(tenancy.current()["id"], item)
    summary = (f"<p>For {name}</p><p>USD ${p['cents'] / 100:,.2f} {terms}</p>"
               + (f"<p id='trial'>{html.escape(trial_line(free))} Your card is needed to start and is not charged today.</p>"
                  if free else "") +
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
