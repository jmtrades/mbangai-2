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
    # t939u (5 Dec live check): Whop's token endpoint now accepts our client (a test code gets invalid_grant, not invalid_client), so the
    # old oauth:token_exchange note is gone; it stays unproven until a real member sign-in records ok.
    "typeform": ("provider_rejected", "Typeform accepts our app credentials at the token endpoint, but its sign-in page shows 'Not found' in a real "
                                      "browser for our client ID (5 Dec 11:15 check). Check the Typeform app (Developer apps) is live and its redirect is "
                                      "https://mbangai.com/oauth/typeform/callback; one real sign-in then clears this."),
    # t939u correction: Salesforce and ClickFunnels have no static note any more. Their state comes from the live credential
    # check (creds_check) run on the server with the values actually on Render; the 5 Dec morning notes used a stale local copy.
    "square": ("provider_rejected", "Square sandbox only signs in after the seller test account is launched from the Developer Console, so "
                                    "members can't connect in sandbox. Register https://mbangai.com/oauth/square/callback in the Square production "
                                    "app and set OPERATOR_SQUARE_MODE=live (production keys are already saved)."),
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
# connectors-live (2 Dec): three more misses found by loading every authorize URL in a real browser.
#  - Google answers 302 to /signin/oauth/error?authError=<base64 proto> (redirect_uri_mismatch was inside the base64, so it passed);
#  - PayPal answers 200 with an error page ("We're sorry ... (invalid scope)"), so a 2xx page with an error title + an OAuth code counts;
#  - Square sandbox only errors one redirect later (400 "first launch the seller test account"), so up to 2 provider redirects are followed.
# And one false alarm: a bot wall (Cloudflare "Cf-Mitigated: challenge" / "Just a moment..." / "Verify it's you") is not the provider
# rejecting our app (Canva's real sign-in page loads fine in a browser), so it is inconclusive: nothing is recorded against the provider.
_ERROR_TITLE = ("sorry", "error", "went wrong", "not supported", "invalid", "denied", "problem", "can't sign in", "cannot sign in", "blocked")
_SQUARE_SANDBOX = "first launch the seller test account"
_BOT_WALL = ("just a moment", "verify it’s you", "verify it's you", "unusual traffic", "captcha", "attention required", "checking your browser")
PROBE_MAX_HOPS = 2
PROBE_UA = "Mozilla/5.0 (MBang AI connector check)"
PROBE_ACCEPT = "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"

def _google_auth_error(q):
    """Google's /signin/oauth/error carries the error code inside a base64 protobuf in authError."""
    import base64
    raw = "".join(q.get("authError") or [])
    if not raw: return ""
    try: return base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)).decode("utf-8", "ignore")[:400].lower()
    except Exception: return ""

def _title(page):
    import re
    m = re.search(r"<title[^>]*>([^<]{0,160})", page or "", re.I)
    return (m.group(1) if m else "").strip().lower()

def bot_wall(status, headers, body):
    """True when the answer is an anti-bot challenge in front of the provider (inconclusive, never a rejection)."""
    hd = {str(k).lower(): str(v).lower() for k, v in (headers or {}).items()}
    if hd.get("cf-mitigated") == "challenge": return True
    page = (body or "").lower()
    if status in (403, 429, 503) and not any(k in page for k in _PROBE_CODES) and (any(k in _title(page) for k in _BOT_WALL) or any(k in page[:20000] for k in _BOT_WALL)): return True
    return False

def _probe_verdict(status, loc, body, hop=0):
    """(state, reason) for a real provider error in an authorize-page answer, else None. A bare HTTP 4xx counts only on the authorize
    endpoint itself (hop 0): later hops are the provider's login pages, which answer 401/406 to a script (Pipedrive, monday) and load fine
    in a browser, so there only an explicit error (error=, a known phrase, an error page naming an OAuth code) counts."""
    import urllib.parse as up
    q = {}; path = ""
    try:
        if loc: u = up.urlparse(loc); q = up.parse_qs(u.query); path = u.path.lower()
    except Exception: q = {}
    err = " ".join((q.get("error") or []) + (q.get("error_description") or [])).lower()
    gerr = _google_auth_error(q)
    if gerr or "/oauth/error" in path: err = (err + " " + (gerr or "oauth error")).strip()
    page = (body or "").lower()
    redir = next((k for k in _PROBE_REDIRECT_PHRASES if k in err or k in page), None)
    if redir: return "redirect_not_registered", f"{PROBE_REASON_PREFIX} says the redirect address isn't registered ({redir})."
    if _SQUARE_SANDBOX in page:
        return "provider_rejected", (f"{PROBE_REASON_PREFIX} (Square sandbox) only opens after the seller test account is launched from the Square "
                                     "Developer Console, so members can't connect in sandbox. Use the Square production app (OPERATOR_SQUARE_MODE=live).")
    if err:
        code = next((k for k in _PROBE_CODES if k in err), err.split()[0][:40])
        return "provider_rejected", f"{PROBE_REASON_PREFIX} rejects our app ({code})."
    if 400 <= status < 500:
        code = next((k for k in _PROBE_CODES if k in page), None)
        if code: return "provider_rejected", f"{PROBE_REASON_PREFIX} rejects our app ({code})."
        if hop == 0: return "provider_rejected", f"{PROBE_REASON_PREFIX} answered HTTP {status}."
        return None
    if 200 <= status < 300 and any(k in _title(page) for k in _ERROR_TITLE):
        code = next((k for k in _PROBE_CODES if k in page), None) or ("invalid_scope" if "invalid scope" in page else None)
        if code: return "provider_rejected", f"{PROBE_REASON_PREFIX} shows an error page ({code})."
    return None

