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
    if _env("RENDER", "").lower() in ("true", "1"): return True   # sweep t981u: the host always serves https, even if the two settings above are ever unset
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
        cols = [r["name"] for r in db.q("PRAGMA table_info(users)")]
        if "last_login" not in cols: db.x("ALTER TABLE users ADD COLUMN last_login REAL")
        # 8 Dec (test_A02): last_seen used to be added by the member's FIRST signed-in request (_touch_seen below). A schema change
        # inside a request also makes every open connection re-read the ~100-table schema. It is set up here now: when the workspace
        # is created and at start for existing ones. The fallback in _touch_seen stays for a database this has not reached yet.
        if "last_seen" not in cols: db.x("ALTER TABLE users ADD COLUMN last_seen REAL")
    except Exception as e: print("last_login / last_seen column:", type(e).__name__)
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

_DUMMY = {}
def _dummy_hash():
    n = pw_iterations()
    if n not in _DUMMY: _DUMMY[n] = hashpw(secrets.token_hex(8))
    return _DUMMY[n]

def check(username, pw):
    """The user row when the password is right (no session yet), else None. e3: the second factor is checked between this and _session."""
    u = db.q("SELECT * FROM users WHERE username=?", (username,), one=True)
    if u and u["demo"] and _public_host(): u = None   # no demo back door on mbangai.com
    if not u:   # sweep: an unknown login costs the same hash work as a wrong password, so timing does not say which emails have accounts
        checkpw(pw, _dummy_hash()); return None
    if not checkpw(pw, u["pw"]): return None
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
    c.execute("CREATE TABLE IF NOT EXISTS known (u TEXT NOT NULL, h TEXT NOT NULL, t REAL NOT NULL, PRIMARY KEY (u, h))")
    c.execute("CREATE TABLE IF NOT EXISTS seen_ok (ip TEXT NOT NULL, u TEXT NOT NULL, t REAL NOT NULL, PRIMARY KEY (ip, u))")   # t985u: completed sign-ins per address
    try: _os.chmod(str(d / "login_fails.db"), 0o600)
    except OSError: pass
    return c
def _key(k): return f"{k[0]}:{k[1]}"
class _Fails:
    """Old in-memory dict API kept for tests (auth._FAILS.clear())."""
    def clear(self):
        _MEM.clear(); _SEEN_OK.clear()
        try:
            c = _fdb(); c.execute("DELETE FROM fails"); c.execute("DELETE FROM seen_ok"); c.close()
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
# ---- known devices (corrections 67849aa4, B2 "lockout as a weapon"). The per-username lock refuses the right password too, so anyone
# who knows a member's email could keep them out. A device that has completed a sign-in to the account before holds a random
# known-device cookie (stored hashed, per account, in the same shared file). From that device the account-wide lock is not applied;
# the device has its own FAIL_LIMIT bucket instead, so the cookie never buys more guesses than anyone had before the lock. A fresh
# device, a forged cookie or another account's cookie gets the lock exactly as before. Any storage error = not known (the lock holds).
DEVICE_COOKIE, DEVICE_TTL, DEVICE_MAX = "opai_known", 180 * 86400, 10
LOCK_ALERT_IPS = max(1, int(_os.environ.get("OPERATOR_LOGIN_LOCK_ALERT_IPS", "3") or 3))   # alert the owner past this many addresses
def _dh(tok): return hashlib.sha256(tok.encode("utf-8", "ignore")).hexdigest()
def _dev_ok(tok): return isinstance(tok, str) and 20 <= len(tok) <= 100
def device_known(username, tok):
    """Has this device (its cookie value) completed a sign-in to this account within DEVICE_TTL?"""
    if not _dev_ok(tok) or not isinstance(username, str) or not username: return False
    try:
        c = _fdb()
        try: return bool(c.execute("SELECT 1 FROM known WHERE u=? AND h=? AND t>=?", (username.lower(), _dh(tok), time.time() - DEVICE_TTL)).fetchone())
        finally: c.close()
    except Exception: return False
def remember_device(username, tok=None):
    """Called after a COMPLETED sign-in only. Returns the cookie value to set (the same one when the device was already known), or None."""
    u, now = username.lower(), time.time()
    try:
        c = _fdb()
        try:
            if not (_dev_ok(tok) and c.execute("SELECT 1 FROM known WHERE u=? AND h=? AND t>=?", (u, _dh(tok), now - DEVICE_TTL)).fetchone()):
                tok = secrets.token_urlsafe(32)
            c.execute("INSERT OR REPLACE INTO known (u, h, t) VALUES (?, ?, ?)", (u, _dh(tok), now))
            c.execute("DELETE FROM known WHERE t < ?", (now - DEVICE_TTL,))
            c.execute("DELETE FROM known WHERE u=? AND h NOT IN (SELECT h FROM known WHERE u=? ORDER BY t DESC LIMIT ?)", (u, u, DEVICE_MAX))
            return tok
        finally: c.close()
    except Exception as e:
        print("known device:", type(e).__name__); return None
