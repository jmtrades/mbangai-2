"""Launch package E1: one honest state per connector, in the launch vocabulary.

    connected | ready_to_connect | setup_required | provider_rejected | redirect_not_registered
    | pending_provider_review | manual_only | unsupported

Built on top of connections.connection_state() (the member's own grant) and oauth_connect (the platform app credentials).
Platform-level problems (a provider that rejects our app, a redirect URI not yet registered) live in KNOWN until the first
successful sign-in through that provider clears them (record_ok), or a live rejection replaces them (record_rejected).
Adding a missing env name flips setup_required -> ready_to_connect with no code change. Names only: never a value.
"""
import time
from . import db

STATES = ("connected", "ready_to_connect", "setup_required", "provider_rejected", "redirect_not_registered",
          "pending_provider_review", "manual_only", "unsupported")

# Problems Ramsey still owes in a provider console (CLAUDE_LAUNCH_FINAL_PROMPT E2). They apply only while the platform
# credentials are present (missing credentials are setup_required first) and only until one successful sign-in.
KNOWN = {
    "whop": ("provider_rejected", "Whop rejects the token exchange (invalid_client): the client secret lacks the oauth:token_exchange permission. "
                                  "Turn that permission on in the Whop developer app; no code change is needed."),
    "salesforce": ("provider_rejected", "Salesforce answers invalid_client_id: re-copy the consumer key from the Connected App."),
    "square": ("provider_rejected", "Square answers 401 SERVICE.NOT_AUTHORIZED: register https://mbangai.com/oauth/square/callback "
                                    "(and http://localhost:8850/oauth/square/callback for dev) in the Square sandbox app."),
    "stripe": ("redirect_not_registered", "Register https://mbangai.com/api/oauth/callback/stripe in Stripe Connect settings (test mode)."),
    "close": ("redirect_not_registered", "Register https://mbangai.com/oauth/close/callback in the Close OAuth app."),
    # Launch FINAL A-4: Google stays "Coming soon" until O-2 (consent screen verified + redirect registered); TikTok Ads until its app review.
    "google": ("pending_provider_review", "Google sign-in waits for O-2: publish/verify the OAuth consent screen and register the redirect URI."),
    "tiktok": ("pending_provider_review", "TikTok Ads waits for the TikTok for Business app review and redirect registration."),
}
MEMBER_TEXT = {   # what a member sees: never a raw provider error
    "provider_rejected": "This connection isn't available yet. We're finishing setup with the provider.",
    "redirect_not_registered": "This connection isn't available yet. We're finishing setup with the provider.",
    "pending_provider_review": "Waiting for the provider to approve our app.",
    "setup_required": "Not set up on this platform yet.",
    "unsupported": "Not available.",
}
_REJECT_HINTS = (("invalid_client_id", "The provider doesn't recognise the client id: re-copy it from the provider console."),
                 ("invalid_client", "The provider rejected the app credentials (invalid_client): check the client secret and its permissions."),
                 ("redirect_uri", "The provider says the redirect address isn't registered."),
                 ("not_authorized", "The provider says the app isn't authorised (check the app's permissions and redirect address)."))


def _table():
    db.x("CREATE TABLE IF NOT EXISTS connector_provider_status(provider TEXT PRIMARY KEY, state TEXT, reason TEXT, at REAL)")

def _row(p):
    try:
        with db.use(db.DB):
            _table(); return db.q("SELECT * FROM connector_provider_status WHERE provider=?", (p,), one=True)
    except Exception: return None

def _put(p, state, reason):
    try:
        with db.use(db.DB):
            _table(); db.x("INSERT OR REPLACE INTO connector_provider_status VALUES(?,?,?,?)", (p, state, str(reason)[:300], time.time()))
    except Exception: pass

def record_ok(p):
    """A sign-in through provider p succeeded: any known or recorded platform problem is cleared."""
    _put(p, "ok", "")

def classify(err):
    """Map a provider error text onto (state, safe reason), or None when it isn't a platform-credential problem."""
    t = str(err or "").lower()
    for k, msg in _REJECT_HINTS:
        if k in t: return ("redirect_not_registered" if k == "redirect_uri" else "provider_rejected"), msg
    return None

def record_rejected(p, err):
    """A live token exchange failed with a platform-credential error: remember the safe reason (never the raw body)."""
    c = classify(err)
    if c: _put(p, c[0], c[1])
    return c

