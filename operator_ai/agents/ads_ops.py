"""Ads Ops Agent: reads an ad account through the adapter (mock DEMO account by default), diagnoses it with the course's own rules
(If-This-Then-That, Thunder Dome, Hammer Them, Ad Scaling) plus labelled external best practice, and EXECUTES changes through the
action gate: creates are PAUSED and run immediately on the mock; pausing losers, scaling winners and budget shifts wait for owner approval.
Every action stores prior state for one-click rollback."""
from .. import mbang_method as _mm
import time
from ..config import brand as _brand
import json
from .. import tenancy, llm, tools, actions, guardrails, retrieval, external, settings
from ..adapters import ads as ads_mod
from ..runtime import Run
from .. import ad_strategies as AS
from .. import money as MN

TEST_BUDGET = 50   # proposed DEMO test budget per ad set (practice money), applied only on owner go-live approval

def diagnose(ins, target_cpc):
    """Course rules per ad set. Fatigue is strategy-aware (ad_strategies.fatigue_check): a warm retargeting ad set (Hammer / Forester bin 2 /
    Venus warm) wants frequency, so its high frequency is never flagged as cold fatigue; a cold ad set over frequency 3 is."""
    out = []
    for a in ins:
        f = []
        if a["status"] != "ACTIVE": continue
        warm = "warm" in (a.get("name") or "").lower() or a.get("stage") == "warm"
        pol = a.get("frequency_policy") or ({"stage": "warm", "window_hours": 72, "target_min": 15, "target_max": 20, "fatigue_above": None} if warm else None)
        fat = AS.fatigue_check(pol, a.get("frequency"))
        if fat["fatigue"]: f.append(("fatigue", fat["why"], "ad_scaling"))
        if a.get("ctr") is not None and a["ctr"] < 2: f.append(("ctr_low", f"CTR {a['ctr']}% < 2%: rotate new creatives every 72h until >2%", "if_this_then_that"))
        if a.get("booked_calls", 0) == 0 and a.get("spend", 0) >= 2 * target_cpc: f.append(("loser", f"spent {a['spend']} with 0 booked calls (>= 2x target cost per call {target_cpc})", "if_this_then_that"))
        if a.get("cost_per_call") and a["cost_per_call"] <= target_cpc and a.get("ctr", 0) >= 2: f.append(("winner", f"cost per call {a['cost_per_call']} <= target {target_cpc}, CTR {a['ctr']}%", "ad_scaling"))
        if a.get("frequency") and a["frequency"] < 15 and "warm" in a["name"].lower(): f.append(("freq_low", f"warm retarget frequency {a['frequency']}/7d is far below the 15-20 impressions per lead target", "hammer_them"))
        if f: out.append({"id": a["id"], "name": a["name"], "budget": a.get("daily_budget"), "flags": f})
    return out

