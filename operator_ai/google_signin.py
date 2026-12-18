"""F-011: "Continue with Google" for member sign-up and sign-in (OpenID Connect, authorization-code flow with PKCE).

  GET /api/auth/google/start?intent=signin|signup   -> 302 to Google, with a fresh state + nonce + PKCE verifier kept in a short-lived
                                                       HttpOnly cookie (path /api/auth/google, 10 minutes, SameSite=Lax)
  GET /api/auth/google/callback?code=&state=         -> state must match the cookie (CSRF); the code is exchanged server-to-server with
                                                       the verifier and client secret; the ID token's iss / aud / exp / nonce are checked
                                                       (it came straight from Google's token endpoint over TLS, OIDC core 3.1.3.7)

Rules (Junior, 15 Nov): client id/secret from OPERATOR_GOOGLE_CLIENT_ID / OPERATOR_GOOGLE_CLIENT_SECRET; redirect_uri is built from
OPERATOR_PUBLIC_URL only (never the request's Host). Only email_verified=true is accepted. An email that already signs in to an active
client workspace signs in there (and only there). A new email gets the same workspace creation as /api/signup/verify, only from the
sign-up button (whose text says that continuing accepts the terms). The owner's accounts and addresses are never linked or created:
an address on the never-contact list, a reserved name, or any non-client login is refused. The first Google account (its `sub`) that
signs in to an address is remembered; a different Google account for the same address is refused.
Every failure lands back on the door with a plain message code (#/signin?google=<code>); nothing about which accounts exist leaks
beyond "sign in" vs "create an account". Hidden when the client id is unset (GET /api/signup/mail says google: false).
"""
import base64, hashlib, hmac, json, os, secrets, time
from urllib.parse import urlencode, urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse

from . import auth, db, tenancy

router = APIRouter()
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
ISSUERS = ("https://accounts.google.com", "accounts.google.com")
COOKIE, TTL = "opai_gstate", 600
PATH = "/api/auth/google"


def client_id(): return (os.environ.get("OPERATOR_GOOGLE_CLIENT_ID") or "").strip()
def _secret(): return (os.environ.get("OPERATOR_GOOGLE_CLIENT_SECRET") or "").strip()
def _signing_key():
    """Audit of 596beae5, item 24: the state cookie is signed with OPERATOR_SECRET_KEY and nothing else. It used to fall back to the
    Google client secret and then to the literal "opai", so a deployment without the key signed with a value Google also holds, or
    with a constant anyone can read in this file."""
    return (os.environ.get("OPERATOR_SECRET_KEY") or "").strip()
NO_KEY = "OPERATOR_SECRET_KEY is not set: Google sign-in is off until it is (any long random value; it signs the sign-in state cookie)."
def configured(): return bool(client_id() and _secret() and _base() and _signing_key())   # no signing key = not configured: the button is hidden and start answers "off"
def ready_flag():
    """P9 #6: GOOGLE_OAUTH_READY. Unset -> None (no opinion: the button shows exactly as before when configured); 'true' -> True;
    'false' -> False: the owner has said Google's console isn't ready (redirect_uri_mismatch), so the button is hidden."""
    v = (os.environ.get("GOOGLE_OAUTH_READY") or "").strip().lower()
    return None if not v else v not in ("0", "false", "no", "off")
def enabled(): return configured() and ready_flag() is not False
OFF_MSG = ("Google sign-in isn't available right now. Please sign in or create your account with your email address instead; "
           "it takes a minute and works the same.")
def self_check():
    """Startup line for the owner's logs: names and states only, never values."""
    return {"configured": configured(), "GOOGLE_OAUTH_READY": {None: "unset", True: "true", False: "false"}[ready_flag()], "button_shown": enabled(),
            "redirect_uri_set": bool(_base()), "secret_key_set": bool(_signing_key())}
def _base(): return (os.environ.get("OPERATOR_PUBLIC_URL") or "").strip().rstrip("/")
def redirect_uri(): return _base() + PATH + "/callback"


def _twin(base):
    """C1: the www / bare-domain twin of the public URL, only when that host is configured as served (OPERATOR_ALLOWED_HOSTS)."""
    sp = urlsplit(base); h = (sp.hostname or "").lower()
    if not h or not sp.scheme: return ""
    twin = h[4:] if h.startswith("www.") else "www." + h
    hosts = {x.strip().lower().split("://")[-1].split("/")[0].split(":")[0] for x in os.environ.get("OPERATOR_ALLOWED_HOSTS", "").split(",") if x.strip()}
    return f"{sp.scheme}://{twin}" + (f":{sp.port}" if sp.port else "") if twin in hosts else ""


