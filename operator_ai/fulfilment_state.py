"""Package 30: durable per-client fulfilment task / milestone state, bound to one workspace (tenant).

What a row says is the truth about ONE client task:
  planned      -> the task exists in the plan; nothing has been produced for the client yet
  in_progress  -> somebody picked it up
  blocked      -> it cannot be called done: a render failed, a hook errored, an integration call went out without a readback,
                  a required artifact is missing, or a quality check failed; `blocked_reason` says which
  done         -> ONLY with the required output artifact(s) recorded as ok AND a readback / verification record (ok=True).
                  Nothing else turns a task green: not a generated draft, not a plan, not a "ran end to end on paper" pack.

Order of execution for a client comes from that client's SOP sequence (`sop` list of step names), task dependencies, and the
client's resource constraints (`resources`: how many of each resource can be busy at once; `unavailable`: resources the client
does not have). Two clients with different constraints get different orders from the same task list.

Defaults (default_plan) are labelled `source: "default"` / `label: "assumption"` and are never presented as client results.
label_as_plan() stamps any legacy "runs end-to-end on paper" output as PLAN/DRAFT with executed=False.

Deterministic, offline: no AI, no network, no provider. Rows live in the bound tenant database and carry the tenant key; every read
checks it, so a task in one workspace is invisible from another whatever the caller's role."""
from __future__ import annotations
import copy, json, secrets, time
from . import db

STATES = ("planned", "in_progress", "blocked", "done")
TRANSITIONS = {"planned": {"in_progress", "blocked"}, "in_progress": {"blocked", "done"}, "blocked": {"in_progress", "done"}, "done": set()}
CAN_WRITE = {"owner", "coach", "setter", "closer"}
CAN_READ = CAN_WRITE | {"student"}
DRAFT_LABEL = "PLAN/DRAFT: produced on paper for review; nothing here was executed or delivered for the client, and every figure is a model assumption, not a result."
DEFAULT_LABEL = "assumption"
# the default milestone plan: an illustrative SOP sequence, used only when the member gave no plan; always labelled
DEFAULT_TASKS = [
    {"key": "offer", "title": "Offer and avatar map", "milestone": "week 1", "requires": ["document"], "resource": "strategist", "sop_step": 1},
    {"key": "page", "title": "Booking page build", "milestone": "week 2", "requires": ["render"], "resource": "builder", "sop_step": 2, "depends": ["offer"]},
    {"key": "ads", "title": "Ad set live", "milestone": "week 3", "requires": ["integration"], "resource": "media_buyer", "sop_step": 3, "depends": ["page"]},
    {"key": "creative", "title": "Ad creative rendered", "milestone": "week 3", "requires": ["render"], "resource": "designer", "sop_step": 3, "depends": ["offer"]},
    {"key": "report", "title": "Weekly client report", "milestone": "week 4", "requires": ["document"], "resource": "account_manager", "sop_step": 4, "depends": ["ads"]},
]

SCHEMA = """CREATE TABLE IF NOT EXISTS ful_tasks(id TEXT PRIMARY KEY, tenant TEXT, client TEXT, key TEXT, title TEXT, milestone TEXT, owner TEXT,
  state TEXT, requires TEXT, resource TEXT, sop_step INTEGER, depends TEXT, artifacts TEXT, readback TEXT, quality TEXT, hooks TEXT,
  blocked_reason TEXT, source TEXT, label TEXT, history TEXT, created REAL, updated REAL)"""
SCHEMA_CLIENTS = """CREATE TABLE IF NOT EXISTS ful_clients(tenant TEXT, client TEXT, constraints TEXT, sop TEXT, source TEXT, updated REAL, PRIMARY KEY(tenant, client))"""

class FulfilmentError(Exception):
    def __init__(self, code, message): super().__init__(message); self.code, self.message = code, message
class Forbidden(FulfilmentError):
    def __init__(self, message="Not allowed for this role"): super().__init__("forbidden", message)
class NotFound(FulfilmentError):
    def __init__(self, message="No such task in this workspace"): super().__init__("not_found", message)
class TransitionError(FulfilmentError):
    def __init__(self, frm, to): super().__init__("transition", f"{frm} -> {to} is not a legal fulfilment task transition")

