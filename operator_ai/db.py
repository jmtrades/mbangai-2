"""SQLite store in the app's own data dir. Approval queue: nothing is ever sent by the app."""
import json, sqlite3, time, threading
from . import config

DB = config.DATA_DIR / "operator.db"
_lock = threading.Lock()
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
    c = sqlite3.connect(DB, check_same_thread=False, timeout=10); c.row_factory = sqlite3.Row; return c

def init():
    with _lock, conn() as c:
        c.execute("PRAGMA journal_mode=WAL"); c.executescript(SCHEMA)
        if "coach" not in [r[1] for r in c.execute("PRAGMA table_info(students)")]: c.execute("ALTER TABLE students ADD COLUMN coach TEXT")
        c.execute("CREATE INDEX IF NOT EXISTS checkins_sid ON checkins(student_id, week)"); c.execute("CREATE INDEX IF NOT EXISTS leads_email ON leads(email)")

def q(sql, args=(), one=False):
    with _lock, conn() as c:
        cur = c.execute(sql, args); rows = [dict(r) for r in cur.fetchall()]
        return (rows[0] if rows else None) if one else rows

def x(sql, args=()):
    with _lock, conn() as c:
        cur = c.execute(sql, args); return cur.lastrowid

def audit(actor, action, target="", detail=""):
    x("INSERT INTO audit(ts,actor,action,target,detail) VALUES(?,?,?,?,?)", (time.time(), actor, action, str(target), detail if isinstance(detail, str) else json.dumps(detail)[:2000]))

def enqueue(run_id, agent, kind, channel, recipient, subject, body, meta=None, demo=False):
    """Every outgoing item passes the guardrail first. Flagged items are held as 'blocked_guardrail' and cannot be approved until edited clean."""
    from .guardrails import check, is_prospect_facing, is_opener
    from .runtime import scrub
    subject, body = scrub(subject or ""), scrub(body or "")
    meta = dict(meta or {}); meta.setdefault("prospect_facing", is_prospect_facing(agent, kind)); meta.setdefault("opener", is_opener(agent, kind))
    g = check(body, prospect=meta["prospect_facing"], opener=meta["opener"]) if meta["opener"] else check(f"{subject}\n{body}", prospect=meta["prospect_facing"])
    if meta["opener"] and subject: g2 = check(subject, prospect=True); g = {**g, "flags": g["flags"] + g2["flags"], "blocked": g["blocked"] or g2["blocked"]}; meta["guardrail"] = g
    status = "blocked_guardrail" if g["blocked"] else "pending"
    qid = x("INSERT INTO queue(run_id,agent,kind,channel,recipient,subject,body,meta,status,created,demo) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (run_id, agent, kind, channel, recipient, subject, body, json.dumps(meta), status, time.time(), int(demo)))
    audit(agent, "guardrail_blocked" if g["blocked"] else "queued_for_approval", f"queue:{qid}",
          f"{kind} -> {recipient} ({channel})" + (f" flags={[f['rule'] for f in g['flags']]}" if g["blocked"] else ""))
    return qid

def decide(qid, decision, by="owner", note="", body=None):
    assert decision in ("approved", "rejected")
    item = q("SELECT * FROM queue WHERE id=?", (qid,), one=True)
    if not item: return None
    from .guardrails import check
    if body is not None:
        x("UPDATE queue SET body=? WHERE id=?", (body, qid)); item["body"] = body
    meta = json.loads(item.get("meta") or "{}")
    if meta.get("opener"):
        g = check(item["body"] or "", prospect=True, opener=True); g2 = check(item.get("subject") or "", prospect=True)
        g = {**g, "flags": g["flags"] + g2["flags"], "blocked": g["blocked"] or g2["blocked"]}
    else:
        g = check(f"{item.get('subject') or ''}\n{item['body'] or ''}", prospect=bool(meta.get("prospect_facing")))
    meta["guardrail"] = g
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
    return q("SELECT * FROM queue WHERE id=?", (qid,), one=True)