def oauth_check():
    """C1 / J5: what the owner registers in the Google console. The redirect URI is computed exactly as start() and exchange() send it
    (OPERATOR_PUBLIC_URL + /api/auth/google/callback). Booleans only for the client id and secret: their values are never returned."""
    base = _base(); twin = _twin(base) if base else ""
    sends = redirect_uri() if base else None
    flag = {None: "unset", True: "true", False: "false"}[ready_flag()]
    notes = []
    if not base: notes.append("OPERATOR_PUBLIC_URL is not set, so no redirect URI can be built and the button stays hidden.")
    if not client_id() or not _secret(): notes.append("The Google client id or secret is not set, so the button stays hidden.")
    if not _signing_key(): notes.append(NO_KEY + " The button stays hidden.")
    if flag == "false": notes.append("GOOGLE_OAUTH_READY=false: the button is hidden and the start route shows a friendly page instead of Google.")
    if twin: notes.append("The app only ever sends the first redirect URI; a sign-in started on the other host is moved to it first. "
                          "Registering the second one as well is harmless.")
    # G28: sign-in always asks for basic scopes only; Calendar/Gmail/Sheets/Ads connections are a separate switch (oauth_connect)
    try:
        from . import oauth_connect as _oc; sens = _oc.google_sensitive_on()
    except Exception: sens = False
    if not sens: notes.append("OPERATOR_GOOGLE_SENSITIVE_SCOPES is off: Google is used for sign-in only (openid, email, profile). Calendar, Gmail, "
                              "Sheets and Google Ads connections show 'Rolling out' with an alternative until Google verifies those scopes.")
    return {"switch": flag, "button_shown": enabled(), "sign_in_scopes": ["openid", "email", "profile"], "sensitive_scopes": "on" if sens else "off", "client_id_set": bool(client_id()), "client_secret_set": bool(_secret()),
            "secret_key_set": bool(_signing_key()),
            "public_url_set": bool(base), "redirect_uri": sends,
            "register_redirect_uris": ([sends] + ([twin + PATH + "/callback"] if twin else [])) if sends else [],
            "register_js_origins": ([base] + ([twin] if twin else [])) if base else [], "www_served": bool(twin), "notes": notes}
def _b64(b): return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _door(code, view="signin"):
    target = "signin?connect=crm&" if view == "signin-crm" else f"{view}?"
    r = RedirectResponse(f"/#/{target}google={code}", status_code=302)
    r.delete_cookie(COOKIE, path=PATH)
    return r


def _sign(v):
    key = _signing_key()
    if not key: raise RuntimeError(NO_KEY)   # fail closed: nothing is signed, and nothing signed with an old fallback verifies
    return hmac.new(key.encode(), v.encode(), hashlib.sha256).hexdigest()[:32]


@router.get(PATH + "/start")
def start(request: Request, intent: str = "signin"):
    if ready_flag() is False:   # P9 #6: a friendly page, not a redirect into Google's refusal
        from fastapi.responses import HTMLResponse
        return HTMLResponse("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'><title>Sign in</title>"
                            f"<body style='font-family:system-ui;max-width:520px;margin:12vh auto;padding:0 16px'><p>{OFF_MSG}</p>"
                            "<p><a href='/#/signin'>Sign in with email</a> &middot; <a href='/#/signup'>Create an account</a></p></body>", status_code=200)
    if not enabled(): return _door("off")
    # Only a fixed purpose goes into the signed state cookie. No caller-provided redirect URL.
    intent = intent if intent in ("signup", "signin-crm") else "signin"
    twin = _twin(_base())
    if twin and (request.url.hostname or "").lower() == (urlsplit(twin).hostname or ""):
        # C1: started on the www/bare twin. Hop to the public URL first so the state cookie lives on the host Google sends the callback to.
        return RedirectResponse(_base() + PATH + "/start?intent=" + intent, status_code=302)
    state, nonce, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(16), secrets.token_urlsafe(48)
    q = {"client_id": client_id(), "redirect_uri": redirect_uri(), "response_type": "code", "scope": "openid email profile",
         "state": state, "nonce": nonce, "code_challenge": _b64(hashlib.sha256(verifier.encode()).digest()), "code_challenge_method": "S256",
         "prompt": "select_account", "access_type": "online"}
    val = ".".join((state, nonce, verifier, intent, str(int(time.time()))))
    r = RedirectResponse(AUTH_URL + "?" + urlencode(q), status_code=302)
    r.set_cookie(COOKIE, val + "." + _sign(val), max_age=TTL, path=PATH, httponly=True, samesite="lax", secure=auth.COOKIE_SECURE)
    return r


