"""Login + role-based access. Roles: owner, coach, setter, closer, student. DEMO users are seeded with a shared demo password
(documented in README; demo only). A demo role-switcher (OPERATOR_DEMO_MODE=1, default) signs in as a seeded demo user of a role."""
import hashlib, hmac, os, secrets, time
from fastapi import Request, HTTPException
from . import db

ROLES = ["owner", "coach", "setter", "closer", "student"]
from .config import _env
DEMO_MODE = _env("OPERATOR_DEMO_MODE", "1") == "1"
SESSION_TTL = float(_env("OPERATOR_SESSION_DAYS", "30")) * 86400   # a session older than this signs out
COOKIE_SECURE = _env("OPERATOR_COOKIE_SECURE", "0") == "1"           # set to 1 when served over HTTPS (hosted deploy)
def _demo_password():
    """Shared password of the FICTIONAL demo accounts. Set OPERATOR_DEMO_PASSWORD; if unset, a random one is generated once and
    kept in <data dir>/demo_password (mode 600), so nothing secret lives in the code."""
    v = _env("OPERATOR_DEMO_PASSWORD", "")
    if v: return v
    from .config import DATA_DIR
    f = DATA_DIR / "demo_password"
    try:
        if f.exists(): return f.read_text().strip()
        f.parent.mkdir(parents=True, exist_ok=True); v = secrets.token_urlsafe(12)
        f.write_text(v); os.chmod(f, 0o600); return v
    except OSError: return secrets.token_urlsafe(12)
DEMO_PASSWORD = _demo_password()   # fictional demo accounts only
# which roles may use which feature
ACCESS = {"dashboard": {"owner"}, "handover": {"owner"}, "queue": {"owner", "closer", "setter", "coach"}, "audit": {"owner"}, "settings": {"owner"}, "evals": {"owner"},
          "coach": set(ROLES), "review": set(ROLES), "sales": {"owner", "setter", "closer"}, "burst": {"owner"}, "onboarding": {"owner", "coach"},
          "accountability": {"owner", "coach"}, "checkin": {"owner", "coach", "student"}, "fulfilment": {"owner", "coach"}, "webinar": {"owner", "closer", "setter"},
          "ads": {"owner"}, "actions": {"owner"}, "demo": {"owner"}, "students": {"owner", "coach"}, "diagnostic": {"owner", "coach"}, "chain": {"owner", "coach"}, "critique": {"owner", "coach", "setter"}, "coaching": {"owner", "coach", "student"}, "leads": {"owner", "setter", "closer"}}

def init():
    db.x("CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT UNIQUE, role TEXT, display TEXT, pw TEXT, student_id INTEGER, demo INTEGER DEFAULT 1)")
    db.x("CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, user_id INTEGER, created REAL)")

def hashpw(pw, salt=None):
    salt = salt or secrets.token_hex(8); return f"{salt}${hashlib.pbkdf2_hmac('sha256', pw.encode(), salt.encode(), 100_000).hex()}"
def checkpw(pw, h):
    salt, _ = h.split("$", 1); return hmac.compare_digest(hashpw(pw, salt), h)

def create_user(username, role, display, pw=DEMO_PASSWORD, student_id=None, demo=True):
    assert role in ROLES
    return db.x("INSERT OR IGNORE INTO users(username,role,display,pw,student_id,demo) VALUES(?,?,?,?,?,?)", (username, role, display, hashpw(pw), student_id, int(demo)))

def login(username, pw, prefix=""):
    u = db.q("SELECT * FROM users WHERE username=?", (username,), one=True)
    if not u or not checkpw(pw, u["pw"]): return None
    return _session(u, prefix)

def _session(u, prefix=""):
    t = prefix + secrets.token_urlsafe(24); db.x("INSERT INTO sessions VALUES(?,?,?)", (t, u["id"], time.time())); db.audit(u["username"], "login", f"user:{u['id']}", u["role"]); return t

def demo_login(role):
    if not DEMO_MODE: return None
    u = db.q("SELECT * FROM users WHERE role=? AND demo=1 ORDER BY id LIMIT 1", (role,), one=True)
    return _session(u) if u else None

# ---- sign-in throttling: 8 failed attempts per IP or per username in 15 minutes -> wait (in-memory; resets on restart) ----
import threading as _th
_FAILS, _FLOCK, FAIL_WINDOW, FAIL_LIMIT = {}, _th.Lock(), 900, 8
def _recent(key, now):
    xs = [x for x in _FAILS.get(key, []) if now - x < FAIL_WINDOW]; _FAILS[key] = xs; return xs
def throttled(ip, username):
    """Seconds to wait before another attempt (0 = go ahead)."""
    now = time.time()
    with _FLOCK:
        waits = [int(FAIL_WINDOW - (now - xs[0])) + 1 for k in (("ip", ip), ("user", username.lower())) if len(xs := _recent(k, now)) >= FAIL_LIMIT]
    return max(waits) if waits else 0
def note_failure(ip, username):
    now = time.time()
    with _FLOCK:
        for k in (("ip", ip), ("user", username.lower())): _FAILS.setdefault(k, []).append(now)
        if len(_FAILS) > 10000: _FAILS.clear()
def clear_failures(ip, username):
    with _FLOCK:
        for k in (("ip", ip), ("user", username.lower())): _FAILS.pop(k, None)
def end_session(t):
    if isinstance(t, str) and t: db.x("DELETE FROM sessions WHERE token=?", (t,))

def current(request: Request):
    t = request.cookies.get("opai_session") or request.headers.get("x-session")
    if not t: return None
    if not isinstance(t, str) or len(t) > 200: return None
    r = db.q("SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=? AND s.created>?", (t, time.time() - SESSION_TTL), one=True)
    if r: r.pop("pw", None)
    return r

ACCESS.update({"setup": {"owner"}, "knowledge": {"owner", "coach"}, "team": {"owner"}, "billing": {"owner"}, "help": set(ROLES)})

# Pitch-only features (one-button demo run, demo reset, burst/load test): demo accounts only, never on the real owner's paths.
DEMO_ONLY = {"demo", "burst"}
# Client (buyer) workspaces: features that are the course owner's own (his live data, his course KB import, his scorecard, pitch tools)
# never exist there. TENANT_ONLY features exist only in a client workspace (its own setup wizard, knowledge, team and plan pages).
TENANT_HIDE = {"live", "beyond", "console", "kb_import", "scorecard", "drive", "handover", "evals", "demo", "burst", "minis", "voice_clone",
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
