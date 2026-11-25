"""Login + role-based access. Roles: owner, coach, setter, closer, student. DEMO users are seeded with a shared demo password
(documented in README; local pitch database only). Launch v2 CP-01 (Junior, 12 Nov): there is no demo sign-in any more, and on the
public host a demo=1 account can never sign in, whatever its password."""
import hashlib, hmac, os, secrets, time
from fastapi import Request, HTTPException
from . import db

ROLES = ["owner", "coach", "setter", "closer", "student"]
from .config import _env
SESSION_TTL = float(_env("OPERATOR_SESSION_DAYS", "30")) * 86400   # a session older than this signs out
def cookie_secure_default():
    """P1-SEC-1: the session cookie carries Secure whenever the app is served over HTTPS: OPERATOR_PUBLIC_URL starts with https:// or
    OPERATOR_ENV is production (also prod/live), or OPERATOR_COOKIE_SECURE=1. OPERATOR_COOKIE_SECURE=0 is an explicit override for a
    local plain-http run only; it never switches Secure off on a production or https box.
    The __Host- name prefix is deferred: the opai_session name is read in six modules (app, public_edge, request_log, tenant_app,
    agentpc viewer_auth, logout) and a __Host- cookie needs Secure, so plain-http local runs could not use it. A safe rollout needs
    one shared reader that accepts both names, a dual write and a later cut-over; until then Secure + HttpOnly + SameSite=Lax with
    no Domain attribute (host-only) is the protection."""
    if _env("OPERATOR_ENV", "").lower() in ("production", "prod", "live"): return True
    if _env("OPERATOR_PUBLIC_URL", "").lower().startswith("https://"): return True
    return _env("OPERATOR_COOKIE_SECURE", "0") == "1"
COOKIE_SECURE = cookie_secure_default()   # decided once at start-up from the environment above
DEMO_PASSWORD = "demo-only"   # fictional demo accounts only
# which roles may use which feature
ACCESS = {"dashboard": {"owner"}, "handover": {"owner"}, "queue": {"owner", "closer", "setter", "coach"}, "audit": {"owner"}, "settings": {"owner"}, "evals": {"owner"},
          "coach": set(ROLES), "review": set(ROLES), "sales": {"owner", "setter", "closer"}, "burst": {"owner"}, "onboarding": {"owner", "coach"},
          "accountability": {"owner", "coach"}, "checkin": {"owner", "coach", "student"}, "fulfilment": {"owner", "coach"}, "webinar": {"owner", "closer", "setter"},
          "ads": {"owner"}, "actions": {"owner"}, "demo": {"owner"}, "students": {"owner", "coach"}, "diagnostic": {"owner", "coach"}, "chain": {"owner", "coach"}, "critique": {"owner", "coach", "setter"}, "coaching": {"owner", "coach", "student"}, "leads": {"owner", "setter", "closer"},
          "source": {"owner", "coach", "setter", "closer"}}   # F-140: raw course text is staff-only in the owner workspace

def init():
    db.x("CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT UNIQUE, role TEXT, display TEXT, pw TEXT, student_id INTEGER, demo INTEGER DEFAULT 1)")
    db.x("CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, user_id INTEGER, created REAL)")
    try:   # master P1-10: last sign-in on the user row (every database: owner and each workspace)
        if "last_login" not in [r["name"] for r in db.q("PRAGMA table_info(users)")]: db.x("ALTER TABLE users ADD COLUMN last_login REAL")
    except Exception as e: print("last_login column:", type(e).__name__)
    db.hash_stored_sessions()   # F-013: no raw session token at rest

th = db.tok_hash   # stored form of a session token

