"""Buyer accounts: what a coaching / course business sees when it buys the product (platform chrome says "MBang AI"; their own business name brands their workspace and the pages they publish).

Public (no session):
  POST /api/signup/request   ask for access (stored for the owner to review; nothing is sent anywhere)
  POST /api/signup           create a NEW, isolated client workspace with an invite code; the buyer sets their own password
  POST /api/signup/start     no-code path (P18): name + email -> a single-use verification link via the mail boundary (signup_mail.py);
                             neutral answer either way, no token in the response (except the labelled dev transport outside production)
  POST /api/signup/verify    the link's token + chosen password -> the workspace is created now (verification = activation), signed in
  POST /api/auth/reset/start, /api/auth/reset/verify   password reset by email link (same table/token rules); recovery codes still work
  POST /api/join             a team member or student joins a workspace with a one-time join code from its owner
  POST /api/auth/sample      look around the clearly-labelled sample workspace (example data only) as one role
Client workspace (session bound to that workspace's own database, operator_ai/app.py):
  /api/tenant/setup          guided first-run wizard (business, voice, knowledge, integrations, team)
  /api/tenant/kb             the workspace's OWN knowledge (docs, transcripts, pasted pages); the course KB is never available
  /api/tenant/team           invite / remove team members and students
  /api/tenant/billing        plan status (payments not connected)
Owner (the course owner's real account only):
  /api/buyers                workspaces, access requests, invite codes

Isolation: every client workspace is its own SQLite file + directory (tenancy.py). Nothing here reads the owner database except
to check that a new username is not already taken."""
import base64, hashlib, json, re, secrets, threading, time
from pathlib import Path
from fastapi import APIRouter, Body, Depends, HTTPException, Request, Response
from . import auth, db, settings, tenancy

router = APIRouter()
USER_RX = re.compile(r"^[a-z0-9][a-z0-9._-]{2,39}$")
EMAIL_RX = re.compile(r"^[a-z0-9][a-z0-9._%+-]{0,63}@[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,}$")   # ux1: members sign in with their email
PW_MIN = 10
def _pw_ok(password, username):
    return isinstance(password, str) and PW_MIN <= len(password) <= 200 and password.lower() != username and len(set(password)) >= 5
SAMPLE_TID = "sample-studio"
SAMPLE_ROLES = ("owner", "setter", "coach", "student")
TEAM_ROLES = ("coach", "setter", "closer", "student")
KB_MAX_FILES, KB_MAX_CHARS = 200, 400_000
SIGNUP_ENABLED = lambda: __import__("os").environ.get("OPERATOR_BUYER_SIGNUP", "1") == "1"
STEPS = ("business", "voice", "knowledge", "integrations", "team")
INTEGRATIONS = ("meta_ads", "google_calendar", "ghl", "whatsapp", "telegram", "slack", "twilio", "voice", "mailbox", "stripe")

# ------------------------------------------------------------------ small helpers
_RL, _RLL = {}, threading.Lock()
def client_ip(request):
    """The connecting IP. X-Forwarded-For is only believed from loopback (the public proxy, which strips any client-sent value and adds
    the real one); a direct caller can't pick its own rate-limit bucket by sending the header."""
    ip, src = _client_ip_src(request)
    _note_ip_source(src)
    return ip

_IP_SRC_LOGGED = set()
def _note_ip_source(src):
    """v4 B2: say once per worker (in the server log) which header gave client_ip, so it can be read on live."""
    if src in _IP_SRC_LOGGED: return
    _IP_SRC_LOGGED.add(src)
    print(f"client_ip source: {src}", flush=True)

def _client_ip_src(request):
    ip = request.client.host if request.client else "?"
    for hdr in _ip_headers():
        # G2: on Render every request passes Cloudflare's edge, which OVERWRITES CF-Connecting-IP with the visitor's address (also when
        # the owner's own Cloudflare sits in front), so a client can't pick it and no proxy-hop count has to be guessed.
        # SW-1: Render does not always pass CF-Connecting-IP on; its edge sets True-Client-IP instead. Without it the hop rule below took
        # the last X-Forwarded-For entry, which is the edge hop (it rotates per request), so the sign-in lock never filled up.
        v = (request.headers.get(hdr) or "").strip()
        if v: return v[:64], hdr
    hops = _trusted_hops()
    if hops:
        # G2: Render's edge proxy (and any proxy in front of it, counted by OPERATOR_TRUSTED_PROXY_HOPS) APPENDS the address it saw.
        # Only those last N entries were written by proxies we trust; everything to their left is whatever the client sent. uvicorn's
        # --forwarded-allow-ips * makes request.client.host the LEFTMOST (forgeable) entry, so it is never used for limits here.
        parts = [p.strip() for p in (request.headers.get("x-forwarded-for") or "").split(",") if p.strip()]
        if parts: return parts[-min(hops, len(parts))][:64], f"x-forwarded-for hop {hops}"
    if ip in ("127.0.0.1", "::1", "testclient"):
        fwd = (request.headers.get("x-forwarded-for") or "").split(",")[-1].strip()
        if fwd: return fwd[:64], "x-forwarded-for via loopback"
    return ip, "socket"
def _ip_headers():
    """G2 / SW-1: the edge-set client-IP headers to trust, in order. OPERATOR_CLIENT_IP_HEADER wins ("off" disables); on Render it
    defaults to cf-connecting-ip then true-client-ip (both written by Render's edge); elsewhere none."""
    import os as _o
    v = (_o.environ.get("OPERATOR_CLIENT_IP_HEADER") or "").strip().lower()
    if v in ("off", "none", "0"): return ()
    if v: return tuple(x.strip() for x in v.split(",") if x.strip())
    return ("cf-connecting-ip", "true-client-ip") if _o.environ.get("RENDER") else ()
def _ip_header():
    """Kept for callers that want one name: the first trusted header (or "")."""
    h = _ip_headers(); return h[0] if h else ""
def _trusted_hops():
    """G2: how many proxies in front of the app append to X-Forwarded-For. OPERATOR_TRUSTED_PROXY_HOPS wins (e.g. 2 with Cloudflare
    proxying in front of Render); on Render it defaults to 1 (Render's edge); elsewhere 0 (only the local public proxy, below)."""
    import os as _o
    v = (_o.environ.get("OPERATOR_TRUSTED_PROXY_HOPS") or "").strip()
    if v.isdigit(): return min(int(v), 5)
    return 1 if _o.environ.get("RENDER") else 0
def _limit(request, bucket, n, window=3600):
    key = (bucket, client_ip(request)); now = time.time()
    with _RLL:
        xs = [x for x in _RL.get(key, []) if now - x < window]
        if len(xs) >= n: raise HTTPException(429, "Too many attempts from this connection. Try again later.", headers={"Retry-After": str(int(window - (now - xs[0])) + 1)})
        xs.append(now); _RL[key] = xs
        if len(_RL) > 20000: _RL.clear()

def _h(code): return hashlib.sha256(("opai-invite|" + (code or "").strip()).encode()).hexdigest()
def _s(p, k, n=200): v = p.get(k, ""); return v.strip()[:n] if isinstance(v, str) else ""
def _set_cookie(resp, t, remember=True):
    resp.set_cookie("opai_session", t, httponly=True, samesite="lax", secure=auth.COOKIE_SECURE, max_age=int(auth.SESSION_TTL) if remember else None)

def _username_free(u):
    u = u.lower()
    if tenancy.reg_exec("SELECT 1 FROM logins WHERE username=?", (u,), one=True): return False
    import os
    reserved = {x.strip().lower() for x in os.environ.get("OPERATOR_PUBLIC_LOGIN_USERS", "owner-live").split(",") if x.strip()}
    if u in reserved or u.startswith(("owner", "demo", "sample", "admin")): return False
    for p in db.each():
        with db.use(p):
            try:
                if db.q("SELECT 1 FROM users WHERE lower(username)=?", (u,), one=True): return False
            except Exception: pass
    return True

def _check_new_account(p):
    """The sign-in name is the member's email (ux1), or a classic username when one is given."""
    username, password = _s(p, "username", 60).lower(), p.get("password", "")
    email = _s(p, "email", 120).lower()
    display = _s(p, "display", 80)
    if not display: raise HTTPException(400, "Enter your name")
    if not username and email:
        if not EMAIL_RX.match(email): raise HTTPException(400, "Enter a valid email address, like you@yourbusiness.com")
        username = email
    elif not username: raise HTTPException(400, "Enter your email address")
    elif not (USER_RX.match(username) or EMAIL_RX.match(username)):
        raise HTTPException(400, "Username: 3-40 characters, lower-case letters, numbers, dot, dash or underscore")
    if not isinstance(password, str) or len(password) < PW_MIN or len(password) > 200: raise HTTPException(400, f"Password: use at least {PW_MIN} characters")
    if not _pw_ok(password, username): raise HTTPException(400, "That password is too easy to guess. Mix in a few different characters.")
    if not _username_free(username): raise HTTPException(409, "There's already an account with that email. Sign in instead, or reset your password.")
    return username, password, display

def _slug(name):
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:20].strip("-")
    if not s or not s[0].isalpha(): s = "ws-" + s
    s = s if len(s) >= 3 else s + "-ws"
    if s.startswith("sample"): s = "ws-" + s
    return f"{s[:22].rstrip('-')}-{secrets.token_hex(2)}"

def _session_in(t, u_row):
    with tenancy.use(t): return auth._session(u_row, prefix=f"T.{t['id']}.")

def _client():
    t = tenancy.current()
    if not t or t.get("kind") != "client": raise HTTPException(403, "Only inside a client workspace")
    return t
def _sample(): t = tenancy.current() or {}; return t.get("id") == SAMPLE_TID
def _no_sample_writes():
    if _sample(): raise HTTPException(403, "This is the shared sample workspace: settings, team and knowledge are read-only here. Create your own workspace to change them.")

R = auth.require

def init_team_tables():
    db.x("""CREATE TABLE IF NOT EXISTS team_invites(code_hash TEXT PRIMARY KEY, hint TEXT, role TEXT, display TEXT, email TEXT, created REAL,
            expires REAL, used_at REAL, used_by TEXT, revoked INTEGER DEFAULT 0, by TEXT)""")

