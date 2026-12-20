"""CLAUDE_WIRING_TEST_ACCOUNTS_2026-11-23 section 3: the sandbox test accounts Autopilot may operate on, read from env names that are
already on the Render service (non-secret public ids; never put the values in the repo).

    OPERATOR_TEST_META_AD_ACCOUNT               Meta sandbox ad account (act_...)
    OPERATOR_TEST_META_PAGE_ID                  Meta test Page
    OPERATOR_META_APP_ID                        Meta app id (canonical; alias META_APP_ID via oauth_connect.env)
    OPERATOR_TEST_GOOGLE_ADS_LOGIN_CUSTOMER_ID  Google Ads manager (login-customer) id, sent as digits only
    OPERATOR_TEST_GHL_LOCATION_ID               the ONLY GoHighLevel location the owner / test workspace may operate on
    OPERATOR_TEST_GHL_APP_ID                    GoHighLevel marketplace app id (private draft); never the OAuth client id

Scope: the owner workspace (no client tenant bound) and a workspace the box marked `use_test_accounts` (box-only setting). A member's own
workspace keeps its own accounts. Two production accounts are permanently blocked for writes everywhere: Ramsey Ads (Meta
act_2947906705578457, ad_policy.READ_ONLY_ACCOUNTS) and, in the sandbox scope, every GoHighLevel location that is not the sandbox one
(this is what keeps the real Alderstone Systems sub-account out of reach). A missing name is a plain BLOCKED/setup state, never an
exception and never a fallback to a production account."""
import os

META_AD_ACCOUNT = "OPERATOR_TEST_META_AD_ACCOUNT"
META_PAGE = "OPERATOR_TEST_META_PAGE_ID"
META_APP = "OPERATOR_META_APP_ID"
GADS_LOGIN = "OPERATOR_TEST_GOOGLE_ADS_LOGIN_CUSTOMER_ID"
GHL_LOCATION = "OPERATOR_TEST_GHL_LOCATION_ID"
GHL_APP = "OPERATOR_TEST_GHL_APP_ID"
GHL_ALLOWLIST = "OPERATOR_TEST_GHL_LOCATION_ALLOWLIST"   # S1: optional extra sandbox locations, comma-separated (never a production one)
# S1: production GoHighLevel locations that the owner / test workspace can never reach, whatever the env says (Alderstone Systems).
GHL_NEVER = frozenset({"c50h278bZfa5sMg0Lo58"})
SANDBOX_ONLY_MSG = "This workspace may only connect the MBang AI Sandbox location."
NAMES = (META_AD_ACCOUNT, META_PAGE, META_APP, GADS_LOGIN, GHL_LOCATION, GHL_APP)
SCOPE_FLAG = "use_test_accounts"   # box-only (settings.BOX_ONLY): a tenant the box marked as a test workspace


def _env(name):
    if name == META_APP:
        try:
            from .oauth_connect import env
            return env(META_APP)
        except Exception: pass
    return (os.environ.get(name) or "").strip()


def _protected():
    from .ad_policy import READ_ONLY_ACCOUNTS
    return READ_ONLY_ACCOUNTS


def act(x):
    """'act_123' for '123' / 'act_123' / ' act_123 '; '' when there are no digits."""
    d = "".join(ch for ch in str(x or "") if ch.isdigit())
    return f"act_{d}" if d else ""


def digits(x): return "".join(ch for ch in str(x or "") if ch.isdigit())


def is_protected_meta(account):
    a = act(account)
    return bool(a) and (a in _protected() or a[4:] in _protected())


def in_scope():
    """True in the owner workspace or a workspace the box marked as a test workspace."""
    try:
        from . import tenancy, settings
        if not tenancy.is_client(): return True
        return settings.get(SCOPE_FLAG, False) is True
    except Exception:
        # Unknown tenant classification must never turn off sandbox checks.
        return True


def meta_ad_account():
    a = act(_env(META_AD_ACCOUNT))
    return "" if not a or is_protected_meta(a) else a   # the sandbox can never be Ramsey Ads, whatever the env says


def meta_page(): return digits(_env(META_PAGE))
def google_login_customer_id(): return digits(_env(GADS_LOGIN))
def ghl_location(): return _env(GHL_LOCATION)
def ghl_allowed():
    """The GoHighLevel locations the owner / test workspace may operate on: the sandbox one plus the optional allowlist, minus every
    production location in GHL_NEVER (even if someone put one in the env). Empty when nothing is set: the guard then fails closed."""
    ids = {ghl_location()} | {x.strip() for x in _env(GHL_ALLOWLIST).split(",")}
    allowed = {x for x in ids if x and x not in GHL_NEVER}
    # One primary sandbox and one secondary sandbox. Refuse ambiguous lists.
    return allowed if len(allowed) <= 2 else set()
