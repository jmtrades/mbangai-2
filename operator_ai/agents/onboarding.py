"""Onboarding Agent: student intake -> 30/60/90 plan grounded in the course's launch/fulfilment material -> welcome + kickoff drafts queued."""
import json
from .. import llm, tools, db
from ..runtime import Run
from .common import next_slots

def run(intake, _started=None):
    r = Run("onboarding", f"Onboard: {intake.get('name','?')}", intake, subject=intake.get("name", ""))
    if _started: _started(r.id)
    r.plan(["Save intake to the student record", "Retrieve course roadmap / fulfilment / retention material", "Build a 30/60/90 plan with weekly KPIs",
            "Queue welcome message + kickoff call for approval"])
    def save():
        sid = intake.get("student_id")
        if sid: db.x("UPDATE students SET profile=?, stage='onboarding' WHERE id=?", (json.dumps(intake), sid)); return sid
        return db.x("INSERT INTO students(name,email,niche,offer,joined,stage,goal,demo,profile) VALUES(?,?,?,?,date('now'),'onboarding',?,?,?)",
                    (intake.get("name"), intake.get("email"), intake.get("niche"), intake.get("offer"), intake.get("goal"), int(intake.get("demo", 0)), json.dumps(intake)))
    sid = r.tool("save_student", {"name": intake.get("name")}, save, plan_idx=0)
    res = r.tool("search_corpus", {"queries": 3}, lambda: tools.search(["client launch roadmap first clients steps", "fulfillment structure onboarding client retention",
              f"{intake.get('niche','')} outreach first client offer"], k=8), plan_idx=1, summarize=lambda rs: [x["chunk"].id for x in rs])
    ev = tools.evidence_from(res, prefix="E")
    try:
        plan, _ = r.tool("llm.plan_30_60_90", {}, lambda: llm.chat(tools.persona() + (
            "\nYou are the Onboarding Agent. Build a realistic 30/60/90-day plan for this student, using the course EVIDENCE as the method, citing [E#]. "
            "No income promises; targets are activity/learning targets. No pricing/fee wording. Return JSON: {\"summary\":..,\"days_30\":[..],\"days_60\":[..],\"days_90\":[..],"
            "\"weekly_kpis\":[..],\"welcome_message\":\"short warm welcome, no refs, no prices\"}"),
            f"INTAKE: {json.dumps(intake)}\n\nEVIDENCE:\n{tools.fmt_evidence(ev, 600)}", json_mode=True, max_tokens=1600), plan_idx=2, summarize=lambda o: list(o[0].keys()))
        r.llm_used.append("plan")
    except llm.LLMError:
        plan = {"summary": "Template plan (AI unavailable).", "days_30": ["Finish core training modules", "Define niche + offer", "Build lead list of 100", "Start daily outreach"],
                "days_60": ["Run discovery calls", "Land first client", "Set up reporting"], "days_90": ["Deliver results for client 1", "Systemise fulfilment", "Add client 2"],
                "weekly_kpis": ["outreach sent", "calls booked", "calls shown", "clients"], "welcome_message": f"Welcome {intake.get('name','')}! Your plan is ready; let's book your kickoff."}
    for k in ("days_30", "days_60", "days_90", "weekly_kpis"):
        plan[k] = [tools.verify_citations(str(x), ev)[0] for x in plan.get(k, [])]
    slots = next_slots(2)
    qids = r.tool("queue_for_approval", {}, lambda: [
        db.enqueue(r.id, "onboarding", "welcome", "email", intake.get("email") or intake.get("name"), "Welcome aboard", plan.get("welcome_message", ""), {"student_id": sid}, bool(intake.get("demo"))),
        db.enqueue(r.id, "onboarding", "booking", "calendar (placeholder)", intake.get("email") or intake.get("name"), "Kickoff call", f"Proposed: {', '.join(slots)}", {"student_id": sid}, bool(intake.get("demo")))], plan_idx=3)
    db.x("UPDATE students SET profile=? WHERE id=?", (json.dumps({**intake, "plan": plan}), sid))
    return r.finish({"student_id": sid, "plan": plan, "queued": qids, "evidence": ev})