# ------------------------------------------------------------------ public
@router.post("/api/signup/request")
def signup_request(request: Request, p: dict = Body(...)):
    _limit(request, "request", 5)
    name, email, business, msg = _s(p, "name", 80), _s(p, "email", 120), _s(p, "business", 120), _s(p, "message", 1000)
    if not name or not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email): raise HTTPException(400, "Enter your name and a valid email")
    ip = hashlib.sha256(client_ip(request).encode()).hexdigest()[:16]
    tenancy.reg_exec("INSERT INTO access_requests(name,email,business,message,created,status,ip_hash) VALUES(?,?,?,?,?,?,?)",
                     (name, email, business, msg, time.time(), "new", ip), write=True)
    return {"ok": True, "message": "Thanks. Your request is saved for review; you'll get an invite code if it's approved. Nothing has been charged."}

def _use_community(code):
    """Atomically take one use of a community code. Returns its hint, or None if the code isn't a live community code."""
    if not code: return None
    n = tenancy.reg_exec("UPDATE community_codes SET uses=uses+1 WHERE code_hash=? AND revoked=0 AND uses<max_uses AND (expires IS NULL OR expires>?)",
                         (_h(code), time.time()), write="rowcount")
    if not n: return None
    r = tenancy.reg_exec("SELECT hint FROM community_codes WHERE code_hash=?", (_h(code),), one=True)
    return (r or {}).get("hint") or "?"
def _unuse_community(code):
    tenancy.reg_exec("UPDATE community_codes SET uses=MAX(0,uses-1) WHERE code_hash=?", (_h(code),), write=True)

MEMBER_AI_BUDGET = lambda: int(__import__("os").environ.get("OPERATOR_MEMBER_AI_BUDGET", "500000") or 0)
def _new_recovery(username, kind="personal", days=None):
    code = ("RC-" if kind == "personal" else "RESET-") + secrets.token_urlsafe(12)
    tenancy.reg_exec("INSERT OR REPLACE INTO recovery(username,kind,code_hash,created,expires) VALUES(?,?,?,?,?)",
                     (username, kind, _h("rc|" + code), time.time(), time.time() + days * 86400 if days else None), write=True)
    return code

@router.post("/api/signup")
def signup(request: Request, resp: Response, p: dict = Body(...)):
    if not SIGNUP_ENABLED(): raise HTTPException(403, "Sign-up is closed right now. Request access instead.")
    _limit(request, "signup", SIGNUP_PER_IP_HOUR())   # P1-SEC-3: 10/h per IP by default (each sign-up grants free AI credits)
    code, business = _s(p, "invite", 80), _s(p, "business", 80)
    if not code: raise HTTPException(400, "Enter your invite code")
    if not p.get("accept_terms"): raise HTTPException(400, "Please confirm you've read the terms and privacy notice")
    if not business:   # ux1: the business name is asked in onboarding, not at the door
        business = (_s(p, "display", 60).split(" ")[0] or "My") + "'s business"
    if len(business) < 2: raise HTTPException(400, "Enter your business name")
    inv = tenancy.reg_exec("SELECT * FROM invites WHERE code_hash=?", (_h(code),), one=True)
    if inv and (inv.get("used_at") or (inv.get("expires") and inv["expires"] < time.time())): inv = None
    if not inv:
        c = tenancy.reg_exec("SELECT * FROM community_codes WHERE code_hash=?", (_h(code),), one=True)
        if not c or c["revoked"] or (c["expires"] and c["expires"] < time.time()) or c["uses"] >= c["max_uses"]:
            raise HTTPException(403, "That code isn't valid (or it's used up or expired). Check it with whoever shared it, or request access.")
    username, password, display = _check_new_account(p)
    _check_signup_email(username)
    hint = None
    if inv:   # security-audit S-03: one-time invite claimed atomically before provisioning (two racing sign-ups can't both use it)
        if tenancy.reg_exec("UPDATE invites SET used_at=? WHERE code_hash=? AND used_at IS NULL", (time.time(), _h(code)), write="rowcount") != 1:
            raise HTTPException(403, "That code isn't valid (or it's used up or expired). Check it with whoever shared it, or request access.")
    if not inv:
        hint = _use_community(code)
        if not hint: raise HTTPException(403, "That community code has just been used up. Ask whoever shared it for a new one.")
    try:
        t, u, tid = _provision_member(username, password, display, business, via="community" if hint else "invite", hint=hint or "",
                                      after=(lambda tid: tenancy.reg_exec("UPDATE invites SET used_at=?, used_tid=? WHERE code_hash=?", (time.time(), tid, _h(code)), write=True)) if inv else None)
    except Exception:
        if hint: _unuse_community(code)
        if inv: tenancy.reg_exec("UPDATE invites SET used_at=NULL WHERE code_hash=? AND used_tid IS NULL", (_h(code),), write=True)
        raise
    _abuse_note(request, tid, username, p)
    from . import legal; legal.record_acceptance(username, tid, via="signup")   # launch C2: which terms wording was accepted
    rc = _new_recovery(username)
    _set_cookie(resp, _session_in(t, u))
    return {"ok": True, "tenant": {"id": tid, "name": business}, "recovery_code": rc,
            "recovery_note": "Save this recovery code somewhere safe. It's the only way to reset your password yourself (no email is used). It's shown only now."}

def _abuse_note(request, tid, username, p, email="", verified=False):
    """Billing v2 B10: remember this sign-up's IP / device / email as HMACs (abuse.py) for the welcome-credit checks. Never blocks sign-up."""
    try:
        from . import abuse
        email = email or (username if "@" in username else "")
        abuse.note_signup(tid, username, client_ip(request), email, str(p.get("device") or "")[:200])
        if verified: abuse.mark_email_verified(tid, username, email)
    except Exception:
        pass

# ---------------------------------------------------------------- P1-SEC-3: sign-up abuse limits (every sign-up grants free AI credits)
def _env_int(name, default):
    try: return max(1, int((__import__("os").environ.get(name) or "").strip() or default))
    except ValueError: return default
SIGNUP_PER_IP_HOUR = lambda: _env_int("OPERATOR_SIGNUP_PER_IP_HOUR", 10)   # was 150; tests and a big live workshop can raise it
SIGNUP_DAILY_CAP = lambda: _env_int("OPERATOR_SIGNUP_DAILY_CAP", 200)
DISPOSABLE_MSG = "Please sign up with a permanent email address (temporary inbox services can't be used)."
CAP_DAY_MSG = "New sign-ups are paused for today. Please try again tomorrow, or request access instead."
_CAP_NOTICE = {"day": None}

def _signup_blocked_domains():
    v = __import__("os").environ.get("OPERATOR_SIGNUP_BLOCKED_DOMAINS") or ""
    return {d.strip().lower().lstrip("@") for d in v.split(",") if d.strip()}

def disposable_email(email):
    """A throwaway-inbox domain (abuse.disposable_domains.txt) or one the owner listed in OPERATOR_SIGNUP_BLOCKED_DOMAINS."""
    e = str(email or "").strip().lower()
    if "@" not in e: return False
    d = e.rsplit("@", 1)[-1]
    extra = _signup_blocked_domains()
    if d in extra or any(d.endswith("." + x) for x in extra): return True
    try:
        from . import abuse; return abuse.disposable(e)
    except Exception: return False

def _check_signup_email(email):
    if disposable_email(email): raise HTTPException(400, DISPOSABLE_MSG)

def signups_last_day(now=None):
    now = now or time.time()
    r = tenancy.reg_exec("SELECT COUNT(*) n FROM tenants WHERE kind='client' AND created>?", (now - 86400,), one=True)
    return int((r or {}).get("n") or 0)

def _check_daily_cap(now=None):
    """Global cap on new member workspaces in any 24 hours (OPERATOR_SIGNUP_DAILY_CAP, default 200). At the cap the visitor gets a
    plain 503 and the owner is told once per day: an in-app notice plus an ops alert (nothing is sent when no alert sink is set)."""
    n, cap = signups_last_day(now), SIGNUP_DAILY_CAP()
    if n < cap: return
    day = time.strftime("%Y-%m-%d", time.gmtime(now or time.time()))
    if _CAP_NOTICE["day"] != day:
        _CAP_NOTICE["day"] = day
        title = f"Sign-ups paused: {n} new workspaces in 24 hours reached the daily cap of {cap}"
        try:
            from . import notifications
            with db.use(db.DB):
                for o in db.q("SELECT username FROM users WHERE role='owner' AND demo=0"):
                    notifications.add(o["username"], title, href="#/buyers", kind="warn",
                                      body="New sign-ups are refused until the count drops under the cap. Raise OPERATOR_SIGNUP_DAILY_CAP if this is real demand.")
                db.audit("signup", "signup_daily_cap", "signup", title)
        except Exception as e:
            from . import ops_alerts; ops_alerts.report("signup.cap_notice", e)
        try:
            from . import ops_alerts; ops_alerts.alert("signup_cap", title)
        except Exception: pass
    raise HTTPException(503, CAP_DAY_MSG)

def _provision_member(username, password, display, business, via, hint="", after=None):
    """Create one isolated client workspace owned by `username` (shared by the invite, community and verified-email paths).
    Returns (tenant row, user row, tid). `after(tid)` runs once the workspace exists (e.g. marking an invite used)."""
    _check_daily_cap()   # P1-SEC-3: every path (invite, community, email, Google) counts against the global daily cap
    if not tenancy.claim_login(username):   # t972u: two racing sign-ups for one name -> one account, one 409 (was an IntegrityError 500)
        raise HTTPException(409, "There's already an account with that email. Sign in instead, or reset your password.")
    try: out = _provision_claimed(username, password, display, business, via, hint, after)
    except BaseException:
        tenancy.release_login_claim(username); raise
    try:   # 8 Dec: one alert email per new member, to the owner account only (owner_signup_alert). Never delays or fails the sign-up.
        from . import owner_signup_alert
        owner_signup_alert.notify(username, display, via, out[2], tenant=out[0])
    except Exception: pass
    return out

def _new_workspace_id(business):
    # Same business names can collide on a short random suffix. Never reuse a
    # workspace or repeat provisioning after a partial signup.
    for _ in range(5):
        tid = _slug(business)
        if not tenancy.get(tid): return tid
    raise HTTPException(409, "Couldn't create a new workspace. Please try again.")