@router.get("/api/owner/google-oauth-check")
def owner_check(u=Depends(auth.require("google_oauth_check"))):
    """C1 / J5: the platform owner's self-check (owner workspace, owner role). Client workspaces get 403, signed-out callers 401."""
    if tenancy.is_client(): raise HTTPException(403, "Not available in this workspace")
    return oauth_check()


def _read_cookie(request):
    raw = request.cookies.get(COOKIE) or ""
    parts = raw.split(".")
    if len(parts) != 6: return None
    val, sig = ".".join(parts[:5]), parts[5]
    if not _signing_key(): return None   # no key: no cookie can be valid
    if not hmac.compare_digest(sig, _sign(val)): return None
    state, nonce, verifier, intent, ts = parts[:5]
    try:
        if time.time() - int(ts) > TTL: return None
    except ValueError: return None
    return {"state": state, "nonce": nonce, "verifier": verifier, "intent": intent}


def _claims(id_token):
    try:
        body = id_token.split(".")[1]; body += "=" * (-len(body) % 4)
        return json.loads(base64.urlsafe_b64decode(body.encode()))
    except Exception:
        return None


def exchange(code, verifier):
    """Server-to-server code exchange (patched in tests with a fake token endpoint). Returns the token response JSON."""
    import httpx
    r = httpx.post(TOKEN_URL, data={"code": code, "client_id": client_id(), "client_secret": _secret(), "redirect_uri": redirect_uri(),
                                     "grant_type": "authorization_code", "code_verifier": verifier}, timeout=15)
    if r.status_code != 200: raise ValueError(f"token endpoint {r.status_code}")
    return r.json()


def _links():
    tenancy.reg_exec("CREATE TABLE IF NOT EXISTS google_links(email TEXT PRIMARY KEY, sub TEXT, tid TEXT, created REAL)", write=True)


def _sub_ok(email, sub):
    _links()
    row = tenancy.reg_exec("SELECT sub FROM google_links WHERE email=?", (email,), one=True)
    return not row or row.get("sub") == sub


def _link(email, sub, tid):
    _links()
    tenancy.reg_exec("INSERT OR IGNORE INTO google_links(email,sub,tid,created) VALUES(?,?,?,?)", (email, sub, tid, time.time()), write=True)


def _owner_address(email):
    """Never link or create for the owner's own / reserved / suppressed addresses (fails closed)."""
    try:
        from . import action_safety
        if action_safety.never_contact(email): return True
    except Exception:
        return True
    reserved = {x.strip().lower() for x in os.environ.get("OPERATOR_PUBLIC_LOGIN_USERS", "owner-live").split(",") if x.strip()}
    return email in reserved or email.split("@")[0].startswith(("owner", "admin", "demo", "sample"))


def _audit(action, detail):
    try:
        with db.use(db.DB): db.audit("google_signin", action, "google", detail[:160])
    except Exception: pass


def _owner_user():
    """The platform owner's own sign-in row in the owner database: the row named with the owner's Google address if there is one, else
    the most recently used real (non-demo) owner-role row that isn't a reserved public login."""
    from . import vip_access
    rows = db.q("SELECT * FROM users WHERE role='owner' AND demo=0") or []
    reserved = {x.strip().lower() for x in os.environ.get("OPERATOR_PUBLIC_LOGIN_USERS", "owner-live").split(",") if x.strip()}
    for r in rows:
        if str(r.get("username") or "").strip().lower() == vip_access.OWNER_GOOGLE_EMAIL: return r
    rows = [r for r in rows if str(r.get("username") or "").strip().lower() not in reserved]
    rows.sort(key=lambda r: (-float(r.get("last_login") or 0), int(r.get("id") or 0)))
    return rows[0] if rows else None


def _owner_signin(email, sub, view):
    """Junior, 11 Dec 2026: "Let me join with google sign up". The owner's own Google address (vip_access.OWNER_GOOGLE_EMAIL, exact match,
    verified by Google above) signs in to the platform owner account, in the owner database, exactly like the password sign-in does
    (auth._session, no workspace prefix). Never creates a member workspace for it. The first Google account (sub) is pinned; a different
    one is refused. An owner account with two-factor on is refused here (two-factor is never skipped) and signs in with its password and code."""
    if not _sub_ok(email, sub): _audit("google_refused_sub", "different Google account for the owner address"); return _door("not_here", view)
    with db.use(db.DB):
        u = _owner_user()
        if not u: _audit("google_owner_missing", "no owner sign-in row"); return _door("not_here", view)
        from . import mfa
        if mfa.enabled(u):
            db.audit(u["username"], "google_refused_mfa", f"user:{u['id']}", "owner")
            return _door("mfa", "signin-crm" if view == "signin-crm" else "signin")
        t = auth._session(u, "")
        db.audit(u["username"], "signed_in_google_owner", f"user:{u['id']}", "owner")
    _link(email, sub, "owner")
    r = RedirectResponse("/oauth/crm/start?area=ghl_full" if view == "signin-crm" else "/", status_code=302)
    r.delete_cookie(COOKIE, path=PATH)
    r.set_cookie("opai_session", t, httponly=True, samesite="lax", secure=auth.COOKIE_SECURE, max_age=int(auth.SESSION_TTL))   # as app._set_session_cookie
    return r


