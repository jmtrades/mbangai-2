"""Convert an agency approval into a verified, single-location CRM grant.

The long-lived connection is always a location credential. When several locations
are eligible, keep the short-lived choice encrypted in the workspace's OAuth state.
"""
import logging
import re
import secrets
import time
import urllib.parse

from . import connections as C, db, oauth_connect as oc, test_accounts as accounts
from .live import ghl_http as ghl

AGENCY_SCOPES = ("oauth.readonly", "oauth.write")
PICK = "crm_location_choice"
TTL = 600
_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
_log = logging.getLogger(__name__)


def _id(value):
    return value if isinstance(value, str) and _ID.fullmatch(value) else ""


def _error(reason, message):
    # Only bounded, internal result codes. Provider responses may contain grants.
    _log.warning("crm-authorization result=%s", reason)
    return oc.OAuthError(message, kind="crm_setup")


def location_id(grant):
    return _id(grant.get("locationId", grant.get("location_id")))


def kind(grant):
    return str(grant.get("userType", grant.get("user_type", ""))).strip().lower()


def _token(grant):
    token = grant.get("access_token")
    if (not isinstance(token, str) or not re.fullmatch(r"[!-~]{1,16384}", token)
            or token.startswith(C.PLATFORM_PREFIX) or grant.get("error") or grant.get("success") is False):
        raise _error("invalid_token", "The CRM did not issue a usable token. Connect again or use a private integration.")
    return token


def _installed(grant, company, client_id):
    """Find this user's installed locations. Never list an agency from a platform test workspace."""
    if accounts.in_scope():
        return {}
    app = (_id(grant.get("appId")) or _id(oc.env("OPERATOR_GHL_APP_ID")) or _id(oc.env("GHL_OAUTH_APP_ID"))
           or _id(client_id.split(".", 1)[0]))
    if not app:
        return {}
    out = {}
    for page in range(5):
        params = dict(companyId=company, appId=app, isInstalled="true", restrictToUserLocations="true",
                      skip=100 * page, limit=100)
        url = ghl.url("/oauth/installedLocations") + "?" + urllib.parse.urlencode(params)
        ghl.check(url, params, None, None, "crm_installations")
        response = oc._get(url, ghl.headers(_token(grant)))
        rows = response.get("locations")
        if (response.get("error") or response.get("success") is False or not isinstance(rows, list)
                or len(rows) > 100):
            return {}
        for item in rows:
            if not isinstance(item, dict) or item.get("isInstalled") is not True:
                continue
            loc = _id(item.get("_id") or item.get("locationId") or item.get("id"))
            if loc and item.get("companyId", company) == company and item.get("appId", app) == app:
                name = " ".join(str(item.get("name") or "").split())[:80]
                out[loc] = f"{name} ({loc})" if name else loc
        count = response.get("count")
        if (isinstance(count, int) and count <= page * 100 + len(rows)) or (count is None and len(rows) < 100):
            return out
        if len(rows) < 100:
            return {}
    raise _error("too_many", "There are too many sub-accounts to display. Sign in directly to the one you want to connect.")


def _eligible(grant, company, client_id):
    approved = grant.get("approvedLocations", grant.get("approved_locations"))
    if approved is not None and not isinstance(approved, list):
        raise _error("invalid_list", "The CRM returned an invalid account list. Sign in to one sub-account.")
    direct = location_id(grant)
    if approved:
        ids = [_id(x) for x in approved]
        if len(ids) > 500 or not all(ids) or (direct and direct not in ids):
            raise _error("invalid_list", "The CRM returned conflicting sub-accounts. Sign in to one sub-account.")
        options = {direct: direct} if direct else {x: x for x in ids}
    elif direct:
        options = {direct: direct}
    elif approved == [] and not grant.get("approveAllLocations"):
        options = {}
    elif accounts.in_scope():
        # Only the explicitly configured test location may be attempted. The
        # provider must independently authorize it and confirm its exact ID.
        options = {x: x for x in sorted(accounts.ghl_allowed())}
    else:
        options = _installed(grant, company, client_id)
    if accounts.in_scope():
        options = {x: label for x, label in options.items() if x in accounts.ghl_allowed()}
        preferred = accounts.ghl_preferred()
        if preferred:
            if not _id(preferred) or preferred not in options:
                raise _error("sandbox_not_approved", "The selected sandbox wasn't approved. Select the configured sandbox or use its private integration.")
            return {preferred: options[preferred]}
    if not options:
        raise _error("no_locations", "No eligible sub-account was found. Approve a sub-account with Connect an agency or use a private integration.")
    return options