def _provision_claimed(username, password, display, business, via, hint="", after=None):
    tid = _new_workspace_id(business)
    t = tenancy.provision(tid, business, kind="client", kb_scope="own", owner_username=username, owner_password=password, brand=business, by="signup")
    with tenancy.use(t):
        from . import schema
        schema.init_bound(); init_team_tables()
        db.x("UPDATE users SET display=? WHERE username=?", (display, username))
        settings.put("setup_progress", {}, by=username); settings.put("business", {"name": business}, by=username)
        if MEMBER_AI_BUDGET() > 0: settings.put("ai_token_budget", MEMBER_AI_BUDGET(), by="signup")   # AI answers on; spend is capped by the credits wallet + daily limits
        try:
            from . import credits; credits.balance()   # opens the wallet: the plan's monthly credit allowance is granted now
        except Exception: pass
        u = db.q("SELECT * FROM users WHERE username=?", (username,), one=True)
    if after: after(tid)
    tenancy.add_login(username, tid)
    tenancy.reg_exec("INSERT OR REPLACE INTO signups VALUES(?,?,?,?,?)", (username, tid, via, hint or "", time.time()), write=True)
    try:   # L-41: an owner-set launch grant for new members lands at sign-up (idempotent; a later Credits read retries a failure)
        from . import credit_grants as _cg; _cg.apply_for(tid)
    except Exception: pass
    if via != "community" and tenancy.programme_default_for_new():   # P9 #5: owner setting, default OFF (Junior decides)
        try: tenancy.set_programme(tid, True, by="signup:PROGRAMME_DEFAULT_FOR_NEW_MEMBERS")
        except Exception: pass
    return t, u, tid

# ------------------------------------------------------------------ invitation-free sign-up: email -> single-use link -> password (P18)
# Email verification IS activation: the workspace is created only when the link is used. The API answer is the same whether or not the
# address can be used (no account enumeration). Only the token's sha256 is stored; the token itself goes to signup_mail.send and nowhere else.
TOKEN_TTL_MIN = lambda: max(5, int(__import__("os").environ.get("OPERATOR_SIGNUP_TOKEN_MIN", "60") or 60))
EMAIL_REISSUE_MAX = 3            # link re-requests per address per window before we stop re-issuing (answer stays neutral)
NEUTRAL_START = "If that address can be used, we've sent a link. Check your inbox (and spam) and open it within the hour."
NEUTRAL_RESET = "If that address has an account, we've sent a reset link. Check your inbox (and spam) and open it within the hour."
# Audit LD-01 (14 Nov): never say "we've sent" when nothing was sent.
CAP_MSG = "You've asked for several links in the last hour. Use the newest email we sent, or try again in about {mins} minutes."
BLOCKED_MSG = "This email address can't be used for a member account here. Please use a different address."

RETRY_MSG = "We couldn't check this address right now. Try again in a minute."
RESET_BLOCKED_MSG = "This address can't receive email from us. Use a different address, or your recovery code if you saved one."
EXISTS_GAP_S = 3600

def _blocked(email):
    """True: never-contact address. None: the check itself failed (F-010: logged at ERROR, owner told, visitor asked to retry;
    still fail-closed, nothing is sent). False: fine."""
    try:
        from . import action_safety
        return bool(action_safety.never_contact(email))
    except Exception as e:
        import logging
        logging.getLogger("operator_ai.signup").error("signup_block_check_failed: %s", type(e).__name__)
        _owner_notice("Sign-up address check failed", f"The never-contact check raised {type(e).__name__}; a visitor was asked to try again.")
        return None

def _existing_member(email):
    try:
        t = tenancy.login_tenant(email)
        return bool(t and t.get("kind") == "client" and t.get("status") == "active")
    except Exception: return False

def _send_exists(request, email):
    """F-010: sign-up with an address that already has an account -> one 'You already have an account' email an hour (sign-in and
    reset links, no token). The visitor sees the same neutral screen either way (no account enumeration)."""
    now = time.time()
    row = tenancy.reg_exec("SELECT created FROM pending_signups WHERE email_lower=? AND kind='exists'", (email,), one=True)
    if row and row.get("created") and now - float(row["created"]) < EXISTS_GAP_S: return False
    tenancy.reg_exec("""INSERT INTO pending_signups(email_lower,kind,token_hash,created,expires,attempts,ip_hash,revoked) VALUES(?,?,NULL,?,?,1,?,0)
                        ON CONFLICT(email_lower,kind) DO UPDATE SET created=excluded.created, expires=excluded.expires, ip_hash=excluded.ip_hash""",
                     (email, "exists", now, now + EXISTS_GAP_S, _ip_hash(request)), write=True)
    from . import signup_mail
    try: r = signup_mail.send("exists", email, signup_mail.signin_link(request))
    except signup_mail.NotConfigured as e: r = {"transport": "provider", "delivered": False, "reason": str(e), "not_configured": True}
    except Exception as e: r = {"transport": "provider", "delivered": False, "reason": type(e).__name__}
    if r.get("transport") == "provider" and "accepted" in r: _record_mail("exists", email, r)
    if _config_refused(r):   # same answer as a new address would get: nothing leaks about which addresses have accounts
        _MAIL_BROKEN["until"] = time.time() + MAIL_BROKEN_S
        _owner_notice("Sign-up mail is refused by the provider" if r.get("config") else "Sign-up mail is not configured",
                      "A visitor's sign-in reminder could not be sent because the mail settings were refused. Nothing was sent.")
        raise HTTPException(503, signup_mail.MAIL_OFF)
    return True

