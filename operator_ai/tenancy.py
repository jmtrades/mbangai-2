"""Tenants: one isolated workspace per client, each in its own SQLite file and directory.

Isolation model (chosen over a tenant_id column on every row): a tenant's rows, settings, AI budget, branding, users and
sessions, approval queue, audit log, chain state, KB scope and encrypted vault all live under data/tenants/<id>/, and a
request is bound to exactly one tenant database for its lifetime (contextvar, see db.bind). A query cannot reach another
tenant's rows because no other tenant's file is open in that context; a forgotten WHERE clause can't leak across tenants.

Registry: data/tenants/registry.db (id, name, kind, kb_scope, status). Kinds:
  owner   the course owner (MBang-style). The ONLY tenant allowed kb_scope='course' (the course-derived KB). At most one.
  client  a client business. kb_scope is 'own' (its own uploaded material under its kb/ dir) or 'empty'. Never 'course':
          course material is 'not for resale' and is refused in code (provision + set_kb_scope + retrieval).
The original single-tenant app (data/operator.db) is registered as the legacy owner tenant 'owner' when provisioned with
--legacy; its vault stays data/secrets."""
from __future__ import annotations
import contextlib, contextvars, json, os, re, secrets, sqlite3, threading, time
from pathlib import Path
from . import config

ID_RX = re.compile(r"^[a-z][a-z0-9-]{2,31}$")
RESERVED = {"api", "admin", "static", "preview", "classic", "assets", "health", "ready", "mcp", "www", "root", "system", "tenants"}
KINDS = ("owner", "client"); KB_SCOPES = ("course", "own", "empty")
_CUR = contextvars.ContextVar("opai_tenant", default=None)
_lock = threading.Lock()

class TenantError(Exception): pass
class TenantIdTaken(TenantError):
    """No registry row was claimed and no workspace files were touched."""
class LicenceError(TenantError): pass

_MADE = set()
def private_dir(d) -> Path:
    """An owner-only directory (0o700), created on first use. Made and chmod-ed once per process per path; after that the call is
    one stat (which also notices a directory that was removed, and makes it again). It used to be mkdir + chmod on EVERY call:
    connections.has() alone reaches it about 8 times, so one page or one goal step made thousands of system calls just to find
    its own folders (29 Nov profile of tests/test_acceptance_a.py: 205,000 mkdir and 205,000 chmod, about half the run)."""
    k = str(d)
    if k in _MADE and os.path.isdir(k): return d
    d.mkdir(parents=True, exist_ok=True); os.chmod(d, 0o700); _MADE.add(k); return d
def root() -> Path:
    return private_dir(Path(config.DATA_DIR) / "tenants")
def _reg():
    from . import storage
    c = storage.connect(root() / "registry.db")
    c.execute("CREATE TABLE IF NOT EXISTS tenants(id TEXT PRIMARY KEY, name TEXT, kind TEXT, kb_scope TEXT, status TEXT, legacy INTEGER DEFAULT 0, created REAL)")
    return c
def tenant_dir(tid) -> Path:
    if not ID_RX.match(tid or ""): raise TenantError("bad tenant id")
    return private_dir(root() / tid)

_registry_reader = None


def _registry_key(path):
    try:
        st = path.stat()
    except FileNotFoundError:
        return None
    return os.getpid(), path, st.st_dev, st.st_ino


