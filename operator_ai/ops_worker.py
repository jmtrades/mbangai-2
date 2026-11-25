"""Periodic work for the ops modules (one sweep per workspace). Nothing here sends: every outward step it produces is an approval-queue draft.

  lifecycle   due lifecycle steps are released as approval-queue drafts (lifecycle.tick; claims each step once).
  eod         for every EOD config (reporting), yesterday's local day is checked once: who logged a record and who reads 'no record'.
  retention   each recorded client's touchpoints are re-assessed once a day; proposals are counted for the owner, never queued here.
  practice    active practice plans idle past the staleness window are marked stale (the member is asked in-app; no nudge is sent).

tick() walks every workspace (owner DB, demo DB, active member workspaces) like agent_schedules.tick; tick_here() runs one workspace
(the owner route POST /api/ops/worker/tick). The background loop that calls tick() lives in app.py (owned by another stream): the exact
patch is in docs/API_OPS_CONTRACT.md ("Worker registration patch")."""
from __future__ import annotations
import datetime as dt, json, time, traceback
from zoneinfo import ZoneInfo
from . import db, ops_store as S

SYSTEM = {"username": "ops_worker", "role": "owner"}

def _local_yesterday(tz, now):
    try: z = ZoneInfo(tz or "UTC")
    except Exception: z = ZoneInfo("UTC")
    return (dt.datetime.fromtimestamp(now, z) - dt.timedelta(days=1)).date().isoformat()

def _eod(now):
    from . import reporting as R
    n = 0
    for cfg in S.list_("eod_config", SYSTEM, scope="team", status="active", limit=500):
        d = cfg["data"]; day = _local_yesterday(d.get("tz"), now); ref = f"{d['client']}:{day}"
        if S.find("eod_result", SYSTEM, ref, scope="team"): continue
        ms = S.find("report_measurements", SYSTEM, d["client"], scope="team")
        res = R.eod_completeness(d.get("expected") or [], (ms or {}).get("data", {}).get("measurements", []), day, d.get("tz") or "UTC")
        S.put("eod_result", SYSTEM, json.loads(json.dumps(res, default=str)), status="complete" if res["complete"] else "incomplete", ref=ref, member=cfg["member"])
        n += 1
    return n

def _retention(now):
    from . import retention as RT
    try: RT._init()
    except Exception: return 0
    today = dt.date.fromtimestamp(now).isoformat(); n = 0
    for r in db.q("SELECT owner, client_id, data FROM retention_evidence"):
        ref = f"{r['owner']}:{r['client_id']}:{today}"
        if S.find("retention_check", SYSTEM, ref, scope="team"): continue
        try: ev = json.loads(r["data"])
        except (TypeError, ValueError): continue
        a = RT.assess_evidence(ev); tp = RT.touchpoints(ev, a)
        proposed = [it["kind"] for it in tp["items"] if it.get("status") == "proposed"]
        S.put("retention_check", SYSTEM, {"client_id": r["client_id"], "stars": a["stars"], "at_risk": a["at_risk"], "unknown": a["unknown"],
                                          "proposed_touchpoints": proposed, "note": "proposals for the owner; nothing queued or sent by the worker"},
              status="needs_owner" if proposed or a["at_risk"] else "ok", ref=ref, member=r["owner"])
        n += 1
    return n

def _practice(now):
    from . import practice_plan as PP
    today = dt.date.fromtimestamp(now); n = 0
    for rec in S.list_("practice_plan", SYSTEM, scope="team", status="active", limit=500):
        try: st = PP.staleness(rec["data"], today=today)
        except Exception: continue
        if st.get("stale") and not rec["data"].get("stale_flag"):
            S.update(rec["id"], "practice_plan", SYSTEM, data={**rec["data"], "stale_flag": {"at": today.isoformat(), **st}}, scope="team", event="stale_flagged")
            n += 1
    return n

def tick_here(now=None):
    """One workspace (the bound DB / tenant). Each part is isolated: one failing part never stops the others."""
    now = now or time.time(); out = {}
    def part(name, fn):
        try: out[name] = fn()
        except Exception as e:
            traceback.print_exc(); out[name] = {"error": type(e).__name__}
    from . import lifecycle as LC
    part("lifecycle", lambda: LC.tick(now))
    from . import whop_billing as WB
    part("whop_access_ended", lambda: WB.sweep(now))   # parity T1: access ends at the paid period end
    part("eod_checked", lambda: _eod(now))
    part("retention_checked", lambda: _retention(now))
    part("practice_stale_flagged", lambda: _practice(now))
    from . import billing_state
    part("billing_state", lambda: billing_state.tick(now))
    from . import creative_jobs
    part("jobs_resumed", lambda: creative_jobs.resume_paused(now))   # allowance refresh / grant / auto-refill: paused jobs pick up
    from . import paused_builds
    part("builds_resumed", lambda: paused_builds.resume_paused(now))   # paused funnel / webinar builds (Phase 2)
    from . import delivery_bridge
    part("scheduled_emails_sent", lambda: delivery_bridge.send_due(now))   # Phase 1: approved reminders held until their send time
    from . import credits as _cr
    part("orders_reconciled", lambda: _cr.reconcile_open_orders(now))
    from . import lead_search as _ls
    part("suggested_leads_refreshed", lambda: _ls.refresh_suggested(now))   # MASTER_ALL JI-04: 0 credits, no sends   # F-003: a paid top-up is credited even if the webhook never came
    return out

def tick(now=None):
    """Every workspace. Returns {workspace: result}."""
    from . import agent_schedules, tenancy
    now = now or time.time(); res = {}
    try:   # launch B: own-domain verification is box-wide (one registry), so it runs once per tick, not per workspace
        from . import custom_domains
        res["_custom_domains"] = custom_domains.tick(now)
    except Exception:
        traceback.print_exc()
    try:   # MASTER_ALL JI-06: analytics clean-up on the schedule (24 h visitor hashes, 13-month aggregates); box-wide table
        from . import analytics
        with db.use(db.DB):
            analytics.init(); analytics.prune(now)
        res["_analytics_pruned"] = True
    except Exception:
        traceback.print_exc()
    for kind, c in agent_schedules._contexts():
        try:
            cm = db.use(c) if kind == "db" else tenancy.use(c)
            with cm: res[str(c if kind == "db" else c["id"])] = tick_here(now)
        except Exception:
            traceback.print_exc()
    return res
