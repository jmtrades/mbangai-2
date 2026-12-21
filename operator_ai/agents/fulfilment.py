"""Client Fulfilment Agent: runs a student's client end to end ON PAPER: money-maths model (3 scenarios), launch plan, ad hook drafts,
VSL outline, weekly report draft. Drafts only, all queued. Uses the course's reverse-engineered financial model method.
Package 30: everything this agent returns is a PLAN/DRAFT (status plan_draft, executed False): no client task is executed or
delivered here. Delivery state lives in fulfilment_state (planned -> in_progress -> blocked -> done, where done needs the output
artifact and a readback); this run only records the milestone plan as planned tasks. Default metrics are labelled assumptions."""
from .. import mbang_method as _mm
import json, math
from .. import client_pack, llm, tools, db
from .. import fulfilment_state as FS
from ..client_forecast import DEFAULTS, diagnose, validated
from ..runtime import Run

AGENT_USER = {"role": "coach", "username": "fulfilment-agent"}   # the agent records PLANNED tasks only; it never completes one

def money_model(goal, price, close, show, book, cpl):
    """Reverse-engineered model: goal -> sales -> shows -> booked calls -> leads -> ad spend. Inputs are ASSUMPTIONS."""
    out = {}
    for name, f in (("conservative", 0.75), ("expected", 1.0), ("strong", 1.25)):
        c, s, b = min(close * f, 1), min(show * f, 1), min(book * f, 1)
        sales = math.ceil(goal / price); shows = math.ceil(sales / c); calls = math.ceil(shows / s); leads = math.ceil(calls / b)
        out[name] = {"close_rate": round(c, 3), "show_rate": round(s, 3), "book_rate": round(b, 3), "sales": sales, "shows": shows, "booked_calls": calls, "leads": leads, "ad_spend": round(leads * cpl)}
    return out