def registry_read(sql, args=(), *, one=False):
    """Run a fresh lookup, reusing only a read-only registry connection.

    The existing registry lock serializes access across worker threads. Every
    cursor closes before unlocking so no transaction can pin an old snapshot.
    Writes and migrations still use their own connections. Windows must also
    release the file handle between requests for restores and cleanup.
    """
    global _registry_reader
    if not sql.lstrip().upper().startswith("SELECT "):
        raise ValueError("Registry reads require a SELECT")
    if os.name != "posix":
        return reg_exec(sql, args, one=one)
    from . import storage
    with _lock:
        path = root() / "registry.db"
        for _ in range(2):
            key = _registry_key(path)
            if _registry_reader is not None and _registry_reader[0] != key:
                _registry_reader[1].close()
                _registry_reader = None
            if _registry_reader is None:
                with contextlib.closing(_reg()) as setup:
                    _reg_buyers(setup)
                key = _registry_key(path)
                if key is None:
                    continue
                reader = storage.connect(path, readonly=True, shared=True, autocommit=True)
                _registry_reader = key, reader
            conn = _registry_reader[1]
            try:
                with contextlib.closing(conn.execute(sql, args)) as cur:
                    if one:
                        row = cur.fetchone()
                        result = dict(row) if row else None
                    else:
                        result = [dict(r) for r in cur.fetchall()]
                if key == _registry_key(path):
                    return result
            except sqlite3.Error:
                conn.close()
                _registry_reader = None
                raise
        raise TenantError("Workspace directory changed during lookup")


def get(tid):
    if not ID_RX.match(tid or ""): return None
    return registry_read("SELECT * FROM tenants WHERE id=?", (tid,), one=True)
def all_tenants():
    with _lock, contextlib.closing(_reg()) as c: return [dict(r) for r in c.execute("SELECT * FROM tenants ORDER BY created")]

def db_path(t) -> Path:
    from . import db
    return Path(db.DB) if t.get("legacy") else tenant_dir(t["id"]) / "tenant.db"

def current(): return _CUR.get()
def is_client():
    """True while a client (buyer) tenant is bound: owner-only files, the course KB and the owner's live data are out of reach."""
    t = _CUR.get(); return bool(t) and t.get("kind") != "owner"
_PROG = set()  # Legacy invalidators still discard ids here. Never trust a cached entitlement.
def is_programme():
    """t216u/t217u: True when the bound workspace speaks as MBang AI, the official AI of MBang's programme: the owner tenant, or a
    member who joined with the programme's community code (signups.via='community'). Members can't change this themselves. Buyer / white-label tenants (single invites) stay neutral and never name MBang."""
    t = _CUR.get()
    if not t: return False
    if t.get("kind") == "owner": return True
    tid = t.get("id")
    # Both facts come from the same database snapshot. A cached positive
    # used to survive revocation or a new registry with the same tenant id.
    try:
        state = registry_read(
            "SELECT (SELECT on_ FROM programme_marks WHERE tid=?) AS mark, "
            "EXISTS(SELECT 1 FROM signups WHERE tid=? AND via='community') AS joined",
            (tid, tid), one=True)
    except (OSError, sqlite3.Error, TenantError):
        return False
    if state["mark"] is not None: return bool(state["mark"])
    if state["joined"]: return True
    return _paid_member(t)

_IN_PAID = contextvars.ContextVar("opai_prog_paid", default=False)
def _paid_member(t):
    """t915u (Junior, 4 Dec 2026: Joel Mbang and Jeremy Haynes both approved; "all of their information is coming out as Joel's voice"):
    a member workspace holding a paid MBang AI membership speaks as MBang AI in the programme voice (both licensed libraries, one voice),
    like a community-code member. The owner's explicit switch above still wins. Only while the paywall is enforced (production): with
    OPERATOR_PAYWALL=0 every workspace counts as paid, so this stays off and the older neutral-workspace behaviour is unchanged."""
    if _IN_PAID.get(): return False
    tok = _IN_PAID.set(True)
    try:
        from . import paywall
        if not paywall.enforced(): return False
        return paywall.tenant_paid(t) is True
    except Exception: return False
    finally: _IN_PAID.reset(tok)
def programme_mark(tid):
    """The owner's explicit programme-member switch for a client workspace: True / False, or None when never set (sign-up path decides)."""
    try: r = reg_exec("SELECT on_ FROM programme_marks WHERE tid=?", (tid,), one=True)
    except Exception: return None
    return None if r is None else bool(r["on_"])