# bot-fix (oauth-wiring NOTES 2): the probe used to flag "redirect_not_registered" whenever the bare text "redirect_uri" appeared in the
# Location or page, and almost every working sign-in page echoes redirect_uri in a hidden field or script. That put ~16 working providers
# (Calendly, Slack, Microsoft 365, Notion...) into Coming soon, and a later clean probe never cleared it. Now only a REAL provider error
# counts: an error= / error_description= on the redirect, an HTTP 4xx, or a known error phrase on the page. A clean probe clears a
# rejection an earlier PROBE recorded (a rejection recorded by a real token exchange stays until a real sign-in succeeds).
_PROBE_REDIRECT_PHRASES = ("redirect_uri_mismatch", "is not supported by client", "redirect uri is not registered", "redirect_uri is not registered",
                           "redirect uri mismatch", "aadsts50011", "invalid redirect uri", "invalid redirect_uri", "invalid_redirect_uri",
                           "redirect uri is invalid", "redirect_uri is invalid")
_PROBE_CODES = ("invalid_client_id", "invalid_client", "unauthorized_client", "invalid_scope", "invalid_request", "access_denied", "nonce is required")
PROBE_REASON_PREFIX = "The provider's sign-in page"

def _probe_verdict(status, loc, body):
    """(state, reason) for a real provider error in an authorize-page answer, else None."""
    import urllib.parse as up
    q = {}
    try: q = up.parse_qs(up.urlparse(loc).query) if loc else {}
    except Exception: q = {}
    err = " ".join((q.get("error") or []) + (q.get("error_description") or [])).lower()
    page = (body or "").lower()
    redir = next((k for k in _PROBE_REDIRECT_PHRASES if k in err or k in page), None)
    if redir: return "redirect_not_registered", f"{PROBE_REASON_PREFIX} says the redirect address isn't registered ({redir})."
    if err:
        code = next((k for k in _PROBE_CODES if k in err), err.split()[0][:40])
        return "provider_rejected", f"{PROBE_REASON_PREFIX} rejects our app ({code})."
    if 400 <= status < 500:
        code = next((k for k in _PROBE_CODES if k in page), None)
        return "provider_rejected", f"{PROBE_REASON_PREFIX} rejects our app ({code})." if code else f"{PROBE_REASON_PREFIX} answered HTTP {status}."
    return None

def probe(p, request=None, *, get=None):
    """Launch FINAL A-4: GET the provider's authorize URL server-side (no member, no state row, no redirects followed). A real provider
    error (see _probe_verdict) records provider_rejected / redirect_not_registered. A clean answer clears a rejection an earlier probe
    recorded (state probe_ok), but never marks the provider ok: only a real sign-in does (record_ok). Returns (state, reason) or None."""
    from . import oauth_connect as oc
    if p not in oc.PROV or p == "meta" or oc.missing(p): return None
    try: url = oc.probe_url(p, request)
    except Exception: return None
    try:
        if get is None:
            import requests
            get = lambda u: requests.get(u, allow_redirects=False, timeout=10, headers={"User-Agent": "Mozilla/5.0 (MBang AI connector check)"})
        r = get(url)
    except Exception: return None
    hd = getattr(r, "headers", None) or {}
    loc = str(hd.get("location") or hd.get("Location") or "")
    body = ""
    try: body = (r.text or "")[:20000]
    except Exception: pass
    out = _probe_verdict(int(getattr(r, "status_code", 0) or 0), loc, body)
    if out is None:
        old = _row(p)
        if old and old.get("state") in _SOON and str(old.get("reason") or "").startswith(PROBE_REASON_PREFIX):
            _put(p, "probe_ok", "")   # an earlier probe's verdict is replaced by this clean one
        return None
    _put(p, out[0], out[1])
    return out

def probe_all(request=None):
    """Probe every provider that has its app credentials set. {provider: [state, reason] | None}. Owner tool + startup check."""
    from . import oauth_connect as oc
    return {p: probe(p, request) for p in list(oc.PROV) if p != "meta" and not oc.missing(p)}

def provider_state(p):
    """(state, reason) for the platform's app with provider p, ignoring any member grant."""
    from . import oauth_connect as oc
    if p not in oc.PROV: return "unsupported", ""
    miss = oc.missing(p)
    if miss: return "setup_required", "Missing env: " + ", ".join(miss)
    r = _row(p)
    if r and r.get("state") == "ok": return "ready_to_connect", ""
    if r and r.get("state") in STATES: return r["state"], r.get("reason") or ""
    if p in KNOWN and not (p in REVIEW_GATED and p in _confirmed()): return KNOWN[p]
    return "ready_to_connect", ""

REVIEW_GATED = ("google", "tiktok")

def start_blocked(p):
    """A member's Connect is refused (Coming soon) when a live probe or token exchange recorded a rejection, or the provider is still
    review-gated (Google until O-2, TikTok Ads). Static KNOWN notes only change what the row shows."""
    r = _row(p)
    if r and r.get("state") in _SOON: return True
    return p in REVIEW_GATED and p not in _confirmed()
def _confirmed():
    """Providers the owner has confirmed ready (O-2 done): OPERATOR_PROVIDERS_READY=google,tiktok. Names only."""
    import os
    return {x.strip().lower() for x in os.environ.get("OPERATOR_PROVIDERS_READY", "").split(",") if x.strip()}