@_mm.applies(kind='media_buying', text='brief')
def run(account=None, brief=None, mode="diagnose", _started=None):
    """mode: 'diagnose' = READ-ONLY (no writes, no queue items; shows what it would propose)
             'propose'  = queue pauses/scales for approval + add PAUSED test ads to the existing Thunder Dome campaign
             'build'    = also create a new Thunder Dome campaign (PAUSED)"""
    assert mode in ("diagnose", "propose", "build")
    ad = ads_mod.get_adapter(account)
    r = Run("ads_ops", f"Ads Ops ({mode}) {ad.account_id}", {"account": ad.account_id, "mode": mode, "brief": brief})
    if _started: _started(r.id)
    r.plan(["Read the ad account (adapter: " + ad.name + ")", "Check structure + metrics against review criteria", "Gather supporting details",
            "Write diagnosis and new test creatives", "Guardrail + review new creative copy",
            "Read-only: list the changes it WOULD propose (nothing written)" if mode == "diagnose" else "Execute: create PAUSED test ads; queue pauses/scales for approval"])
    acct = r.tool("adapter.read_account", {"adapter": ad.name}, lambda: {"account": ad.account(), "campaigns": [{k: o[k] for k in ("id", "name", "status", "buying", "daily_budget")} for o in ad.list_objects("campaign")]}, plan_idx=0)
    ins = r.tool("adapter.insights", {"level": "adset", "window": "last_7d"}, lambda: ad.insights("adset"), summarize=lambda x: [{k: i.get(k) for k in ("name", "status", "spend", "ctr", "booked_calls", "cost_per_call", "frequency")} for i in x])
    tcpc = float(settings.get("ads_target_cost_per_call", 150))
    diag = r.tool("apply_course_rules", {"target_cost_per_call": tcpc}, lambda: diagnose(ins, tcpc), plan_idx=1)
    struct = [f"{c['name']}: buying {c['buying']}" for c in acct["campaigns"] if "thunder" in c["name"].lower() and c["buying"] != "ABO"]
    def ev_fn():
        res = []
        for q, d in (("CTR below 2% rotate new creatives every 72 hours", "sop:if_this_then_that"), ("never raise budget more than 20% per day duplicate", "sop:if_this_then_that"),
                     ("thunder dome ABO one ad per ad set exclusion audience", "sop:thunderdome"), ("frequency impressions per lead 72 hours", "sop:hammer_them"), ("scale profitable campaigns only", "sop:ad_scaling")):
            res += retrieval.recall(q, [], pool=2, doc_filter={d})[:1]
        return tools.evidence_from(res, prefix="E")
    ev = r.tool("search_course_rules", {"docs": ["if_this_then_that", "thunderdome", "hammer_them", "ad_scaling"]}, ev_fn, plan_idx=2, summarize=lambda e: [f"{x['ref']} {x['file']} L{x['lines']}" for x in e])
    ext = external.snippets("ads,meta,creative")[:4]
    replayed = None
    try:
        out, _ = r.tool("llm.diagnose_and_create", {}, lambda: llm.chat(tools.persona("copy") + (
            "\nYou are the Ads Ops agent. Using the supplied review criteria without reference labels, "
            "write a short diagnosis and 3 new test ad creatives for a Thunder Dome test. Creatives: no invented proof, results, guarantees, prices or fees; no dollar amounts at all. Use only the supplied business. If no brief is supplied, return an empty creatives array. "
            "JSON: {\"diagnosis\":\"markdown bullets\",\"creatives\":[{\"name\":..,\"headline\":..,\"primary_text\":..}]}"),
            f"BRIEF: {brief or 'No brief supplied. Ask for the business and offer before writing creatives.'}\nDIAGNOSTICS: {json.dumps(diag)}\nSTRUCTURE ISSUES: {struct}\n\nCOURSE EVIDENCE:\n{tools.fmt_evidence(ev, 500)}\n\n{external.fmt(ext)}",
            json_mode=True, max_tokens=1300), plan_idx=3, summarize=lambda o: {"creatives": len(o[0].get("creatives", []))})
        r.llm_used.append("ads"); diagnosis, creatives = out.get("diagnosis", ""), out.get("creatives", [])[:3]
    except llm.LLMError:
        from ..runtime import replay
        rep = None if tenancy.is_client() else replay("ads_ops", "ads", lambda inp: True)
        if rep and rep[2].get("creatives"):
            replayed = {"run_id": rep[0], "at": time.strftime("%d %b %H:%M", time.localtime(rep[1] or time.time())), "label": f"Diagnosis and creatives replayed from AI run #{rep[0]}: the AI is offline right now"}
            # AI offline: reuse the last real AI diagnosis + creatives (labelled); every action below is still freshly gated on the mock account
            rid, ts, prev = rep
            r.note(f"AI offline: diagnosis and creatives replayed from AI run #{rid}; actions are freshly created on the practice account.")
            r.mark(3, "replayed")
            diagnosis = f"_Replayed from AI run #{rid} (the AI is offline right now). Actions below are new and gated as usual._\n\n" + (prev.get("diagnosis") or "")
            creatives = [{k: c.get(k) for k in ("name", "headline", "primary_text")} for c in prev["creatives"]][:3]
            ev = prev.get("evidence") or ev; ext = prev.get("external") or ext
        else:
          diagnosis = "\n".join(f"- **{d['name']}**: " + "; ".join(x[1] for x in d["flags"]) for d in diag) or "No rule breaches found."
          creatives = [] if tenancy.is_client() else [{"name": "DEMO test A", "headline": "Empty chairs are a follow-up problem", "primary_text": "Most clinics buy more ads. The leak is the 5 minutes after an enquiry. See the 3-step fix."}]
    if tenancy.is_client() and not (brief or "").strip():
        creatives = []
        diagnosis = "Share your business and offer so I can draft relevant ads."
    diagnosis = tools.verify_citations(diagnosis, ev + [{"ref": x["ref"]} for x in ext])[0]
    from .. import claim_check
    diagnosis = claim_check.generated(diagnosis,(brief,diag,ins))
    creatives = claim_check.generated(creatives,brief)
    def gate():
        ok = []
        for c in creatives:
            g = guardrails.check(f"{c.get('headline','')}\n{c.get('primary_text','')}", prospect=True)
            ok.append({**c, "guardrail": g["flags"], "allowed": not g["blocked"]})
        return ok
    checked = r.tool("guardrail_creatives", {"n": len(creatives)}, gate, plan_idx=4, summarize=lambda x: [(c["name"], c["allowed"]) for c in x])
    def preview():
        out = [{"op": "create_adset + create_ad (PAUSED, zero budget)", "target": c["name"], "status": "preview: not executed", "needs_approval": False} for c in checked if c["allowed"]]
        for d in diag:
            kinds = {x[0] for x in d["flags"]}
            if "loser" in kinds: out.append({"op": "set_status PAUSED", "target": d["name"], "status": "preview: would need owner approval", "needs_approval": True})
            elif "winner" in kinds and d.get("budget"): out.append({"op": "set_budget +20%", "target": d["name"], "status": "preview: would need owner approval", "needs_approval": True})
        return out
    def act():
        done = []
        tdc = next((c["id"] for c in acct["campaigns"] if "thunder" in c["name"].lower()), None)
        if mode == "build" or not tdc:
            a = actions.propose("ads", "create_campaign", {"name": f"DEMO | Thunder Dome | {_brand()} build", "objective": "LEADS", "buying": "ABO"}, "Build a Thunder Dome test campaign (ABO) per course rules", ad.account_id, run_id=r.id)
            done.append(a); tdc = (a.get("result") or {}).get("id")
        new_cmp = tdc if (mode == "build" or not any("thunder" in c["name"].lower() for c in acct["campaigns"])) else None
        budgets, activate = {}, ([tdc] if new_cmp and tdc else [])
        for c in [c for c in checked if c["allowed"]]:
            # created PAUSED at $0/day; the proposed test budget only applies after the owner's one-tap go-live approval
            s = actions.propose("ads", "create_adset", {"campaign_id": tdc, "name": f"DEMO | {c['name']}", "daily_budget": 0, "proposed_daily_budget": TEST_BUDGET, "targeting": {"geo": ["GB"], "audience": "broad"},
                                "exclusions": ["3s-video-viewers-of-this-ad"]},   # ad_policy fails closed on unknown params, so the capability note lives in the description
                                "Thunder Dome: one creative per ad set, own budget, exclude its own 3-second viewers (3s-view audience support on this account: unverified until the Builder checks it)", ad.account_id, run_id=r.id)
            done.append(s); sid = (s.get("result") or {}).get("id")
            if sid:
                budgets[sid] = TEST_BUDGET; activate.append(sid)
                ad_a = actions.propose("ads", "create_ad", {"adset_id": sid, "name": f"DEMO ad | {c['name']}", "creative": {"headline": c["headline"], "primary_text": c["primary_text"]}}, "New test creative (PAUSED)", ad.account_id, run_id=r.id)
                done.append(ad_a); aid_ = (ad_a.get("result") or {}).get("id")
                if aid_: activate.append(aid_)
        if budgets:
            done.append(actions.propose("ads", "launch_test", {"campaign_id": tdc, "budgets": budgets, "activate": activate},
                                        f"Go live: Thunder Dome test, {len(budgets)} ad sets at {TEST_BUDGET}/day each (practice account). Created PAUSED at zero budget; this is the only step that spends.",
                                        ad.account_id, tdc, run_id=r.id))
        for d in diag:
            kinds = {x[0] for x in d["flags"]}
            if "loser" in kinds: done.append(actions.propose("ads", "set_status", {"status": "PAUSED"}, "Pause loser: " + "; ".join(x[1] for x in d["flags"]), ad.account_id, d["id"], run_id=r.id))
            elif "winner" in kinds and d.get("budget"):
                done.append(actions.propose("ads", "set_budget", {"daily_budget": MN.num(MN.q(MN.D(d["budget"]) * MN.D("1.2"), (acct["account"] if isinstance(acct.get("account"), dict) else {}).get("currency") or "GBP"))}, "Scale winner +20% (course: don't raise automated budgets more than 10-30%/day)", ad.account_id, d["id"], run_id=r.id))
        return [{"id": a["id"], "op": a["op"], "target": a["target"], "status": a["status"], "needs_approval": bool(a["needs_approval"]), "queue_id": a.get("queue_id"),
                 "name": (a.get("params") or {}).get("name") or a.get("target"), "daily_budget": (a.get("params") or {}).get("daily_budget")} for a in done]
    if mode == "diagnose":
        acts = r.tool("preview_changes (read-only)", {"adapter": ad.name, "writes": 0}, preview, plan_idx=5)
    else:
        acts = r.tool("execute_via_action_gate", {"adapter": ad.name}, act, plan_idx=5)
    honesty = ("This is a generic DEMO test structure on the practice adapter, not a Thunder Dome manifest: a faithful Thunder Dome needs "
               "ad_strategies.thunderdome_manifest (own-video 3-second exclusions per ad set, coherent ABO budget, readback) and an exec_hub approval.")
    return r.finish({"replayed": replayed, "strategy_fidelity": honesty, "mode": mode, "read_only": mode == "diagnose", "account": acct["account"], "insights": ins, "diagnostics": diag, "structure_issues": struct, "diagnosis": diagnosis, "creatives": checked,
                     "actions": acts, "evidence": ev, "external": ext})
