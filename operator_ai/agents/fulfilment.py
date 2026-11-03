"""Client Fulfilment Agent: runs a student's client end to end on paper: money-maths model (3 scenarios), launch plan, ad hook drafts,
VSL outline, weekly report draft. Drafts only, all queued. Uses the course's reverse-engineered financial model method."""
from .. import mbang_method as _mm
import json, math
from .. import llm, tools, db
from ..runtime import Run

def money_model(goal, price, close, show, book, cpl):
    """Reverse-engineered model: goal -> sales -> shows -> booked calls -> leads -> ad spend. Inputs are ASSUMPTIONS."""
    out = {}
    for name, f in (("conservative", 0.75), ("expected", 1.0), ("strong", 1.25)):
        c, s, b = min(close * f, .9), min(show * f, .95), min(book * f, .9)
        sales = math.ceil(goal / price); shows = math.ceil(sales / c); calls = math.ceil(shows / s); leads = math.ceil(calls / b)
        out[name] = {"close_rate": round(c, 3), "show_rate": round(s, 3), "book_rate": round(b, 3), "sales": sales, "shows": shows, "booked_calls": calls, "leads": leads, "ad_spend": round(leads * cpl)}
    return out

@_mm.applies(kind='fulfilment', text=0)
def run(client, _started=None):
    r = Run("fulfilment", f"Fulfilment: {client.get('name','?')}", client, subject=client.get("name", ""))
    if _started: _started(r.id)
    r.plan(["Build the reverse-engineered money model (3 scenarios)", "Find the bottleneck from the client's funnel metrics", "Retrieve course method: financial model, ads, funnel, reporting",
            "Draft launch plan, ad hooks, VSL outline and weekly client report", "Work Reviewer audits the hooks; regenerate any that score low", "Run guardrails and queue client-facing drafts for approval"])
    m = dict(client.get("model") or {})
    for k, top in (("monthly_goal", "monthly_goal"), ("offer_value", "price")):   # the form posts goal/price at the top level
        if m.get(k) in (None, "") and client.get(top) not in (None, ""):
            from .sales import money
            if money(client[top]) > 0: m[k] = money(client[top])
    model = r.tool("financial_model", m, lambda: money_model(float(m.get("monthly_goal", 20000)), float(m.get("offer_value", 3000)), float(m.get("close_rate", .2)),
                   float(m.get("show_rate", .6)), float(m.get("book_rate", .1)), float(m.get("cost_per_lead", 15))), plan_idx=0)
    met = client.get("metrics") or {"opt_in_rate": .18, "show_rate": .45, "close_rate": .22, "ctr": 1.4}
    BENCH = {"ctr": (2.0, "CTR below 2% (If-This-Then-That SOP)"), "opt_in_rate": (.30, "opt-in below 30% (Mastering Webinars SOP)"), "show_rate": (.65, "show rate low: no-show above 35% (If-This-Then-That SOP)"), "close_rate": (.20, "close rate")}
    def bottleneck():
        gaps = sorted(((m, v / BENCH[m][0], BENCH[m][1]) for m, v in met.items() if m in BENCH and v < BENCH[m][0]), key=lambda x: x[1])
        return {"metrics": met, "bottleneck": gaps[0][2] if gaps else "none below course thresholds", "all_below": [g[2] for g in gaps], "note": "DEMO metrics; thresholds from course SOPs"}
    bn = r.tool("find_bottleneck", met, bottleneck, plan_idx=1)
    res = r.tool("search_corpus", {}, lambda: tools.search(["financial model reverse engineer goal booked calls leads ad spend", "client launch roadmap fulfilment",
              "direct response ad hook", "VSL script structure", "client reporting communication retention", bn["bottleneck"]], k=10), plan_idx=2, summarize=lambda rs: [x["chunk"].id for x in rs])
    ev = tools.evidence_from(res, prefix="E")
    try:
        out, _ = r.tool("llm.draft_fulfilment_pack", {}, lambda: llm.chat(tools.persona("copy") + (
            "\nYou are the Client Fulfilment Agent working for a student on their client's account. Using the EVIDENCE as method (cite [E#] in plan items), produce drafts. "
            "Ad hooks/VSL must not contain invented proof, results, guarantees, prices or fees. Report must state that figures are model assumptions, not results. "
            "JSON: {\"launch_plan\":[\"week-by-week items with [E#]\"],\"ad_hooks\":[\"5 hooks, no refs, no dollar amounts\"],\"vsl_outline\":[\"9 parts\"],\"client_report\":\"short weekly update to the client, no refs, no fees or pricing words; write every $ amount as e.g. $1,200 (DEMO data)\"}"),
            f"CLIENT: {json.dumps(client)}\nBOTTLENECK: {json.dumps(bn)} (the launch plan must attack this first)\nMODEL: {json.dumps(model)}\n\nEVIDENCE:\n{tools.fmt_evidence(ev, 500)}", json_mode=True, max_tokens=1800), plan_idx=3,
            summarize=lambda o: list(o[0].keys()))
        r.llm_used.append("pack"); pack = out
    except llm.LLMError:
        pack = {"launch_plan": ["Week 1: offer + avatar map", "Week 2: ads + funnel build", "Week 3: launch test", "Week 4: bottleneck review"],
                "ad_hooks": [f"{client.get('niche','Owners')}: the one fix before you spend more on ads"], "vsl_outline": ["Hook", "Credibility", "Opportunity", "Offer", "Objections", "Who it's for", "CTA", "Proof (real only)", "Recap"],
                "client_report": "Weekly update: plan and model attached for review. Figures are planning assumptions, not results."}
    pack["launch_plan"] = [tools.verify_citations(str(x), ev)[0] for x in pack.get("launch_plan", [])]
    def review_hooks():
        from . import reviewer
        rv = reviewer.run("\n".join(pack.get("ad_hooks", [])), kind="ad", student=f"fulfilment:{client.get('name')}")
        out = {"score": rv["score"], "top_fixes": rv["top_fixes"][:3], "regenerated": False}
        if rv["score"] < 60:
            try:
                new, _ = llm.chat(tools.persona("copy") + "\nRewrite these ad hooks applying the reviewer's fixes. No proof claims, prices, fees, guarantees or dollar amounts. JSON {\"ad_hooks\":[5 strings]}",
                                  f"HOOKS: {pack.get('ad_hooks')}\nFIXES: {rv['top_fixes']}", json_mode=True, max_tokens=500)
                if new.get("ad_hooks"): pack["ad_hooks"] = new["ad_hooks"][:5]; out["regenerated"] = True
            except llm.LLMError:
                pass
        return out
    rvw = r.tool("agent.reviewer(ad hooks)", {"hooks": len(pack.get("ad_hooks", []))}, review_hooks, plan_idx=4)
    demo = bool(client.get("demo"))
    if demo:   # every $ in a DEMO client report is labelled DEMO data on its line (report rule)
        from ..guardrails import MONEY
        pack["client_report"] = "\n".join(l if not MONEY.search(l) or "DEMO" in l else l.rstrip() + " (DEMO data)" for l in str(pack.get("client_report", "")).splitlines())
    qids = r.tool("queue_for_approval", {}, lambda: [
        db.enqueue(r.id, "fulfilment", "client report", "email", client.get("name"), f"Weekly update: {client.get('name')}", pack.get("client_report", ""), {"client": client.get("name")}, demo),
        db.enqueue(r.id, "fulfilment", "ad copy", "ads manager (not connected)", client.get("name"), "Ad hook drafts", "\n".join(f"- {h}" for h in pack.get("ad_hooks", [])), {"client": client.get("name")}, demo)], plan_idx=3)
    return r.finish({"model": model, "bottleneck": bn, "hook_review": rvw, "pack": pack, "queued": qids, "evidence": ev})
