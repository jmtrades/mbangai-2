"""Operator AI web app (FastAPI). Own port, own data dir. Nothing in this app sends email/DMs or books real calendars."""
import json, time
from pathlib import Path
from fastapi import FastAPI, HTTPException, Body
from fastapi.responses import HTMLResponse, FileResponse
from . import config, db, index, corpus, llm, guardrails, seed
from .runtime import launch, scrub
from .agents import coach, reviewer, sales, onboarding, accountability, fulfilment
from .rubrics import RUBRICS

app = FastAPI(title=config.BRAND)
STATIC = Path(__file__).parent / "static"

@app.on_event("startup")
def _start():
    db.init(); seed.seed(); index.get_index()

def _run(rid):
    r = db.q("SELECT * FROM runs WHERE id=?", (rid,), one=True)
    if not r: raise HTTPException(404)
    for k in ("trace", "output", "input", "llm"):
        r[k] = json.loads(r[k]) if r.get(k) else None
    return r

@app.get("/", response_class=HTMLResponse)
def home():
    return (STATIC / "index.html").read_text().replace("{{BRAND}}", config.BRAND)

@app.get("/api/health")
def health():
    ix = index.get_index()
    return {"ok": True, "brand": config.BRAND, "chunks": ix.N, "llm": "available" if llm.available() else "unavailable (retrieval-only)", "model": config.LLM_MODEL}

@app.get("/api/config")
def cfg():
    return {"brand": config.BRAND, "rubrics": {k: v["label"] for k, v in RUBRICS.items()}, "lead_questions": sales.QUESTIONS, "llm": llm.available()}

@app.get("/api/corpus")
def corpus_stats():
    return corpus.stats()

@app.get("/api/source")
def source(path: str, start: int = 1, end: int = 0):
    """Open the cited passage of a real corpus file (read-only, only files that are in the index)."""
    allowed = {d["path"] for d in corpus.list_documents()}
    if path not in allowed: raise HTTPException(403, "not a corpus file")
    lines = open(path, errors="ignore").read().splitlines()
    end = end or start + 30
    lo, hi = max(1, start - 3), min(len(lines), end + 3)
    return {"path": path.replace("/workspace/", ""), "from": lo, "to": hi, "highlight": [start, end],
            "lines": [scrub(l) for l in lines[lo - 1:hi]]}

# ---- agents (async: return run id, UI polls the live trace) ----
@app.post("/api/coach")
def api_coach(p: dict = Body(...)):
    if not (p.get("question") or "").strip(): raise HTTPException(400, "question required")
    return {"run_id": launch(coach.run, p["question"].strip(), p.get("history"), p.get("student"))}

@app.post("/api/review")
def api_review(p: dict = Body(...)):
    if len((p.get("text") or "").strip()) < 20: raise HTTPException(400, "paste the asset text (20+ chars)")
    return {"run_id": launch(reviewer.run, p["text"], p.get("kind", "auto"), p.get("student"))}

@app.post("/api/sales/qualify")
def api_sales(p: dict = Body(...)):
    if p.get("lead_id"):
        l = db.q("SELECT * FROM leads WHERE id=?", (p["lead_id"],), one=True)
        if not l: raise HTTPException(404)
        p = {"id": l["id"], "name": l["name"], "email": l["email"], "source": l["source"], "message": l["message"], "answers": json.loads(l["answers"] or "{}"), "demo": l["demo"]}
    return {"run_id": launch(sales.run, p)}

@app.post("/api/onboarding")
def api_onb(p: dict = Body(...)):
    return {"run_id": launch(onboarding.run, p)}

@app.post("/api/accountability")
def api_acc():
    return {"run_id": launch(accountability.run)}

@app.post("/api/fulfilment")
def api_ful(p: dict = Body(...)):
    return {"run_id": launch(fulfilment.run, p)}

@app.get("/api/runs")
def runs(agent: str = "", limit: int = 50):
    rows = db.q("SELECT id,agent,title,status,started,finished,llm FROM runs " + ("WHERE agent=? " if agent else "") + "ORDER BY id DESC LIMIT ?",
                ((agent, limit) if agent else (limit,)))
    return rows

@app.get("/api/runs/{rid}")
def run_detail(rid: int):
    return _run(rid)

# ---- approval queue ----
@app.get("/api/queue")
def queue(status: str = ""):
    rows = db.q("SELECT * FROM queue " + ("WHERE status=? " if status else "") + "ORDER BY id DESC LIMIT 200", ((status,) if status else ()))
    for r in rows: r["meta"] = json.loads(r["meta"] or "{}")
    return rows

@app.post("/api/queue/{qid}/decide")
def decide(qid: int, p: dict = Body(...)):
    if p.get("decision") not in ("approved", "rejected"): raise HTTPException(400)
    r = db.decide(qid, p["decision"], "owner", p.get("note", ""), p.get("body"))
    if not r: raise HTTPException(404)
    r["meta"] = json.loads(r["meta"] or "{}")
    r["delivery"] = "NOT SENT: v0 never sends. Approved items are ready for the owner to send manually."
    return r

@app.post("/api/guardrail/check")
def guard(p: dict = Body(...)):
    return guardrails.check(p.get("text", ""))

# ---- command centre ----
@app.get("/api/dashboard")
def dashboard():
    agents = db.q("SELECT agent, COUNT(*) runs, SUM(status='done') done, SUM(status='error') errors, MAX(started) last FROM runs GROUP BY agent")
    qs = db.q("SELECT status, COUNT(*) n FROM queue GROUP BY status")
    studs = db.q("SELECT id,name,niche,stage,last_checkin,demo FROM students ORDER BY id")
    for s in studs:
        ch = db.q("SELECT * FROM checkins WHERE student_id=? ORDER BY week DESC", (s["id"],))
        s.update(accountability.risk(s, ch)); s["latest"] = ch[0] if ch else None
    leads = db.q("SELECT id,name,source,score,tier,status,demo FROM leads ORDER BY id DESC")
    tot = db.q("SELECT SUM(outreach) o, SUM(calls_booked) b, SUM(calls_shown) s, SUM(clients) c FROM checkins", one=True)
    return {"brand": config.BRAND, "agents": agents, "queue": {r["status"]: r["n"] for r in qs}, "students": studs, "leads": leads,
            "kpis": {"students": len(studs), "at_risk": sum(s["level"] != "low" for s in studs), "outreach_total": tot["o"] or 0,
                     "calls_booked": tot["b"] or 0, "calls_shown": tot["s"] or 0, "clients_won": tot["c"] or 0,
                     "show_rate": round((tot["s"] or 0) / (tot["b"] or 1), 2), "demo_data": True},
            "llm": llm.available()}

@app.get("/api/students")
def students(): return db.q("SELECT * FROM students ORDER BY id")

@app.get("/api/leads")
def leads(): return db.q("SELECT * FROM leads ORDER BY id DESC")

@app.get("/api/clients")
def clients(): return db.q("SELECT c.*, s.name student FROM clients c JOIN students s ON s.id=c.student_id")

@app.get("/api/audit")
def audit(limit: int = 100): return db.q("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (limit,))
