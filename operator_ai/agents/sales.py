"""Sales Agent: qualifies + scores an inbound lead (transparent rules), drafts reply / setter script / pre-call brief / follow-ups grounded
in the course's sales SOPs, proposes a call slot (calendar placeholder). Everything outgoing goes to the approval queue."""
import json
from .. import llm, tools, db
from ..runtime import Run
from .common import next_slots

QUESTIONS = [
    {"key": "business", "q": "What do you sell and to whom?"},
    {"key": "revenue", "q": "Roughly what's your monthly revenue right now?", "type": "number"},
    {"key": "capital", "q": "Do you have capital set aside to invest in growing this (ads, team, programme)?", "options": ["yes", "some", "no"]},
    {"key": "timeline", "q": "How soon do you want to start?", "options": ["now", "1-3 months", "later"]},
    {"key": "decision", "q": "Are you the decision-maker?", "options": ["yes", "shared", "no"]},
    {"key": "bottleneck", "q": "What's the single biggest thing holding growth back?"},
]

def score_lead(a):
    pts, why = 0, []
    def add(n, reason): nonlocal pts; pts += n; why.append(f"{'+' if n >= 0 else ''}{n} {reason}")
    rev = float(a.get("revenue") or 0)
    add(25 if rev >= 10000 else 15 if rev >= 3000 else 5 if rev > 0 else 0, f"monthly revenue {rev:,.0f}")
    add({"yes": 25, "some": 12}.get(a.get("capital"), 0), f"capital to invest: {a.get('capital') or 'unknown'}")
    add({"now": 20, "1-3 months": 10}.get(a.get("timeline"), 0), f"timeline: {a.get('timeline') or 'unknown'}")
    add({"yes": 15, "shared": 8}.get(a.get("decision"), 0), f"decision-maker: {a.get('decision') or 'unknown'}")
    add(15 if len((a.get("bottleneck") or "").split()) >= 4 else 0, "clear bottleneck stated" if len((a.get("bottleneck") or "").split()) >= 4 else "bottleneck vague")
    tier = "hot" if pts >= 70 else "warm" if pts >= 40 else "cold"
    return {"score": pts, "tier": tier, "breakdown": why}

LEVERS = [("show", "show rate on calls already booked"), ("no-show", "show rate on calls already booked"), ("booked", "booked calls from existing leads"),
          ("calls", "booked calls from existing leads"), ("close", "close rate on calls taken"), ("lead", "lead-to-call conversion"), ("client", "booked calls from existing leads")]