# P9 addendum O1/O5: test / QA workspaces must not pollute the owner's metrics (queue tiles, support SLA, member counts). A workspace is a
# test workspace when the owner marked it so, else by its id/name (qa-..., test-..., e2e-..., smoke-..., "(test)", "livetest"). The owner's
# mark wins either way (POST /api/owner/workspaces/{tid}/test). The owner workspace is never a test workspace.
TEST_ID_PREFIXES = ("qa-", "test-", "e2e-", "smoke-")
TEST_NAME_PREFIXES = ("qa ", "qa-", "test ", "test-", "e2e ", "smoke ")
# D3/J4: also "Fit Dads Coaching (test 2)", "Acme [test]", "Gym Co (TEST DELETE ME)", "Anything - DELETE ME"
TEST_NAME_MARKS = ("(test", "[test", "delete me", "delete-me")
def test_mark(tid):
    try: r = reg_exec("SELECT on_ FROM test_marks WHERE tid=?", (tid,), one=True)
    except Exception: return None
    return None if r is None else bool(r["on_"])
def is_test(t):
    if not t or t.get("kind") == "owner": return False
    m = test_mark(t.get("id"))
    if m is not None: return m
    i, n = (t.get("id") or "").lower(), (t.get("name") or "").strip().lower()
    return (i.startswith(TEST_ID_PREFIXES) or n.startswith(TEST_NAME_PREFIXES) or "livetest" in i or "livetest" in n
            or any(m in n for m in TEST_NAME_MARKS))
def set_test(tid, on, by="owner"):
    """Owner only (callers check). on=True/False marks a client workspace as test / real; None clears the mark (id/name rule decides)."""
    t = get(tid)
    if not t or t.get("kind") != "client": raise TenantError("no such client workspace")
    if on is None: reg_exec("DELETE FROM test_marks WHERE tid=?", (tid,), write=True)
    else: reg_exec("INSERT OR REPLACE INTO test_marks(tid, on_, by, at) VALUES(?,?,?,?)", (tid, int(bool(on)), by, time.time()), write=True)
    try:
        from . import db
        with use(t): db.audit(by, "test_workspace_set", f"tenant:{tid}", "cleared" if on is None else ("on" if on else "off"))
    except Exception: pass
    return {"id": tid, "test_mark": on, "test": is_test(t)}

def programme_default_for_new():
    """P9 #5: PROGRAMME_DEFAULT_FOR_NEW_MEMBERS (owner env setting). Default OFF: a self sign-up is NOT a programme member unless it
    joined with the community code or the owner turns it on (one workspace or one invite wave: programme_wave())."""
    return os.environ.get("PROGRAMME_DEFAULT_FOR_NEW_MEMBERS", "0").strip().lower() in ("1", "true", "on", "yes")

def programme_wave(emails, apply=False, by="owner"):
    """P9 #5: turn programme access on for the member workspaces owned by these sign-up emails (one invite wave). Dry run by default:
    returns who WOULD change; apply=True writes the owner's mark (audited). Emails with no workspace are listed as not found."""
    want = sorted({str(e or "").strip().lower() for e in emails if "@" in str(e or "")})
    rows = []
    for e in want:
        sg = reg_exec("SELECT tid FROM signups WHERE lower(username)=?", (e,)) or []
        tids = sorted({r["tid"] for r in sg})
        if not tids: rows.append({"email": e, "workspace": None, "action": "not found"}); continue
        for tid in tids:
            t = get(tid)
            if not t or t.get("kind") != "client": rows.append({"email": e, "workspace": tid, "action": "not a member workspace"}); continue
            now = _effective_programme(t)
            if now: rows.append({"email": e, "workspace": tid, "action": "already on"}); continue
            if apply: set_programme(tid, True, by=by)
            rows.append({"email": e, "workspace": tid, "action": "turned on" if apply else "would turn on"})
    return {"dry_run": not apply, "rows": rows, "changed": sum(1 for r in rows if r["action"] in ("turned on", "would turn on"))}

