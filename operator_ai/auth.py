"""Login + role-based access. Roles: owner, coach, setter, closer, student. DEMO users are seeded with a shared demo password
(documented in README; local pitch database only). Launch v2 CP-01 (Junior, 12 Nov): there is no demo sign-in any more, and on the
public host a demo=1 account can never sign in, whatever its password."""
import hashlib, hmac, os, secrets, time
from fastapi import Request, HTTPException
from . import db

ROLES = ["owner", "coach", "setter", "closer", "student"]
from .config import _env
SESSION_TTL = float(_env("OPERATOR_SESSION_DAYS", "30")) * 86400   # a session older than this signs out
COOKIE_SECURE = _env("OPERATOR_COOKIE_SECURE", "0") == "1"           # set to 1 when served over HTTPS (hosted deploy)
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
    db.hash_stored_sessions()   # F-013: no raw session token at rest

th = db.tok_hash   # stored form of a session token

def hashpw(pw, salt=None):
    salt = salt or secrets.token_hex(8); return f"{salt}${hashlib.pbkdf2_hmac('sha256', pw.encode(), salt.encode(), 100_000).hex()}"
def checkpw(pw, h):
    salt, _ = h.split("$", 1); return hmac.compare_digest(hashpw(pw, salt), h)

def create_user(username, role, display, pw=DEMO_PASSWORD, student_id=None, demo=True):
    assert role in ROLES
    return db.x("INSERT OR IGNORE INTO users(username,role,display,pw,student_id,demo) VALUES(?,?,?,?,?,?)", (username, role, display, hashpw(pw), student_id, int(demo)))

def _public_host():
    try:
        from .public_edge import public_host; return public_host()
    except Exception: return True   # fail closed

def login(username, pw, prefix=""):
    u = db.q("SELECT * FROM users WHERE username=?", (username,), one=True)
    if u and u["demo"] and _public_host(): return None   # no demo back door on mbangai.com
    if not u or not checkpw(pw, u["pw"]): return None
    return _session(u, prefix)

def _session(u, prefix=""):
    t = prefix + secrets.token_urlsafe(24); db.x("INSERT INTO sessions VALUES(?,?,?)", (th(t), u["id"], time.time())); db.audit(u["username"], "login", f"user:{u['id']}", u["role"]); return t


# ---- sign-in throttling: 8 failed attempts per username, or OPERATOR_LOGIN_FAILS_PER_IP (default 20) per IP, in 15 minutes -> wait.
# The IP limit is higher because a whole workshop room shares one public IP on the venue wifi. Shared across every uvicorn worker
# (audit fix): failures live in a small SQLite file DATA_DIR/run/login_fails.db, so 3 workers no longer give 3x the attempts. Any
# error with that file falls back to the old per-process memory store (fail-safe for sign-in, never fail-open to zero). ----
import threading as _th, os as _os, sqlite3 as _sq
_FLOCK, FAIL_WINDOW, FAIL_LIMIT = _th.Lock(), 900, 8
# F-014 / NR-29: the 8-try lock is on the (device IP, username) PAIR, so someone hammering a member's name from elsewhere can't lock
# that member out. A much higher per-username ceiling (OPERATOR_LOGIN_FAILS_PER_USER, default 100) still slows guessing spread over many IPs.
FAIL_LIMIT_USER = max(FAIL_LIMIT, int(_os.environ.get("OPERATOR_LOGIN_FAILS_PER_USER", "100") or 100))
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
    except Exception:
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
        except Exception:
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
LOCKED_MSG = "Too many attempts from this device. Try again in {m} minute(s), or reset your password."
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