def _cap_out(email, kind):
    """The cap answer, with the minutes until the hour window ends (the newest link stays valid)."""
    row = tenancy.reg_exec("SELECT created FROM pending_signups WHERE email_lower=? AND kind=?", (email, kind), one=True) or {}
    mins = max(1, int((3600 - (time.time() - float(row.get("created") or time.time()))) // 60) + 1)
    return {"ok": True, "capped": True, "message": CAP_MSG.format(mins=mins), "expires_minutes": TOKEN_TTL_MIN()}
_TOKEN_RX = re.compile(r"^(SU|PR)-[A-Za-z0-9_-]{20,80}$")

def _th(token): return hashlib.sha256(("opai-pending|" + (token or "").strip()).encode()).hexdigest()
def _ip_hash(request): return hashlib.sha256(client_ip(request).encode()).hexdigest()[:16]

def _email_can_start(email, kind):
    """May this address start a `kind` flow? signup: nobody may already sign in with it, it must not be reserved and it must not be on the
    never-contact list. reset: it must be an active client member. The caller never tells the visitor which check failed."""
    if not EMAIL_RX.match(email or ""): return False
    try:
        from . import action_safety
        if action_safety.never_contact(email): return False     # owner's own / suppressed addresses: nothing is ever sent to them
    except Exception: return False                                # fail closed
    if kind == "signup": return _username_free(email)
    t = tenancy.login_tenant(email)
    return bool(t and t.get("kind") == "client" and t.get("status") == "active")

def _owner_notice(title, body=""):
    """In-app note for the real owner account(s) (never an outgoing message). Best effort: never fails the visitor's request."""
    try:
        from . import notifications
        with db.use(db.DB):
            for o in db.q("SELECT username FROM users WHERE role='owner' AND demo=0"):
                notifications.add(o["username"], title, href="#/buyers", kind="warn", body=body)
            db.audit("signup_mail", "mail_not_configured", "signup_mail", title)
    except Exception: pass

def _issue_pending(request, email, kind, display="", business=""):
    """Create or re-issue the single-use token for (email, kind). Returns the raw token, or None when the per-address cap is reached
    (old token stays revoked either way, so a flood of requests leaves at most ONE live token per address)."""
    now = time.time(); ttl = TOKEN_TTL_MIN() * 60
    row = tenancy.reg_exec("SELECT * FROM pending_signups WHERE email_lower=? AND kind=?", (email, kind), one=True)
    attempts = 0
    if row and row.get("created") and now - row["created"] < 3600 and not row.get("consumed_at"):
        attempts = int(row.get("attempts") or 0)
        if attempts >= EMAIL_REISSUE_MAX:
            return None   # audit LD-01c: the cap no longer revokes the newest emailed link
    token = ("SU-" if kind == "signup" else "PR-") + secrets.token_urlsafe(24)
    if row and row.get("token_hash") and not row.get("consumed_at"): _mark_replaced(row["token_hash"])   # master I-1: the old link says "replaced"
    tenancy.reg_exec("""INSERT INTO pending_signups(email_lower,kind,token_hash,display,business,created,expires,attempts,consumed_at,tid,ip_hash,revoked)
                        VALUES(?,?,?,?,?,?,?,?,NULL,NULL,?,0)
                        ON CONFLICT(email_lower,kind) DO UPDATE SET token_hash=excluded.token_hash, display=excluded.display, business=excluded.business,
                        created=CASE WHEN pending_signups.created IS NOT NULL AND ?-pending_signups.created<3600 AND pending_signups.consumed_at IS NULL THEN pending_signups.created ELSE excluded.created END,
                        expires=excluded.expires, attempts=?, consumed_at=NULL, tid=NULL, ip_hash=excluded.ip_hash, revoked=0""",
                     (email, kind, _th(token), display, business, now, now + ttl, 1, _ip_hash(request), now, attempts + 1), write=True)
    return token

REPLACED = "This link was replaced by a newer one. Open the newest email, or request a new link."
def _replaced_db():
    tenancy.reg_exec("CREATE TABLE IF NOT EXISTS pending_replaced(token_hash TEXT PRIMARY KEY, at REAL)", write=True)
def _mark_replaced(h):
    try:
        _replaced_db(); tenancy.reg_exec("INSERT OR REPLACE INTO pending_replaced(token_hash,at) VALUES(?,?)", (h, time.time()), write=True)
        tenancy.reg_exec("DELETE FROM pending_replaced WHERE at<?", (time.time() - 7 * 86400,), write=True)
    except Exception: pass
def _was_replaced(h):
    try: _replaced_db(); return bool(tenancy.reg_exec("SELECT 1 FROM pending_replaced WHERE token_hash=?", (h,), one=True))
    except Exception: return False

BOUNCED = "We couldn't deliver email to that address before. Check it's spelled right, or use a different address."

def _record_mail(kind, email, r):
    """What the provider said, for the owner's audit trail: accepted is not delivered. The address is hashed; the link is never recorded."""
    try:
        with db.use(db.DB):
            state = "accepted" if r.get("accepted") else ("unknown" if r.get("accepted") is None else "refused")
            db.audit("signup_mail", f"signup_mail_{state}", f"address:{_th(email)[:16]}", f"{kind} via {r.get('provider') or 'provider'}; message {r.get('message_id') or 'no id'}; delivery not known")
    except Exception: pass

def _mail_off(kind):
    """No transport can deliver a link: tell the owner, and tell the visitor plainly (503). No token is issued."""
    from . import signup_mail
    _owner_notice("Sign-up mail is not configured", f"A visitor asked for a {kind} link but no mail transport is set (OPERATOR_SIGNUP_MAIL). They were told email isn't set up.")
    raise HTTPException(503, signup_mail.MAIL_OFF)

MAIL_BROKEN_S = 900
_MAIL_BROKEN = {"until": 0.0}
def _config_refused(r):
    """The mail transport can't send to ANY address (not configured, or the provider refused our key/sender)."""
    return r.get("transport") == "off" or bool(r.get("config")) or bool(r.get("not_configured"))
def _mail_broken():
    return time.time() < _MAIL_BROKEN["until"]
def _check_mail(kind):
    """Before any address-specific step: when mail is off (or the provider refused our settings in the last 15 min), every address
    gets the same MAIL_OFF answer, so the reply leaks nothing about which addresses exist."""
    from . import signup_mail
    if not signup_mail.ready() or _mail_broken(): _mail_off(kind)

def _hand_to_mail(request, kind, email, token, hint):
    """Give the token to the mail boundary. Returns the dev echo (token + link) only when signup_mail.dev_tokens_visible().
    A config refusal (NotConfigured, provider 401/403, SMTP login refused) revokes the token, tells the owner and answers MAIL_OFF
    (503) instead of "we've sent a link"; the same answer then goes to every address for MAIL_BROKEN_S."""
    from . import signup_mail
    link = signup_mail.link_for(kind, token, request)
    try: r = signup_mail.send(kind, email, link, hint)
    except signup_mail.NotConfigured as e:
        r = {"transport": "provider", "delivered": False, "reason": str(e), "not_configured": True}
    if _config_refused(r):
        _MAIL_BROKEN["until"] = time.time() + MAIL_BROKEN_S
        try: tenancy.reg_exec("UPDATE pending_signups SET revoked=1 WHERE token_hash=?", (_th(token),), write=True)
        except Exception: pass
        if r.get("transport") == "provider" and "accepted" in r: _record_mail(kind, email, r)
        _owner_notice("Sign-up mail is refused by the provider" if r.get("config") else "Sign-up mail is not configured",
                      f"A visitor asked for a {kind} link but the mail settings were refused ({str(r.get('reason') or 'not configured')[:120]}). "
                      "Nothing was sent; visitors are told email isn't set up until it works again.")
        raise HTTPException(503, signup_mail.MAIL_OFF)
    if r.get("transport") == "off" or (r.get("transport") == "provider" and not r.get("delivered") and "accepted" not in r):
        _owner_notice("Sign-up mail is not configured", f"A visitor asked for a {kind} link but no mail transport is set (OPERATOR_SIGNUP_MAIL). The link was not sent.")
    elif r.get("transport") == "provider" and not r.get("accepted") and not r.get("delivered"):
        _owner_notice("Sign-up mail failed", f"A visitor asked for a {kind} link but it may not have gone out: {str(r.get('reason') or 'no reason given')[:160]}. They can ask again.")
    if r.get("transport") == "provider" and "accepted" in r:
        _record_mail(kind, email, r)
    if "before, so nothing was sent" in str(r.get("reason") or ""):   # master I-1: a bounced address is told plainly; never a silent retry
        return {"ok": False, "delivered": False, "message": BOUNCED}
    if signup_mail.dev_tokens_visible() and r.get("transport") == "dev":
        return {"dev_only": True, "dev_note": "DEV transport: this token is shown only because OPERATOR_SIGNUP_MAIL=dev on a non-production server. Nothing was emailed.",
                "dev_token": token, "dev_link": link}
    return {}

@router.get("/api/signup/mail")
def signup_mail_state():
    """Public: whether sign-up / reset email can be sent, so the forms can say so up front. No provider names or settings."""
    from . import signup_mail
    ok = signup_mail.ready() and not _mail_broken()   # 17 Nov: same 15-minute circuit as the POSTs, so the form never says "ready" while they 503
    from . import google_signin
    return {"ready": ok, "message": None if ok else signup_mail.MAIL_OFF, "google": google_signin.enabled()}

@router.post("/api/signup/start")
def signup_start(request: Request, p: dict = Body(...)):
    """Step 1 of the no-code path: name + email (+ optional business, terms). Always the same neutral 200 unless the input is malformed."""
    if not SIGNUP_ENABLED(): raise HTTPException(403, "Sign-up is closed right now. Request access instead.")
    _limit(request, "signup_start", int(__import__("os").environ.get("OPERATOR_SIGNUP_START_PER_IP_HOUR", "30")))
    email = _s_exact(p, "email", 120, "Email").lower()
    display, business = _s_exact(p, "display", 80, "Your name"), _s_exact(p, "business", 80, "Business name")
    if not display: raise HTTPException(400, "Enter your name")
    if not EMAIL_RX.match(email): raise HTTPException(400, "Enter a valid email address, like you@yourbusiness.com")
    if not p.get("accept_terms"): raise HTTPException(400, "Please confirm you've read the terms and privacy notice")
    _check_signup_email(email); _check_daily_cap()   # P1-SEC-3: no throwaway inboxes; no link mailed once today's cap is reached
    _check_mail("sign-up")   # honest: never "we've sent a link" when nothing can be sent (or the provider refused our settings)
    if not business: business = (display.split(" ")[0] or "My") + "'s business"
    out = {"ok": True, "message": NEUTRAL_START, "expires_minutes": TOKEN_TTL_MIN(), "mail_hint": mail_hint()}
    blk = _blocked(email) if EMAIL_RX.match(email or "") else False
    if blk is None: return {"ok": False, "retry": True, "message": RETRY_MSG}                              # F-010: check failed, say so
    if blk: return {"ok": False, "blocked": True, "message": BLOCKED_MSG}   # LD-01a: say so
    if not _email_can_start(email, "signup"):                       # existing account or reserved: same answer, no token
        if _existing_member(email): _send_exists(request, email)    # F-010: the real owner of the address hears about it
        return out
    token = _issue_pending(request, email, "signup", display, business)
    if not token: return _cap_out(email, "signup")                   # LD-01c: honest cap answer
    out.update(_hand_to_mail(request, "signup", email, token, business))
    return out

NEUTRAL_RESEND = "If that address is waiting to finish signing up, we've sent a fresh link. Any earlier link stops working."

def _s_exact(p, k, n, label):
    """F-3: what the visitor typed, whitespace-trimmed, stored exactly; too long is refused with a message, never cut silently."""
    v = p.get(k, ""); v = v.strip() if isinstance(v, str) else ""
    if len(v) > n: raise HTTPException(400, f"{label}: use {n} characters or fewer")
    return v

def mail_hint():
    """F-5: who the sign-up email comes from and its subject, from the same compose() the mail uses. Identical for every address, so it
    says nothing about which accounts exist. The sender address is read (never changed) and left out when it isn't set."""
    import os
    from . import signup_mail
    m = signup_mail.compose("signup", "")
    h = {"from_name": m["from_name"]}
    a = (os.environ.get("OPERATOR_SIGNUP_MAIL_FROM") or "").strip()
    if a: h["from_address"] = a
    h["subject"] = m["subject"]
    return h

@router.post("/api/signup/resend")
def signup_resend(request: Request, p: dict = Body(...)):
    """Master I-1: "Resend the email". One live link per address: the new one replaces the old, which then says it was replaced.
    Same neutral answer whether or not the address has a sign-up waiting (no account enumeration)."""
    if not SIGNUP_ENABLED(): raise HTTPException(403, "Sign-up is closed right now. Request access instead.")
    _limit(request, "signup_resend", int(__import__("os").environ.get("OPERATOR_SIGNUP_START_PER_IP_HOUR", "30")))
    email = _s(p, "email", 120).lower()
    if not EMAIL_RX.match(email): raise HTTPException(400, "Enter a valid email address, like you@yourbusiness.com")
    _check_mail("sign-up")
    out = {"ok": True, "message": NEUTRAL_RESEND, "expires_minutes": TOKEN_TTL_MIN(), "mail_hint": mail_hint()}
    row = tenancy.reg_exec("SELECT * FROM pending_signups WHERE email_lower=? AND kind='signup'", (email,), one=True)
    if not row or row.get("consumed_at") or not _email_can_start(email, "signup"): return out
    token = _issue_pending(request, email, "signup", row.get("display") or "", row.get("business") or "")
    if not token: return _cap_out(email, "signup")
    out.update(_hand_to_mail(request, "signup", email, token, row.get("business") or ""))
    return out

def _take_token(token, kind):
    """Validate and atomically consume a pending token. Returns the row. 400 on a malformed token, 403 on unknown / expired / replayed / revoked."""
    if not isinstance(token, str) or not _TOKEN_RX.match(token.strip()): raise HTTPException(400, "That link isn't complete. Open the link from the email again.")
    token = token.strip()
    if token[:2] != ("SU" if kind == "signup" else "PR"): raise HTTPException(400, "That link is for a different step.")
    now = time.time(); h = _th(token)
    row = tenancy.reg_exec("SELECT * FROM pending_signups WHERE token_hash=? AND kind=?", (h, kind), one=True)
    dead = "That link has expired or was already used. Request a new one."
    if not row and _was_replaced(h): raise HTTPException(400, REPLACED)
    if not row or row.get("revoked") or row.get("consumed_at") or not row.get("expires") or row["expires"] < now: raise HTTPException(403, dead)
    # exactly one caller wins: a concurrent duplicate sees rowcount 0 and fails closed
    n = tenancy.reg_exec("UPDATE pending_signups SET consumed_at=? WHERE token_hash=? AND kind=? AND consumed_at IS NULL AND revoked=0 AND expires>?",
                         (now, h, kind, now), write="rowcount")
    if n != 1: raise HTTPException(403, dead)
    return row

def _peek_token(token):
    """C-16: the same checks as _take_token, never consuming. Returns the kind ("signup" | "reset")."""
    if not isinstance(token, str) or not _TOKEN_RX.match(token.strip()): raise HTTPException(400, "That link isn't complete. Open the link from the email again.")
    token = token.strip(); kind = "signup" if token[:2] == "SU" else "reset"; h = _th(token)
    row = tenancy.reg_exec("SELECT revoked, consumed_at, expires FROM pending_signups WHERE token_hash=? AND kind=?", (h, kind), one=True)
    if not row and _was_replaced(h): raise HTTPException(400, REPLACED)
    if not row or row.get("revoked") or row.get("consumed_at") or not row.get("expires") or row["expires"] < time.time():
        raise HTTPException(403, "That link has expired or was already used. Request a new one.")
    return kind

@router.post("/api/auth/link/check")
def link_check(request: Request, p: dict = Body(...)):
    """C-16: the door checks the emailed link before Step 3 says the email is verified. Read-only; the token is in the body, not the URL."""
    _limit(request, "link_check", 60)
    return {"ok": True, "kind": _peek_token((p or {}).get("token", ""))}

def _untake_token(row):
    tenancy.reg_exec("UPDATE pending_signups SET consumed_at=NULL WHERE email_lower=? AND kind=? AND tid IS NULL", (row["email_lower"], row["kind"]), write=True)

@router.post("/api/signup/verify")
def signup_verify(request: Request, resp: Response, p: dict = Body(...)):
    """Step 2: the link's token + the member's chosen password -> their own workspace, signed in, recovery code shown once."""
    if not SIGNUP_ENABLED(): raise HTTPException(403, "Sign-up is closed right now. Request access instead.")
    _limit(request, "signup_verify", 30)
    token, password = p.get("token", ""), p.get("password", "")
    if not isinstance(token, str) or not token.strip(): raise HTTPException(400, "That link isn't complete. Open the link from the email again.")
    if not isinstance(password, str) or len(password) < PW_MIN or len(password) > 200: raise HTTPException(400, f"Password: use at least {PW_MIN} characters")
    row = _take_token(token, "signup")
    email = row["email_lower"]
    if not _pw_ok(password, email):
        _untake_token(row); raise HTTPException(400, "That password is too easy to guess. Mix in a few different characters.")
    if not _username_free(email):                                    # an account appeared since the link was requested (e.g. via an invite)
        raise HTTPException(409, "There's already an account with that email. Sign in instead, or reset your password.")
    display, business = row.get("display") or email.split("@")[0], row.get("business") or (email.split("@")[0] + "'s business")
    try:
        t, u, tid = _provision_member(email, password, display, business, via="email",
                                      after=lambda tid: tenancy.reg_exec("UPDATE pending_signups SET tid=? WHERE email_lower=? AND kind='signup'", (tid, email), write=True))
    except Exception:
        _untake_token(row); raise
    _abuse_note(request, tid, email, p, email=email, verified=True)
    from . import legal; legal.record_acceptance(email, tid, via="email_signup")
    rc = _new_recovery(email)
    _set_cookie(resp, _session_in(t, u))
    return {"ok": True, "tenant": {"id": tid, "name": business}, "recovery_code": rc, "verified": True,
            "recovery_note": "Your email is verified and your workspace is ready. Save this recovery code somewhere safe: it resets your password even if email is down. It's shown only now."}

@router.post("/api/auth/reset/start")
def reset_start(request: Request, p: dict = Body(...)):
    """Password reset by email: neutral answer; a single-use reset link goes to the mail boundary only for an active member address."""
    _limit(request, "reset_start", 20)
    email = _s(p, "email", 120).lower()
    if not EMAIL_RX.match(email): raise HTTPException(400, "Enter the email address you sign in with")
    _check_mail("password reset")
    out = {"ok": True, "message": NEUTRAL_RESET, "expires_minutes": TOKEN_TTL_MIN()}
    blk = _blocked(email)
    if blk is None: return {"ok": False, "retry": True, "message": RETRY_MSG}
    if blk: return {"ok": False, "blocked": True, "message": RESET_BLOCKED_MSG}   # F-010: honest, same as sign-up blocked
    if not _email_can_start(email, "reset"): return out
    token = _issue_pending(request, email, "reset")
    if not token: return _cap_out(email, "reset")
    t = tenancy.login_tenant(email) or {}
    out.update(_hand_to_mail(request, "reset", email, token, t.get("name", "")))
    return out

@router.post("/api/auth/reset/verify")
def reset_verify(request: Request, resp: Response, p: dict = Body(...)):
    """Use a reset link: new password, every old session signed out, token consumed, new recovery code. The recovery-code reset still works."""
    _limit(request, "reset_verify", 30)
    token, password = p.get("token", ""), p.get("password", "")
    if not isinstance(token, str) or not token.strip(): raise HTTPException(400, "That link isn't complete. Open the link from the email again.")
    if not isinstance(password, str) or len(password) < PW_MIN or len(password) > 200: raise HTTPException(400, f"Password: use at least {PW_MIN} characters")
    row = _take_token(token, "reset")
    email = row["email_lower"]
    if not _pw_ok(password, email):
        _untake_token(row); raise HTTPException(400, "That password is too easy to guess. Mix in a few different characters.")
    t = tenancy.login_tenant(email)
    if not t or t.get("kind") != "client" or t.get("status") != "active": raise HTTPException(403, "That account isn't available. Ask the workspace owner.")
    with tenancy.use(t):
        u = db.q("SELECT * FROM users WHERE username=? AND demo=0", (email,), one=True)
        if not u: raise HTTPException(403, "That account isn't available. Ask the workspace owner.")
        db.x("UPDATE users SET pw=? WHERE id=?", (auth.hashpw(password), u["id"])); db.x("DELETE FROM sessions WHERE user_id=?", (u["id"],))
        db.audit(email, "password_reset", f"user:{email}", "email_link")
        auth.forget_devices(email)   # B2: a reset also ends every device's way round the account lock
        from . import mfa as _mfa   # master e3: a password reset never skips the second factor; sign in again with the code
        tok = None if _mfa.enabled(u) else auth._session(u, prefix=f"T.{t['id']}.")
    auth.clear_failures(client_ip(request), email)
    if tok: _set_cookie(resp, tok)
    if tok:   # P0-12: the browser that proved the mailbox is this account's one known device now (never without a session: e3)
        kd = auth.remember_device(email)
        if kd: resp.set_cookie(auth.DEVICE_COOKIE, kd, httponly=True, samesite="lax", secure=auth.COOKIE_SECURE, max_age=auth.DEVICE_TTL)
    return {"ok": True, "signed_in": bool(tok), "recovery_code": _new_recovery(email),
            "recovery_note": "Your password is changed and other devices are signed out. Here's a NEW recovery code (the old one no longer works). Save it; it's shown only now."}

@router.post("/api/join")
def join(request: Request, resp: Response, p: dict = Body(...)):
    _limit(request, "join", 10)
    if not p.get("accept_terms"): raise HTTPException(400, "Please confirm you've read the terms and privacy notice")   # Phase 4: every sign-up path
    code = _s(p, "code", 120)
    tid, _, secret = code.partition(".")
    t = tenancy.get(tid) if tid and secret else None
    if not t or t.get("kind") != "client" or t.get("status") != "active" or tid == SAMPLE_TID: raise HTTPException(403, "That join code isn't valid. Ask your workspace owner for a new one.")
    with tenancy.use(t):
        init_team_tables()
        inv = db.q("SELECT * FROM team_invites WHERE code_hash=?", (_h(code),), one=True)
        bad = "That join code isn't valid (used, revoked or expired). Ask your workspace owner for a new one."
        if not inv or inv["used_at"] or inv["revoked"] or (inv["expires"] and inv["expires"] < time.time()): raise HTTPException(403, bad)
    username, password, display = _check_new_account(p)   # sweep: only after a real unused code, so a made-up code can't probe which emails have accounts
    with tenancy.use(t):
        # security-audit S-03: claim the one-time code atomically BEFORE the account is made. Two joins racing on one code used to
        # both pass the check above and both create an account; now exactly one claim wins and the other is refused.
        if db.xn("UPDATE team_invites SET used_at=?, used_by=? WHERE code_hash=? AND used_at IS NULL AND COALESCE(revoked,0)=0",
                 (time.time(), username, _h(code))) != 1: raise HTTPException(403, bad)
        sid = None
        if inv["role"] == "student":
            sid = db.x("INSERT INTO students(name,email,niche,offer,joined,stage,goal,last_checkin,demo,profile) VALUES(?,?,?,?,?,?,?,?,0,?)",
                       (display, inv["email"] or "", "", "", time.strftime("%Y-%m-%d"), "onboarding", "", None, "{}"))
        try: auth.create_user(username, inv["role"], display, pw=password, student_id=sid, demo=False)
        except Exception:
            db.x("UPDATE team_invites SET used_at=NULL, used_by=NULL WHERE code_hash=? AND used_by=?", (_h(code), username)); raise
        db.audit(username, "team_joined", f"user:{username}", inv["role"])
        from . import legal; legal.record_acceptance(username, tid, via="join")
        u = db.q("SELECT * FROM users WHERE username=?", (username,), one=True)
    tenancy.add_login(username, tid)
    _set_cookie(resp, _session_in(t, u))
    return {"ok": True, "tenant": {"id": tid, "name": t["name"]}, "role": inv["role"], "recovery_code": _new_recovery(username),
            "recovery_note": "Save this recovery code somewhere safe. It's the only way to reset your password yourself (no email is used). It's shown only now."}

_RESET_FAILS = {}
@router.post("/api/auth/reset")
def reset_password(request: Request, resp: Response, p: dict = Body(...)):
    """Reset a member password WITHOUT email: the personal recovery code from sign-up, or a one-time reset code the course owner
    issued (24 h). Wrong codes are rate-limited per connection and per username. Every old session is signed out."""
    _limit(request, "reset", 10)
    username, code, password = (_s(p, "username", 120) or _s(p, "email", 120)).lower(), _s(p, "code", 80), p.get("password", "")
    now = time.time()
    with _RLL:
        fails = [x for x in _RESET_FAILS.get(username, []) if now - x < 3600]; _RESET_FAILS[username] = fails
        if len(fails) >= 5: raise HTTPException(429, "Too many wrong codes for this username. Try again in an hour or ask the workspace owner for a reset code.")
    t = tenancy.login_tenant(username) if username else None
    row = None
    if t and code:
        for kind in ("personal", "owner"):
            r = tenancy.reg_exec("SELECT * FROM recovery WHERE username=? AND kind=?", (username, kind), one=True)
            if r and secrets.compare_digest(r["code_hash"], _h("rc|" + code)) and (not r["expires"] or r["expires"] > now): row = r; break
    if not row or t.get("kind") != "client" or t.get("status") != "active":
        with _RLL: _RESET_FAILS.setdefault(username, []).append(now)
        raise HTTPException(403, "That email (or username) and recovery code don't match. Check the code you saved at sign-up, or ask the workspace owner for a reset code.")
    if not _pw_ok(password, username):
        raise HTTPException(400, f"Choose a stronger password: at least {PW_MIN} characters, with a few different ones")
    with tenancy.use(t):
        u = db.q("SELECT * FROM users WHERE username=? AND demo=0", (username,), one=True)
        if not u: raise HTTPException(403, "That username and recovery code don't match.")
        db.x("UPDATE users SET pw=? WHERE id=?", (auth.hashpw(password), u["id"])); db.x("DELETE FROM sessions WHERE user_id=?", (u["id"],))
        db.audit(username, "password_reset", f"user:{username}", row["kind"])
        auth.forget_devices(username)   # B2: a reset also ends every device's way round the account lock
        from . import mfa as _mfa   # master e3: a password reset never skips the second factor; sign in again with the code
        tok = None if _mfa.enabled(u) else auth._session(u, prefix=f"T.{t['id']}.")
    if row["kind"] == "owner": tenancy.reg_exec("DELETE FROM recovery WHERE username=? AND kind='owner'", (username,), write=True)
    auth.clear_failures(client_ip(request), username)
    if tok: _set_cookie(resp, tok)
    return {"ok": True, "signed_in": bool(tok), "recovery_code": _new_recovery(username),
            "recovery_note": "Your password is changed and other devices are signed out. Here's a NEW recovery code (the old one no longer works). Save it; it's shown only now."}

@router.get("/api/auth/sample")
def sample_available():
    """Public: is the sample workspace set up here? The sign-in screen hides "Explore sample" when it isn't (stress test 12 Nov 2026: 404 for every role)."""
    from .public_edge import public_host
    if public_host(): return {"available": False}   # launch v2 CP-01 L1: no shared sample/demo sign-in on the public site
    t = tenancy.get(SAMPLE_TID)
    return {"available": bool(t and t.get("status") == "active")}

@router.post("/api/auth/sample")
def sample_login(request: Request, resp: Response, p: dict = Body(...)):
    from .public_edge import public_host
    if public_host(): raise HTTPException(404, "Not Found")   # launch v2 CP-01 L1
    _limit(request, "sample", 60)
    role = p.get("role", "owner")
    if role not in SAMPLE_ROLES: raise HTTPException(400, "role must be one of " + ", ".join(SAMPLE_ROLES))
    t = tenancy.get(SAMPLE_TID)
    if not t or t.get("status") != "active": raise HTTPException(404, "The sample workspace isn't set up on this server")
    with tenancy.use(t):
        u = db.q("SELECT * FROM users WHERE role=? AND username LIKE 'sample-%' ORDER BY id LIMIT 1", (role,), one=True)
    if not u: raise HTTPException(404, "No sample account for that role")
    try:   # tidy up: visitor builds older than the sample TTL are deleted (seeded examples are never touched)
        from . import sample_scope
        with tenancy.use(t): sample_scope.purge_expired()
    except Exception: pass
    _set_cookie(resp, _session_in(t, u)); return {"ok": True, "tenant": {"id": SAMPLE_TID, "name": t["name"]}, "role": role}

# ------------------------------------------------------------------ setup wizard
def _kb_dir():
    t = _client(); d = tenancy.tenant_dir(t["id"]) / "kb"; d.mkdir(exist_ok=True); return d

def _integrations():
    from . import connections
    st = {c["id"]: c for c in connections.status()}
    out = []
    for cid in INTEGRATIONS:
        c = st.get(cid)
        if not c: continue
        mode = "key saved" if c["ready"] else "practice mode"
        out.append({"id": cid, "label": c["label"], "mode": mode, "ready": c["ready"], "how": c["how"].replace("Junior's OK", "your OK").replace("Junior", "the workspace owner"),
                    "fields": c["fields"], "tested": bool((c.get("last_test") or {}).get("ok")),
                    "note": "Live sending stays switched off. Everything runs as practice drafts until you connect a key and approve each action."})
    return out

def _setup_derived(biz, pers, kb, team, integ, user=None):
    """Fix 13 Nov (onboarding P1): one story. A step is done when what it asks for is already saved, by this page OR the guided
    onboarding (business name + offer, a voice set, a document, a teammate, a tested key), so Get started never says 0 of 5
    while the answers are there."""
    from . import voice_style as vs
    onb_voice = False; onb_done = False
    if user:
        try:
            from . import member_onboard as mo
            m = mo._mine(user); onb_voice = bool((m.get("steps") or {}).get("voice"))
            onb_done = bool(m.get("done")) and not m.get("skipped")
        except Exception: pass
    own = lambda k, dflt: bool(str(pers.get(k) or "").strip()) and str(pers.get(k) or "").strip() != str(dflt).strip()   # changed from the stock default
    return {"business": bool(str(biz.get("name") or "").strip() and str(biz.get("offer") or "").strip()),
            "voice": onb_voice or own("speaking_style", vs.NEUTRAL_SPEAKING_STYLE) or own("instructions", vs.NEUTRAL_INSTRUCTIONS),
            "knowledge": bool(kb), "integrations": any(i.get("tested") or i.get("ready") for i in integ), "team": team > 1}, onb_done

def _setup_state(user=None):
    from . import console
    prog = settings.get("setup_progress", {}) or {}
    biz = settings.get("business", {}) or {}
    pers = console.personality()
    kb = [x for x in _kb_dir().glob("**/*") if x.is_file() and x.suffix in (".md", ".txt")]
    team = db.q("SELECT COUNT(*) n FROM users WHERE demo=0", one=True)["n"]
    integ = _integrations()
    have, onb_done = _setup_derived(biz, pers, kb, team, integ, user)
    return {"steps": [{"key": k, "done": bool(prog.get(k)) or have.get(k, False)} for k in STEPS],
            "finished": bool(prog.get("done")) or (onb_done and have["business"]),
            "business": _setup_business_view(user, biz) if user else {k: biz.get(k, "") for k in ("name", "offer", "icp", "audience", "price", "goal")},
            "voice": {k: pers.get(k) for k in ("assistant_name", "owner_display_name", "speaking_style", "instructions", "no_answer_message")},
            "voice_rules": pers.get("rules", []), "knowledge_docs": len(kb), "team_members": team, "integrations": integ,
            "sample": _sample(), "ai": {"budget": int(settings.get("ai_token_budget", 0) or 0),
                                         "note": "Answers are quoted straight from your own material."}}

# P9 addendum L2: "Get started > Your business" wrote only settings["business"], while every builder, the Business profile screen and
# onboarding read the workers profile (profiles table), so a save there changed nothing the member could see. Now the same save writes
# the profile too (one source of truth), and the screen reads the profile first, so both screens always show the same values.
SETUP_TO_PROFILE = {"name": "business_name", "offer": "offer", "icp": "avatar", "audience": "channels", "goal": "goal_90d"}
_CUR_SYM = (("NZ$", "NZD"), ("A$", "AUD"), ("C$", "CAD"), ("£", "GBP"), ("€", "EUR"), ("$", "USD"))

def _price_parts(txt):
    """'£1,500 programme' -> (1500, 'GBP'); '1500' -> (1500, None); 'on application' -> (None, None). Never guesses a currency."""
    import re as _re
    s = str(txt or ""); m = _re.search(r"(\d[\d,]*(?:\.\d+)?)\s*(k)?\b", s, _re.I)
    if not m: return None, None
    try: n = float(m.group(1).replace(",", "")) * (1000 if m.group(2) else 1)
    except ValueError: return None, None
    cur = next((c for sym, c in _CUR_SYM if sym in s), None)
    for code in ("GBP", "USD", "EUR", "AUD", "CAD", "NZD"):
        if _re.search(rf"\b{code}\b", s, _re.I): cur = code
    return (int(n) if n == int(n) else n), cur

def _setup_to_profile(user, biz, stage=None):
    from . import workers
    upd = {dst: biz.get(src) for src, dst in SETUP_TO_PROFILE.items() if (biz.get(src) or "").strip()}
    n, cur = _price_parts(biz.get("price"))
    if n is not None: upd["price"] = n
    old = workers.get_profile(user)["data"]
    if cur and not old.get("currency"): upd["currency"] = cur
    if stage in {k for k, _ in workers.CHOICES["stage"]}: upd["stage"] = stage
    upd["_provenance"] = {k: "setup:business" for k in upd}
    try: workers.put_profile(user, upd, user)
    except ValueError: pass   # a malformed number never blocks the settings save; the Business profile screen validates it

def _setup_business_view(user, biz):
    """What the Get started form shows: the profile's current value first (it is what the builders use), else the old setting."""
    from . import workers
    try: prof = workers.get_profile(user)["data"]
    except Exception: prof = {}
    out = {k: biz.get(k, "") for k in ("name", "offer", "icp", "audience", "price", "goal")}
    for src, dst in SETUP_TO_PROFILE.items():
        if prof.get(dst) not in (None, ""): out[src] = str(prof[dst])
    if prof.get("price") not in (None, "") and _price_parts(out.get("price"))[0] != prof["price"]:   # keep "£1,500 programme" when it still matches
        out["price"] = workers.money(prof, prof["price"]) if hasattr(workers, "money") else str(prof["price"])
    if prof.get("stage"): out["stage"] = prof["stage"]
    return out

@router.get("/api/tenant/setup")
def setup_get(u=Depends(R("setup"))): return _setup_state(u["username"])

@router.post("/api/tenant/setup")
def setup_post(p: dict = Body(...), u=Depends(R("setup"))):
    _no_sample_writes()
    from . import console
    step = p.get("step"); data = p.get("data") or {}
    if step not in STEPS + ("done", "reopen"): raise HTTPException(400, "unknown step")
    prog = dict(settings.get("setup_progress", {}) or {})
    if step == "business":
        biz = {k: (_s(data, k, 600) if k in ("offer", "icp", "audience") else _s(data, k, 120)) for k in ("name", "offer", "icp", "audience", "price", "goal")}
        if len(biz["name"]) < 2: raise HTTPException(400, "Enter your business name")
        from .runtime import scrub
        biz = {k: scrub(v) for k, v in biz.items()}
        settings.put("business", biz, by=u["username"]); settings.put("brand", biz["name"], by=u["username"])
        _setup_to_profile(u["username"], biz, data.get("stage"))
        tenancy.reg_exec("UPDATE tenants SET name=? WHERE id=?", (biz["name"], _client()["id"]), write=True)
        cur = console.personality()
        if cur.get("assistant_name", "").endswith(" assistant") or not (settings.get("personality", {}) or {}).get("assistant_name"):
            console.set_personality({"owner_display_name": biz["name"], "assistant_name": f"{biz['name'][:60]} assistant"}, u["username"])
    elif step == "voice":
        tone = data.get("tone") or data.get("speaking_style")
        if tone:
            from . import workers
            try: workers.put_profile(u["username"], {"tone": str(tone)[:300]}, u["username"])
            except Exception: pass
        keep = {k: data[k] for k in ("assistant_name", "owner_display_name", "instructions", "no_answer_message") if k in data}
        try:
            if keep: console.set_personality(keep, u["username"])
        except ValueError as e: raise HTTPException(400, str(e))
    if step == "reopen": prog.pop("done", None)
    else: prog[step] = time.time()
    settings.put("setup_progress", prog, by=u["username"]); db.audit(u["username"], "setup_step", f"setup:{step}", "")
    return _setup_state(u["username"])

@router.post("/api/tenant/voice/reset")
def voice_reset(u=Depends(R("setup"))):
    _no_sample_writes()
    from . import console
    d = console.client_defaults(); console.set_personality({k: d[k] for k in ("assistant_name", "owner_display_name", "speaking_style", "instructions", "no_answer_message")}, u["username"])
    return _setup_state()

# ------------------------------------------------------------------ own knowledge
def _safe_name(title, ext=".md"):
    base = re.sub(r"[^\w\- ]", "", title or "").strip().replace(" ", "_")[:60] or f"doc_{secrets.token_hex(3)}"
    return base + ext

def _kb_list():
    d = _kb_dir(); out = []
    links = _links()
    for x in sorted(d.glob("*")):
        if not x.is_file() or x.suffix not in (".md", ".txt"): continue
        txt = x.read_text(errors="ignore")
        out.append({"name": x.name, "title": x.stem.replace("_", " "), "words": len(txt.split()), "added": x.stat().st_mtime, "preview": txt[:220]})
    return {"docs": sorted(out, key=lambda r: -r["added"]), "links": links, "limit": KB_MAX_FILES,
            "note": "Only you and your team's answers use this material. It never leaves your workspace and isn't shared with other customers."}

def _links():
    f = _kb_dir() / ".links.json"
    try: return json.loads(f.read_text())
    except Exception: return []

def _write_doc(title, text, src):
    d = _kb_dir()
    if len([x for x in d.glob("*") if x.suffix in (".md", ".txt")]) >= KB_MAX_FILES: raise HTTPException(400, f"Knowledge is limited to {KB_MAX_FILES} documents per workspace")
    from .runtime import scrub
    if len(text or "") > KB_MAX_CHARS:
        raise HTTPException(400, f"This document exceeds the {KB_MAX_CHARS:,} character limit. Split it into smaller documents.")
    text = scrub(text or "").strip()
    if len(text.split()) < 12: raise HTTPException(400, "That's too short to be useful. Add at least a few sentences.")
    base = Path(_safe_name(title)).stem
    suffix = ""
    for _ in range(10):
        p = d / (base[:60 - len(suffix)] + suffix + ".md")
        try:
            with p.open("x", encoding="utf-8") as doc:
                doc.write(f"# {title}\n\n{text}\n")
            break
        except FileExistsError:
            suffix = "_" + secrets.token_hex(4)
    else:
        raise HTTPException(409, "That name is already in use. Please choose a different title.")
    db.audit(tenancy.current()["id"], "kb_added", f"kb:{p.name}", f"{src} {len(text.split())} words")
    return {"ok": True, "name": p.name, "words": len(text.split())}

@router.get("/api/tenant/kb")
def kb_list(u=Depends(R("knowledge"))): _client(); return _kb_list()

@router.post("/api/tenant/kb/text")
def kb_text(p: dict = Body(...), u=Depends(R("knowledge"))):
    _client(); _no_sample_writes()
    title = _s(p, "title", 80) or "Untitled note"; text = p.get("text", "")
    if not isinstance(text, str): raise HTTPException(400, "text must be text")
    return _write_doc(title, text, "pasted")

@router.post("/api/tenant/kb/upload")
def kb_upload(p: dict = Body(...), u=Depends(R("knowledge"))):
    _client(); _no_sample_writes()
    from . import threads
    name = re.sub(r"[^\w.\- ]", "_", Path(_s(p, "name", 120) or "file").name)
    try: data = base64.b64decode(p.get("b64") or "", validate=False)
    except Exception: raise HTTPException(400, "Couldn't read that file")
    if not data: raise HTTPException(400, "Empty file")
    if len(data) > 10 * 1024 * 1024: raise HTTPException(400, "Files are limited to 10 MB")
    from . import upload_guard
    try: upload_guard.check(data); text, method = threads.parse(name, data); upload_guard.check(text)
    except upload_guard.KnownBad as e: raise HTTPException(400, str(e)) from None   # a listed malware signature: never indexed
    if not text: raise HTTPException(400, "No text found in that file. Supported: .txt .md .pdf .docx .srt .vtt .csv .html, or paste the text.")
    return {**_write_doc(Path(name).stem.replace("_", " "), text, method), "method": method}

@router.post("/api/tenant/kb/link")
def kb_link(p: dict = Body(...), u=Depends(R("knowledge"))):
    _client(); _no_sample_writes()
    url, title, text = _s(p, "url", 500), _s(p, "title", 80), p.get("text") or ""
    if not re.match(r"^https?://[^\s]+$", url): raise HTTPException(400, "Enter a full link starting with https://")
    if isinstance(text, str) and text.strip(): return _write_doc(title or url, f"Source: {url}\n\n{text}", "link+text")
    links = _links(); links.insert(0, {"url": url, "title": title or url, "added": time.time(),
                                       "status": "Saved as a reminder only. Web reading is switched off, so paste the page text or transcript to use it in answers."})
    (_kb_dir() / ".links.json").write_text(json.dumps(links[:200])); return {"ok": True, "saved_link_only": True}

@router.delete("/api/tenant/kb/{name}")
def kb_delete(name: str, u=Depends(R("knowledge"))):
    _client(); _no_sample_writes()
    if u["role"] != "owner": raise HTTPException(403, "Only the workspace owner can remove knowledge")
    p = _kb_dir() / Path(name).name
    if p.suffix not in (".md", ".txt") or not p.exists(): raise HTTPException(404, "not found")
    p.unlink(); db.audit(u["username"], "kb_removed", f"kb:{p.name}", ""); return _kb_list()

# ------------------------------------------------------------------ team
@router.get("/api/tenant/team")
def team(u=Depends(R("team"))):
    _client(); init_team_tables()
    members = db.q("SELECT username, role, display FROM users WHERE demo=0 ORDER BY role, username")
    inv = db.q("SELECT hint, role, display, email, created, expires FROM team_invites WHERE used_at IS NULL AND revoked=0 AND (expires IS NULL OR expires>?) ORDER BY created DESC", (time.time(),))
    return {"members": members, "invites": inv, "roles": list(TEAM_ROLES), "sample": _sample()}

@router.post("/api/tenant/team/invite")
def team_invite(p: dict = Body(...), u=Depends(R("team"))):
    t = _client(); _no_sample_writes(); init_team_tables()
    role, display, email = p.get("role"), _s(p, "display", 80), _s(p, "email", 120)
    if role not in TEAM_ROLES: raise HTTPException(400, "role must be one of " + ", ".join(TEAM_ROLES))
    if db.q("SELECT COUNT(*) n FROM team_invites WHERE used_at IS NULL AND revoked=0", one=True)["n"] >= 100: raise HTTPException(400, "Too many open invites: revoke some first")
    code = f"{t['id']}.{secrets.token_urlsafe(12)}"; hint = code[-4:]
    db.x("INSERT INTO team_invites(code_hash,hint,role,display,email,created,expires,by) VALUES(?,?,?,?,?,?,?,?)",
         (_h(code), hint, role, display, email, time.time(), time.time() + 14 * 86400, u["username"]))
    db.audit(u["username"], "team_invited", f"invite:{hint}", role)
    return {"ok": True, "code": code, "hint": hint, "role": role, "expires_days": 14,
            "how": "Share this code yourself (nothing is emailed). They open the sign-in page, choose 'Join with a code', and set their own password. It works once and is shown only now."}

@router.post("/api/tenant/team/revoke")
def team_revoke(p: dict = Body(...), u=Depends(R("team"))):
    _client(); _no_sample_writes(); init_team_tables()
    hint = _s(p, "hint", 8)
    db.x("UPDATE team_invites SET revoked=1 WHERE hint=? AND used_at IS NULL", (hint,)); return team(u)

@router.post("/api/tenant/team/remove")
def team_remove(p: dict = Body(...), u=Depends(R("team"))):
    _client(); _no_sample_writes()
    name = _s(p, "username", 60).lower()
    if name == u["username"]: raise HTTPException(400, "You can't remove yourself")
    m = db.q("SELECT id, role FROM users WHERE username=? AND demo=0", (name,), one=True)
    if not m: raise HTTPException(404, "not found")
    if m["role"] == "owner": raise HTTPException(400, "Owners can't be removed here")
    db.x("DELETE FROM sessions WHERE user_id=?", (m["id"],)); db.x("DELETE FROM users WHERE id=?", (m["id"],)); auth.forget_devices(name)
    tenancy.reg_exec("DELETE FROM logins WHERE username=? AND tid=?", (name, _client()["id"]), write=True)
    db.audit(u["username"], "team_removed", f"user:{name}", m["role"]); return team(u)

# ------------------------------------------------------------------ plan
@router.get("/api/tenant/billing")
def billing(u=Depends(R("billing"))):
    _client()
    from . import credits as _cr   # C-14: the same plan label and charged flag as /api/credits (one source)
    try: b = _cr.balance()
    except Exception: b = {"charged": False}
    return {"status": "not connected", "plan": b.get("plan_label") or "Early access", "charged": bool(b.get("charged")), "currency": _cr.currency(),
            "note": "Payments aren't connected yet, so nothing is charged and no card is stored. When billing goes live you'll see your plan, invoices and a way to cancel here.",
            "ai": {"budget": int(settings.get("ai_token_budget", 0) or 0), "mode": "rules-only answers" if not int(settings.get("ai_token_budget", 0) or 0) else "AI answers on"}}

@router.get("/api/tenant/tips")
def tips(u=Depends(R("help"))):
    """First-run checklist for the signed-in role (all roles)."""
    _client()
    role = u["role"]; kb = len([x for x in _kb_dir().glob("*") if x.suffix in (".md", ".txt")])
    prog = settings.get("setup_progress", {}) or {}
    return {"role": role, "sample": _sample(), "knowledge_docs": kb, "setup_finished": bool(prog.get("done")), "workspace": _client()["name"]}

# ------------------------------------------------------------------ owner (course owner's real account): buyers
def OWNER(request: Request):
    u = auth.current(request)
    if not u: raise HTTPException(401, "Sign in first")
    if tenancy.is_client() or u["role"] != "owner" or u.get("demo", 1): raise HTTPException(403, "Owner account only")
    return u

def new_invite(note="", days=30, by="cli"):
    code = "OPAI-" + secrets.token_urlsafe(10)
    tenancy.reg_exec("INSERT INTO invites(code_hash,note,created,expires,by) VALUES(?,?,?,?,?)", (_h(code), note[:200], time.time(), time.time() + days * 86400, by), write=True)
    return code

@router.get("/api/buyers")
def buyers(u=Depends(OWNER)):
    ts = [t for t in tenancy.all_tenants() if t["kind"] == "client"]
    reqs = tenancy.reg_exec("SELECT id,name,email,business,message,created,status FROM access_requests ORDER BY created DESC LIMIT 200")
    inv = tenancy.reg_exec("SELECT note,created,expires,used_at,used_tid FROM invites ORDER BY created DESC LIMIT 200")
    return {"workspaces": ts, "requests": reqs, "invites": inv}

@router.post("/api/buyers/invite")
def buyers_invite(p: dict = Body(default={}), u=Depends(OWNER)):
    return {"code": new_invite(_s(p, "note", 200), int(p.get("days") or 30), u["username"]), "note": "Shown once. Share it yourself; nothing is sent."}


# ------------------------------------------------------------------ owner: community launch (codes, members, resets)
def new_community_code(note="", max_uses=500, days=30, by="cli"):
    code = "JOIN-" + secrets.token_urlsafe(9)
    tenancy.reg_exec("INSERT INTO community_codes(code_hash,hint,note,created,expires,max_uses,uses,revoked,by) VALUES(?,?,?,?,?,?,0,0,?)",
                     (_h(code), code[-4:], note[:200], time.time(), time.time() + days * 86400, int(max_uses), by), write=True)
    return code

@router.post("/api/buyers/community")
def community_create(p: dict = Body(default={}), u=Depends(OWNER)):
    mx = max(1, min(5000, int(p.get("max_uses") or 500))); days = max(1, min(365, int(p.get("days") or 30)))
    code = new_community_code(_s(p, "note", 200), mx, days, u["username"])
    path = f"/?invite={code}#/signup"
    try:
        from . import oauth_connect
        base = oauth_connect.public_base(None) or ""   # OPERATOR_PUBLIC_URL; never the browser's origin
    except Exception: base = ""
    return {"code": code, "max_uses": mx, "expires_days": days, "link_path": path,
            "link_url": (base.rstrip("/") + path) if base.startswith("https://") else "",
            "note": "Shown once. Share the link yourself (nothing is sent). Each person who uses it gets their own private workspace."}

@router.get("/api/buyers/community")
def community_list(u=Depends(OWNER)):
    return {"codes": tenancy.reg_exec("SELECT hint,note,created,expires,max_uses,uses,revoked FROM community_codes ORDER BY created DESC LIMIT 100")}

@router.post("/api/buyers/community/revoke")
def community_revoke(p: dict = Body(...), u=Depends(OWNER)):
    tenancy.reg_exec("UPDATE community_codes SET revoked=1 WHERE hint=?", (_s(p, "hint", 8),), write=True); return community_list(u)

@router.post("/api/buyers/reset-code")
def owner_reset_code(p: dict = Body(...), u=Depends(OWNER)):
    name = _s(p, "username", 60).lower(); t = tenancy.login_tenant(name)
    if not t or t.get("kind") != "client": raise HTTPException(404, "No member with that username")
    code = _new_recovery(name, "owner", days=1); db.audit(u["username"], "member_reset_code", f"user:{name}", t["id"])
    return {"username": name, "code": code, "expires_hours": 24,
            "how": "Give this to the member yourself (nothing is sent). On the sign-in page they choose 'Forgot password?', enter their username, this code and a new password. It works once."}

@router.post("/api/buyers/suspend")
def owner_suspend(p: dict = Body(...), u=Depends(OWNER)):
    tid = _s(p, "tid", 40); t = tenancy.get(tid)
    if not t or t.get("kind") != "client" or tid == SAMPLE_TID: raise HTTPException(404, "not found")
    (tenancy.resume if p.get("resume") else tenancy.suspend)(tid, by=u["username"])
    if not p.get("resume"):   # P18: a suspended workspace's members are signed out everywhere at once (the session cache is bumped too)
        try:
            with tenancy.use({**t, "status": "active"}): db.x("DELETE FROM sessions")
        except Exception: pass
    invalidate_overview()
    return {"ok": True, "tenant": tenancy.get(tid)}

@router.get("/api/buyers/signups")
def pending_signups(u=Depends(OWNER)):
    """P18: pending / used / revoked email sign-up and reset links (never the tokens: only their state)."""
    rows = tenancy.reg_exec("SELECT email_lower, kind, display, business, created, expires, attempts, consumed_at, tid, revoked FROM pending_signups ORDER BY created DESC LIMIT 200")
    now = time.time()
    for r in rows: r["state"] = "revoked" if r["revoked"] else "used" if r["consumed_at"] else "expired" if (r["expires"] or 0) < now else "pending"
    return {"signups": rows}

@router.post("/api/buyers/signups/revoke")
def revoke_pending(p: dict = Body(...), u=Depends(OWNER)):
    """P18: kill a pending sign-up / reset link for an address. The token stops working immediately; if the link already created a
    workspace, that workspace is suspended too (its sessions are rejected from the next request)."""
    email = _s(p, "email", 120).lower()
    if not EMAIL_RX.match(email): raise HTTPException(400, "Enter the email address")
    rows = tenancy.reg_exec("SELECT * FROM pending_signups WHERE email_lower=?", (email,))
    tenancy.reg_exec("UPDATE pending_signups SET revoked=1, token_hash=NULL WHERE email_lower=?", (email,), write=True)
    suspended = []
    for r in rows:
        if r.get("tid") and r["tid"] != SAMPLE_TID and (tenancy.get(r["tid"]) or {}).get("kind") == "client":
            tenancy.suspend(r["tid"], by=u["username"])
            try:
                with tenancy.use({**tenancy.get(r["tid"]), "status": "active"}): db.x("DELETE FROM sessions")
            except Exception: pass
            suspended.append(r["tid"])
    db.audit(u["username"], "signup_revoked", f"email:{email}", json.dumps({"rows": len(rows), "suspended": suspended}))
    return {"ok": True, "revoked": len(rows), "suspended": suspended}

_OV_LOCK = threading.Lock()
_OV = {"t": 0, "v": None, "generation": 0}


def invalidate_overview():
    with _OV_LOCK:
        _OV.update(t=0, v=None, generation=_OV["generation"] + 1)

@router.get("/api/buyers/overview")
def buyers_overview(u=Depends(OWNER), fresh: bool = False, include_test: bool = False):
    """Members admin: every member workspace with sign-up time, how it joined, last sign-in, credits left and today's AI use (cached 20 s)."""
    from .workspace_scan import bounded
    from .api_credits import _wallet_stamp
    from . import workspace_kind, price_book
    tenants, test_total = workspace_kind.owner_clients(include_test)
    try:
        stamps = (include_test, test_total, price_book.view()["version"],
                  [(t["id"], t["status"], t["name"], t["test"], _wallet_stamp(t)) for t in tenants])
    except OSError:
        stamps = None
    with _OV_LOCK:
        generation = _OV["generation"]
        if (not fresh and stamps is not None and stamps == _OV.get("stamps")
                and _OV["v"] and time.time() - _OV["t"] < 20):
            return _OV["v"]
    sig = {r["tid"]: r for r in tenancy.reg_exec("SELECT * FROM signups")}
    day = time.time() - 86400

    def read(t):
        r = {"id": t["id"], "name": t["name"], "status": t["status"], "created": t["created"], "via": (sig.get(t["id"]) or {}).get("via", "cli"),
             "owner": (sig.get(t["id"]) or {}).get("username", ""), "test": t["test"]}   # D3: the owner's list hides these by default
        try:
            with tenancy.use(t) if t["status"] == "active" else _null():
                if t["status"] == "active":
                    # Read each tenant once. Older workspaces may predate login or usage tracking.
                    with db.snapshot():
                        users = db.q("SELECT COUNT(*) AS users, (SELECT MAX(last_login) t FROM users WHERE demo=0) AS last_login FROM users WHERE demo=0", one=True) if any(
                            col["name"] == "last_login" for col in db.q("SELECT name FROM pragma_table_info('users')")
                        ) else db.q("SELECT COUNT(*) AS users FROM users WHERE demo=0", one=True)
                        r["users"] = users["users"]
                        session = db.q("SELECT MAX(created) AS t FROM sessions", one=True)
                        r["last_login"] = max((x for x in (users.get("last_login"), session["t"]) if x), default=None)
                        try:
                            r["tokens_24h"] = int(db.q("SELECT SUM(qty) n FROM usage_events WHERE kind='tokens' AND ts>?", (day,), one=True)["n"] or 0)
                        except Exception:
                            r["tokens_24h"] = None
                    from .api_credits import _credits_row
                    b = _credits_row(t)
                    r["credits_left"] = b.get("balance")
                    r["plan"] = "Unlimited" if b.get("unlimited") else b.get("plan_label")
                    r["plan_id"] = "unlimited" if b.get("unlimited") else b.get("plan")
                    if b.get("error"): r["error"] = b["error"]
        except Exception as e: r["error"] = type(e).__name__
        return r

    rows, coverage = bounded(tenants,read)
    real = [r for r in rows if not r["test"]]
    out = {**coverage, "members": rows, "total": len(rows), "last_24h": sum(1 for r in rows if (r["created"] or 0) > day),
           "real_total": len(real), "real_last_24h": sum(1 for r in real if (r["created"] or 0) > day), "test_total": test_total,
           "codes": tenancy.reg_exec("SELECT hint,note,created,expires,max_uses,uses,revoked FROM community_codes ORDER BY created DESC LIMIT 50"),
           "requests": _mark_test_requests(tenancy.reg_exec("SELECT id,name,email,business,created,status FROM access_requests ORDER BY created DESC LIMIT 100"))}
    # A slow pre-change read must not repopulate the cache after an edit.
    with _OV_LOCK:
        if not coverage["partial"] and generation == _OV["generation"]:
            _OV.update(t=time.time(), v=out, stamps=stamps)
    return out

import contextlib as _ctx
_null = _ctx.nullcontext


def _mark_test_requests(rows):
    """t984u: QA rows on the access-request list ('DELETE ME', '(test', 'e2e ...') are marked test, so the owner view hides them by default
    like test workspaces (workers.is_test_row). Nothing is deleted; 'Show test accounts' brings them back."""
    from . import workers
    out = []
    for r in rows or []:
        r = dict(r); r["test"] = workers.is_test_row(r.get("name"), r.get("business"), r.get("email")); out.append(r)
    return out
