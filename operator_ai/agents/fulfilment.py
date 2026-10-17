"""Client Fulfilment Agent: runs a student's client end to end on paper: money-maths model (3 scenarios), launch plan, ad hook drafts,
VSL outline, weekly report draft. Drafts only, all queued. Uses the course's reverse-engineered financial model method."""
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

def run(client, _started=None):
    r = Run("fulfilment", f"Fulfilment: {client.get('name','?')}", client, subject=client.get("name", ""))
    if _started: _started(r.id)
    r.plan(["Build the reverse-engineered money model (3 scenarios)", "Retrieve course method: financial model, ads, funnel, reporting",
            "Draft launch plan, ad hooks, VSL outline and weekly client report", "Run guardrails and queue client-facing drafts for approval"])
    m = client.get("model", {})
    model = r.tool("financial_model", m, lambda: money_model(float(m.get("monthly_goal", 20000)), float(m.get("offer_value", 3000)), float(m.get("close_rate", .2)),
                   float(m.get("show_rate", .6)), float(m.get("book_rate", .1)), float(m.get("cost_per_lead", 15))), plan_idx=0)
    res = r.tool("search_corpus", {}, lambda: tools.search(["financial model reverse engineer goal booked calls leads ad spend", "client launch roadmap fulfilment",
              "direct response ad hook", "VSL script structure", "client reporting communication retention"], k=10), plan_idx=1, summarize=lambda rs: [x["chunk"].id for x in rs])
    ev = tools.evidence_from(res, prefix="E")
    try:
        out, _ = r.tool("llm.draft_fulfilment_pack", {}, lambda: llm.chat(tools.persona() + (
            "\nYou are the Client Fulfilment Agent working for a student on their client's account. Using the EVIDENCE as method (cite [E#] in plan items), produce drafts. "
            "Ad hooks/VSL must not contain invented proof, results, guarantees, prices or fees. Report must state that figures are model assumptions, not results. "
            "JSON: {\"launch_plan\":[\"week-by-week items with [E#]\"],\"ad_hooks\":[\"5 hooks, no refs\"],\"vsl_outline\":[\"9 parts\"],\"client_report\":\"short weekly update to the client, no refs, no fees\"}"),
            f"CLIENT: {json.dumps(client)}\nMODEL: {json.dumps(model)}\n\nEVIDENCE:\n{tools.fmt_evidence(ev, 500)}", json_mode=True, max_tokens=1800), plan_idx=2,
            summarize=lambda o: list(o[0].keys()))
        r.llm_used.append("pack"); pack = out
    except llm.LLMError:
        pack = {"launch_plan": ["Week 1: offer + avatar map", "Week 2: ads + funnel build", "Week 3: launch test", "Week 4: bottleneck review"],
                "ad_hooks": [f"{client.get('niche','Owners')}: the one fix before you spend more on ads"], "vsl_outline": ["Hook", "Credibility", "Opportunity", "Offer", "Objections", "Who it's for", "CTA", "Proof (real only)", "Recap"],
                "client_report": "Weekly update: plan and model attached for review. Figures are planning assumptions, not results."}
    pack["launch_plan"] = [tools.verify_citations(str(x), ev)[0] for x in pack.get("launch_plan", [])]
    demo = bool(client.get("demo"))
    qids = r.tool("queue_for_approval", {}, lambda: [
        db.enqueue(r.id, "fulfilment", "client report", "email", client.get("name"), f"Weekly update: {client.get('name')}", pack.get("client_report", ""), {"client": client.get("name")}, demo),
        db.enqueue(r.id, "fulfilment", "ad copy", "ads manager (not connected)", client.get("name"), "Ad hook drafts", "\n".join(f"- {h}" for h in pack.get("ad_hooks", [])), {"client": client.get("name")}, demo)], plan_idx=3)
    return r.finish({"model": model, "pack": pack, "queued": qids, "evidence": ev})