def forget_devices(username):
    try:
        c = _fdb()
        try: c.execute("DELETE FROM known WHERE u=?", (username.lower(),))
        finally: c.close()
    except Exception: pass
def _dev_key(username, device):
    return ("dev", f"{_dh(device)}|{username.lower()}") if device_known(username, device) else None

# ---- t985u: the lock is on the (address, account) PAIR first. Before this, 8 wrong passwords for one username from anywhere (a stranger,
# a script, our own monitoring) refused the member's very first try on a new browser, and 20 misses from one shared address refused
# everyone behind it. Now:
# - pair: FAIL_LIMIT (8) misses for this account from this address lock that pair, as before;
# - account under pressure (FAIL_LIMIT_USER misses from anywhere): an address gets FAIL_SOFT_PAIR tries at it, not 8, and not zero;
# - account hard ceiling (FAIL_HARD_USER misses from anywhere): locked for every device the account has not signed in on, as before.
#   So guessing spread over many addresses is still capped per account (40 per 15 minutes by default), and the owner is alerted;
# - address: FAIL_LIMIT_IP misses across all accounts, plus IP_SHARED_BONUS for each DIFFERENT account that completed a sign-in from
#   that address in the last day (an office, a workshop room), up to IP_SHARED_MAX. An address nobody has ever signed in from stays at 20.
FAIL_SOFT_PAIR = 2
FAIL_HARD_USER = max(FAIL_LIMIT_USER, int(_os.environ.get("OPERATOR_LOGIN_FAILS_HARD_PER_USER", "40") or 40))
IP_SHARED_BONUS, IP_SHARED_MAX, IP_SEEN_TTL = 10, 200, 86400
_SEEN_OK = {}   # memory fallback: ip -> {account: t}
def note_success(ip, username):
    """A COMPLETED sign-in from this address (called by the sign-in routes only). Feeds the shared-address allowance; never raises."""
    u, now = username.lower(), time.time()
    try:
        c = _fdb()
        try:
            c.execute("INSERT OR REPLACE INTO seen_ok (ip, u, t) VALUES (?, ?, ?)", (ip, u, now))
            c.execute("DELETE FROM seen_ok WHERE t < ?", (now - IP_SEEN_TTL,))
        finally: c.close()
    except Exception:
        if len(_SEEN_OK) > 10000: _SEEN_OK.clear()
        _SEEN_OK.setdefault(ip, {})[u] = now
def ip_limit(ip):
    """How many misses this address gets in the window before everyone unknown behind it waits."""
    now = time.time(); n = 0
    try:
        c = _fdb()
        try: n = c.execute("SELECT COUNT(*) FROM seen_ok WHERE ip=? AND t>=?", (ip, now - IP_SEEN_TTL)).fetchone()[0]
        finally: c.close()
    except Exception: n = 0
    n = max(n, sum(1 for t in _SEEN_OK.get(ip, {}).values() if now - t < IP_SEEN_TTL))
    return min(IP_SHARED_MAX, FAIL_LIMIT_IP + IP_SHARED_BONUS * n)

def throttled(ip, username, device=None):
    """Seconds to wait before another attempt (0 = go ahead). `device` is the request's known-device cookie value, if any."""
    now = time.time(); u = username.lower()
    pk, uk, ik = ("pair", f"{ip}|{u}"), ("user", u), ("ip", ip)
    dk = _dev_key(username, device)
    with _FLOCK: got = _counts([pk, uk, ik] + ([dk] if dk else []), now)
    def _w(k, lim): return int(FAIL_WINDOW - (now - got[k][0])) + 1 if len(got[k]) >= lim else 0
    if dk:   # this account's own device: its own limit instead of the account-wide lock, and not the shared per-address bucket either:
        # a member on a known device behind an office, school or phone-carrier address must not be locked out by other people's wrong passwords
        return max(_w(pk, FAIL_LIMIT), _w(dk, FAIL_LIMIT))
    waits = [_w(pk, FAIL_LIMIT), _w(uk, FAIL_HARD_USER), _w(ik, ip_limit(ip))]
    if len(got[uk]) >= FAIL_LIMIT_USER and len(got[pk]) >= FAIL_SOFT_PAIR: waits.append(_w(uk, FAIL_LIMIT_USER))
    return max(waits)