# G3: PBKDF2-SHA256 at OWASP 2023's 600,000 iterations with a 16-byte salt, stored as "pbkdf2_sha256$<iterations>$<salt>$<hex>".
# Old hashes ("<8-byte hex salt>$<hex>", 100,000 iterations) still verify and are rewritten on the next successful sign-in.
PW_SCHEME, PW_MIN_ITERATIONS, LEGACY_ITERATIONS = "pbkdf2_sha256", 600_000, 100_000
def pw_iterations():
    """OPERATOR_PW_ITERATIONS may RAISE the work factor anywhere. A lower value is honoured only off the public host (the offline
    test suite uses it to stay fast); on the hosted app nothing below 600,000 is ever written."""
    try: n = int(os.environ.get("OPERATOR_PW_ITERATIONS") or PW_MIN_ITERATIONS)
    except ValueError: n = PW_MIN_ITERATIONS
    if n < PW_MIN_ITERATIONS and (_public_host() or os.environ.get("OPERATOR_ENV", "").strip().lower() in ("production", "prod", "live")): n = PW_MIN_ITERATIONS
    return max(1000, n)
def _pbkdf2(pw, salt, n): return hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), n).hex()
def hashpw(pw, salt=None, iterations=None):
    n = iterations or pw_iterations(); salt = salt or secrets.token_hex(16)
    return f"{PW_SCHEME}${n}${salt}${_pbkdf2(pw, salt, n)}"
def checkpw(pw, h):
    if not isinstance(h, str) or not isinstance(pw, str): return False
    parts = h.split("$")
    if len(parts) == 4 and parts[0] == PW_SCHEME and parts[1].isdigit():
        return hmac.compare_digest(_pbkdf2(pw, parts[2], int(parts[1])), parts[3])
    if len(parts) == 2:   # legacy: "<salt>$<hex>" at 100,000 iterations
        return hmac.compare_digest(_pbkdf2(pw, parts[0], LEGACY_ITERATIONS), parts[1])
    return False
def needs_rehash(h):
    """True when a stored hash is older or weaker than what hashpw() writes now (legacy format, fewer iterations, short salt)."""
    parts = (h or "").split("$")
    if len(parts) != 4 or parts[0] != PW_SCHEME or not parts[1].isdigit(): return True
    return int(parts[1]) < pw_iterations() or len(parts[2]) < 32

def create_user(username, role, display, pw=DEMO_PASSWORD, student_id=None, demo=True):
    assert role in ROLES
    return db.x("INSERT OR IGNORE INTO users(username,role,display,pw,student_id,demo) VALUES(?,?,?,?,?,?)", (username, role, display, hashpw(pw), student_id, int(demo)))

def _public_host():
    try:
        from .public_edge import public_host; return public_host()
    except Exception: return True   # fail closed

def check(username, pw):
    """The user row when the password is right (no session yet), else None. e3: the second factor is checked between this and _session."""
    u = db.q("SELECT * FROM users WHERE username=?", (username,), one=True)
    if u and u["demo"] and _public_host(): return None   # no demo back door on mbangai.com
    if not u or not checkpw(pw, u["pw"]): return None
    if needs_rehash(u["pw"]):   # G3: upgrade an old hash now that we hold the right password; a failed write never blocks sign-in
        try: db.x("UPDATE users SET pw=? WHERE id=? AND pw=?", (hashpw(pw), u["id"], u["pw"]))
        except Exception as e: print("password rehash:", type(e).__name__)
    return u

def login(username, pw, prefix="", code=None):
    """A session token, or None. Master e3: an account with two-factor on needs a current code too; without one this returns None
    (mfa.gate_login tells the caller which of the two was missing)."""
    from . import mfa
    u, _need = mfa.gate_login(username, pw, code)
    return _session(u, prefix) if u else None

def _session(u, prefix=""):
    t = prefix + secrets.token_urlsafe(24); now = time.time()
    db.x("INSERT INTO sessions VALUES(?,?,?)", (th(t), u["id"], now)); db.audit(u["username"], "login", f"user:{u['id']}", u["role"])
    try: db.x("UPDATE users SET last_login=? WHERE id=?", (now, u["id"]))   # master P1-10: the owner's Members list reads this, not sessions
    except Exception:
        try:   # an older database without the column: add it once, then record the sign-in
            db.x("ALTER TABLE users ADD COLUMN last_login REAL"); db.x("UPDATE users SET last_login=? WHERE id=?", (now, u["id"]))
        except Exception as e: print("last_login:", type(e).__name__)
    return t