def set_programme(tid, on, by="owner"):
    """Owner only (callers check): mark a CLIENT workspace as a programme member (on=True: MBang AI voice, programme lessons applied and
    cited by lesson name) or as neutral (on=False); on=None removes the mark so the sign-up path decides again. Audited in the workspace."""
    t = get(tid)
    if not t or t.get("kind") != "client": raise TenantError("no such client workspace")
    if on is None: reg_exec("DELETE FROM programme_marks WHERE tid=?", (tid,), write=True)
    else: reg_exec("INSERT OR REPLACE INTO programme_marks(tid, on_, by, at) VALUES(?,?,?,?)", (tid, int(bool(on)), by, time.time()), write=True)
    _PROG.discard(tid)
    try:
        from . import db
        with use(t): db.audit(by, "programme_member_set", f"tenant:{tid}", "cleared" if on is None else ("on" if on else "off"))
    except Exception: pass
    return {"id": tid, "programme": on, "effective": _effective_programme(t)}

def _effective_programme(t):
    tok = _CUR.set(t)
    try: return is_programme()
    finally: _CUR.reset(tok)

def is_neutral():
    """Buyer / white-label workspace: neutral brand ('Operator'), never names MBang."""
    return is_client() and not is_programme()
def require():
    t = current()
    if not t: raise TenantError("no tenant bound to this request")
    return t

@contextlib.contextmanager
def use(tid):
    """Bind tenant + its database for the duration of the block (request, job or test)."""
    from . import db
    t = tid if isinstance(tid, dict) else get(tid)
    if not t: raise TenantError(f"unknown tenant {tid!r}")
    if t.get("status") != "active": raise TenantError(f"tenant {t['id']} is {t.get('status')}")
    tok = _CUR.set(t); dtok = db.bind(db_path(t))
    try: yield t
    finally: db.unbind(dtok); _CUR.reset(tok)

DEFAULT_SETTINGS = {
    "live_meta_enabled": False, "live_calendar_enabled": False, "meta_allowlist": [],
    "live_phone_enabled": False, "live_sms_enabled": False, "live_telegram_enabled": False, "live_slack_enabled": False,
    "live_whatsapp_enabled": False, "live_ghl_enabled": False, "live_hubspot_enabled": False, "live_voice_enabled": False, "live_voice_clone_enabled": False, "live_web_read_enabled": False,
    "calendar_timezone": "Europe/London", "calendar_hours": [10, 11, 14, 15, 16], "calendar_slot_minutes": 30,
    "calendar_blocked_attendees": ["jmtrades1990@gmail.com", "juniorcontentai@gmail.com"],
    "ai_token_budget": 0,
}

def _init_schema():
    from . import db, auth, actions, settings, outreach_loop, channels, chain
    db.init(); auth.init(); actions.init(); settings._init(); outreach_loop.init(); channels.init(); chain.init()

