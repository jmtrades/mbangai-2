"""Action gate for external-system writes (ads + CRM).
 - Every action stores the PRIOR state of its target, the reason, who/what proposed it, and the result -> one-click rollback.
 - Ads: creates are forced PAUSED. Anything that spends, activates or changes a live object needs owner approval in the
   approval queue before it executes. With a real adapter EVERYTHING needs approval (and real mode is off by default).
 - Full audit log entries for propose / approve / execute / fail / rollback."""
import json, time
from . import db
from .adapters import ads as ads_mod
from .adapters.crm import MockCRM

SCHEMA = """CREATE TABLE IF NOT EXISTS actions(id INTEGER PRIMARY KEY, run_id INTEGER, system TEXT, adapter TEXT, account TEXT, op TEXT, target TEXT,
  params TEXT, reason TEXT, needs_approval INTEGER, status TEXT, prior TEXT, result TEXT, queue_id INTEGER, created REAL, executed REAL, rolled_back REAL, error TEXT)"""
def init(): db.x(SCHEMA)

def _adapter(system, account):
    return ads_mod.get_adapter(account) if system == "ads" else MockCRM()

def needs_approval(system, adapter, op, params, prior):
    if system == "ads":
        if adapter.name != "mock": return True
        if op == "launch_test": return True                                             # go-live: spend + activation, always the owner's tap
        if op.startswith("create_") or op == "upload_creative": return False          # paused, no spend
        if op == "set_budget": return True                                              # spends money
        if op == "set_status": return params.get("status") == "ACTIVE" or (prior or {}).get("status") == "ACTIVE"
        if op == "set_targeting": return (prior or {}).get("status") == "ACTIVE"
        return True
    return op in ("move_stage",) and params.get("stage") in ("won", "lost")             # CRM: only terminal stage moves need approval

def _launch_ids(params):
    return list(dict.fromkeys([*(params.get("budgets") or {}).keys(), *(params.get("activate") or [])]))

def _money(v, cur=None):
    try: v = float(v)
    except (TypeError, ValueError): return str(v)
    return f"{cur or '£'}{v:,.2f}".replace(".00", "")

def _money_list(vals, cur=None):
    vs = sorted({float(v) for v in vals if isinstance(v, (int, float))})
    if not vs: return ", ".join(str(v) for v in vals)
    return " and ".join([", ".join(_money(v, cur) for v in vs[:-1]), _money(vs[-1], cur)]) if len(vs) > 1 else _money(vs[0], cur)

def describe(op, target, params, prior):
    if op == "launch_test":
        b = params.get("budgets") or {}
        return (f"Go live on the PRACTICE (mock) account: activate {len(params.get('activate') or [])} paused objects, "
                f"{len(b)} ad sets from zero budget to {_money_list(b.values(), params.get('cur'))}/day each (practice money, total {_money(sum(b.values()), params.get('cur'))}/day)")
    if op == "set_budget": return f"Change daily budget of {target}: {prior.get('daily_budget')} -> {params['daily_budget']}"
    if op == "set_status": return f"Set {target} status: {prior.get('status')} -> {params['status']}"
    if op == "set_targeting": return f"Change targeting of {target}"
    return f"{op} {json.dumps(params)[:160]}"

def propose(system, op, params, reason, account=None, target=None, run_id=None, demo=True):
    init()
    a = _adapter(system, account)
    if system == "ads" and op.startswith("create_"): params = {**params, "status": "PAUSED"}
    if op == "launch_test":   # snapshot every object the launch touches, so rollback returns all of them to PAUSED at $0
        prior = {"objects": {i: {k: (a.get(i) or {}).get(k) for k in ("status", "daily_budget")} for i in _launch_ids(params)}}
    else:
        prior = (a.get(target) if target else None) or {}
    na = needs_approval(system, a, op, params, prior)
    aid = db.x("INSERT INTO actions(run_id,system,adapter,account,op,target,params,reason,needs_approval,status,prior,created) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
               (run_id, system, a.name, getattr(a, "account_id", ""), op, target, json.dumps(params), reason, int(na), "awaiting_approval" if na else "approved", json.dumps(prior, default=str), time.time()))
    db.audit("agent", f"{system}_action_proposed", f"action:{aid}", f"{op} on {target or '-'} via {a.name}: {reason[:200]}")
    if na:
        qid = db.enqueue(run_id, "actions", f"{system}-change", f"{system} ({a.name} adapter)", getattr(a, "account_id", "crm"), describe(op, target, params, prior),
                         f"{describe(op, target, params, prior)}\nReason: {reason}\nAdapter: {a.name} ({'DEMO' if a.name == 'mock' else 'LIVE Meta: creates stay PAUSED, no spend until a separate approved change'}). Prior state stored; revertible.", {"action_id": aid}, demo)
        db.x("UPDATE actions SET queue_id=? WHERE id=?", (qid, aid))
        return get(aid)
    return execute(aid, by="auto (no spend, paused/internal)")