def probe(p, request=None, *, get=None):
    """Launch FINAL A-4: GET the provider's authorize URL server-side (no member, no state row). Up to PROBE_MAX_HOPS redirects that stay
    off our own site are followed (each hop is checked). A real provider error (see _probe_verdict) records provider_rejected /
    redirect_not_registered. A clean or inconclusive answer (bot wall) clears a rejection an earlier probe recorded (state probe_ok), but
    never marks the provider ok: only a real sign-in does (record_ok). Returns (state, reason) or None."""
    from . import oauth_connect as oc
    import urllib.parse as up
    if p not in oc.PROV or p == "meta" or oc.missing(p): return None
    try: url = oc.probe_url(p, request)
    except Exception: return None
    if get is None:
        import requests
        # Accept: text/html like a browser. Without it Pipedrive answers 401 JSON "unauthorized access" to the very URL that opens its
        # login page in a browser: that one header was the whole of live's Pipedrive "provider_rejected" (connectors-live, 2 Dec).
        get = lambda u: requests.get(u, allow_redirects=False, timeout=10, headers={"User-Agent": PROBE_UA, "Accept": PROBE_ACCEPT, "Accept-Language": "en-GB,en;q=0.8"})
    ours = up.urlparse(oc.public_base(request)).netloc.lower()
    out = None
    for hop in range(PROBE_MAX_HOPS + 1):
        try: r = get(url)
        except Exception: return None if hop == 0 else out
        hd = getattr(r, "headers", None) or {}
        loc = str(hd.get("location") or hd.get("Location") or "")
        body = ""
        try: body = (r.text or "")[:20000]
        except Exception: pass
        st = int(getattr(r, "status_code", 0) or 0)
        if bot_wall(st, hd, body): break   # inconclusive: the provider's page is behind an anti-bot check
        out = _probe_verdict(st, loc, body, hop)
        if out is not None or not (300 <= st < 400 and loc): break
        nxt = up.urljoin(url, loc)
        if up.urlparse(nxt).netloc.lower() in ("", ours) or nxt == url: break   # back to us (or nowhere new): nothing more to learn
        url = nxt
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
    if p in KNOWN and not (p in _NOTE_CLEARED_BY_OWNER and p in _confirmed()): return KNOWN[p]
    return "ready_to_connect", ""

# launch-push: "stripe" (Stripe Connect for members' own accounts) is gated too. The Connect client id on the server belongs to another
# platform, so Stripe's page said "Connect with ramsey elkhatib". Members see Coming soon until MBang's own Connect app is registered
# and the owner confirms it (OPERATOR_PROVIDERS_READY=stripe). Pasting a restricted key on the card still works.
# sweep t981u: Figma, ClickFunnels and Square are gated the same way. Their app credentials are currently rejected by the provider, and the
# live checks below fail OPEN (no row, a locked database, an inconclusive answer or a boot thread that hasn't run all leave Connect on),
# so a member could still land on a provider page that errors. Members see Coming soon until the owner names the provider in
# OPERATOR_PROVIDERS_READY; the platform owner can still test the sign-in from their own workspace.
REVIEW_GATED = ("google", "tiktok", "stripe", "figma", "clickfunnels", "square")
_NOTE_CLEARED_BY_OWNER = ("google", "tiktok", "stripe", "close")   # as before the sweep: Square's known note still clears only on a real sign-in
# t939u correction: the app credentials of these providers are checked live on the server (creds_check: a deliberately invalid code
# at the token endpoint). invalid_client = our credentials are wrong -> Coming soon; invalid_grant / bad code = they are accepted.
# t973u: Figma is checked at its REFRESH endpoint (invalid_client = wrong id/secret pair); its token endpoint answers invalid_grant for every bad input.
CREDS_CHECK = ("salesforce", "clickfunnels", "typeform", "close", "square", "pipedrive", "whop", "calendly", "keap", "kit", "figma")
CREDS_REASON_PREFIX = "Credential check: "
_CREDS_BAD = ("invalid_client", "unauthorized_client", "client identifier invalid", "client authentication failed", "invalid client",
              "invalid_authorization", "bad_client", "client_id is invalid", "unknown client")
