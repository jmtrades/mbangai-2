"""Tenant + member scoped record store for the ops routes (api_ops.py) and chat tools (chat_ops_tools.py).

Several build modules are pure functions (rev_share, experiments, hiring scorecards, ecommerce manifests, migration plans, practice plans,
team cadence, capacity models, ...). The features built on them need state: an agreement and its versions, a statement, an experiment
plan and its evaluation, a hiring pipeline, a catalogue and its events, a member's practice plan. This module keeps that state in ONE
small table in the bound database (owner DB or the member workspace DB), and every row also carries the tenant key and the member
(username) that owns it, so:
  - a row from another workspace is never returned (tenant check on every read, on top of the separate database file);
  - a member-private row (practice plan, thinking session, positioning draft) is returned only to that member;
  - a team row (rev share, hiring, experiments, catalogue) is returned to the roles the route allows, inside the same workspace.

Nothing here sends, charges or publishes. Migration notes: docs/API_OPS_MIGRATIONS.md."""
from __future__ import annotations
import json, secrets, time
from . import db

SQL = (
    """CREATE TABLE IF NOT EXISTS ops_records(id TEXT PRIMARY KEY, tenant TEXT NOT NULL, member TEXT NOT NULL, kind TEXT NOT NULL,
       ref TEXT, status TEXT, data TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1, created REAL, updated REAL)""",
    "CREATE INDEX IF NOT EXISTS ops_records_scope ON ops_records(tenant, kind, member)",
    "CREATE INDEX IF NOT EXISTS ops_records_ref ON ops_records(tenant, kind, ref)",
    """CREATE TABLE IF NOT EXISTS ops_events(id INTEGER PRIMARY KEY AUTOINCREMENT, record_id TEXT NOT NULL, tenant TEXT NOT NULL,
       member TEXT, event TEXT NOT NULL, detail TEXT, at REAL)""",
    "CREATE INDEX IF NOT EXISTS ops_events_rec ON ops_events(record_id)",
)

class NotFound(LookupError):
    """No such record in this workspace for this caller (never says whether it exists elsewhere)."""

def _init():
    for s in SQL: db.x(s)   # cheap IF NOT EXISTS; not cached because a workspace DB file can be replaced (restore, purge, tests)

def tenant_key():
    """The workspace this call is bound to, or 'owner' for the owner's own database (same rule as refund_triage / reporting)."""
    try:
        from . import tenancy
        return (tenancy.current() or {}).get("id") or "owner"
    except Exception:
        return "owner"

def who(user):
    u = (user or {}).get("username") if isinstance(user, dict) else user
    if not u: raise PermissionError("Sign in first.")
    return str(u)

def _row(r):
    if not r: return None
    d = dict(r)
    try: d["data"] = json.loads(d.get("data") or "{}")
    except (TypeError, ValueError): d["data"] = {}
    return d

def _dump(data):
    return json.dumps(data, default=str)

def put(kind, user, data, status="draft", ref=None, member=None):
    """Create a record owned by `member` (default: the caller)."""
    _init(); now = time.time(); rid = kind[:3] + "_" + secrets.token_hex(6)
    m = str(member) if member else who(user)
    db.x("INSERT INTO ops_records(id,tenant,member,kind,ref,status,data,version,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?)",
         (rid, tenant_key(), m, kind, None if ref is None else str(ref), status, _dump(data), 1, now, now))
    log(rid, user, "created", {"kind": kind, "status": status})
    return get(rid, kind, user, scope="any")

def get(rid, kind, user, scope="member"):
    """scope='member': only the caller's own record. scope='team': any member's record in this workspace (the route already checked
    the role). scope='any': internal use right after a write."""
    _init()
    r = _row(db.q("SELECT * FROM ops_records WHERE id=? AND kind=? AND tenant=?", (str(rid), kind, tenant_key()), one=True))
    if not r: raise NotFound(kind)
    if scope == "member" and r["member"] != who(user): raise NotFound(kind)
    return r

def find(kind, user, ref, scope="member"):
    """The latest record of this kind with this ref (e.g. the catalogue for store 'main', the measurements for client 'acme')."""
    _init()
    args = [tenant_key(), kind, str(ref)]
    sql = "SELECT * FROM ops_records WHERE tenant=? AND kind=? AND ref=?"
    if scope == "member": sql += " AND member=?"; args.append(who(user))
    return _row(db.q(sql + " ORDER BY updated DESC LIMIT 1", tuple(args), one=True))

def list_(kind, user, scope="member", status=None, ref=None, limit=100):
    _init()
    sql, args = "SELECT * FROM ops_records WHERE tenant=? AND kind=?", [tenant_key(), kind]
    if scope == "member": sql += " AND member=?"; args.append(who(user))
    if status: sql += " AND status=?"; args.append(status)
    if ref is not None: sql += " AND ref=?"; args.append(str(ref))
    sql += " ORDER BY updated DESC LIMIT ?"; args.append(max(1, min(int(limit or 100), 500)))
    return [_row(r) for r in db.q(sql, tuple(args))]

def update(rid, kind, user, data=None, status=None, scope="member", event="updated", detail=None):
    cur = get(rid, kind, user, scope)
    new = cur["data"] if data is None else data
    st = cur["status"] if status is None else status
    db.x("UPDATE ops_records SET data=?, status=?, version=version+1, updated=? WHERE id=? AND tenant=?",
         (_dump(new), st, time.time(), cur["id"], tenant_key()))
    log(cur["id"], user, event, detail if detail is not None else {"status": st})
    return get(cur["id"], kind, user, scope="any")

def log(rid, user, event, detail=None):
    _init()
    u = (user or {}).get("username") if isinstance(user, dict) else user
    db.x("INSERT INTO ops_events(record_id,tenant,member,event,detail,at) VALUES(?,?,?,?,?,?)",
         (str(rid), tenant_key(), u, event, _dump(detail)[:4000] if detail is not None else None, time.time()))

def events(rid):
    _init()
    out = db.q("SELECT event, member, detail, at FROM ops_events WHERE record_id=? AND tenant=? ORDER BY id", (str(rid), tenant_key()))
    for e in out:
        try: e["detail"] = json.loads(e["detail"]) if e.get("detail") else None
        except (TypeError, ValueError): pass
    return out

def public(rec):
    """The shape routes return: no tenant key."""
    if not rec: return None
    return {k: rec[k] for k in ("id", "kind", "member", "ref", "status", "data", "version", "created", "updated") if k in rec}