def _init():
    db.x(SCHEMA); db.x(SCHEMA_CLIENTS); db.x("CREATE INDEX IF NOT EXISTS ful_tasks_client ON ful_tasks(tenant, client)")

def tenant_key():
    """The workspace this call is bound to (tenancy) or 'owner' for the owner's own database. Every row carries it; reads check it."""
    try:
        from . import tenancy
        t = tenancy.current()
        return (t or {}).get("id") or "owner"
    except Exception:
        return "owner"

def _role(user): return str((user or {}).get("role") or "").lower()
def _who(user): return (user or {}).get("username") or (user or {}).get("email") or "owner"
def _need(user, roles):
    if _role(user) not in roles: raise Forbidden()

def _j(v, default):
    try: return json.loads(v) if v else copy.deepcopy(default)
    except Exception: return copy.deepcopy(default)

def _row(r):
    if not r: return None
    return {"id": r["id"], "client": r["client"], "key": r["key"], "title": r["title"], "milestone": r["milestone"], "owner": r["owner"],
            "state": r["state"], "requires": _j(r["requires"], []), "resource": r["resource"], "sop_step": r["sop_step"], "depends": _j(r["depends"], []),
            "artifacts": _j(r["artifacts"], []), "readback": _j(r["readback"], None), "quality": _j(r["quality"], []), "hooks": _j(r["hooks"], []),
            "blocked_reason": r["blocked_reason"], "source": r["source"], "label": r["label"], "history": _j(r["history"], []),
            "created": r["created"], "updated": r["updated"], "done": r["state"] == "done",
            "is_result": r["state"] == "done"}   # anything not done is a plan item, never a client result

def _get(tid):
    _init()
    r = db.q("SELECT * FROM ful_tasks WHERE id=? AND tenant=?", (tid, tenant_key()), one=True)
    if not r: raise NotFound()
    return _row(r)

def get(tid, user):
    _need(user, CAN_READ); return _get(tid)

def _save(t, event, user, detail=""):
    t["history"] = list(t.get("history") or []) + [{"ts": time.time(), "event": event, "by": _who(user), "state": t["state"], "detail": str(detail)[:300]}]
    t["updated"] = time.time()
    db.x("""UPDATE ful_tasks SET state=?, owner=?, artifacts=?, readback=?, quality=?, hooks=?, blocked_reason=?, history=?, updated=? WHERE id=? AND tenant=?""",
         (t["state"], t["owner"], json.dumps(t["artifacts"]), json.dumps(t["readback"]), json.dumps(t["quality"]), json.dumps(t["hooks"]),
          t["blocked_reason"], json.dumps(t["history"]), t["updated"], t["id"], tenant_key()))
    db.audit(_who(user), f"ful_{event}", f"ful:{t['id']}", f"{t['client']}/{t['key']} -> {t['state']}" + (f" ({detail})" if detail else ""))
    return _get(t["id"])

def _move(t, to, user, event, detail=""):
    if to not in TRANSITIONS.get(t["state"], set()) and to != t["state"]: raise TransitionError(t["state"], to)
    t["state"] = to
    return _save(t, event, user, detail)

def _block(t, reason, user, event="blocked"):
    if t["state"] == "done": raise TransitionError("done", "blocked")
    t["state"] = "blocked"; t["blocked_reason"] = reason
    return _save(t, event, user, reason)

def _reassess(t, user, event, detail):
    """After new positive evidence: a planned task is now in progress; a blocked task is unblocked only when nothing is missing or failed."""
    if t["state"] == "done": raise TransitionError("done", "in_progress")
    if t["state"] == "planned": t["state"] = "in_progress"
    elif t["state"] == "blocked":
        why = missing_evidence(t)
        if not why: t["state"] = "in_progress"; t["blocked_reason"] = None
        else: t["blocked_reason"] = "; ".join(why)
    return _save(t, event, user, detail)

# ---------------------------------------------------------------- planning
def default_plan(client):
    """The illustrative default milestone plan, every task labelled as an assumption. Never a client result."""
    return [{**copy.deepcopy(t), "owner": None, "source": "default", "label": DEFAULT_LABEL} for t in DEFAULT_TASKS]