_CREDS_OK = ("invalid_grant", "invalid_code", "bad_verification_code", "authorization code", "code is invalid", "invalid code",
             "code_verifier", "expired", "errtokeninvalid", "code not found", "code doesn't exist", "code does not exist")

def _creds_verdict(p, status, body):
    """('ok'|'rejected'|'unknown', label). Only the provider's error code / a short fixed label is kept, never a value we sent."""
    import json as _j
    try: j = _j.loads(body or "{}")
    except Exception: j = {}
    j = j if isinstance(j, dict) else {}
    err = j.get("error")
    code = err if isinstance(err, str) else (err.get("code") if isinstance(err, dict) else "") or j.get("code") or ""
    text = " ".join(str(x) for x in (code, j.get("error_description") or "", j.get("message") or "", (body or "")[:400])).lower()
    from .oauth_connect import _public_code
    label = _public_code(code, f"HTTP {status}")
    if status >= 500 or status == 429 or 300 <= status < 400:
        return "unknown", label
    if any(k in text for k in _CREDS_BAD): return "rejected", label
    if p == "typeform" and status == 401: return "ok", label + " (401 = client accepted, code refused)"   # fake secret -> 400 INVALID_AUTHORIZATION
    if any(k in text for k in _CREDS_OK): return "ok", label
    return "unknown", label

def creds_check(p, *, post=None, record=True):
    """POST a deliberately invalid authorization code with the live client id/secret to p's token endpoint. Returns
    {'creds': ok|rejected|unknown|missing, 'error': label}. Records provider_rejected on 'rejected', clears an earlier credential-check
    rejection on 'ok'. Never returns, logs or stores a credential value."""
    from . import oauth_connect as oc
    if p not in oc.PROV: return {"creds": "unknown", "error": "not a provider"}
    if oc.missing(p): return {"creds": "missing", "error": "missing env: " + ", ".join(oc.missing(p))}
    cid, sec = oc.creds(p)
    try: url = oc._url(p, "token")
    except Exception: return {"creds": "unknown", "error": "no token url"}
    ru = oc.redirect_uri(p, None)
    data = {"grant_type": "authorization_code", "code": "mbang-creds-check-invalid-code", "redirect_uri": ru, "client_id": cid, "client_secret": sec}
    if (oc.PROV[p].get("pkce")): data["code_verifier"] = "v" * 64
    if p == "figma": url, data = oc.FIGMA_REFRESH, {"refresh_token": oc.FIGMA_FAKE_REFRESH, "client_id": cid, "client_secret": sec}
    if post is None:
        import requests
        def post(u, d, as_json, basic):
            hd = {"Accept": "application/json", "User-Agent": PROBE_UA}
            if basic: return requests.post(u, data={k: v for k, v in d.items() if k not in ("client_id", "client_secret")}, auth=(cid, sec), headers=hd, timeout=15, allow_redirects=False)
            return requests.post(u, json=d, headers=hd, timeout=15, allow_redirects=False) if as_json else requests.post(u, data=d, headers=hd, timeout=15, allow_redirects=False)
    try:
        r = post(url, data, p in ("square", "clickfunnels"), p in ("pipedrive", "figma"))
        st = int(getattr(r, "status_code", 0) or 0); body = getattr(r, "text", "") or ""
    except Exception as e:
        return {"creds": "unknown", "error": type(e).__name__}
    if 200 <= st < 300: verdict, label = "unknown", "unexpected 2xx"
    elif p == "figma":
        fv, label = oc.figma_creds_verdict(st, body); verdict = {"accepted": "ok", "rejected": "rejected"}.get(fv, "unknown")
    else: verdict, label = _creds_verdict(p, st, body)
    for v in (sec, cid):   # belt and braces: a provider that echoes what we sent never gets it into a label
        if v and v in label: label = "redacted"
    if record:
        old = _row(p)
        if verdict == "rejected": _put(p, "provider_rejected", CREDS_REASON_PREFIX + f"{oc.PROV[p]['label']} rejects our app credentials ({label}).")
        elif verdict == "ok" and old and old.get("state") in _SOON and str(old.get("reason") or "").startswith(CREDS_REASON_PREFIX): _put(p, "probe_ok", "")
    return {"creds": verdict, "error": label}