def launch_state(cid, v=None):
    """{state, reason, missing_env, last_read, member_text} for connector cid. Names and fixed texts only."""
    from . import connections as C
    v = C._load() if v is None else v
    if cid not in C.CONN: return {"state": "unsupported", "reason": "unknown connector", "missing_env": [], "last_read": None, "member_text": MEMBER_TEXT["unsupported"]}
    st = C.connection_state(cid, v)
    p, _aid = C._wiring(cid)
    miss = []
    if p:
        from . import oauth_connect as oc
        if p in oc.PROV: miss = oc.missing(p)
    ident = (v.get(C.IDENT_KEY) or {}).get(cid) or {}
    test = (v.get("_tests") or {}).get(cid) or {}
    # epoch seconds on both sides: a read-only test stores "at" as an ISO string for people and "ts" as epoch (mixing them was a TypeError)
    _ta = test.get("ts") if isinstance(test.get("ts"), (int, float)) else None
    _ia = ident.get("at") if isinstance(ident.get("at"), (int, float)) else None
    last = max([x for x in (_ia if ident.get("verified") else None, _ta if test.get("ok") else None) if x] or [0]) or None
    if st == "connected": out = ("connected", "")
    elif st == "refresh_failed": out = ("provider_rejected", "Token refresh failed: reconnect this account.")
    elif st == "revoked": out = ("ready_to_connect", "Disconnected: connect again to use it.")
    elif st == "setup_required" and (v.get(cid) or {}):
        out = ("setup_required", "Account details incomplete or not yet verified.")
    elif p:
        from . import oauth_connect as oc
        out = provider_state(p) if p in oc.EXCH else ("manual_only", "No one-click sign-in here: paste the account's own key.")
    else:
        out = ("manual_only", "Paste the account's own key.") if C.CONN[cid].get("fields") else ("unsupported", "")
    s, why = out
    mt = "" if s in ("connected", "ready_to_connect", "manual_only") else MEMBER_TEXT.get(s, "")
    if p == "netlify" and s == "setup_required" and miss: mt = "Netlify publishing isn't available yet. Use built-in hosting."   # launch B2.7
    return {"state": s, "reason": why, "missing_env": miss, "last_read": last, "member_text": mt}

COMING_SOON = "Coming soon"
_SOON = ("provider_rejected", "redirect_not_registered", "pending_provider_review", "unsupported")

def member_view(cid, v=None, connected=None):
    """Phase 4: the ONE status a member sees for a connector: connected | available | coming_soon, plus plain text.
    coming_soon = the platform side isn't finished (no app keys on the server, the provider rejects our app, the redirect isn't
    registered, waiting on provider review). Env names and redirect URIs are never part of this."""
    ls = launch_state(cid, v); s = ls["state"]
    if s == "connected" or connected:   # connected = the area's own "ready" flag (what the card shows), when the caller has it
        return {"status": "connected", "label": "Connected", "text": ""}
    if s in _SOON or (s == "setup_required" and ls["missing_env"]):
        return {"status": "coming_soon", "label": COMING_SOON, "text": "We're finishing setup with this provider. It will appear here as soon as it's ready."}
    return {"status": "available", "label": "Not connected", "text": ls.get("member_text") or ""}

def member_summary():
    """Every connector with its member status (names only): the Phase 4 status list."""
    from . import connections as C
    v = C._load()
    return [{"id": cid, "label": c["label"], **member_view(cid, v), "launch_state": launch_state(cid, v)["state"]} for cid, c in list(C.CONN.items())]

def summary():
    """Owner view: every connector in this workspace with its launch state (no values)."""
    from . import connections as C
    v = C._load()
    return [{"id": cid, "label": c["label"], **launch_state(cid, v)} for cid, c in list(C.CONN.items())]

def env_notes():
    """Things Ramsey should confirm, by name only (E2): duplicated TikTok sandbox/content values, legacy alias in use."""
    from . import oauth_connect as oc
    notes = []
    pairs = (("OPERATOR_TIKTOK_SANDBOX_CLIENT_KEY", "OPERATOR_TIKTOK_CONTENT_CLIENT_KEY"), ("OPERATOR_TIKTOK_SANDBOX_CLIENT_SECRET", "OPERATOR_TIKTOK_CONTENT_CLIENT_SECRET"))
    for a, b in pairs:
        va, vb = oc.env(a), oc.env(b)
        if va and vb and va == vb: notes.append(f"{a} and {b} hold the same value: confirm that is intentional.")
    if oc._raw("MONDAY_CLIENT_ID") and oc._raw("OPERATOR_MONDAY_CLIENT_ID"): notes.append("MONDAY_CLIENT_ID (old copy) is set; OPERATOR_MONDAY_CLIENT_ID wins. The old name can be removed.")
    return notes