def provision(tid, name, kind="client", kb_scope=None, owner_username=None, owner_password=None, brand=None, legacy=False, by="cli"):
    """Create a tenant (idempotent on schema; refuses to re-create an existing id). Returns the registry row.
    Seeds: schema, default owner settings (every live switch OFF, AI budget 0 for new tenants), branding, owner user,
    and a practice webhook secret so the lead webhook is signature-checked even before Meta is connected."""
    from . import db, auth, settings, connections
    if not ID_RX.match(tid or "") or tid in RESERVED: raise TenantError("tenant id: 3-32 chars, a-z 0-9 -, starts with a letter, not reserved")
    if kind not in KINDS: raise TenantError("kind must be owner or client")
    kb_scope = kb_scope or ("course" if kind == "owner" else "empty")
    if kb_scope not in KB_SCOPES: raise TenantError("kb_scope must be course, own or empty")
    if kb_scope == "course" and kind != "owner":
        raise LicenceError("course-derived KB is 'not for resale': only the owner tenant may use kb_scope=course")
    if get(tid): raise TenantIdTaken(f"tenant {tid} already exists")
    if kind == "owner" and any(t["kind"] == "owner" for t in all_tenants()): raise TenantError("there is already an owner tenant")
    # ref b525e7e6 (16 Nov): checked BEFORE the registry row is written. The door and /api/signup/verify accept 10+ characters for a
    # member workspace (buyer.PW_MIN); a 12 minimum here turned a 10-11 character password into a 500 and left an orphan tenant row.
    pw_min = 12 if kind == "owner" else 10
    if owner_username and (not owner_password or len(owner_password) < pw_min): raise TenantError(f"owner password must be {pw_min}+ characters")
    with _lock, contextlib.closing(_reg()) as c:
        # Another worker may have claimed the same ID since the first read.
        # Only that specific conflict is safe to retry before any tenant setup.
        row = c.execute(
            "INSERT INTO tenants VALUES(?,?,?,?,?,?,?) ON CONFLICT(id) DO NOTHING",
            (tid, name, kind, kb_scope, "active", int(bool(legacy)), time.time()),
        )
        if row.rowcount != 1:
            raise TenantIdTaken(f"tenant {tid} already exists")
        c.commit()
    t = get(tid); tenant_dir(tid); (tenant_dir(tid) / "kb").mkdir(exist_ok=True)
    with use(t):
        _init_schema()
        for k, v in DEFAULT_SETTINGS.items():
            if k == "calendar_blocked_attendees" and kind != "owner": v = []   # the owner's own addresses never go into a client tenant
            if legacy and settings.db.q("SELECT 1 FROM settings WHERE k=?", (k,), one=True): continue   # never reset the owner's settings
            if legacy and k == "ai_token_budget": continue                                                # owner's 500000 stays as is
            settings.put(k, v, by=by)
        settings.put("brand", brand or name, by=by)
        if owner_username:
            auth.create_user(owner_username, "owner", name, pw=owner_password, demo=False)
        if not connections.get("meta_ads", "verify_token") and not connections.get("meta_ads", "practice_verify_token"):
            # practice signing material: random, per tenant, never shown. Replaced by the real app secret when Meta is connected.
            # v4 N-9: kept under practice_* keys, so the member's own "verify token" field reads Not set
            with connections.writing():
                v = connections._load(); m = v.setdefault("meta_ads", {})
                m.setdefault("practice_app_secret", secrets.token_hex(32)); m.setdefault("practice_verify_token", secrets.token_urlsafe(24))
                m["practice_token_sha"] = connections.practice_token_sha(m["practice_verify_token"])   # the marker: which token provisioning made
                connections._save(v)
        db.audit(by, "tenant_provisioned", f"tenant:{tid}", json.dumps({"kind": kind, "kb_scope": kb_scope}))
    return t

def set_kb_scope(tid, scope, by="owner"):
    t = get(tid)
    if not t: raise TenantError("unknown tenant")
    if scope not in KB_SCOPES: raise TenantError("bad scope")
    if scope == "course" and t["kind"] != "owner": raise LicenceError("course-derived KB is 'not for resale': owner tenant only")
    with _lock, contextlib.closing(_reg()) as c: c.execute("UPDATE tenants SET kb_scope=? WHERE id=?", (scope, tid)); c.commit()
    with use(tid):
        from . import db; db.audit(by, "kb_scope_changed", f"tenant:{tid}", scope)
    return get(tid)

def suspend(tid, by="owner"):
    with _lock, contextlib.closing(_reg()) as c: c.execute("UPDATE tenants SET status='suspended' WHERE id=?", (tid,)); c.commit()
    return get(tid)