def target(a):
    """Conservative outcome TARGET for line 1 of outreach (house style RULE 1-3). Internal maths only; never a guarantee.
    Assumption: one lever lifts current monthly revenue by 10% (low end), rounded DOWN to the nearest $1K."""
    rev = float(a.get("revenue") or 0)
    b = (a.get("bottleneck") or "").lower()
    lever = next((l for k, l in LEVERS if k in b), "booked calls from existing leads")
    if rev < 5000:
        return {"figure": None, "lever": lever, "internal_math": f"Stated revenue {rev:,.0f}/mo is too low/unknown for a credible conservative target; owner must add numbers or drop the figure."}
    raw = rev * 0.10; step = 1000 if raw >= 5000 else 100
    fig = int(raw // step * step)
    return {"figure": fig, "lever": lever, "internal_math": f"Stated revenue ${rev:,.0f}/mo x 10% (conservative single-lever lift: {lever}) = ${raw:,.0f} -> rounded down to ${fig:,}. Assumption, not a result."}

def run(lead, _started=None):
    a = lead.get("answers", {})
    r = Run("sales", f"Lead: {lead.get('name','?')}", lead, subject=lead.get("name", ""))
    if _started: _started(r.id)
    r.plan(["Score the lead against qualification rules", "Work out a conservative outcome target (internal maths)", "Retrieve the course's setter / show-rate / follow-up guidance",
            "Draft reply, setter script, pre-call brief and follow-ups", "Propose call slots (calendar placeholder)", "Queue every outgoing item for owner approval"])
    sc = r.tool("score_lead", {"answers": a}, lambda: score_lead(a), plan_idx=0)
    lid = lead.get("id") or db.x("INSERT INTO leads(name,email,source,message,answers,score,tier,status,created,demo) VALUES(?,?,?,?,?,?,?,?,strftime('%s','now'),?)",
        (lead.get("name"), lead.get("email"), lead.get("source"), lead.get("message"), json.dumps(a), sc["score"], sc["tier"], "qualified", int(lead.get("demo", 0))))
    db.x("UPDATE leads SET score=?, tier=?, status='qualified' WHERE id=?", (sc["score"], sc["tier"], lid))
    tg = r.tool("outcome_target", {"revenue": a.get("revenue"), "bottleneck": a.get("bottleneck")}, lambda: target(a), plan_idx=1)
    res = r.tool("search_corpus", {"queries": 3}, lambda: tools.search(["setter opener value first micro yes qualify form answers",
              "speed to lead follow up earn the call show rate", f"sales call {a.get('bottleneck','')} objection"], k=8), plan_idx=2,
              summarize=lambda rs: [x["chunk"].id for x in rs])
    ev = tools.evidence_from(res, prefix="E")
    slots = next_slots(3)
    drafts = None
    try:
        out, _ = r.tool("llm.draft_sales_assets", {"tier": sc["tier"]}, lambda: llm.chat(tools.persona() + (
            "\nYou are the Sales Agent for the programme. Write drafts for the OWNER to approve; nothing is sent automatically. Ground tactics in EVIDENCE with [E#]. "
            "HOUSE STYLE for 'reply' and 'followups' (these go to the lead; write the finished message, never instructions or notes to yourself; no [E#] refs in them): "
            "line 1 is EXACTLY the TARGET line given (if TARGET is null use the literal '[TARGET $ needs the lead's numbers]'); line 2 says where it comes from using their own words/numbers; "
            "then 1-2 short lines of real insight from the EVIDENCE applied to them; then one selective/no-pressure line; then a small ask. One idea per line, 5-15 words per line, under 90 words, "
            "no greeting, no 'hey', no emoji. Hot/warm ask = two specific times copied verbatim from PROPOSED SLOTS. Cold ask = 'Want the short breakdown?'. "
            "Banned: price, pricing, cost (except 'cost per call'), fee, setup, retainer, rev share, investment, discount, guarantee, 'you will make', 'proven to', past results or case studies, "
            "'reaching out because', 'just checking in', 'let me know your thoughts', 'hope you're well'. "
            "Follow-ups: each starts with the same TARGET line, then offers ONE new asset chosen only from: a breakdown of their funnel numbers, the money model with their numbers, "
            "a short clip of the agent working on clearly fictional demo data. Never invent videos, guides, results or content that doesn't exist. "
            "EXAMPLE reply shape (illustrative numbers):\nWe're going to add $4,000/month to your business.\nIt comes from the booked calls you said aren't showing.\nMost no-shows are a trust gap before the call, not a lead problem.\nA short pre-call video plus a reminder ladder closes it.\nIf calls aren't a priority right now, ignore this.\n<slot A> or <slot B> work for a quick look?\n(<slot A>/<slot B> = two of PROPOSED SLOTS, copied verbatim)\n"
            "Return JSON: {\"reply\":\"email/DM reply to the lead (under 120 words, no [E#] refs inside)\",\"setter_script\":\"bulleted call opener + 5 questions, with [E#]\","
            "\"pre_call_brief\":\"bullets for the closer: situation, likely objections, angle, with [E#]\",\"followups\":[\"day1\",\"day3\",\"day7 short messages, no refs\"]}"),
            f"LEAD: {json.dumps(lead)}\nSCORE: {sc}\nTARGET: {json.dumps(('We are going to add $' + format(tg['figure'], ',') + '/month to your business.') if tg['figure'] else None)} (lever: {tg['lever']})\nPROPOSED SLOTS: {slots if sc['tier']!='cold' else 'none (cold lead: nurture, no booking)'}\n\nEVIDENCE:\n{tools.fmt_evidence(ev, 600)}",
            json_mode=True, max_tokens=1500), plan_idx=3, summarize=lambda o: list(o[0].keys()))
        r.llm_used.append("drafts"); drafts = out
    except llm.LLMError:
        n = lead.get("name", "there").split()[0]
        l1 = f"We're going to add ${tg['figure']:,}/month to your business." if tg["figure"] else "[TARGET $ needs the lead's numbers]"
        ask = f"I can map it with you {slots[0]} or {slots[1]}. Either work?" if sc["tier"] != "cold" else "Want the short breakdown?"
        drafts = {"reply": f"{l1}\nThe lever is {tg['lever']}.\nYou said the blocker is: {a.get('bottleneck','unclear')}.\nThat's one fix, not ten.\nIf the timing's wrong, no problem.\n{ask}",
                  "setter_script": "- Thank them, reference their form answer\n- Ask what they've tried so far\n- Ask what fixing the bottleneck would change\n- Confirm decision-maker + timeline\n- Offer a time",
                  "pre_call_brief": f"- Score {sc['score']} ({sc['tier']})\n- Bottleneck: {a.get('bottleneck')}", "followups": [f"{l1}\nOne idea on {tg['lever']} you can test this week: [owner adds a specific insight].", f"{l1}\nHere's a short breakdown of where {tg['lever']} leaks: [owner attaches asset].", "Last note from me on this.\nIf it becomes a priority, reply 'model' and I'll send the numbers."]}
    r.tool("propose_slots", {"calendar": "placeholder"}, lambda: slots if sc["tier"] != "cold" else [], plan_idx=4)
    drafts["reply"] = tools.REF.sub("", drafts.get("reply", ""))
    drafts["followups"] = [tools.REF.sub("", f) for f in drafts.get("followups", [])]
    def queue():
        ids = []
        demo = bool(lead.get("demo"))
        ids.append(db.enqueue(r.id, "sales", "reply", "email", lead.get("email") or lead.get("name"), "Re: your application", drafts["reply"], {"lead_id": lid}, demo))
        if sc["tier"] != "cold":
            ids.append(db.enqueue(r.id, "sales", "booking", "calendar (placeholder)", lead.get("email") or lead.get("name"), f"Strategy call: {lead.get('name')}",
                                  f"Proposed slots: {', '.join(slots)}\n(Calendar not connected in v0; on approval, book manually.)", {"lead_id": lid, "slots": slots}, demo))
        for i, f in enumerate(drafts.get("followups", [])[:3]):
            ids.append(db.enqueue(r.id, "sales", f"follow-up {i+1}", "email", lead.get("email") or lead.get("name"), "Following up", f, {"lead_id": lid, "day": [4, 11, 18][i]}, demo))
        return ids
    qids = r.tool("queue_for_approval", {"items": "reply, booking, follow-ups (guardrail-checked)"}, queue, plan_idx=5)
    for k in ("reply",):
        drafts[k] = tools.REF.sub("", drafts.get(k, "")).replace("  ", " ")
    drafts["followups"] = [tools.REF.sub("", f).replace("  ", " ") for f in drafts.get("followups", [])]
    setter, _, _ = tools.verify_citations(drafts.get("setter_script", ""), ev)
    brief, used, _ = tools.verify_citations(drafts.get("pre_call_brief", ""), ev)
    _, u2, _ = tools.verify_citations(setter, ev)
    return r.finish({"lead_id": lid, "score": sc, "target_internal": tg, "drafts": {**drafts, "setter_script": setter, "pre_call_brief": brief}, "slots": slots if sc["tier"] != "cold" else [],
                     "queued": qids, "evidence": [e for e in ev if e["ref"] in set(used) | set(u2)] or ev[:4]})