# ---- sign-in throttling: 8 failed attempts per username, or OPERATOR_LOGIN_FAILS_PER_IP (default 20) per IP, in 15 minutes -> wait.
# The IP limit is higher because a whole workshop room shares one public IP on the venue wifi. Shared across every uvicorn worker
# (audit fix): failures live in a small SQLite file DATA_DIR/run/login_fails.db, so 3 workers no longer give 3x the attempts. Any
# error with that file falls back to the old per-process memory store (fail-safe for sign-in, never fail-open to zero). ----
import threading as _th, os as _os, sqlite3 as _sq
_FLOCK, FAIL_WINDOW, FAIL_LIMIT = _th.Lock(), 900, 8
# v4 B2 (SW-1 / LT-62, replaces F-014 / NR-29's 100-try ceiling): 8 failed tries for one USERNAME in 15 minutes lock it, whatever IP
# they came from. On live the client IP is not always stable (edge headers vary by client), so the (IP, username) pair alone never filled.
# The pair and the per-IP cap stay. OPERATOR_LOGIN_FAILS_PER_USER can raise it (never below 8).
FAIL_LIMIT_USER = max(FAIL_LIMIT, int(_os.environ.get("OPERATOR_LOGIN_FAILS_PER_USER", "8") or 8))
def _keys(ip, username):
    u = username.lower(); return {("ip", ip): FAIL_LIMIT_IP, ("pair", f"{ip}|{u}"): FAIL_LIMIT, ("user", u): FAIL_LIMIT_USER}
FAIL_LIMIT_IP = max(FAIL_LIMIT, int(_os.environ.get("OPERATOR_LOGIN_FAILS_PER_IP", "20") or 20))   # stress test 12 Nov 2026: 25 wrong passwords got no 429 at 40
_MEM = {}
def _fdb():
    from . import config as _cfg
    d = _cfg.DATA_DIR / "run"; d.mkdir(parents=True, exist_ok=True)
    c = _sq.connect(str(d / "login_fails.db"), timeout=5, isolation_level=None)
    c.execute("PRAGMA journal_mode=WAL"); c.execute("CREATE TABLE IF NOT EXISTS fails (k TEXT NOT NULL, t REAL NOT NULL)")
    c.execute("CREATE INDEX IF NOT EXISTS fails_k ON fails(k, t)")
    try: _os.chmod(str(d / "login_fails.db"), 0o600)
    except OSError: pass
    return c
def _key(k): return f"{k[0]}:{k[1]}"
class _Fails:
    """Old in-memory dict API kept for tests (auth._FAILS.clear())."""
    def clear(self):
        _MEM.clear()
        try:
            c = _fdb(); c.execute("DELETE FROM fails"); c.close()
        except Exception: pass
_FAILS = _Fails()
def _counts(keys, now):
    try:
        c = _fdb()
        try:
            c.execute("DELETE FROM fails WHERE t < ?", (now - FAIL_WINDOW,))
            return {k: [r[0] for r in c.execute("SELECT t FROM fails WHERE k=? AND t>=? ORDER BY t", (_key(k), now - FAIL_WINDOW))] for k in keys}
        finally: c.close()
    except Exception as e:
        try:
            from . import ops_alerts; ops_alerts.report("auth.login_fails_read", e)
        except Exception: print("login_fails read:", type(e).__name__)
        return {k: [x for x in _MEM.get(k, []) if now - x < FAIL_WINDOW] for k in keys}
def throttled(ip, username):
    """Seconds to wait before another attempt (0 = go ahead)."""
    now = time.time(); lims = _keys(ip, username)
    with _FLOCK: got = _counts(list(lims), now)
    waits = [int(FAIL_WINDOW - (now - xs[0])) + 1 for k, xs in got.items() if len(xs) >= lims[k]]
    return max(waits) if waits else 0
