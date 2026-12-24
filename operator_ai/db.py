"""SQLite store in the app's own data dir. Approval queue: nothing is sent without a person's approval; approved email drafts from the
member agents go out through exec_hub email_send (delivery_bridge, Phase 1), labelled practice when email isn't connected."""
from . import swallowed as _sw   # audit 596beae5 item 31: swallowed exceptions on outbound paths are logged
import contextlib, contextvars, json, os, sqlite3, time, threading
from pathlib import Path
from . import config

# Two databases (Junior, 21 Oct 21:07): the REAL owner's data and the fictional pitch demo never share a file.
#   DB       data/operator.db  real accounts (demo=0) and everything they create; the startup seed never writes here
#   DEMO_DB  data/demo.db      the demo owner/roles, seeded DEMO students, leads, ads, calls, queue: pitch and screenshots only
# Each request is bound to one of them by the session it carries (app.py middleware); background threads inherit the binding.
# OPERATOR_DEMO_DB may point at the same file as DB (the legacy single-file mode the older test files use).
DB = config.DATA_DIR / "operator.db"
DEMO_DB = Path(os.environ.get("OPERATOR_DEMO_DB", str(config.DATA_DIR / "demo.db")))
_CUR = contextvars.ContextVar("opai_db", default=None)
class PathLock:
    """One lock PER DATABASE FILE (was one process-wide lock around every query in every workspace: at 50 concurrent members the
    first reply waited 12s behind other workspaces' writes). Same-file access stays serialised exactly as before; different
    workspaces no longer wait on each other. Used as `with db._lock:`; the lock taken is the one for the bound database."""
    def __init__(self, reentrant=False):
        self._m = {}; self._g = threading.Lock(); self._tl = threading.local(); self._mk = threading.RLock if reentrant else threading.Lock
    def _get(self):
        k = str(path())
        with self._g:
            lk = self._m.get(k)
            if lk is None: lk = self._m[k] = self._mk()
        return lk
    def __enter__(self):
        lk = self._get(); lk.acquire()
        st = getattr(self._tl, "s", None)
        if st is None: st = self._tl.s = []
        st.append(lk); return self
    def __exit__(self, *a):
        self._tl.s.pop().release(); return False
_lock = PathLock()