def note_failure(ip, username, device=None):
    now = time.time(); keys = tuple(_keys(ip, username)); u = username.lower()
    dk = _dev_key(username, device)
    if dk: keys += (dk,)
    n_user = n_ips = 0
    with _FLOCK:
        try:
            c = _fdb()
            try:
                c.executemany("INSERT INTO fails (k, t) VALUES (?, ?)", [(_key(k), now) for k in keys])
                n_user = c.execute("SELECT COUNT(*) FROM fails WHERE k=? AND t>=?", (_key(("user", u)), now - FAIL_WINDOW)).fetchone()[0]
                if n_user >= FAIL_LIMIT_USER:
                    suf = "|" + u
                    n_ips = c.execute("SELECT COUNT(DISTINCT k) FROM fails WHERE substr(k, 1, 5)='pair:' AND substr(k, ?)=? AND t>=?",
                                      (-len(suf), suf, now - FAIL_WINDOW)).fetchone()[0]
            finally: c.close()
        except Exception as e:
            # SW-1: no longer silent. Memory is per worker, so the lock is weaker until the file works again: tell the owner.
            try:
                from . import ops_alerts; ops_alerts.report("auth.login_fails_write", e)
            except Exception: print("login_fails write:", type(e).__name__)
            for k in keys: _MEM.setdefault(k, []).append(now)
            if len(_MEM) > 10000: _MEM.clear()
    if n_ips > LOCK_ALERT_IPS:   # one username over the limit from many addresses: someone may be keeping a member out (cooldown per account)
        try:
            from . import ops_alerts
            ops_alerts.alert("login_lock:" + hashlib.sha256(u.encode()).hexdigest()[:12],
                             f"Sign-in lock: the account {u[:2]}*** had {n_user} failed sign-ins from {n_ips} different addresses in "
                             f"{FAIL_WINDOW // 60} minutes. Each new address now gets {FAIL_SOFT_PAIR} tries at it, and past {FAIL_HARD_USER} misses new devices are locked out; a device the member has signed in on before still works.")
        except Exception as e: print("login lock alert:", type(e).__name__)
def clear_failures(ip, username, device=None, signin=False):
    """After a completed sign-in (or a password reset). A sign-in that came through on a known device while the account-wide lock was
    full clears that device's own counts only: the member signing in must not hand everyone else a fresh set of guesses."""
    lims = _keys(ip, username); u = username.lower()
    dk = _dev_key(username, device)
    keys = list(lims) + ([dk] if dk else [])
    with _FLOCK:
        # t985u: the same for any completed SIGN-IN while the account is under pressure (a fresh address can get through now). A reset
        # by emailed link proved the mailbox, so it still clears everything.
        if (dk or signin) and len(_counts([("user", u)], time.time())[("user", u)]) >= lims[("user", u)]: keys.remove(("user", u))
        for k in keys: _MEM.pop(k, None)
        try:
            c = _fdb()
            try: c.executemany("DELETE FROM fails WHERE k=?", [(_key(k),) for k in keys])
            finally: c.close()
        except Exception: pass
def locked_msg(wait_s):
    """The sign-in lock line with the wait in whole minutes: "1 minute", "5 minutes"."""
    from . import plurals as _pl
    return LOCKED_MSG.format(m=_pl.n(max(1, int(wait_s or 0) // 60), "minute"))

LOCKED_MSG = "Too many sign-in attempts. Try again in {m}, or reset your password."   # {m} = "1 minute" / "5 minutes" (locked_msg)   # v4 B2: the lock is per account too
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
        if t.startswith("EV."):
            from . import eval_workspace
            if not eval_workspace.permitted(request, r): return None
        r.pop("pw", None); r["session"] = t   # Package 41: proposals made over HTTP are bound to this sign-in (hash stored, never the token)
        from . import usage; usage.set_user(r.get("username"))
        _touch_seen(r, t)
    return r

# owner-analytics: "who is using it" without a fresh sign-in or chat. users.last_seen moves at most every SEEN_EVERY_S per process,
# and one 'active_day' audit row per member per UK day gives the owner a daily-active history. A view-as session (the owner looking
# at a member workspace) never counts as the member being active. Never raises into the request.
SEEN_EVERY_S = 900
_SEEN: dict = {}
def _touch_seen(u, tok):
    try:
        from . import view_as
        if view_as.is_view(tok): return
        now = time.time(); k = (str(db.path()), u.get("id")); last = _SEEN.get(k)
        if last and now - last < SEEN_EVERY_S: return
        if len(_SEEN) > 50000: _SEEN.clear()
        _SEEN[k] = now
        try: db.x("UPDATE sessions SET created=? WHERE token=?", (now, th(tok)))   # sweep: a session in daily use does not end mid-work on day 30; an idle one still ends after SESSION_TTL
        except Exception: pass
        try: db.x("UPDATE users SET last_seen=? WHERE id=?", (now, u["id"]))
        except Exception:
            try: db.x("ALTER TABLE users ADD COLUMN last_seen REAL"); db.x("UPDATE users SET last_seen=? WHERE id=?", (now, u["id"]))
            except Exception: pass
        import datetime as _dt
        from zoneinfo import ZoneInfo as _Z
        d0 = _dt.datetime.fromtimestamp(now, _Z("Europe/London")).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        if not db.q("SELECT 1 FROM audit WHERE action='active_day' AND actor=? AND ts>=? LIMIT 1", (u.get("username"), d0), one=True):
            db.audit(u.get("username"), "active_day", f"user:{u.get('id')}", "")
    except Exception: pass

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
