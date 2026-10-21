"""Login + role-based access. Roles: owner, coach, setter, closer, student. DEMO users are seeded with a shared demo password
(documented in README; demo only). A demo role-switcher (OPERATOR_DEMO_MODE=1, default) signs in as a seeded demo user of a role."""
import hashlib, hmac, os, secrets, time
from fastapi import Request, HTTPException
from . import db

ROLES = ["owner", "coach", "setter", "closer", "student"]
DEMO_MODE = os.environ.get("OPERATOR_DEMO_MODE", "1") == "1"
DEMO_PASSWORD = "demo-only"   # fictional demo accounts only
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

def login(username, pw):
    u = db.q("SELECT * FROM users WHERE username=?", (username,), one=True)
    if not u or not checkpw(pw, u["pw"]): return None
    return _session(u)

def _session(u):
    t = secrets.token_urlsafe(24); db.x("INSERT INTO sessions VALUES(?,?,?)", (t, u["id"], time.time())); db.audit(u["username"], "login", f"user:{u['id']}", u["role"]); return t

def demo_login(role):
    if not DEMO_MODE: return None
    u = db.q("SELECT * FROM users WHERE role=? AND demo=1 ORDER BY id LIMIT 1", (role,), one=True)
    return _session(u) if u else None

def current(request: Request):
    t = request.cookies.get("opai_session") or request.headers.get("x-session")
    if not t: return None
    r = db.q("SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=?", (t,), one=True)
    if r: r.pop("pw", None)
    return r

# Pitch-only features (one-button demo run, demo reset, burst/load test): demo accounts only, never on the real owner's paths.
DEMO_ONLY = {"demo", "burst"}
def allowed(u, feature):
    if not u or u["role"] not in ACCESS.get(feature, {"owner"}): return False
    if feature in DEMO_ONLY and not u.get("demo", 1): return False
    if feature in ("live", "beyond") and u.get("demo", 1): return False
    return True

def require(feature):
    def dep(request: Request):
        u = current(request)
        if not u: raise HTTPException(401, "Sign in first")
        if feature in DEMO_ONLY and not u.get("demo", 1): raise HTTPException(403, "Pitch demo only")
        if u["role"] not in ACCESS.get(feature, {"owner"}): raise HTTPException(403, f"Role '{u['role']}' can't use {feature}")
        return u
    return dep