def path(): return _CUR.get() or DB
def prepared(seen, table):
    """True when this database was already prepared by a module (its set of paths, `seen`) AND still has that module's table. A database
    replaced at the same path (a restore, a reset file) loses the table, so the module prepares it again rather than trusting its memory."""
    if str(path()) not in seen: return False
    try: return bool(q("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,), one=True))
    except Exception: _sw.note("db.prepared"); return False
def is_demo_db(): return split() and Path(path()) == Path(DEMO_DB)
def is_tenant_db():
    """True when the current connection is a member workspace DB (DATA_DIR/tenants/...), not the owner's own DB."""
    return "/tenants/" in str(path()).replace("\\", "/")
def split(): return Path(DEMO_DB) != Path(DB)
def bind(p):
    """Bind the current context (request or thread) to a database file. Returns a token for unbind()."""
    return _CUR.set(Path(p))
def unbind(tok): _CUR.reset(tok)
@contextlib.contextmanager
def use(p):
    tok = bind(p)
    try: yield
    finally: unbind(tok)
def each():
    """The distinct database files (one in legacy mode)."""
    return [DB] if not split() else [DB, DEMO_DB]
SCHEMA = """
CREATE TABLE IF NOT EXISTS runs(id INTEGER PRIMARY KEY, agent TEXT, title TEXT, status TEXT, input TEXT, trace TEXT, output TEXT, llm TEXT, started REAL, finished REAL, subject TEXT);
CREATE TABLE IF NOT EXISTS queue(id INTEGER PRIMARY KEY, run_id INTEGER, agent TEXT, kind TEXT, channel TEXT, recipient TEXT, subject TEXT, body TEXT, meta TEXT, status TEXT DEFAULT 'pending', created REAL, decided REAL, decided_by TEXT, note TEXT, demo INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, ts REAL, actor TEXT, action TEXT, target TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS students(id INTEGER PRIMARY KEY, name TEXT, email TEXT, niche TEXT, offer TEXT, joined TEXT, stage TEXT, goal TEXT, last_checkin TEXT, demo INTEGER DEFAULT 0, profile TEXT);
CREATE TABLE IF NOT EXISTS checkins(id INTEGER PRIMARY KEY, student_id INTEGER, week TEXT, outreach INTEGER, calls_booked INTEGER, calls_shown INTEGER, clients INTEGER, revenue REAL, blockers TEXT, mood INTEGER, demo INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS leads(id INTEGER PRIMARY KEY, name TEXT, email TEXT, source TEXT, message TEXT, answers TEXT, score INTEGER, tier TEXT, status TEXT, created REAL, demo INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS clients(id INTEGER PRIMARY KEY, student_id INTEGER, name TEXT, niche TEXT, offer TEXT, price REAL, monthly_goal REAL, metrics TEXT, demo INTEGER DEFAULT 0);
"""

def conn():
    c = sqlite3.connect(path(), check_same_thread=False, timeout=10); c.row_factory = sqlite3.Row
    c.execute("PRAGMA synchronous=NORMAL")   # WAL + NORMAL: no fsync per commit (safe against app crashes; launch-day signups were fsync-bound)
    return c

def init():
    with _lock, conn() as c:
        c.execute("PRAGMA journal_mode=WAL"); c.executescript(SCHEMA)
        if "coach" not in [r[1] for r in c.execute("PRAGMA table_info(students)")]: c.execute("ALTER TABLE students ADD COLUMN coach TEXT")
        _uc = [r[1] for r in c.execute("PRAGMA table_info(users)")]   # master P1-10 (auth.init creates users; add the column once it exists)
        if _uc and "last_login" not in _uc: c.execute("ALTER TABLE users ADD COLUMN last_login REAL")
        c.execute("CREATE INDEX IF NOT EXISTS checkins_sid ON checkins(student_id, week)"); c.execute("CREATE INDEX IF NOT EXISTS leads_email ON leads(email)")

def _exec(c, sql, args):
    try:
        for i in range(4):   # hardening2: a brief "database is locked"/busy across the 3 workers retries instead of failing the member's request
            try: return c.execute(sql, args)
            except sqlite3.OperationalError as e:
                m = str(e).lower()
                if i == 3 or c.in_transaction or not ("locked" in m or "busy" in m): raise
                time.sleep(0.05 * (3 ** i))
    except (sqlite3.ProgrammingError, sqlite3.InterfaceError) as e:   # a list/object reached a bind: bad request input, not a server fault
        if "binding parameter" not in str(e) and "type" not in str(e): raise
        from .validate import BadInput
        raise BadInput("A field has the wrong type (expected text or a number)") from e

# q()/x() reuse a few connections per thread instead of opening one per statement. Opening a connection (file + WAL index + parsing a
# ~100-table schema) cost far more than the query itself: at 50 concurrent members ~75% of server time was spent in conn().
# A cached connection is dropped when its file is replaced or deleted (inode/mtime change: tenant purge, restore, tests).
# Only q()/x() use it; code that needs its own transaction still calls conn() and gets a fresh connection.
_TL = threading.local(); _KEEP = 3
def _key(p):
    try: st = os.stat(p); return (st.st_ino, st.st_dev, st.st_mtime_ns)
    except OSError: _sw.note("db._key"); return None
def _cached():
    p = str(path()); k = _key(p)
    cache = getattr(_TL, "c", None)
    if cache is None: cache = _TL.c = {}
    hit = cache.get(p)
    if hit and k is not None and hit[0][:2] == k[:2]:   # same file (ino, dev): another thread's write/checkpoint moving mtime is not a reason to reopen.
        # (an open connection pins the inode, so a deleted-and-recreated file always gets a new inode and is caught here)
        cache[p] = cache.pop(p); return hit[1]   # most recently used last
    if hit:
        cache.pop(p, None)
        try: hit[1].close()
        except Exception: _sw.note("db._cached")
    c = conn(); c.execute("PRAGMA cache_size=-512")
    k = _key(p)
    if k is None: return c
    cache[p] = (k, c)
    while len(cache) > _KEEP:
        _, old = cache.pop(next(iter(cache)))   # least recently used
        try: old.close()
        except Exception: _sw.note("db._cached")
    return c

def drop_cached(prefix):
    """Close this thread's cached connections to databases under `prefix` (a workspace folder about to be moved: P6 item 9)."""
    cache = getattr(_TL, "c", None) or {}
    for p in [p for p in cache if str(p).startswith(str(prefix))]:
        try: cache.pop(p)[1].close()
        except Exception: _sw.note("db.drop_cached")

def _rekey(c):
    """After a write the main file can change (checkpoint): refresh the stored key so the next call doesn't reopen needlessly."""
    p = str(path()); hit = getattr(_TL, "c", {}).get(p)
    if hit and hit[1] is c:
        k = _key(p)
        if k and k[:2] == hit[0][:2]: _TL.c[p] = (k, c)   # same file, only its mtime moved

_SNAP = contextvars.ContextVar("opai_db_snapshot", default=None)
@contextlib.contextmanager
def snapshot():
    """Every q() SELECT inside sees the bound database at ONE moment, whatever other threads or workers write meanwhile (PR 61: a goal's
    status, cards and steps were read one after the other while the goal runner moved it). Writes inside go through as usual and are not
    seen by the reads here. Nested use keeps the outer moment."""
    p = str(path()); cur = _SNAP.get()
    if cur and cur[0] == p: yield; return
    c = conn(); tok = None
    try:
        c.isolation_level = None; c.execute("BEGIN"); c.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchall()   # the first read fixes the moment
        tok = _SNAP.set((p, c)); yield
    finally:
        if tok is not None: _SNAP.reset(tok)
        c.close()

def q(sql, args=(), one=False):
    snap = _SNAP.get()
    if snap and snap[0] == str(path()) and sql.lstrip()[:6].upper() == "SELECT":
        rows = [dict(r) for r in _exec(snap[1], sql, args).fetchall()]
        return (rows[0] if rows else None) if one else rows
    with _lock:
        c = _cached()
        with c:
            cur = _exec(c, sql, args); rows = [dict(r) for r in cur.fetchall()]
        return (rows[0] if rows else None) if one else rows

def x(sql, args=()):
    with _lock:
        c = _cached()
        with c:
            cur = _exec(c, sql, args); rid = cur.lastrowid
        _rekey(c)
    if "sessions" in sql and sql.lstrip()[:6].upper() in ("DELETE", "UPDATE"): sessions_changed()   # sign-out / password reset / removal
    return rid

def xs(stmts):
    """Several writes as one: [(sql, args), ...]. Another thread or worker sees all of them or none, and if one fails none are kept."""
    with _lock:
        c = _cached()
        with c:
            for sql, args in stmts: _exec(c, sql, args)
        _rekey(c)

# ---- short session-check cache (ent-v1). Every request with a member token checked its sessions row in SQLite. A 5s cache keyed
# by (database, token) skips that read; ANY delete/update of a sessions table (logout, password reset, member removed, workspace
# suspended, refund revoke) bumps a generation file, which clears the cache in this and every other worker process at once.
import os as _os, time as _time
SESSION_TTL = float(_os.environ.get("OPERATOR_SESSION_CACHE_S", "5"))
_SC, _SC_GEN = {}, [None]
def _gen_file():
    from . import config
    d = config.DATA_DIR / "run"; d.mkdir(parents=True, exist_ok=True); return d / "sessions.gen"
def sessions_changed():
    _SC.clear()
    try:
        f = _gen_file(); f.write_text(str(_time.time_ns()))
    except OSError: _sw.note("db.sessions_changed")
def tok_hash(token):
    """What the sessions table stores for a session token (F-013): 's2$' + sha256. A leaked database or backup holds no usable sign-in.
    The raw token lives only in the member's cookie. A stored value presented as a cookie hashes to something else, so it never matches."""
    import hashlib
    return "s2$" + hashlib.sha256(str(token).encode()).hexdigest()
def hash_stored_sessions():
    """One-off, repeatable: rows written before F-013 hold the raw token; replace each with its hash so members stay signed in."""
    try: rows = q("SELECT token FROM sessions WHERE token NOT LIKE 's2$%'")
    except Exception: _sw.note("db.hash_stored_sessions"); return 0
    if not rows: return 0
    with _lock:
        c = _cached()
        with c:
            for r in rows: _exec(c, "UPDATE OR REPLACE sessions SET token=? WHERE token=?", (tok_hash(r["token"]), r["token"]))
        _rekey(c)
    sessions_changed(); return len(rows)
def session_live(token):
    """True if `token` is a live row in the bound database's sessions table (cached up to SESSION_TTL seconds)."""
    try: g = _gen_file().stat().st_mtime_ns
    except OSError: g = None
    if g != _SC_GEN[0]: _SC.clear(); _SC_GEN[0] = g
    k, now = (str(path()), token), _time.time()
    hit = _SC.get(k)
    if hit and hit[0] > now: return hit[1]
    try: live = bool(q("SELECT 1 FROM sessions WHERE token=?", (tok_hash(token),), one=True))
    except Exception: _sw.note("db.session_live"); return False
    if live:   # only positive answers are cached; a not-yet-seen token is always re-checked
        if len(_SC) > 20000: _SC.clear()
        _SC[k] = (now + SESSION_TTL, True)
    return live

def audit(actor, action, target="", detail=""):
    x("INSERT INTO audit(ts,actor,action,target,detail) VALUES(?,?,?,?,?)", (time.time(), actor, action, str(target), detail if isinstance(detail, str) else json.dumps(detail)[:2000]))

NOT_QUEUED = "Not queued: nothing was left after removing claims we couldn't back up."   # c87 E-15: what a caller says when enqueue returns None

def enqueue(run_id, agent, kind, channel, recipient, subject, body, meta=None, demo=False):
    """Every outgoing item passes the guardrail first. Flagged items are held as 'blocked_guardrail' and cannot be approved until edited clean."""
    try:
        q("SELECT 1 FROM queue LIMIT 0")
    except Exception:
        init()   # a caller can enqueue before the app has opened the database (actions.init does not create queue)
    from .guardrails import check_item, is_prospect_facing, is_opener
    from .runtime import scrub
    # S2 (sandbox wiring run): a card that QUOTES a payload (meta.verbatim: every executor / CRM-change card) is stored byte-for-byte.
    # The owner approves exactly what goes out; the white-label scrub is for the assistant's own prose and never rewrites such a card.
    verbatim = bool((meta or {}).get("verbatim"))
    if verbatim: subject, body = subject or "", body or ""
    else: subject, body = scrub(subject or ""), scrub(body or "")
    from .outbound_filter import is_fallback
    if is_fallback(body) or is_fallback(subject):   # L-02: template fallback text is never queued to go out
        audit(agent, "not_queued_fallback_text", f"{kind} -> {recipient}", "template fallback text")
        return None
    meta = dict(meta or {})
    from .guardrails import warm_followup
    if warm_followup(meta): meta["opener"] = False   # round on 53d72055, C-2: a follow-up to an enquiry or to a time the owner proposed is not a cold opener
    meta.setdefault("prospect_facing", is_prospect_facing(agent, kind)); meta.setdefault("opener", is_opener(agent, kind))
    from . import member_facts as _mf596   # audit 596beae5 items 10/11: no earlier contact that never happened, no offer not on file, never signed in a lead's name
    _s596, _b596 = (subject, body) if verbatim else _mf596.guard_draft(agent, kind, recipient, subject, body, meta)
    if _b596 != body and not _b596.strip():
        audit(agent, "not_queued_empty_after_fact_check", f"{kind} -> {recipient}", "nothing in the draft was backed by what is on file"); return None
    subject, body = _s596, _b596
    if (meta.get("prospect_facing") or meta.get("opener")) and not verbatim:   # P0-2 (fix-all 81b79317): a slot / "Add:" text never reaches a prospect
        from .claim_check import place_slots
        nb, gaps = place_slots(body, "prospect")
        if nb != body:
            if not nb.strip():   # nothing left to send: not queued; the caller tells the member why (gaps are in the audit row)
                audit(agent, "not_queued_empty_after_claim_check", f"{kind} -> {recipient}", "; ".join(gaps)[:300])
                return None
            body = nb; meta["claims_removed"] = gaps
    meta.setdefault("report", (kind or "").lower() == "client report")
    from . import recipients as _rcp   # audit 596beae5 item 3: a send addressed to "[client name]", "{first_name}" or nobody is never queued
    if agent == "sales" and channel == "email" and _rcp.invalid_name(recipient):
        recipient = "New lead"
        meta["needs_recipient"] = True
    if _rcp.is_send({"kind": kind, "channel": channel, "meta": meta}) and _rcp.placeholder(recipient) and not _rcp.real(recipient, meta):
        audit(agent, "not_queued_no_recipient", f"{kind} -> {str(recipient)[:60]!r}", "no real recipient: the draft is kept, nothing is queued until it names who it is for")
        return None
    if demo: meta.setdefault("demo_data", True)   # P0-7: the report "$ labelled DEMO" rule is for demo data only (guardrails._report_demo_rule)
    try:   # P0-7: no merge field ([First Name], {{first_name}}) reaches a queued draft (review_guard's placeholder pass)
        from .review_guard import no_merge_fields
        if not verbatim: subject, body = no_merge_fields(subject), no_merge_fields(body)
    except Exception: _sw.note("db.enqueue")
    if "reply" in (kind or "").lower(): meta.setdefault("prior_contact", "reply to an inbound message")   # a reply has a real thread
    g = check_item(meta, subject, body); meta["guardrail"] = g
    status = "blocked_guardrail" if g["blocked"] else "pending"
    qid = x("INSERT INTO queue(run_id,agent,kind,channel,recipient,subject,body,meta,status,created,demo) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (run_id, agent, kind, channel, recipient, subject, body, json.dumps(meta), status, time.time(), int(demo)))
    item = f"{kind} -> {recipient} ({channel})"
    if g["blocked"]:   # P0-7: structured JSON (rules + plain words), never a Python list repr; the Support queue shows the plain line
        from .guardrails import plain_flags
        rules = list(dict.fromkeys(f["rule"] for f in g["flags"]))
        audit(agent, "guardrail_blocked", f"queue:{qid}", json.dumps({"item": item, "flags": rules, "plain": plain_flags(rules)}))
    else:
        audit(agent, "queued_for_approval", f"queue:{qid}", item + (" needs a person to check: " + "; ".join(str(f["match"]) for f in g.get("review", [])) if g.get("review") else ""))
    return qid

OPEN = ("pending", "blocked_guardrail")   # agentichard-v1: the only states a person can still decide; every decision is final

def xn(sql, args=()):
    """Like x() but returns the number of rows changed (used for atomic claims: UPDATE ... WHERE status IN OPEN)."""
    with _lock:
        c = _cached()
        with c:
            cur = _exec(c, sql, args); n = cur.rowcount
        _rekey(c)
    return n

def _already(item, decision, by):
    """A repeated or late decision (double tap, retry, second worker, approve after reject): nothing runs again."""
    audit(by, "decide_repeat_ignored", f"queue:{item['id']}", f"asked {decision}; already {item.get('status')}")
    item = dict(item); item["already_decided"] = True
    return item

def decide(qid, decision, by="owner", note="", body=None):
    assert decision in ("approved", "rejected")
    item = q("SELECT * FROM queue WHERE id=?", (qid,), one=True)
    if not item: return None
    if item.get("status") not in OPEN: return _already(item, decision, by)
    from .guardrails import check_item
    if decision == "approved" and item.get("agent") == "weekly_report" and item.get("kind") == "weekly report":
        # The queue stores the ledger's original metric identifiers for
        # audit. Use the same projection as the approval preview, including
        # on already-saved reports, before the existing copy checks and send gate.
        from . import member_face
        body = member_face.presentation(item["body"] if body is None else body)
    if body is not None:
        if xn("UPDATE queue SET body=? WHERE id=? AND status IN ('pending','blocked_guardrail')", (body, qid)) == 0:
            return _already(q("SELECT * FROM queue WHERE id=?", (qid,), one=True), decision, by)
        item["body"] = body
    meta = json.loads(item.get("meta") or "{}")
    g = check_item(meta, item.get("subject") or "", item["body"] or ""); meta["guardrail"] = g
    x("UPDATE queue SET meta=? WHERE id=?", (json.dumps(meta), qid))
    if decision == "approved" and g["blocked"]:
        x("UPDATE queue SET status='blocked_guardrail' WHERE id=? AND status IN ('pending','blocked_guardrail')", (qid,))
        from .guardrails import plain_flags   # c87 P2-1: JSON + plain words, never a Python list repr
        rules = list(dict.fromkeys(f["rule"] for f in g["flags"]))
        audit(by, "approve_refused_guardrail", f"queue:{qid}", json.dumps({"flags": rules, "plain": plain_flags(rules)}))
        return q("SELECT * FROM queue WHERE id=?", (qid,), one=True)
    if decision == "approved":
        from . import spend_guard as _SG
        if _SG.ad_kind(item.get("kind")):
            if item.get("status") != "pending": return item   # an ad card is approved once, from pending, or never
            _SG.check_queue_tap(qid)   # hardening2: an ad card is approved only by the owner's own tap on it (PermissionError otherwise)
        elif (item.get("kind") or "").startswith(("ex-", "brain-")):
            _SG.check_queue_tap(qid)   # hardening3: executor-hub actions (email, social, CRM, payments...) also need the owner's own tap
    if xn("UPDATE queue SET status=?, decided=?, decided_by=?, note=? WHERE id=? AND status IN ('pending','blocked_guardrail')", (decision, time.time(), by, note, qid)) == 0:
        return _already(q("SELECT * FROM queue WHERE id=?", (qid,), one=True), decision, by)   # another tap/worker won the claim: its hooks run, ours don't
    # v0: approval NEVER triggers delivery. Approved items are marked ready for the owner to send manually / via a future connector.
    audit(by, decision, f"queue:{qid}", note or "")
    try:   # S11: a goal step polling for this decision runs on the next pass, not a minute later
        from . import goals as _goals
        _goals.wake_after_decision()
    except Exception: _sw.note("db.decide.wake")
    if (item.get("kind") or "").endswith("-change"):   # external-system action: approval executes it (mock adapter by default)
        from . import actions
        actions.on_queue_decision(item, decision)
    if (item.get("kind") or "") == "calendar-book":   # one calendar port: the approval tap books (Demo calendar unless a real one is live)
        from . import calendar_port
        calendar_port.on_queue_decision({**item, "meta": json.dumps(meta)}, decision, by=by)
    if (item.get("kind") or "").startswith("meta-"):   # Meta ads spend: approving here is the same owner tap as the chat card
        from . import meta_ads
        meta_ads.on_queue_decision({**item, "meta": json.dumps(meta)}, decision, by=by)
    if (item.get("kind") or "").startswith("ex-"):   # executor hub (Google/TikTok ads, email, social, GHL, Stripe...): same owner tap as the chat card
        from . import exec_hub
        exec_hub.on_queue_decision({**item, "meta": json.dumps(meta)}, decision, by=by)
    if meta.get("pipeline_job"):
        x("""UPDATE brain_decisions SET approval=?,status=? WHERE job_id=? AND queue_id=? AND action='follow_up'""",
          (decision,decision,meta["pipeline_job"],item["id"]))
    if (item.get("kind") or "").startswith("brain-"):   # addendum c87a9f85 OB-5: the operator brain's account changes (owner tap)
        from . import operator_brain
        operator_brain.on_queue_decision({**item, "meta": json.dumps(meta)}, decision, by=by)
    if (item.get("kind") or "") == "calendar-invite":   # booking: approval is the ONLY path to a calendar event / invite
        from . import chain
        chain.on_queue_decision({**item, "meta": json.dumps(meta)}, decision, by=by)
    if (item.get("kind") or "") == "funnel-publish":   # vslfn: approving is the ONLY way a VSL funnel goes live
        from . import vslfunnel
        vslfunnel.on_queue_decision({**item, "meta": json.dumps(meta)}, decision, by=by)
    if (item.get("kind") or "") == "webinar-publish":   # webrun: approving is the ONLY way a done-for-you webinar goes live
        from . import webinarrun
        webinarrun.on_queue_decision({**item, "meta": json.dumps(meta)}, decision, by=by)
    if (item.get("kind") or "") in ("goal-publish", "goal-slot-offer", "goal-crm-contact"):   # a goal's prepared pages go out only on this tap, and only if they still hash to what was shown
        from . import goal_engine
        goal_engine.on_queue_decision({**item, "meta": json.dumps(meta)}, decision, by=by)
    if (item.get("kind") or "") in ("flow-publish", "flow-activate", "flow-crm-proposal") or (item.get("kind") or "").endswith(" flow message"):
        from . import flows   # A4: a flow card is settled at decision time with the tick's own owner-only / stale checks (the tick stays as the fallback)
        flows.on_queue_decision({**item, "meta": json.dumps(meta)}, decision, by=by)
    return q("SELECT * FROM queue WHERE id=?", (qid,), one=True)
