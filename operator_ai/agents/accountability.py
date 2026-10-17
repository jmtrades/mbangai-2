"""Accountability / Ops Agent: reads weekly check-ins, flags at-risk / churn signals with transparent rules, drafts nudges (queued), writes the owner digest."""
import datetime as dt, json
from .. import llm, tools, db
from ..runtime import Run

def risk(student, checkins):
    flags = []
    last = checkins[0] if checkins else None
    if not last: flags.append(("no check-ins yet", 30))
    else:
        days = (dt.date.today() - dt.date.fromisoformat(student["last_checkin"] or last["week"])).days if (student.get("last_checkin") or last.get("week")) else 99
        if days > 10: flags.append((f"no check-in for {days} days", 35))
        if (last["outreach"] or 0) < 50: flags.append((f"low outreach ({last['outreach']}/wk)", 20))
        if last["calls_booked"] and (last["calls_shown"] or 0) / last["calls_booked"] < 0.6: flags.append((f"show rate {last['calls_shown']}/{last['calls_booked']}", 15))
        if (last["mood"] or 3) <= 2: flags.append((f"low confidence (mood {last['mood']}/5)", 20))
        if len(checkins) >= 3 and all((c["clients"] or 0) == 0 for c in checkins[:3]): flags.append(("no client in 3+ weeks", 15))
    s = min(100, sum(p for _, p in flags))
    return {"risk": s, "level": "high" if s >= 50 else "medium" if s >= 25 else "low", "flags": [f for f, _ in flags]}

def run(_started=None):
    r = Run("accountability", "Weekly accountability sweep", {})
    if _started: _started(r.id)
    r.plan(["Load students + latest check-ins", "Score at-risk / churn signals", "Retrieve course guidance for each signal", "Draft nudges (queued) + owner digest"])
    studs = r.tool("load_students", {}, lambda: db.q("SELECT * FROM students ORDER BY id"), plan_idx=0, summarize=lambda s: f"{len(s)} students")
    scored = []
    def score_all():
        for s in studs:
            ch = db.q("SELECT * FROM checkins WHERE student_id=? ORDER BY week DESC", (s["id"],))
            scored.append({"id": s["id"], "name": s["name"], "email": s["email"], "demo": s["demo"], "stage": s["stage"], **risk(s, ch), "latest": ch[0] if ch else None})
        return [{"name": x["name"], "risk": x["risk"], "flags": x["flags"]} for x in scored]
    r.tool("score_risk", {"rules": "check-in gap, outreach, show rate, mood, no clients"}, score_all, plan_idx=1)
    at = [x for x in scored if x["level"] != "low"]
    res = r.tool("search_corpus", {}, lambda: tools.search(["bottleneck analysis one metric fix", "outreach volume daily activity consistency", "show rate reminders pre-call nurture"], k=6),
                 plan_idx=2, summarize=lambda rs: [x["chunk"].id for x in rs])
    ev = tools.evidence_from(res, prefix="E")
    try:
        out, _ = r.tool("llm.draft_nudges_and_digest", {"at_risk": len(at)}, lambda: llm.chat(tools.persona() + (
            "\nYou are the Accountability Agent. For each at-risk student write a short, supportive, specific check-in message (no refs, no prices, no guilt-tripping), "
            "and an owner digest (bullets, cite [E#] for recommended interventions). JSON: {\"nudges\":{\"<student id>\":\"message\"},\"digest\":\"markdown\"}"),
            f"STUDENTS: {json.dumps(scored, default=str)}\n\nEVIDENCE:\n{tools.fmt_evidence(ev, 500)}", json_mode=True, max_tokens=1600), plan_idx=3,
            summarize=lambda o: {"nudges": len(o[0].get("nudges", {}))})
        r.llm_used.append("nudges"); nudges, digest = out.get("nudges", {}), out.get("digest", "")
    except llm.LLMError:
        nudges = {str(x["id"]): f"Hi {x['name'].split()[0]}, checking in on this week. I noticed: {', '.join(x['flags'])}. What's the one thing blocking you? Let's fix that first." for x in at}
        digest = "\n".join(f"- **{x['name']}**: risk {x['risk']} ({', '.join(x['flags'])})" for x in at) or "No at-risk students."
    digest = tools.verify_citations(digest, ev)[0]
    qids = [db.enqueue(r.id, "accountability", "check-in nudge", "email", x["email"] or x["name"], "Quick check-in", nudges.get(str(x["id"]), ""), {"student_id": x["id"], "risk": x["risk"]}, bool(x["demo"]))
            for x in at if nudges.get(str(x["id"]))]
    return r.finish({"students": scored, "at_risk": len(at), "digest": digest, "queued": qids, "evidence": ev})
