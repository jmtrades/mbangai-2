"""S1 (sandbox wiring run, 1 Dec 2026): the ONE place a GoHighLevel (LeadConnector) request is built and let out.

Every GHL caller goes through here: adapters/ghl.py (LiveGHL), areas/ghl_full.py (the executor hub area), connections._t_ghl (the
card's Test button), connectors.GHLLive (read-only reports), oauth_connect (token exchange + location lookup) and, through LiveGHL,
goal_adapters.SystemAdapter. No other module names the LeadConnector host (tests/test_s01_ghl_guard.py greps for it).

Before any network I/O `check()` collects every location id the request names: the path (/locations/{id}...), the query (locationId,
location_id), the JSON body (locationId) and the connection's own stored location id (contact-, opportunity- and appointment-scoped
paths carry none in the URL, so the stored one stands for them). In the owner / test workspace (test_accounts.in_scope()) every one
of them must be an allowlisted sandbox location: OPERATOR_TEST_GHL_LOCATION_ID, plus OPERATOR_TEST_GHL_LOCATION_ALLOWLIST. It fails
closed when neither is set, and a production location in test_accounts.GHL_NEVER (Alderstone Systems) is refused even if someone put
it in the env. A member's own workspace keeps its own location. Each refusal is audited with a digest of the location id, never the
id itself and never a token."""
import hashlib, json, re
from urllib.parse import urlsplit, parse_qs

HOST = "services.leadconnectorhq.com"
BASE = "https://" + HOST
TOKEN_URL = BASE + "/oauth/token"
VERSION = "2021-07-28"
_LOC_PATH = re.compile(r"/locations/([^/?#]+)")
_NO_LOCATION_PATHS = ("/oauth/token",)   # the code-for-token exchange names no location yet; the callback checks the one it returns


class Refused(Exception):
    """A GoHighLevel request that may not leave this workspace. Nothing was sent."""


def url(path): return BASE + (path if str(path).startswith("/") else "/" + str(path))
def is_ghl(u): return (urlsplit(str(u)).hostname or "").lower().endswith("leadconnectorhq.com")
def headers(token, version=None): return {"Authorization": f"Bearer {token}", "Version": version or VERSION, "Accept": "application/json"}
def digest(location_id): return hashlib.sha256(str(location_id or "").encode()).hexdigest()[:12]


def named_locations(u, params=None, body=None):
    """Every location id a request names: in the path, the query string / params and the JSON body."""
    out = []
    sp = urlsplit(str(u))
    out += _LOC_PATH.findall(sp.path)
    q = parse_qs(sp.query)
    for src in (q, params or {}):
        for k in ("locationId", "location_id"):
            v = src.get(k) if isinstance(src, dict) else None
            for x in (v if isinstance(v, (list, tuple)) else [v]):
                if x not in (None, ""): out.append(str(x))
    if isinstance(body, (bytes, str)):
        try: body = json.loads(body)
        except ValueError: body = None
    if isinstance(body, dict):
        for k in ("locationId", "location_id"):
            if body.get(k) not in (None, ""): out.append(str(body[k]))
    return list(dict.fromkeys(out))


def reason(u, params=None, body=None, location_id=None):
    """None when the request may go out from this workspace, else the plain reason it may not."""
    from .. import test_accounts as TA
    if not TA.in_scope(): return None
    path = urlsplit(str(u)).path if "://" in str(u) else str(u).split("?")[0]
    named = named_locations(u, params, body)
    if path in _NO_LOCATION_PATHS and not named and not location_id: return None
    ids = named + ([str(location_id)] if location_id not in (None, "") else [])
    if not ids:
        return "This workspace may only operate on the GoHighLevel sandbox location (MBang AI Sandbox), and this request names no location."
    for x in ids:
        why = TA.ghl_location_reason(x)
        if why: return why
    return None


def check(u, params=None, body=None, location_id=None, where=""):
    """Raise Refused (and audit it) unless every location this request names is allowed here. Called before any network I/O."""
    why = reason(u, params, body, location_id)
    if not why: return
    try:
        from .. import db
        ids = named_locations(u, params, body) + ([str(location_id)] if location_id else [])
        db.audit("ghl_guard", "ghl_location_refused", "location:" + ",".join(sorted({digest(x) for x in ids})) if ids else "location:none",
                 (where or "ghl")[:80])
    except Exception:
        pass   # the refusal stands even when the audit table is unavailable
    raise Refused(why)


def request(method, path, *, token, location_id, tenant="-", params=None, json=None, where="ghl", version=None, **kw):
    """One guarded LeadConnector call through live/net.py (timeouts, retries, redaction). Returns the httpx response; raises
    Refused before the network when the location isn't allowed, net.LiveError on an HTTP error."""
    u = url(path)
    check(u, params, json, location_id, where)
    from . import net
    return net.request(method, u, tenant=tenant, params=params, json=json, headers=headers(token, version), **kw)   # version: the Voice AI endpoints document their own


def matches_location(payload, expected):
    """A 200 alone can be an empty or unexpected account response."""
    loc = payload.get("location") if isinstance(payload, dict) else None
    return bool(expected and isinstance(loc, dict) and not payload.get("error") and payload.get("success") is not False
                and isinstance(loc.get("id"), str)
                and loc["id"] == str(expected))


def call(method, path, *, token, location_id, params=None, json=None, where="ghl", tenant="-"):
    """request() for callers that want (status, body) instead of an exception on a 4xx/5xx (the card's Test button). Refused still raises."""
    from . import net
    try: r = request(method, path, token=token, location_id=location_id, tenant=tenant, params=params, json=json, where=where)
    except net.LiveError as e:
        return int(getattr(e, "status", 0) or 0), {}
    try: return r.status_code, (r.json() if r.content else {})
    except ValueError: return r.status_code, {}


def hub_check(aid, u, params=None, body=None):
    """exec_hub.Http calls this before every LIVE request: a GoHighLevel URL is checked against the area's stored location."""
    if not is_ghl(u): return
    from .. import connections, exec_hub as hub
    cid = (hub.AREAS.get(aid) or {}).get("conn")
    try: stored = connections.get(cid, "location_id") if cid else None
    except Exception: stored = None
    try: check(u, params, body, stored, f"ex:{aid}")
    except Refused as e:
        raise hub.ExError(str(e), "Connect the MBang AI Sandbox location instead.", "blocked", 403) from None