def resume(tid, by="owner"):
    with _lock, contextlib.closing(_reg()) as c: c.execute("UPDATE tenants SET status='active' WHERE id=? AND status='suspended'", (tid,)); c.commit()
    return get(tid)

def remove(tid, confirm, by="owner"):
    """P6 item 9: remove a (test) CLIENT workspace. Only after suspend() (so approvals are cancelled and sessions signed out), and only when
    `confirm` equals the workspace id. Never the owner workspace or a legacy one. Its sign-in names, sign-up rows and programme mark leave the
    registry; its folder is MOVED to tenants/.removed/<id>-<UTC stamp> (kept on the data disk, not deleted, so a mistake can be undone by
    hand). Returns {"id", "removed": True, "moved_to", "logins_removed"}. Raises TenantError with a plain reason otherwise."""
    t = get(tid)
    if not t: raise TenantError("no such workspace")
    if t.get("legacy") or t.get("kind") != "client": raise TenantError("only a client workspace can be removed")
    if (confirm or "") != tid: raise TenantError(f"confirm must be the workspace id ({tid})")
    if t.get("status") != "suspended": raise TenantError("suspend the workspace first (that cancels its approvals and signs everyone out)")
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    src = root() / tid; dst = root() / ".removed" / f"{tid}-{stamp}"
    with _lock, contextlib.closing(_reg()) as c:
        _reg_buyers(c)
        n = c.execute("DELETE FROM logins WHERE tid=?", (tid,)).rowcount
        for sql in ("DELETE FROM signups WHERE tid=?", "DELETE FROM programme_marks WHERE tid=?", "UPDATE pending_signups SET revoked=1 WHERE tid=?",
                    "DELETE FROM tenants WHERE id=?"):
            c.execute(sql, (tid,))
        c.execute("CREATE TABLE IF NOT EXISTS removed_tenants(id TEXT, name TEXT, removed_at REAL, by TEXT, moved_to TEXT)")
        c.execute("INSERT INTO removed_tenants VALUES(?,?,?,?,?)", (tid, t.get("name"), time.time(), str(by)[:80], str(dst)))
        c.commit()
    if src.exists():
        dst.parent.mkdir(parents=True, exist_ok=True); os.chmod(dst.parent, 0o700)
        try:
            from . import db as _db; _db.drop_cached(src)
        except Exception: pass
        try: src.rename(dst)
        except OSError:   # Windows: another thread still holds a file open; keep a copy aside and remove what can be removed
            import shutil
            shutil.copytree(src, dst); shutil.rmtree(src, ignore_errors=True)
    try:
        from . import db
        with db.use(db.DB): db.audit(str(by)[:80], "workspace_removed", f"tenant:{tid}", f"logins={n}; data moved to {dst.name}")
    except Exception: pass
    return {"id": tid, "removed": True, "moved_to": str(dst) if dst.exists() else None, "logins_removed": n}


