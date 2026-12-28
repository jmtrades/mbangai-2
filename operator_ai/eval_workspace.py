"""Disposable evaluation identities. Never accept the bootstrap secret at normal sign-in."""
import re
import secrets
import shutil
import time
from fastapi import HTTPException

from . import auth, db, minis, tenancy, uploads, agent_memory, scaling_plan

NAME = re.compile(r"demo-eval-[a-z0-9]{6,20}@example\.invalid")
TTL = 3600


def owner(u):
    if (u.get("role") != "owner" or tenancy.is_client() or db.is_tenant_db()
            or (u.get("demo") and (db.split() or auth._public_host()))):
        raise HTTPException(403, "Workspace owner required")
    if not db.split() and auth._public_host():
        raise HTTPException(409, "Separate demo storage required")
    return u["username"]


def provision(u):
    by = owner(u)
    name = "demo-eval-" + secrets.token_hex(5) + "@example.invalid"
    password = secrets.token_urlsafe(32)
    with db.use(db.DEMO_DB):
        minis.init()
        db.x("""CREATE TABLE IF NOT EXISTS eval_identities (
            username TEXT PRIMARY KEY, creator TEXT, uid INTEGER, mini INTEGER,
            bootstrap TEXT, created REAL)""")
        with db.conn() as c:
            uid = c.execute("INSERT INTO users(username,role,display,pw,demo) VALUES(?,?,?,?,1)",
                            (name, "coach", "DEMO evaluation", auth.hashpw(secrets.token_urlsafe(32)))).lastrowid
            slug = minis._slug("DEMO Hooks")
            mid = c.execute("""INSERT INTO minis(slug,name,intro,topics,max_questions,cta,status,created,by)
                VALUES(?, 'DEMO Hooks', '', '["hooks"]', 3, '', 'preview', ?, ?)""", (slug, time.time(), name)).lastrowid
            c.execute("INSERT INTO eval_identities VALUES(?,?,?,?,?,?)",
                      (name, by, uid, mid, auth.hashpw(password), time.time()))
    return {"username": name, "password": password, "mini": slug}


def _identity(c, name, by):
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise HTTPException(404, "Unknown evaluation")
    if c.execute("SELECT 1 FROM sqlite_master WHERE name='eval_identities'").fetchone():
        row = c.execute("""SELECT e.*, u.role FROM eval_identities e JOIN users u
            ON u.id=e.uid AND u.username=e.username AND u.demo=1
            WHERE e.username=? AND e.creator=?""", (name, by)).fetchone()
        if row: return row
    raise HTTPException(404, "Unknown evaluation")


def exchange(u, name, password):
    by = owner(u)
    with db.use(db.DEMO_DB):
        with db.conn() as c:
            c.execute("BEGIN IMMEDIATE")
            row = _identity(c, name, by)
            if (not row["bootstrap"] or time.time()-row["created"] > 120 or not isinstance(password, str)
                    or not auth.checkpw(password, row["bootstrap"])):
                raise HTTPException(403, "Invalid or expired evaluation")
            c.execute("UPDATE eval_identities SET bootstrap=NULL WHERE username=?", (name,))
            token = "EV." + secrets.token_urlsafe(32)
            c.execute("INSERT INTO sessions VALUES(?,?,?)", (auth.th(token), row["uid"], time.time()))
            return token


def remove(u, name):
    by = owner(u)
    with db.use(db.DEMO_DB):
        with db.conn() as c:
            c.execute("BEGIN IMMEDIATE")
            row = _identity(c, name, by)
            tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "messages" in tables:
                c.execute("DELETE FROM messages WHERE thread_id IN (SELECT id FROM threads WHERE username=?)", (name,))
            if "voice_agent" in tables and "voice_sessions" in tables:
                c.execute("DELETE FROM voice_agent WHERE sid IN (SELECT id FROM voice_sessions WHERE username=?)", (name,))
            for table in ("threads", "agent_client_msgs", "voice_sessions", "uploads", "member_memory", "member_memory_tombstones"):
                if table in tables:
                    c.execute(f"DELETE FROM {table} WHERE username=?", (name,))
            if "deliverables" in tables:
                c.execute("DELETE FROM deliverables WHERE owner=?", (name,))
            for table in ("mini_sessions", "mini_submissions"):
                c.execute(f"DELETE FROM {table} WHERE mini_id IN (SELECT id FROM minis WHERE id=? AND by=?)", (row["mini"], name))
            c.execute("DELETE FROM minis WHERE id=? AND by=? AND slug LIKE 'demo-hooks-%'", (row["mini"], name))
            c.execute("DELETE FROM sessions WHERE user_id=?", (row["uid"],))
            c.execute("DELETE FROM users WHERE id=? AND username=? AND demo=1", (row["uid"], name))
            c.execute("DELETE FROM eval_identities WHERE username=?", (name,))
            shutil.rmtree(uploads._dir(name))
            agent_memory._p(name).unlink(missing_ok=True)
            scaling_plan._p(name).unlink(missing_ok=True)
    return {"removed": True}


def permitted(request, user):
    """A short-lived eval cookie cannot administer the demo workspace."""
    if not user.get("demo") or not NAME.fullmatch(user["username"]):
        return False
    if db.split() and not db.is_demo_db():
        return False
    match = db.q("SELECT mini FROM eval_identities WHERE username=? AND uid=? AND created>?",
                 (user["username"], user["id"], time.time()-TTL), one=True)
    if not match: return False
    return bool(re.fullmatch(
        r"/api/(?:me|mini/demo-hooks-[a-f0-9]{4}/ask|threads/\d+|voice/agent/(?:start|\d+/(?:turn|end))|"
        r"mbang/agent/(?:threads(?:/\d+(?:/messages(?:/\d+)?)?)?|memory(?:/all|/\d+)?|uploads|"
        r"eval/(?:status|draft|provision(?:/[^/]+)?|uploads/[a-f0-9]+)))", request.url.path))
