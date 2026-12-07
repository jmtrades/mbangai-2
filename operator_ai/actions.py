"""Action gate for external-system writes (ads + CRM).
 - Every action stores the PRIOR state of its target, the reason, who/what proposed it, and the result -> one-click rollback.
 - Ads: creates are forced PAUSED. Anything that spends, activates or changes a live object needs owner approval in the
   approval queue before it executes. With a real adapter EVERYTHING needs approval (and real mode is off by default).
 - Full audit log entries for propose / approve / execute / fail / rollback."""
import json, time
from . import db
from . import spend_guard as SG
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

def _budget_of(a, obj_id, depth=3):
    """Daily budget that actually governs an object (its own, else its ad set's / campaign's). None if unknown."""
    o = a.get(obj_id) if obj_id else None
    for _ in range(depth):
        if not o: return None
        if o.get("daily_budget") not in (None, ""): return float(o["daily_budget"])
        par = o.get("parent") or o.get("adset_id") or o.get("campaign_id")
        o = a.get(par) if par else None
    return None

def _risk(a, op, target, params, prior):
    """What an ads action can do to spend, for spend_guard's caps and before/after preview."""
    if op.startswith("create_") or op == "upload_creative":
        return {"risk": "change", "before": None, "after": {"created": op, "status": "PAUSED"}}
    if op == "launch_test":
        b = {k: float(v) for k, v in (params.get("budgets") or {}).items()}
        was = sum(float((prior.get("objects") or {}).get(i, {}).get("daily_budget") or 0) for i in b)
        return {"risk": "spend", "amount_after": round(sum(b.values()), 2), "delta": round(sum(b.values()) - was, 2), "pct": None,
                "before": {"daily": was, "status": "PAUSED"}, "after": {"daily": sum(b.values()), "budgets": b, "activate": params.get("activate") or []}}
    if op == "set_budget":
        try: new = float(params["daily_budget"])
        except (KeyError, TypeError, ValueError): return {"risk": "spend", "amount_after": None, "delta": None, "pct": None}
        old = float(prior.get("daily_budget") or 0)
        if new <= old: return {"risk": "reduce", "before": {"daily": old}, "after": {"daily": new}}
        return {"risk": "spend", "amount_after": new, "delta": round(new - old, 2), "pct": ((new / old - 1) * 100) if old else None,
                "before": {"daily": old}, "after": {"daily": new}}
    if op == "set_status":
        st = str(params.get("status") or "").upper()
        if st != "ACTIVE": return {"risk": "reduce", "before": {"status": prior.get("status")}, "after": {"status": st}}
        if str(prior.get("status") or "").upper() == "ACTIVE": return {"risk": "change", "before": {"status": "ACTIVE"}, "after": {"status": "ACTIVE"}}
        b = _budget_of(a, target)
        return {"risk": "spend", "amount_after": b, "delta": b, "pct": None, "before": {"status": prior.get("status"), "daily": 0}, "after": {"status": "ACTIVE", "daily": b}}
    if op == "set_targeting": return {"risk": "change", "before": {"targeting": prior.get("targeting")}, "after": {"targeting": params.get("targeting")}}
    return {"risk": "spend", "amount_after": None, "delta": None, "pct": None}

def _fp(act):
    return SG.fingerprint("actions", act["op"], {"target": act["target"], "params": act["params"]}, act["account"], "practice" if act["adapter"] == "mock" else "live")