# ---------------------------------------------------------------- buyer accounts (registry side)
# logins: every username that signs in on the main door to a CLIENT tenant, so the door knows which workspace to open.
# Usernames are unique across the owner's database and all client tenants (checked at sign-up and on team joins).
def _reg_buyers(c):
    c.execute("CREATE TABLE IF NOT EXISTS logins(username TEXT PRIMARY KEY, tid TEXT, created REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS invites(code_hash TEXT PRIMARY KEY, note TEXT, created REAL, expires REAL, used_at REAL, used_tid TEXT, by TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS access_requests(id INTEGER PRIMARY KEY, name TEXT, email TEXT, business TEXT, message TEXT, created REAL, status TEXT DEFAULT 'new', ip_hash TEXT)")
    # community codes (launch, 1 Nov 2026): ONE code the owner shares with a whole community; each use creates its own isolated workspace
    c.execute("CREATE TABLE IF NOT EXISTS community_codes(code_hash TEXT PRIMARY KEY, hint TEXT, note TEXT, created REAL, expires REAL, max_uses INTEGER, uses INTEGER DEFAULT 0, revoked INTEGER DEFAULT 0, by TEXT)")
    # password recovery without email: a personal recovery code shown once at sign-up (kind='personal') and owner-issued one-time reset codes (kind='owner')
    c.execute("CREATE TABLE IF NOT EXISTS recovery(username TEXT, kind TEXT, code_hash TEXT, created REAL, expires REAL, PRIMARY KEY(username, kind))")
    c.execute("CREATE TABLE IF NOT EXISTS signups(username TEXT PRIMARY KEY, tid TEXT, via TEXT, code_hint TEXT, created REAL)")
    c.execute("CREATE INDEX IF NOT EXISTS signups_tid_via ON signups(tid, via)")
    c.execute("CREATE TABLE IF NOT EXISTS programme_marks(tid TEXT PRIMARY KEY, on_ INTEGER, by TEXT, at REAL)")   # owner's programme-member switch
    c.execute("CREATE TABLE IF NOT EXISTS test_marks(tid TEXT PRIMARY KEY, on_ INTEGER, by TEXT, at REAL)")   # P9 addendum O5: owner's test-workspace switch
    # P18: invitation-free sign-up and password reset by email. One row per (email, kind); kind 'signup' or 'reset'. Only the sha256 of
    # the single-use token is stored (never the token); attempts counts re-requests in the window; consumed_at is set exactly once by an
    # atomic conditional UPDATE; revoked=1 (owner) kills the token. tid is filled when a signup token provisioned a workspace.
    c.execute("""CREATE TABLE IF NOT EXISTS pending_signups(email_lower TEXT NOT NULL, kind TEXT NOT NULL DEFAULT 'signup', token_hash TEXT, display TEXT,
                 business TEXT, created REAL, expires REAL, attempts INTEGER DEFAULT 0, consumed_at REAL, tid TEXT, ip_hash TEXT, revoked INTEGER DEFAULT 0,
                 PRIMARY KEY(email_lower, kind))""")
    c.execute("CREATE INDEX IF NOT EXISTS pending_signups_token ON pending_signups(token_hash)")

def reg_exec(sql, args=(), one=False, write=False):
    with _lock, contextlib.closing(_reg()) as c:
        _reg_buyers(c); cur = c.execute(sql, args)
        if write == "rowcount": c.commit(); return cur.rowcount
        if write: c.commit(); return cur.lastrowid
        rows = [dict(r) for r in cur.fetchall()]
    return (rows[0] if rows else None) if one else rows

def login_tenant(username):
    r = reg_exec("SELECT tid FROM logins WHERE username=?", ((username or "").strip().lower(),), one=True)
    return get(r["tid"]) if r else None

def claim_login(username):
    """t972u: reserve a sign-in name BEFORE its workspace is built (a placeholder row, tid ''). The logins primary key makes this atomic
    across threads and processes, so two racing sign-ups for one name (a double click) get one account and one clean 409, instead of
    an IntegrityError 500 after a second workspace was already provisioned. True when this caller holds the name."""
    try: return reg_exec("INSERT INTO logins VALUES(?,?,?)", (username.strip().lower(), "", time.time()), write="rowcount") == 1
    except sqlite3.IntegrityError: return False

def release_login_claim(username):
    """Drop this request's own placeholder (provisioning failed); a finished login (tid set) is never touched."""
    reg_exec("DELETE FROM logins WHERE username=? AND tid=''", (username.strip().lower(),), write=True)

def add_login(username, tid):
    u = username.strip().lower()
    if reg_exec("UPDATE logins SET tid=?, created=? WHERE username=? AND tid=''", (tid, time.time(), u), write="rowcount") == 1: return   # t972u: fills the claim
    reg_exec("INSERT INTO logins VALUES(?,?,?)", (u, tid, time.time()), write=True)