@_mm.applies(kind='fulfilment', text=0)
def run(client, _started=None):
    client = validated(client)
    r = Run("fulfilment", f"Fulfilment: {client.get('name','?')}", client, subject=client.get("name", ""))
    if _started: _started(r.id)
    r.plan(["Calculate three scenarios from the planning inputs", "Check the client's reported numbers",
            "Review the offer, budget and audience", "Draft the plan, ad hooks, video outline and weekly update",
            "Check the hooks and revise weak openings", "Review the drafts and hold them for approval",
            "Save planned milestones separately from completed work"])
    m = client["model"]
    model_assumed = {k: f"{v} (assumption, not your data)" for k, v in DEFAULTS.items() if k not in m}
    figures = {**DEFAULTS, **m}
    model = r.tool("financial_model", m, lambda: money_model(
        figures["monthly_goal"], figures["offer_value"], figures["close_rate"],
        figures["show_rate"], figures["book_rate"], figures["cost_per_lead"]), plan_idx=0)
    bn = r.tool("find_bottleneck", client["metrics"], lambda: diagnose(client), plan_idx=1)
    met_src = bn["metrics_source"]
    res = r.tool("search_corpus", {}, lambda: tools.search(["financial model reverse engineer goal booked calls leads ad spend", "client launch roadmap fulfilment",
              "direct response ad hook", "VSL script structure", "client reporting communication retention", bn["bottleneck"]], k=10), plan_idx=2, summarize=lambda rs: [x["chunk"].id for x in rs])
    ev = tools.evidence_from(res, prefix="E")
    fallback = client_pack.drafts(client, bn)
    try:
        out, _ = r.tool("llm.draft_fulfilment_pack", {}, lambda: llm.chat(tools.persona("copy") + (
            "\nYou are the Client Fulfilment Agent working for a student on their client's account. Use the evidence privately to prepare drafts. Omit references, source labels and internal instructions. "
            "Use only the supplied offer, confirmed process and target customer. Never invent proof, results, guarantees, prices or fees. "
            "JSON: {\"launch_plan\":[\"specific weekly actions with a measurable checkpoint\"],\"ad_hooks\":[\"5 hooks, no refs, no dollar amounts\"],\"vsl_outline\":[\"9 parts\"]}"),
            f"CLIENT: {json.dumps(client)}\nOBSERVATIONS: {json.dumps(bn)} (lead with next_step. Never report model assumptions as observations or assert an unmeasured bottleneck.)\nMODEL: {json.dumps(model)}\n\nEVIDENCE:\n{tools.fmt_evidence(ev, 500)}", json_mode=True, max_tokens=1800), plan_idx=3,
            summarize=lambda o: list(o[0]) if isinstance(o[0], dict) else [])
        pack = client_pack.checked_pack(out, fallback)
        if pack != fallback:
            r.llm_used.append("pack")
    except llm.LLMError:
        pack = fallback
    def review_hooks():
        if not pack["ad_hooks"]:
            return {"score": None, "top_fixes": ["Add the offer in My clients to draft ad hooks."], "regenerated": False}
        from . import reviewer
        rv = reviewer.run("\n".join(pack.get("ad_hooks", [])), kind="ad", student=f"fulfilment:{client.get('name')}")
        out = {"score": rv["score"], "top_fixes": rv["top_fixes"][:3], "regenerated": False}
        if rv["score"] is not None and rv["score"] < 60:   # G17: no score (too little to check) is not a low score
            try:
                new, _ = llm.chat(tools.persona("copy") + "\nRewrite these ad hooks applying the reviewer's fixes. No proof claims, prices, fees, guarantees or dollar amounts. JSON {\"ad_hooks\":[5 strings]}",
                                  f"HOOKS: {pack.get('ad_hooks')}\nFIXES: {rv['top_fixes']}", json_mode=True, max_tokens=500)
                checked = client_pack.hooks(new.get("ad_hooks")) if isinstance(new, dict) else []
                if checked:
                    pack["ad_hooks"] = checked
                    out["regenerated"] = True
            except llm.LLMError:
                pass
        return out
    rvw = r.tool("agent.reviewer(ad hooks)", {"hooks": len(pack.get("ad_hooks", []))}, review_hooks, plan_idx=4)
    pack = FS.label_as_plan(pack)   # Package 30: a pack produced on paper is a plan/draft, never evidence that a client task ran
    rep = str(pack.get("client_report", ""))
    label = "Plan/draft for review. "
    label += ("Reported figures are from the selected group." if bn["stages"]
              else "Performance figures have not been supplied.")
    pack["client_report"] = label + "\n\n" + rep
    demo = bool(client.get("demo"))
    if demo:   # every $ in a DEMO client report is labelled DEMO data on its line (report rule)
        from ..guardrails import MONEY
        pack["client_report"] = "\n".join(l if not MONEY.search(l) or "DEMO" in l else l.rstrip() + " (DEMO data)" for l in str(pack.get("client_report", "")).splitlines())
    def drafts_for_review():
        name = client.get("name")
        meta = {"client": name, "client_id": client.get("client_id")}
        items = [db.enqueue(r.id, "fulfilment", "client report", "email", name, f"Weekly update: {name}",
                            pack["client_report"], meta, demo)]
        if pack["ad_hooks"]:
            items.append(db.enqueue(r.id, "fulfilment", "ad copy", "ads manager (not connected)", name,
                                    "Ad hook drafts", "\n".join(f"- {h}" for h in pack["ad_hooks"]), meta, demo))
        return items
    qids = r.tool("queue_for_approval", {}, drafts_for_review, plan_idx=5)
    def record_plan():
        name = client.get("name") or ""
        if not name: return {"recorded": 0, "why": "no client name"}
        if FS.tasks_for(name, AGENT_USER): return {"recorded": 0, "why": "plan already recorded for this client"}
        rows = FS.plan_client(name, AGENT_USER, tasks=None)   # the labelled default plan: every task 'planned', source 'default'
        return {"recorded": len(rows), "states": sorted({t["state"] for t in rows}), "label": FS.DEFAULT_LABEL}
    try: tasks = r.tool("fulfilment_state.plan_client", {"client": client.get("name")}, record_plan, plan_idx=6)
    except Exception as e: tasks = {"recorded": 0, "why": f"{type(e).__name__}"}
    return r.finish({"model": model, "model_assumptions": model_assumed, "bottleneck": bn, "hook_review": rvw, "pack": pack, "queued": qids, "report_id": qids[0], "evidence": ev,
                     "status": "plan_draft", "executed": False, "label": FS.DRAFT_LABEL, "tasks": tasks,
                     "inputs": {"model": "assumptions (member figures where given, defaults otherwise)", "metrics": met_src}})