def note_failure(ip, username):
    now = time.time(); keys = tuple(_keys(ip, username))
    with _FLOCK:
        try:
            c = _fdb()
            try: c.executemany("INSERT INTO fails (k, t) VALUES (?, ?)", [(_key(k), now) for k in keys])
            finally: c.close()
        except Exception as e:
            # SW-1: no longer silent. Memory is per worker, so the lock is weaker until the file works again: tell the owner.
            try:
                from . import ops_alerts; ops_alerts.report("auth.login_fails_write", e)
            except Exception: print("login_fails write:", type(e).__name__)
            for k in keys: _MEM.setdefault(k, []).append(now)
            if len(_MEM) > 10000: _MEM.clear()
def clear_failures(ip, username):
    keys = tuple(_keys(ip, username))
    with _FLOCK:
        for k in keys: _MEM.pop(k, None)
        try:
            c = _fdb()
            try: c.executemany("DELETE FROM fails WHERE k=?", [(_key(k),) for k in keys])
            finally: c.close()
        except Exception: pass
LOCKED_MSG = "Too many sign-in attempts. Try again in {m} minute(s), or reset your password."   # v4 B2: the lock is per account too
def end_session(t):
    if isinstance(t, str) and t: db.x("DELETE FROM sessions WHERE token=?", (th(t),))

def end_other_sessions(user_id, keep_token):
    """Signs this member out everywhere except this device. Returns how many sessions ended."""
    n = (db.q("SELECT COUNT(*) n FROM sessions WHERE user_id=? AND token<>?", (user_id, th(keep_token)), one=True) or {}).get("n", 0)
    db.x("DELETE FROM sessions WHERE user_id=? AND token<>?", (user_id, th(keep_token)))
    return n

def current(request: Request):
    t = request.cookies.get("opai_session") or request.headers.get("x-session")
    if not t: return None
    if not isinstance(t, str) or len(t) > 200: return None
    r = db.q("SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=? AND s.created>?", (th(t), time.time() - SESSION_TTL), one=True)
    if r:
        r.pop("pw", None); r["session"] = t   # Package 41: proposals made over HTTP are bound to this sign-in (hash stored, never the token)
        from . import usage; usage.set_user(r.get("username"))
    return r

ACCESS.update({"setup": {"owner"}, "knowledge": {"owner", "coach"}, "team": {"owner"}, "billing": {"owner"}, "help": set(ROLES), "support": set(ROLES),
               "usage": {"owner", "coach"}, "usage_admin": {"owner"}})

# Pitch-only features (one-button demo run, demo reset, burst/load test): demo accounts only, never on the real owner's paths.
DEMO_ONLY = {"demo", "burst"}
# Client (buyer) workspaces: features that are the course owner's own (his live data, his course KB import, his scorecard, pitch tools)
# never exist there. TENANT_ONLY features exist only in a client workspace (its own setup wizard, knowledge, team and plan pages).
TENANT_HIDE = {"source", "live", "beyond", "console", "kb_import", "scorecard", "drive", "handover", "evals", "demo", "burst", "minis", "voice_clone",
               "chain", "mcp", "connectors", "brief"}
TENANT_ONLY = {"setup", "knowledge", "team", "billing", "help"}
def _client():
    from . import tenancy
    return tenancy.is_client()
def allowed(u, feature):
    if not u or u["role"] not in ACCESS.get(feature, {"owner"}): return False
    c = _client()
    if c and feature in TENANT_HIDE: return False
    if not c and feature in TENANT_ONLY: return False
    if feature in DEMO_ONLY and not u.get("demo", 1): return False
    if feature in ("live", "beyond") and u.get("demo", 1): return False
    return True

def require(feature):
    def dep(request: Request):
        u = current(request)
        if not u: raise HTTPException(401, "Sign in first")
        if feature in DEMO_ONLY and not u.get("demo", 1): raise HTTPException(403, "Pitch demo only")
        if u["role"] not in ACCESS.get(feature, {"owner"}): raise HTTPException(403, f"Role '{u['role']}' can't use {feature}")
        c = _client()
        if (c and feature in TENANT_HIDE) or (not c and feature in TENANT_ONLY): raise HTTPException(403, "Not available in this workspace")
        return u
    return dep
