"""Explicit platform checks from the billing screen. No client accounts or paid submissions."""

from contextlib import closing
import os
import re
import time

from fastapi import HTTPException

from . import db, deploy_checks, tenancy

KINDS = ("checkout", "delivery", "crm", "usage", "image", "video", "sound")
TTL = 900
SAFE = deploy_checks._RESULT | {
    "wrong_origin",
    "wrong_environment",
    "provider_not_selected",
    "signing_unavailable",
    "checkout_paused",
    "no_subscription",
    "body_unverified",
    "unconfirmed",
    "signed_test_verified",
    "sandbox_unbound",
    "sandbox_not_selected",
    "running",
    "timed_out",
}


def require_owner(user):
    if (
        tenancy.is_client()
        or db.is_demo_db()
        or db.path() != db.DB
        or user.get("role") != "owner"
        or user.get("demo", True)
    ):
        raise HTTPException(403, "Only the platform owner can check these services.")


def _payments(delivery):
    from . import commas_billing as billing, whop_billing

    if whop_billing.provider() != "commas":
        return "provider_not_selected"
    if billing.mode() != "production":
        return "wrong_environment"
    if billing.origin() != "https://mbangai.com":
        return "wrong_origin"
    if not billing._env("COMMAS_API_KEY"):
        return "missing_key"
    if not billing._signer().get("secret"):
        return "signing_unavailable"
    if delivery:
        # verify_delivery re-reads registration, destination, event coverage and bound ID.
        return billing.verify_delivery()
    status = billing.connection_check()
    if not status.get("ok"):
        return status.get("state")
    return "registered" if billing.view()["open"] else "checkout_paused"


def _crm():
    """Use a single bound token/location pair. Never borrow a credential for a second location."""
    from . import connections, test_accounts

    if not test_accounts.in_scope() or tenancy.is_client():
        return "scope_mismatch"
    allowed = test_accounts.ghl_allowed()
    selected = (
        os.getenv("OPERATOR_TEST_GHL_PREFERRED_LOCATION_ID", "").strip()
        or test_accounts.ghl_location()
    )
    if selected not in allowed or not re.fullmatch("[a-zA-Z0-9_-]{1,128}", selected):
        return "sandbox_not_selected"
    if connections.has("ghl"):
        grant = connections.get("ghl")
        if grant.get("location_id") == selected and grant.get("private_token"):
            return deploy_checks.verify_location(grant["private_token"], selected)
    token = os.getenv("OPERATOR_TEST_GHL_PRIVATE_INTEGRATION_TOKEN", "").strip()
    if token and test_accounts.ghl_location() == selected:
        return deploy_checks.verify_location(token, selected)
    if os.getenv("GHL_LOCATION_ID", "").strip() == selected:
        token = os.getenv("GHL_PRIVATE_INTEGRATION_TOKEN", "").strip()
        if token:
            return deploy_checks.verify_location(token, selected)
    return "sandbox_unbound"


def _run(kind):
    if kind in ("checkout", "delivery"):
        return _payments(kind == "delivery")
    if kind == "crm":
        return _crm()
    if kind == "sound":
        from . import higgsfield

        return higgsfield.quote_check("ugc")
    target = {
        "usage": "higgsfield",
        "image": "higgsfield_image",
        "video": "higgsfield_video",
    }[kind]
    return deploy_checks._check(deploy_checks._platform, target)


def _init(c):
    c.execute("""CREATE TABLE IF NOT EXISTS owner_service_checks (
        kind TEXT PRIMARY KEY, revision TEXT NOT NULL, started REAL NOT NULL,
        finished REAL, result TEXT NOT NULL)""")


def _safe(value):
    return value if isinstance(value, str) and value in SAFE else "unverified"


def _release():
    return os.environ.get("RENDER_GIT_COMMIT", "local")


def _retry_at(kind, started, finished):
    # A timestamp rounded down to a whole second re-enabled the button before
    # the server could accept it. Both sides now use the same exact deadline.
    if finished is None:
        return started + 90
    return finished + (60 if kind == "delivery" else 10)


def results(user):
    require_owner(user)
    now = time.time()
    with closing(db.conn()) as c, c:
        _init(c)
        rows = c.execute(
            "SELECT kind,started,finished,result FROM owner_service_checks WHERE revision=?",
            (_release(),),
        ).fetchall()
    out = {}
    for kind, started, finished, result in rows:
        if kind not in KINDS:
            continue
        if finished is None and now - started >= 90:
            result = "timed_out"
        stamp = finished or started
        out[kind] = {
            "state": _safe(result),
            "at": int(stamp),
            "retry_at": _retry_at(kind, started, finished),
            "stale": now - stamp > TTL,
        }
    return out


def run(user, payload):
    require_owner(user)
    kind = payload.get("check")
    if kind not in KINDS or set(payload) != (
        {"check", "confirm"} if kind == "delivery" else {"check"}
    ):
        raise HTTPException(422, "Select one available check.")
    if kind == "delivery" and payload.get("confirm") is not True:
        raise HTTPException(422, "Confirm the signed test first.")
    started = time.time()
    revision = _release()
    with closing(db.conn()) as c, c:
        c.execute("BEGIN IMMEDIATE")
        _init(c)
        row = c.execute(
            "SELECT started,finished FROM owner_service_checks WHERE kind=?", (kind,)
        ).fetchone()
        if row and started < _retry_at(kind, *row):
            raise HTTPException(
                429, "A check already started. Refresh the results in a minute."
            )
        c.execute(
            "INSERT OR REPLACE INTO owner_service_checks VALUES(?,?,?,NULL,'running')",
            (kind, revision, started),
        )
    # Do not hold an operation lock across network IO. Never return provider bodies or exception text.
    try:
        result = _safe(_run(kind))
    except Exception:
        result = "check_failed"
    with closing(db.conn()) as c, c:
        c.execute(
            """UPDATE owner_service_checks SET result=?,finished=?
                       WHERE kind=? AND revision=? AND started=?""",
            (result, time.time(), kind, revision, started),
        )
    return results(user)