def ghl_app_id(): return _env(GHL_APP)


def config():
    """Which names are set (values are public ids, shown only as present / missing here). Never raises."""
    vals = {META_AD_ACCOUNT: meta_ad_account(), META_PAGE: meta_page(), META_APP: digits(_env(META_APP)), GADS_LOGIN: google_login_customer_id(),
            GHL_LOCATION: ghl_location(), GHL_APP: ghl_app_id()}
    missing = [k for k, v in vals.items() if not v]
    bad = [META_AD_ACCOUNT] if act(_env(META_AD_ACCOUNT)) and not meta_ad_account() else []
    return {"names": list(NAMES), "present": [k for k in NAMES if vals[k]], "missing": missing, "invalid": bad,
            "status": "ready" if not missing else "BLOCKED",
            "reason": "" if not missing else "Sandbox test accounts aren't fully set on the server: " + ", ".join(missing) + " missing."}


# ---------------------------------------------------------------- guards
class Blocked(Exception):
    def __init__(self, msg, kind="sandbox"):
        super().__init__(msg); self.kind = kind


PROTECTED_META_MSG = "That ad account is read-only (Ramsey Ads): nothing is written to it, queued for it or defaulted to it."


def meta_write_ok(account=None, path=""):
    """None when a Meta write may go ahead as far as the protected-account rule is concerned, else the plain reason."""
    s = f"{account or ''} {path or ''}"
    if any(p.replace("act_", "") in s for p in _protected()): return PROTECTED_META_MSG
    return None


def ghl_location_reason(location_id):
    """None when this GoHighLevel location may be operated on here; else why not. Outside the sandbox scope a member's own location is
    theirs. In the owner / test workspace only OPERATOR_TEST_GHL_LOCATION_ID is allowed (fail closed when it isn't set)."""
    if not in_scope(): return None
    ok = ghl_allowed()
    if not ok: return f"GoHighLevel is limited to the sandbox location in this workspace, and {GHL_LOCATION} isn't set on the server."
    if str(location_id or "").strip() not in ok:
        return "This workspace may only operate on the GoHighLevel sandbox location (MBang AI Sandbox). That location is blocked."
    return None


def check_ghl(location_id):
    r = ghl_location_reason(location_id)
    if r: raise Blocked(r, "ghl_location")


def propose_block(aid, conn, mode, op, payload):
    """exec_hub.propose: None, or why this action is refused BEFORE it is queued (so it never becomes an executable write).
    * GoHighLevel, live: the owner / test workspace may only touch the sandbox location (reads too: Alderstone is never listed or synced).
    * Ad areas: any write (anything that isn't a read / report / draft / proposal) aimed at Ramsey Ads, named in the payload or as the
      connection's selected account, in any mode."""
    try:
        from . import connections
        if aid == "ghl_full" and mode == "live":
            return ghl_location_reason(connections.get(conn or "ghl", "location_id"))
        from .ad_policy import _OPS, _n, NON_WRITE
        opcls = next((c for c, rx in _OPS if rx.search(_n(op))), None)
        if opcls in NON_WRITE: return None
        acct = str((payload or {}).get("account") or (payload or {}).get("ad_account_id") or "")
        if not acct and conn:
            try: acct = connections.get(conn, "ad_account_id") or ""
            except Exception: acct = ""
        if is_protected_meta(acct) or meta_write_ok(path=str(payload or "")): return PROTECTED_META_MSG
    except Exception:
        if aid == "ghl_full" and mode == "live":
            return "We could not verify the CRM workspace. Reconnect before trying again."
        return None
    return None


def allowlist_extra():
    """The sandbox ad account joins the effective Meta allowlist only in the owner / test workspace (OPERATOR_META_ALLOWLIST is untouched)."""
    a = meta_ad_account()
    return [a] if a and in_scope() else []


def google_ads_login(card_value=None):
    """The login-customer-id header value: the card's own when it has one, else (owner / test workspace) the sandbox manager. Digits only."""
    v = digits(card_value)
    if v: return v
    return google_login_customer_id() if in_scope() else ""