def set_constraints(client, user, constraints=None, sop=None, source="member"):
    """Per-client resource constraints and SOP sequence. constraints: {"resources": {name: concurrent slots}, "unavailable": [names]}; sop: [step names in order]."""
    _need(user, CAN_WRITE); _init()
    db.x("INSERT OR REPLACE INTO ful_clients(tenant, client, constraints, sop, source, updated) VALUES(?,?,?,?,?,?)",
         (tenant_key(), client, json.dumps(constraints or {}), json.dumps(list(sop or [])), source, time.time()))
    return client_config(client)

def client_config(client):
    _init()
    r = db.q("SELECT * FROM ful_clients WHERE tenant=? AND client=?", (tenant_key(), client), one=True)
    if not r: return {"client": client, "constraints": {}, "sop": [], "source": "none", "label": "no constraints recorded"}
    return {"client": client, "constraints": _j(r["constraints"], {}), "sop": _j(r["sop"], []), "source": r["source"], "label": "member" if r["source"] == "member" else DEFAULT_LABEL}

def plan_client(client, user, tasks=None, constraints=None, sop=None):
    """Create the planned tasks for a client. tasks=None -> the labelled default plan (source 'default'). Returns the rows, all 'planned'."""
    _need(user, CAN_WRITE); _init()
    src = "member" if tasks is not None else "default"
    tasks = copy.deepcopy(tasks) if tasks is not None else default_plan(client)
    if constraints is not None or sop is not None: set_constraints(client, user, constraints, sop, source="member")
    out = []
    for i, t in enumerate(tasks):
        tid = "ft_" + secrets.token_hex(5); now = time.time()
        label = t.get("label") or (DEFAULT_LABEL if t.get("source", src) == "default" else "member plan")
        db.x("""INSERT INTO ful_tasks(id,tenant,client,key,title,milestone,owner,state,requires,resource,sop_step,depends,artifacts,readback,quality,hooks,
                blocked_reason,source,label,history,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
             (tid, tenant_key(), client, t.get("key") or f"t{i + 1}", t.get("title") or t.get("key") or f"task {i + 1}", t.get("milestone"), t.get("owner"),
              "planned", json.dumps(list(t.get("requires") or [])), t.get("resource"), int(t.get("sop_step") or i + 1), json.dumps(list(t.get("depends") or [])),
              "[]", "null", "[]", "[]", None, t.get("source", src), label,
              json.dumps([{"ts": now, "event": "planned", "by": _who(user), "state": "planned", "detail": label}]), now, now))
        out.append(_get(tid))
    db.audit(_who(user), "ful_planned", f"ful:{client}", f"{len(out)} tasks ({src})")
    return out

def tasks_for(client, user):
    _need(user, CAN_READ); _init()
    rows = db.q("SELECT * FROM ful_tasks WHERE tenant=? AND client=? ORDER BY sop_step, created", (tenant_key(), client))
    return [_row(r) for r in rows]

def board_rows(names, user):
    """Fetch only board fields for the caller's active clients in this workspace."""
    _need(user, CAN_READ)
    names = list(dict.fromkeys(names))
    groups = {name: [] for name in names}
    if names:
        _init()
    for start in range(0, len(names), 400):
        chunk = names[start:start + 400]
        slots = ",".join("?" for _ in chunk)
        rows = db.q("SELECT id, client, key, title, state, blocked_reason, artifacts, source "
                    f"FROM ful_tasks WHERE tenant=? AND client IN ({slots}) ORDER BY client, sop_step, created",
                    (tenant_key(), *chunk))
        for row in rows:
            row["artifacts"] = _j(row["artifacts"], [])
            groups[row["client"]].append(row)
    return groups


def assign(tid, owner, user):
    t = _get(tid); _need(user, CAN_WRITE); t["owner"] = owner
    return _save(t, "assigned", user, owner)

def start(tid, user):
    t = _get(tid); _need(user, CAN_WRITE)
    return _move(t, "in_progress", user, "started")

def block(tid, reason, user):
    t = _get(tid); _need(user, CAN_WRITE)
    return _block(t, reason, user)

# ---------------------------------------------------------------- evidence
def record_artifact(tid, kind, ref, user, ok=True, detail=""):
    """The required output (a render, a document, an integration object). A failed artifact (ok=False) blocks the task with the reason."""
    t = _get(tid); _need(user, CAN_WRITE)
    t["artifacts"] = [a for a in t["artifacts"] if a.get("kind") != kind] + [{"kind": kind, "ref": ref, "ok": bool(ok), "detail": str(detail)[:300], "ts": time.time(), "by": _who(user)}]
    if not ok: return _block(t, f"{kind} failed: {detail or 'no detail'}", user, "artifact_failed")
    return _reassess(t, user, "artifact", f"{kind} {ref}")

def record_hook(tid, name, ok, user, detail=""):
    """A delivery hook (webhook / automation) result. An errored hook blocks the task."""
    t = _get(tid); _need(user, CAN_WRITE)
    t["hooks"] = list(t["hooks"]) + [{"name": name, "ok": bool(ok), "detail": str(detail)[:300], "ts": time.time()}]
    if not ok: return _block(t, f"hook {name} errored: {detail or 'no detail'}", user, "hook_failed")
    return _save(t, "hook", user, name)

def record_integration_call(tid, provider, request_ref, user, readback=None):
    """An outside integration call. Without a readback (the provider's own object read back) the task stays blocked: the call
    going out is not evidence the thing exists."""
    t = _get(tid); _need(user, CAN_WRITE)
    t["artifacts"] = [a for a in t["artifacts"] if a.get("kind") != "integration"] + [{"kind": "integration", "ref": request_ref, "provider": provider, "ok": readback is not None,
                                                                                      "detail": "readback recorded" if readback is not None else "no readback", "ts": time.time(), "by": _who(user)}]
    if readback is None:
        t["readback"] = None
        return _block(t, f"integration call to {provider} ({request_ref}) has no readback: not verified", user, "integration_unverified")
    t["readback"] = {"source": provider, "ok": True, "detail": readback if isinstance(readback, str) else json.dumps(readback, default=str)[:500], "ts": time.time(), "by": _who(user)}
    return _reassess(t, user, "integration", f"{provider} {request_ref} read back")

def record_readback(tid, source, ok, user, detail=""):
    """The verification record: the artifact was read back / checked (a page fetched, a render opened, a provider object fetched)."""
    t = _get(tid); _need(user, CAN_WRITE)
    t["readback"] = {"source": source, "ok": bool(ok), "detail": str(detail)[:500], "ts": time.time(), "by": _who(user)}
    if not ok: return _block(t, f"readback from {source} failed: {detail or 'no detail'}", user, "readback_failed")
    return _reassess(t, user, "readback", source)

def record_quality(tid, check, passed, user, note=""):
    t = _get(tid); _need(user, CAN_WRITE)
    t["quality"] = [c for c in t["quality"] if c.get("check") != check] + [{"check": check, "passed": bool(passed), "note": str(note)[:300], "by": _who(user), "ts": time.time()}]
    if not passed: return _block(t, f"quality check '{check}' failed: {note or 'no note'}", user, "quality_failed")
    return _save(t, "quality", user, check)

def missing_evidence(t):
    """Why this task cannot be done yet: [] when the artifact(s) and readback are in place and nothing failed."""
    why = []
    have = {a["kind"]: a for a in t.get("artifacts") or []}
    for k in t.get("requires") or []:
        a = have.get(k)
        if not a: why.append(f"required {k} artifact missing")
        elif not a.get("ok"): why.append(f"{k} failed: {a.get('detail') or 'no detail'}")
    if not (t.get("requires") or []) and not have: why.append("no output artifact recorded")
    for a in have.values():
        if not a.get("ok") and f"{a['kind']} failed: {a.get('detail') or 'no detail'}" not in why: why.append(f"{a['kind']} failed: {a.get('detail') or 'no detail'}")
    rb = t.get("readback")
    if not rb: why.append("no readback / verification record")
    elif not rb.get("ok"): why.append(f"readback from {rb.get('source')} failed")
    for h in t.get("hooks") or []:
        if not h.get("ok"): why.append(f"hook {h.get('name')} errored")
    for c in t.get("quality") or []:
        if not c.get("passed"): why.append(f"quality check '{c.get('check')}' failed")
    return why

def complete(tid, user):
    """Mark done ONLY with the required artifact(s) ok and a readback ok. Otherwise the task is blocked with the reasons and returned."""
    t = _get(tid); _need(user, CAN_WRITE)
    why = missing_evidence(t)
    if why: return _block(t, "; ".join(why), user, "completion_refused")
    if t["state"] == "planned": t["state"] = "in_progress"
    t["blocked_reason"] = None
    return _move(t, "done", user, "done", "artifact + readback verified")

# ---------------------------------------------------------------- order of execution
def execution_order(client, user=None):
    """Tasks in the order this client should run them: SOP sequence first (the client's own `sop` names, then sop_step), then
    dependencies (a task never precedes what it depends on), then resource constraints (a task needing an unavailable resource is
    deferred to the end and labelled; a resource with N slots releases at most N tasks per round). Done tasks are left out."""
    if user is not None: _need(user, CAN_READ)
    cfg = client_config(client); cons = cfg.get("constraints") or {}; sop = [str(s) for s in (cfg.get("sop") or [])]
    slots = {str(k): int(v) for k, v in (cons.get("resources") or {}).items()}; unavailable = {str(x) for x in (cons.get("unavailable") or [])}
    unavailable |= {k for k, v in slots.items() if v <= 0}; slots = {k: v for k, v in slots.items() if v > 0}   # zero slots = not available for this client
    _init(); rows = [_row(r) for r in db.q("SELECT * FROM ful_tasks WHERE tenant=? AND client=? ORDER BY sop_step, created", (tenant_key(), client))]
    open_ = [t for t in rows if t["state"] != "done"]; done_keys = {t["key"] for t in rows if t["state"] == "done"}
    def rank(t):
        pos = sop.index(t["key"]) if t["key"] in sop else len(sop) + int(t["sop_step"] or 0)
        return (1 if (t["resource"] in unavailable) else 0, pos, t["created"])
    pending = sorted(open_, key=rank); order = []; placed = set(done_keys)
    while pending:
        used = {}; newly = []; rest = []
        for t in pending:
            ready = all(d in placed for d in (t["depends"] or [])) or t["state"] == "in_progress"
            res = t["resource"]; cap = slots.get(res)
            if ready and (cap is None or used.get(res, 0) < cap):
                order.append(t); newly.append(t["key"]); used[res] = used.get(res, 0) + 1
            else: rest.append(t)
        placed.update(newly)
        if not newly:   # a dependency cycle or a dependency on a task that does not exist: emit what is left in SOP order, labelled
            for t in rest: t["note"] = "dependency not in plan or cyclic: order by SOP only"
            order.extend(rest); break
        pending = rest
    out = []
    for i, t in enumerate(order):
        o = {"position": i + 1, "id": t["id"], "key": t["key"], "title": t["title"], "state": t["state"], "resource": t["resource"], "owner": t["owner"], "sop_step": t["sop_step"]}
        if t["resource"] in unavailable: o["note"] = f"waiting: resource '{t['resource']}' is not available for this client"
        elif t.get("note"): o["note"] = t["note"]
        out.append(o)
    return {"client": client, "order": out, "constraints": cons, "sop": sop, "constraints_source": cfg.get("source")}

def summary(client, user):
    """Counts by state plus what is a result and what is still plan. Default tasks are listed as assumptions."""
    return summarize_tasks(client, tasks_for(client, user))


def summarize_tasks(client, rows):
    by = {s: sum(1 for t in rows if t["state"] == s) for s in STATES}
    return {"client": client, "tasks": len(rows), "by_state": by, "results": [t["key"] for t in rows if t["state"] == "done"],
            "plan_only": [t["key"] for t in rows if t["state"] != "done"], "blocked": [{"key": t["key"], "reason": t["blocked_reason"]} for t in rows if t["state"] == "blocked"],
            "assumptions": [t["key"] for t in rows if t["source"] == "default"],
            "label": ("no client results yet: everything is plan" if not by["done"] else f"{by['done']} of {len(rows)} tasks verified done (artifact + readback)"),
            "rule": "done = required output artifact + readback/verification; drafts, plans and paper runs are never results"}

def label_as_plan(pack):
    """Stamp a legacy end-to-end-on-paper pack as a plan/draft: nothing in it was executed for the client."""
    out = dict(pack or {})
    out["status"] = "plan_draft"; out["executed"] = False; out["label"] = DRAFT_LABEL
    return out