def get(aid):
    r = db.q("SELECT * FROM actions WHERE id=?", (aid,), one=True)
    if r:
        for k in ("params", "prior", "result"): r[k] = json.loads(r[k]) if r.get(k) else None
    return r

def execute(aid, by="owner"):
    act = get(aid)
    if not act or act["status"] not in ("approved", "awaiting_approval"): return act
    if act["needs_approval"] and act["status"] != "approved": raise PermissionError("action needs owner approval first")
    a = _adapter(act["system"], act["account"]); p = act["params"]; op = act["op"]
    try:
        if op == "create_campaign": res = a.create_campaign(p["name"], p.get("objective", "LEADS"), p.get("buying", "ABO"), p.get("daily_budget"))
        elif op == "create_adset": res = a.create_adset(p["campaign_id"], p["name"], p["daily_budget"], p.get("targeting"), p.get("exclusions"))
        elif op == "create_ad": res = a.create_ad(p["adset_id"], p["name"], p.get("creative_id", ""), p.get("creative"))
        elif op == "set_status": res = a.set_status(act["target"], p["status"])
        elif op == "set_budget": res = a.set_budget(act["target"], p["daily_budget"])
        elif op == "set_targeting": res = a.set_targeting(act["target"], p["targeting"])
        elif op == "launch_test":
            for i, b in (p.get("budgets") or {}).items(): a.set_budget(i, b)
            for i in p.get("activate") or []: a.set_status(i, "ACTIVE")
            res = {"id": act["target"], "activated": p.get("activate") or [], "daily_budget_total": sum((p.get("budgets") or {}).values()), "adapter": a.name}
        elif op == "upsert_contact": res = a.upsert_contact(p["name"], p["email"], p.get("stage", "new"), p.get("owner"), p.get("heat"))
        elif op == "move_stage": res = a.move_stage(act["target"], p["stage"])
        elif op == "add_note": res = {"note_id": a.add_note(act["target"], p["body"])}
        elif op == "create_task": res = {"task_id": a.create_task(act["target"], p["title"], p["assignee"], p["due"])}
        else: raise ValueError(f"unknown op {op}")
        if op.startswith("create_") and act["system"] == "ads" and res.get("status") not in (None, "PAUSED"):
            raise RuntimeError("safety: created object is not PAUSED")
        db.x("UPDATE actions SET status='executed', result=?, executed=? WHERE id=?", (json.dumps(res, default=str), time.time(), aid))
        db.audit(by, f"{act['system']}_action_executed", f"action:{aid}", f"{op} via {a.name}")
    except Exception as e:
        db.x("UPDATE actions SET status='failed', error=? WHERE id=?", (str(e)[:300], aid)); db.audit(by, f"{act['system']}_action_failed", f"action:{aid}", str(e)[:200])
    return get(aid)

def rollback(aid, by="owner"):
    act = get(aid)
    if not act or act["status"] != "executed": return act
    a = _adapter(act["system"], act["account"]); prior = act["prior"] or {}; res = act["result"] or {}; op = act["op"]
    if op.startswith("create_"):
        if act["system"] == "ads": a.delete(res.get("id"))
        else: a.delete_contact(res.get("id"))
    elif op == "launch_test":
        for i, st in (prior.get("objects") or {}).items():
            if a.get(i) is None: continue
            a.set_status(i, st.get("status") or "PAUSED"); a.set_budget(i, st.get("daily_budget"))
    elif op == "set_status": a.set_status(act["target"], prior.get("status", "PAUSED"))
    elif op == "set_budget": a.set_budget(act["target"], prior.get("daily_budget"))
    elif op == "set_targeting": a.set_targeting(act["target"], prior.get("targeting") or {})
    elif op == "move_stage": a.move_stage(act["target"], prior.get("stage", "new"))
    elif op == "upsert_contact" and not prior: a.delete_contact(res.get("id"))
    db.x("UPDATE actions SET status='rolled_back', rolled_back=? WHERE id=?", (time.time(), aid))
    db.audit(by, f"{act['system']}_action_rolled_back", f"action:{aid}", f"{op} reverted to prior state")
    return get(aid)

def on_queue_decision(item, decision):
    """Called by db.decide for '<system>-change' queue items."""
    meta = json.loads(item.get("meta") or "{}"); aid = meta.get("action_id")
    if not aid: return
    if decision == "approved":
        db.x("UPDATE actions SET status='approved' WHERE id=? AND status='awaiting_approval'", (aid,)); execute(aid)
    else:
        db.x("UPDATE actions SET status='rejected' WHERE id=?", (aid,)); db.audit("owner", "action_rejected", f"action:{aid}")