def creds_check_all(request=None):
    """Owner diagnostic + startup check: {provider: {creds, error, authorize}} for CREDS_CHECK. Error types only, never values."""
    from . import oauth_connect as oc
    out = {}
    for p in CREDS_CHECK:
        if p not in oc.PROV: continue
        res = creds_check(p)
        r = _row(p) or {}
        res["state"] = r.get("state") or "none"
        res["authorize"] = "rejected: " + str(r.get("reason") or "")[:120] if r.get("state") in _SOON and str(r.get("reason") or "").startswith(PROBE_REASON_PREFIX) else "clean or inconclusive"
        res["member_connect"] = "blocked" if start_blocked(p) else "open"
        if p == "figma" and res.get("creds") != "missing":   # t973u: which env names supply the pair, their lengths, and whether Figma accepts each pair on offer
            try: res["credentials"] = oc.cred_report(p); res["pairs"] = oc.figma_doctor()
            except Exception as e: res["credentials"] = type(e).__name__
        out[p] = res
    return out

# Providers whose authorize page fails in a real browser although the server-side probe (no JavaScript) looks clean. Blocked until a real
# sign-in records ok (record_ok).
BROWSER_FAILED = ("typeform", "close")

def start_blocked(p):
    """A member's Connect is refused (Coming soon) when a live probe or token exchange recorded a rejection, or the provider is still
    review-gated (Google until O-2, TikTok Ads). Static KNOWN notes only change what the row shows."""
    r = _row(p)
    if r and r.get("state") in _SOON: return True
    if p in BROWSER_FAILED and not (r and r.get("state") == "ok"):
        return p not in _NOTE_CLEARED_BY_OWNER or p not in _confirmed()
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

def member_view(cid, v=None, connected=None, *, wiring_map=None):
    """Phase 4: the ONE status a member sees for a connector: connected | available | coming_soon, plus plain text.
    coming_soon = the platform side isn't finished (no app keys on the server, the provider rejects our app, the redirect isn't
    registered, waiting on provider review). Env names and redirect URIs are never part of this."""
    ls = launch_state(cid, v); s = ls["state"]
    if s == "connected" or connected:   # connected = the area's own "ready" flag (what the card shows), when the caller has it
        try:   # Phase H: "Connected" is only said for a connection proven working; otherwise the one thing that is missing
            from . import connector_health as _ch
            h = _ch.health(cid, v)
            if h["state"] != "working":
                return {"status": "connected", "label": h["label"], "text": h["text"], "health": h["state"], "fix": h["fix"]}
        except Exception:
            return {"status": "connected", "label": "Check connection", "text": "Try the read-only test again.",
                    "health": "not_tested", "fix": {"action": "test", "label": "Test connection"}}
        return {"status": "connected", "label": "Connected", "text": "", "health": "working", "fix": None}
    gated = False
    try:   # sweep t981u: the chat card agrees with the Connections page and the start gate (a Connect that would answer 404 is never shown)
        from . import connections as C
        p, _aid = C._wiring(cid)
        gated = bool(p) and p != "meta" and start_blocked(p)
        if C._member_scope():
            # Use the same registration, review and app configuration checks as Connections.
            wiring = (C._wiring_map() if wiring_map is None else wiring_map).get(cid)
            info = C.connect_info(cid, wiring, True, v)
            gated = info.get("available") is False
            if not wiring and info.get("guided") and s == "setup_required" and not gated:
                return {"status": "available", "label": "Not connected", "text": ""}
    except Exception: gated = True
    if gated or s in _SOON or (s == "setup_required" and ls["missing_env"]):
        return {"status": "coming_soon", "label": COMING_SOON, "text": "We're finishing setup with this provider. It will appear here as soon as it's ready."}
    return {"status": "available", "label": "Not connected", "text": ls.get("member_text") or ""}

def member_summary():
    """Every connector with its member status (names only): the Phase 4 status list."""
    from . import connections as C
    v = C._load()
    with C.card_read(v):
        wiring = C._wiring_map()
        return [{"id": cid, "label": c["label"], **member_view(cid, v, wiring_map=wiring),
                 "launch_state": launch_state(cid, v)["state"]} for cid, c in list(C.CONN.items())]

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
