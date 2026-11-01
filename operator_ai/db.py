"""SQLite store in the app's own data dir. Approval queue: nothing is ever sent by the app."""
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
_lock = threading.Lock()

def path(): return _CUR.get() or DB
def is_demo_db(): return split() and Path(path()) == Path(DEMO_DB)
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
CREATE TABLE IF NOT EXISTS students(id INTEGER PRIMARY KEY, name TEXT, email TEXT, niche TEXT, offer TEXT, joined TEXT, stage TEXT, goal TEXT, last_checkin TEXT, demo INTEGER DEFAULT 1, profile TEXT);
CREATE TABLE IF NOT EXISTS checkins(id INTEGER PRIMARY KEY, student_id INTEGER, week TEXT, outreach INTEGER, calls_booked INTEGER, calls_shown INTEGER, clients INTEGER, revenue REAL, blockers TEXT, mood INTEGER, demo INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS leads(id INTEGER PRIMARY KEY, name TEXT, email TEXT, source TEXT, message TEXT, answers TEXT, score INTEGER, tier TEXT, status TEXT, created REAL, demo INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS clients(id INTEGER PRIMARY KEY, student_id INTEGER, name TEXT, niche TEXT, offer TEXT, price REAL, monthly_goal REAL, metrics TEXT, demo INTEGER DEFAULT 1);
"""

def conn():
    c = sqlite3.connect(path(), check_same_thread=False, timeout=10); c.row_factory = sqlite3.Row
    c.execute("PRAGMA synchronous=NORMAL")   # WAL + NORMAL: no fsync per commit (safe against app crashes; launch-day signups were fsync-bound)
    return c

def init():
    with _lock, conn() as c:
        c.execute("PRAGMA journal_mode=WAL"); c.executescript(SCHEMA)
        if "coach" not in [r[1] for r in c.execute("PRAGMA table_info(students)")]: c.execute("ALTER TABLE students ADD COLUMN coach TEXT")
        c.execute("CREATE INDEX IF NOT EXISTS checkins_sid ON checkins(student_id, week)"); c.execute("CREATE INDEX IF NOT EXISTS leads_email ON leads(email)")

def _exec(c, sql, args):
    try: return c.execute(sql, args)
    except (sqlite3.ProgrammingError, sqlite3.InterfaceError) as e:   # a list/object reached a bind: bad request input, not a server fault
        if "binding parameter" not in str(e) and "type" not in str(e): raise
        from .validate import BadInput
        raise BadInput("A field has the wrong type (expected text or a number)") from e

def q(sql, args=(), one=False):
    with _lock, conn() as c:
        cur = _exec(c, sql, args); rows = [dict(r) for r in cur.fetchall()]
        return (rows[0] if rows else None) if one else rows

def x(sql, args=()):
    with _lock, conn() as c:
        cur = _exec(c, sql, args); return cur.lastrowid

def audit(actor, action, target="", detail=""):
    x("INSERT INTO audit(ts,actor,action,target,detail) VALUES(?,?,?,?,?)", (time.time(), actor, action, str(target), detail if isinstance(detail, str) else json.dumps(detail)[:2000]))

def enqueue(run_id, agent, kind, channel, recipient, subject, body, meta=None, demo=False):
    """Every outgoing item passes the guardrail first. Flagged items are held as 'blocked_guardrail' and cannot be approved until edited clean."""
    from .guardrails import check_item, is_prospect_facing, is_opener
    from .runtime import scrub
    subject, body = scrub(subject or ""), scrub(body or "")
    meta = dict(meta or {}); meta.setdefault("prospect_facing", is_prospect_facing(agent, kind)); meta.setdefault("opener", is_opener(agent, kind))
    meta.setdefault("report", (kind or "").lower() == "client report")
    if "reply" in (kind or "").lower(): meta.setdefault("prior_contact", "reply to an inbound message")   # a reply has a real thread
    g = check_item(meta, subject, body); meta["guardrail"] = g
    status = "blocked_guardrail" if g["blocked"] else "pending"
    qid = x("INSERT INTO queue(run_id,agent,kind,channel,recipient,subject,body,meta,status,created,demo) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (run_id, agent, kind, channel, recipient, subject, body, json.dumps(meta), status, time.time(), int(demo)))
    audit(agent, "guardrail_blocked" if g["blocked"] else "queued_for_approval", f"queue:{qid}",
          f"{kind} -> {recipient} ({channel})" + (f" flags={[f['rule'] for f in g['flags']]}" if g["blocked"] else f" needs a person to check: {[f['match'] for f in g.get('review', [])]}" if g.get("review") else ""))
    return qid

def decide(qid, decision, by="owner", note="", body=None):
    assert decision in ("approved", "rejected")
    item = q("SELECT * FROM queue WHERE id=?", (qid,), one=True)
    if not item: return None
    from .guardrails import check_item
    if body is not None:
        x("UPDATE queue SET body=? WHERE id=?", (body, qid)); item["body"] = body
    meta = json.loads(item.get("meta") or "{}")
    g = check_item(meta, item.get("subject") or "", item["body"] or ""); meta["guardrail"] = g
    x("UPDATE queue SET meta=? WHERE id=?", (json.dumps(meta), qid))
    if decision == "approved" and g["blocked"]:
        x("UPDATE queue SET status='blocked_guardrail' WHERE id=?", (qid,))
        audit(by, "approve_refused_guardrail", f"queue:{qid}", str([f["rule"] for f in g["flags"]]))
        return q("SELECT * FROM queue WHERE id=?", (qid,), one=True)
    x("UPDATE queue SET status=?, decided=?, decided_by=?, note=? WHERE id=?", (decision, time.time(), by, note, qid))
    # v0: approval NEVER triggers delivery. Approved items are marked ready for the owner to send manually / via a future connector.
    audit(by, decision, f"queue:{qid}", note or "")
    if (item.get("kind") or "").endswith("-change"):   # external-system action: approval executes it (mock adapter by default)
        from . import actions
        actions.on_queue_decision(item, decision)
    if (item.get("kind") or "").startswith("meta-"):   # Meta ads spend: approving here is the same owner tap as the chat card
        from . import meta_ads
        meta_ads.on_queue_decision({**item, "meta": json.dumps(meta)}, decision, by=by)
    if (item.get("kind") or "").startswith("ex-"):   # executor hub (Google/TikTok ads, email, social, GHL, Stripe...): same owner tap as the chat card
        from . import exec_hub
        exec_hub.on_queue_decision({**item, "meta": json.dumps(meta)}, decision, by=by)
    if (item.get("kind") or "") == "calendar-invite":   # booking: approval is the ONLY path to a calendar event / invite
        from . import chain
        chain.on_queue_decision({**item, "meta": json.dumps(meta)}, decision, by=by)
    return q("SELECT * FROM queue WHERE id=?", (qid,), one=True)