def _exchange(company_token, company, selected):
    url = ghl.url("/oauth/locationToken")
    data = {"companyId": company, "locationId": selected}
    try:
        ghl.check(url, None, data, selected, "crm_location_token")
    except ghl.Refused:
        raise _error("scope_blocked", "Choose an approved sandbox sub-account.") from None
    try:
        result = oc._post(url, data=data, headers=ghl.headers(company_token))
    except Exception:
        raise _error("location_exchange_failed", "The CRM did not authorize this sub-account. Try Connect an agency with location access or use a private integration.") from None
    if (not isinstance(result, dict) or location_id(result) != selected
            or result.get("companyId", company) != company or kind(result) not in ("", "location")
            or _token(result) == company_token):
        raise _error("location_mismatch", "The CRM did not confirm the selected sub-account. Nothing was saved.")
    return result


def resolve(grant, client_id, row, by, generation):
    """Direct grants pass through. Company grants must be exchanged, never used for location reads."""
    if not isinstance(grant, dict):
        raise _error("bad_response", "The CRM returned an invalid response. Try connecting again.")
    token = _token(grant)
    source = kind(grant)
    loc = location_id(grant)
    if ("locationId" in grant and "location_id" in grant and grant["locationId"] != grant["location_id"]
            or "userType" in grant and "user_type" in grant and source != str(grant["user_type"]).strip().lower()):
        raise _error("conflicting_grant", "The CRM returned conflicting account information. Nothing changed.")
    if loc and source in ("", "location"):
        if accounts.in_scope() and accounts.ghl_preferred() and (
                loc != accounts.ghl_preferred() or loc not in accounts.ghl_allowed()):
            raise _error("sandbox_not_approved", "Choose the approved sandbox in your CRM. Nothing changed.")
        return grant
    company = _id(grant.get("companyId", grant.get("company_id")))
    if (source not in ("company", "agency", "") or not company
            or (not source and not any(k in grant for k in ("approvedLocations", "isBulkInstallation", "approveAllLocations")))):
        raise _error("missing_location", "No sub-account was authorized. Use Connect an agency for an agency login, or use a private integration.")
    options = _eligible(grant, company, client_id)
    if len(options) == 1:
        return _exchange(token, company, next(iter(options)))
    key = secrets.token_urlsafe(24)
    now = time.time()
    pending = dict(token=token, company=company, options=options, generation=generation, started=row["created"],
                   nonce=key, by=by, expires=min(now + TTL, oc._exp(grant)))
    db.x("DELETE FROM oauth_states WHERE provider=? AND by=? AND created<=?", (PICK, by, now))
    db.x("INSERT INTO oauth_states(state,provider,by,created,tenant,verifier) VALUES(?,?,?,?,?,?)",
         (key, PICK, by, now, oc._tenant_id(), C._seal(pending)))
    return None


def _pending(by):
    if not db.q("SELECT 1 FROM sqlite_master WHERE type='table' AND name='oauth_states'", one=True):
        return None
    row = db.q("SELECT * FROM oauth_states WHERE provider=? AND by=? ORDER BY created DESC LIMIT 1", (PICK, by), one=True)
    if not row or row.get("tenant") != oc._tenant_id():
        return None
    try:
        pending = C._open(row["verifier"])
    except (C.VaultError, ValueError, TypeError):
        _log.warning("crm-authorization result=choice_unreadable")
        return None
    if (pending["nonce"] != row["state"] or pending["by"] != by or pending["expires"] <= time.time()
            or row["created"] < time.time() - TTL or pending["generation"] != C.generation("ghl")):
        db.x("DELETE FROM oauth_states WHERE state=? AND provider=?", (row["state"], PICK))
        return None
    return pending


def choices(by):
    pending = _pending(by)
    if not pending:
        return None
    return {"field": "selection", "label": "Choose the CRM sub-account for this workspace",
            "endpoint": "/api/oauth/leadconnector/pick",
            "choices": [{"id": f"{pending['nonce']}.{i}", "title": label}
                        for i, label in enumerate(pending["options"].values())]}


def choose(selection, by):
    pending = _pending(by)
    expired = oc.OAuthError("This choice expired or changed. Start the CRM connection again.")
    if not pending or not isinstance(selection, str):
        raise expired
    loc = next((x for i, x in enumerate(pending["options"]) if selection == f"{pending['nonce']}.{i}"), None)
    if not loc or db.xn("DELETE FROM oauth_states WHERE state=? AND provider=? AND by=?",
                        (pending["nonce"], PICK, by)) != 1:
        raise expired
    grant = _exchange(pending["token"], pending["company"], loc)
    oc._save_ghl(grant, pending["started"], by, pending["generation"])
    from . import connector_states
    connector_states.record_ok("leadconnector")
    db.audit(by, "oauth_connected", "leadconnector", "area ghl_full")