def propose(system, op, params, reason, account=None, target=None, run_id=None, demo=True):
    init()
    a = _adapter(system, account)
    if system == "ads" and op.startswith("create_"): params = {**params, "status": "PAUSED"}
    if op == "launch_test":   # snapshot every object the launch touches, so rollback returns all of them to PAUSED at $0
        prior = {"objects": {i: {k: (a.get(i) or {}).get(k) for k in ("status", "daily_budget")} for i in _launch_ids(params)}}
    elif op == "upsert_contact" and system != "ads":
        # t985u: remember the contact as it was. With no snapshot, undo treated every upsert as a new contact and deleted one that already existed.
        try: ex = db.q("SELECT * FROM crm_contacts WHERE email=?", (params.get("email"),), one=True)
        except Exception: ex = None
        prior = dict(ex) if ex else {}
    else:
        prior = (a.get(target) if target else None) or {}
    na = needs_approval(system, a, op, params, prior)
    pol = None
    if system == "ads":   # ad_policy (Junior 3 Nov): pause / resume / spend = exact owner tap; allowed + real account = one tap; only sandboxes run untapped
        from . import ad_policy as AP
        pol = AP.classify(op, params, system="actions", prior=prior, account=" ".join(x for x in (account or "", getattr(a, "account_id", "") or "") if x), sandbox=(a.name == "mock"), by="agent", ref=f"actions:{op}:{target or '-'}")
        if pol["needs_tap"]: na = True
    params = json.loads(json.dumps(params, default=str))
    aid = db.x("INSERT INTO actions(run_id,system,adapter,account,op,target,params,reason,needs_approval,status,prior,created) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
               (run_id, system, a.name, getattr(a, "account_id", ""), op, target, json.dumps(params), reason, int(na), "awaiting_approval" if na else "approved", json.dumps(prior, default=str), time.time()))
    db.audit("agent", f"{system}_action_proposed", f"action:{aid}", f"{op} on {target or '-'} via {a.name}: {reason[:200]}")
    if pol and pol["class"] == "protected":
        db.x("UPDATE actions SET status='failed', error=? WHERE id=?", (pol["reason"], aid))
        db.audit("ad_policy", "ads_action_refused_protected", f"action:{aid}", op)
        return get(aid)
    if na and system == "ads":   # hardening2: caps + kill switch + dry-run preview before anything is queued
        try:
            SG.register("actions", aid, op, {"target": target, "params": params}, account=getattr(a, "account_id", ""),
                        mode="practice" if a.name == "mock" else "live", by="agent", **_risk(a, op, target, params, prior))
        except SG.Blocked as e:
            db.x("UPDATE actions SET status='failed', error=? WHERE id=?", (str(e)[:300], aid))
            db.audit("spend_guard", "ads_action_blocked", f"action:{aid}", f"{op} {e.kind}")
            return get(aid)
    if na:
        qid = db.enqueue(run_id, "actions", f"{system}-change", f"{system} ({a.name} adapter)", getattr(a, "account_id", "crm"), describe(op, target, params, prior),
                         f"{describe(op, target, params, prior)}\nReason: {reason}\nAdapter: {a.name} ({'DEMO' if a.name == 'mock' else 'LIVE Meta: creates stay PAUSED, no spend until a separate approved change'}). Prior state stored; revertible." + (f"\nPolicy: {pol['class']} ({'blocked: needs your exact approval' if not pol['allowed'] else 'allowed: one approval tap before it touches the platform'})." if pol else ""), {"action_id": aid, **({"ad_policy": pol["class"]} if pol else {})}, demo)
        db.x("UPDATE actions SET queue_id=? WHERE id=?", (qid, aid))
        if system == "ads": SG.link_queue("actions", aid, qid)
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
    if act["system"] == "ads":   # hardening2: the one choke point (single-use claim, fingerprint, expiry, caps, kill switch)
        if not act["needs_approval"]:   # ad_policy, second check at the writer: an untapped write must be an allowed op on a sandbox
            from . import ad_policy as AP
            pol = AP.classify(op, p, system="actions.execute", account=act["account"] or "", sandbox=(act["adapter"] == "mock"), by=by, ref=f"action:{aid}")
            if not pol["may_execute_without_tap"]:
                db.x("UPDATE actions SET status='failed', error=? WHERE id=?", (("needs approval: " + pol["reason"])[:300], aid))
                db.audit("ad_policy", "ads_untapped_write_refused", f"action:{aid}", f"{op} {pol['class']}")
                return get(aid)
        try:
            gate = (SG.execute("actions", aid, _fp(act), by) if act["needs_approval"] else
                    SG.no_spend("actions", aid, op, {"target": act["target"], "params": p}, act["account"], "practice" if act["adapter"] == "mock" else "live", by))
            with gate: return _do(act, a, p, op, aid, by)
        except SG.Duplicate:
            return get(aid)
        except SG.Blocked as e:
            db.x("UPDATE actions SET status='failed', error=? WHERE id=? AND status IN ('approved','awaiting_approval')", (str(e)[:300], aid))
            db.audit("spend_guard", "ads_action_blocked", f"action:{aid}", f"{op} {e.kind}")
            return get(aid)
        except _Failed:
            return get(aid)
    return _do(act, a, p, op, aid, by, swallow=True)

class _Failed(Exception): pass

def _do(act, a, p, op, aid, by, swallow=False):
    try:
        if op == "create_campaign": res = a.create_campaign(p["name"], p.get("objective", "LEADS"), p.get("buying", "ABO"), p.get("daily_budget"))
        elif op == "create_adset": res = a.create_adset(p["campaign_id"], p["name"], p["daily_budget"], p.get("targeting"), p.get("exclusions"))
        elif op == "create_ad": res = a.create_ad(p["adset_id"], p["name"], p.get("creative_id", ""), p.get("creative"))
        elif op == "upload_creative": res = a.upload_creative(p.get("name", ""), p.get("primary_text", ""), p.get("headline", ""), p.get("media_ref", ""))   # agentichard H6: was 'unknown op'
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
        if isinstance(e, SG.Blocked): raise
        db.x("UPDATE actions SET status='failed', error=? WHERE id=?", (str(e)[:300], aid)); db.audit(by, f"{act['system']}_action_failed", f"action:{aid}", str(e)[:200])
        if not swallow: raise _Failed() from e   # the guard records the run as failed (not executed)
    return get(aid)