@router.get(PATH + "/callback")
def callback(request: Request, code: str = "", state: str = "", error: str = ""):
    from . import buyer
    ck = _read_cookie(request)
    if not enabled(): return _door("off")
    matched = ck and state and state.isascii() and hmac.compare_digest(ck["state"], state)
    if error: return _door("cancelled", "signin-crm" if matched and ck["intent"] == "signin-crm" else "signin")
    if not matched: _audit("google_state_mismatch", "state/cookie mismatch"); return _door("expired")
    view = ck["intent"] if ck["intent"] in ("signup", "signin-crm") else "signin"
    if not code: return _door("failed", view)
    try:
        tok = exchange(code, ck["verifier"])
    except Exception as e:
        _audit("google_exchange_failed", type(e).__name__); return _door("failed", view)
    c = _claims(str((tok or {}).get("id_token") or "")) or {}
    aud = c.get("aud"); aud = aud if isinstance(aud, list) else [aud]
    if c.get("iss") not in ISSUERS or client_id() not in aud or float(c.get("exp") or 0) < time.time() or c.get("nonce") != ck["nonce"] or not c.get("sub"):
        _audit("google_token_invalid", "iss/aud/exp/nonce"); return _door("failed", view)
    if c.get("email_verified") not in (True, "true"): return _door("unverified", view)
    email = str(c.get("email") or "").strip().lower()
    if not buyer.EMAIL_RX.match(email): return _door("unverified", view)
    from . import vip_access
    if vip_access.is_owner_google_email(email): return _owner_signin(email, str(c["sub"]), view)   # Junior 11 Dec 2026: the owner's own Google
    if _owner_address(email): _audit("google_refused_reserved", "reserved/never-contact address"); return _door("not_here", view)
    if not _sub_ok(email, str(c["sub"])): _audit("google_refused_sub", "different Google account for this address"); return _door("not_here", view)
    t = tenancy.login_tenant(email)
    if t:
        if t.get("kind") != "client" or t.get("status") != "active" or t.get("id") == buyer.SAMPLE_TID: return _door("not_here", view)
        with tenancy.use(t):
            u = db.q("SELECT * FROM users WHERE username=? AND demo=0", (email,), one=True)
            if not u: return _door("not_here", view)
            from . import mfa
            if mfa.enabled(u):   # sweep: two-factor is never skipped; this account signs in with its password and code
                db.audit(email, "google_refused_mfa", f"user:{email}", ""); return _door("mfa", "signin-crm" if view == "signin-crm" else "signin")
            db.audit(email, "signed_in_google", f"user:{email}", "")
        _link(email, str(c["sub"]), t["id"])
        r = RedirectResponse("/oauth/crm/start?area=ghl_full" if view == "signin-crm" else "/", status_code=302); r.delete_cookie(COOKIE, path=PATH)
        buyer._set_cookie(r, buyer._session_in(t, u)); return r
    if view == "signin-crm": return _door("not_here", view)
    if not buyer._username_free(email): _audit("google_refused_taken", "address belongs to a non-member login"); return _door("not_here", view)
    if view != "signup": return _door("no_account", "signup")      # a new address only from the sign-up button (terms accepted there)
    if not buyer.SIGNUP_ENABLED(): return _door("closed", "signup")
    try: buyer._limit(request, "signup_google", buyer.SIGNUP_PER_IP_HOUR()); buyer._check_daily_cap()   # P1-SEC-3: same limits as e-mail sign-up
    except Exception: return _door("busy", "signup")
    display = str(c.get("name") or email.split("@")[0])[:80].strip() or email.split("@")[0]
    business = (display.split(" ")[0] or "My") + "'s business"
    password = secrets.token_urlsafe(32) + "!aA9"      # never shown: they sign in with Google, or set one with a reset link
    t, u, tid = buyer._provision_member(email, password, display, business, via="google")
    _link(email, str(c["sub"]), tid)
    buyer._abuse_note(request, tid, email, {}, email=email, verified=True)
    from . import legal; legal.record_acceptance(email, tid, via="google_signup")
    r = RedirectResponse("/", status_code=302); r.delete_cookie(COOKIE, path=PATH)
    buyer._set_cookie(r, buyer._session_in(t, u)); return r