ROLLBACK_SPENDS = ("Undoing this would switch ads back on or raise a budget, so I won't do it as an undo. Ask me for that change and "
                   "you'll get an approval card with the exact numbers. Nothing was changed.")

def _rollback_raises_spend(a, act):
    """True if restoring the prior state would activate something or raise a budget (that needs a fresh approval)."""
    prior = act["prior"] or {}; op = act["op"]
    def up(obj_id, st, bud):
        now = a.get(obj_id) or {}
        if str(st or "").upper() == "ACTIVE" and str(now.get("status") or "").upper() != "ACTIVE": return True
        try: return bud is not None and float(bud) > float(now.get("daily_budget") or 0) + 1e-9
        except (TypeError, ValueError): return True
    if op == "launch_test": return any(up(i, v.get("status"), v.get("daily_budget")) for i, v in (prior.get("objects") or {}).items() if a.get(i) is not None)
    if op == "set_status": return up(act["target"], prior.get("status", "PAUSED"), None)
    if op == "set_budget": return up(act["target"], None, prior.get("daily_budget"))
    if op == "set_targeting": return str((a.get(act["target"]) or {}).get("status") or "").upper() == "ACTIVE"
    return False

def rollback(aid, by="owner"):
    act = get(aid)
    if not act or act["status"] != "executed": return act
    a = _adapter(act["system"], act["account"]); prior = act["prior"] or {}; res = act["result"] or {}; op = act["op"]
    if act["system"] == "ads":
        if _rollback_raises_spend(a, act):
            db.audit(by, "ads_rollback_refused", f"action:{aid}", "would raise spend or re-activate: needs a fresh approval")
            raise PermissionError(ROLLBACK_SPENDS)
        with SG.internal(f"rollback:{aid}"):   # reduce-only ticket: any write that could spend is refused by the adapters
            return _rollback(act, a, prior, res, op, aid, by)
    return _rollback(act, a, prior, res, op, aid, by)

class CannotUndo(PermissionError):
    """t985u: an action with no automatic undo. Raised BEFORE anything is marked, so the list never says 'rolled back' for a change that is still there."""

NO_UNDO = {"add_note": "The note is still on the contact: I can't take a note back automatically. Remove it in your CRM if you don't want it there.",
           "create_task": "The task is still on the contact: I can't take a task back automatically. Remove it in your CRM if you don't want it there.",
           "upload_creative": "The uploaded creative is still in the ad account's library (unused, nothing is spending on it). I can't remove it automatically.",
           "upsert_contact": "This change updated a contact that already existed, and I didn't keep the earlier values, so I can't put them back automatically."}

def _rollback(act, a, prior, res, op, aid, by):
    if op in ("add_note", "create_task", "upload_creative") or (op == "upsert_contact" and prior and not (prior.get("id") and hasattr(a, "set_fields")))             or (op.startswith("create_") and not res.get("id")):
        db.audit(by, f"{act['system']}_rollback_not_possible", f"action:{aid}", op)
        raise CannotUndo(NO_UNDO.get(op, "This change can't be undone automatically, so nothing was changed."))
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
    elif op == "upsert_contact":   # the contact existed before: put its earlier values back (never delete it)
        a.set_fields(prior["id"], **{k: prior.get(k) for k in ("name", "stage", "owner", "heat")})
    db.x("UPDATE actions SET status='rolled_back', rolled_back=? WHERE id=?", (time.time(), aid))
    db.audit(by, f"{act['system']}_action_rolled_back", f"action:{aid}", f"{op} reverted to prior state")
    return get(aid)

def on_queue_decision(item, decision):
    """Called by db.decide for '<system>-change' queue items."""
    meta = json.loads(item.get("meta") or "{}"); aid = meta.get("action_id")
    if not aid: return
    if decision == "approved":
        act = get(aid)
        if act and act["system"] == "ads" and act["status"] == "awaiting_approval":
            try: SG.approve("actions", aid, None, _fp(act))   # needs a person's tap on this exact queue card; single use
            except SG.Duplicate: return
            except SG.Blocked as e:
                if e.kind in ("not_human", "not_owner"): raise PermissionError(str(e))
                db.x("UPDATE actions SET status='failed', error=? WHERE id=? AND status='awaiting_approval'", (str(e)[:300], aid))
                db.x("UPDATE queue SET status='failed' WHERE id=? AND status='approved'", (item["id"],)); return
        db.x("UPDATE actions SET status='approved' WHERE id=? AND status='awaiting_approval'", (aid,)); execute(aid)
    else:
        SG.reject("actions", aid, None)
        db.x("UPDATE actions SET status='rejected' WHERE id=? AND status='awaiting_approval'", (aid,)); db.audit("owner", "action_rejected", f"action:{aid}")
