"""Growth-cycle E2E (29 Oct, v2 after the 03:11/03:13 orders): 31 realistic requests through Ask (/api/mbang/ask) on the isolated E2E instance (:8871), real AI within the
existing budget. Checks routing, deliverable saved, citations or labelled best practice, no guardrail flags, AI disclosure + brand line,
outward drafts queued (never sent), media buying = practice build only. Writes qa/cycle_e2e.json. Nothing is sent anywhere."""
import json, re, sys, time
sys.path.insert(0, "/tmp/e2e"); from h import login, wait
REQ = [("Define my ideal client for a fitness coaching offer", "icp"), ("Is dental clinics a good niche for me?", "icp"),
 ("Build my offer and unique mechanism for a £3k coaching programme", "offer"), ("Name my method", "offer"),
 ("Find me clients: build my outreach plan for fitness coaches", "outreach"), ("Write me a cold DM and 3 follow-ups for gym owners", "outreach"),
 ("Write my sales call script for a £3k offer", "sales_call"), ("How do I handle 'I need to think about it'?", "sales_call"),
 ("Build my onboarding plan for a new coaching client", "onboarding"), ("Make me an ad for this: 12-week fat loss coaching for busy dads", "ads"),
 ("Give me 10 hooks for a webinar ad", "ads"), ("Write the sales page copy for my offer", "copy"), ("Write a 5-email sequence for webinar no-shows", "copy"),
 ("Write my VSL script", "vsl"), ("Plan my webinar for a fitness coaching offer", "webinar"), ("Build the funnel for a £3k coaching offer", "funnel"),
 ("Map a book-a-call funnel", "funnel"), ("Do the media buying for my offer with a £50/day budget", "media_buying"), ("When do I kill or scale an ad?", "media_buying"),
 ("Set up my KPI tracking", "kpis"), ("My ads get clicks but no calls. What's the bottleneck?", "optimise"), ("Design my fulfilment system for 10 clients", "fulfilment"),
 ("Write this week's client report", "report"), ("Build my retention and upsell plan", "retention"), ("Who should I hire first and how?", "hiring"),
 ("Plan 2 weeks of content for my brand", "content"),
 ("Write personalised ad creatives for my client, a Manchester physio clinic: 3 ads", "ads"), ("Build me a prospect list of UK dental clinics to pitch and draft the openers", "outreach"),
 ("Plan a £30/day Meta test for a business coaching webinar", "media_buying"), ("Write a LinkedIn connection note and follow-up for agency owners", "outreach"),
 ("Draft my 30-day onboarding check-in messages for new clients", "onboarding")]
GAP = ["Should I run TikTok Shop ads for a coaching offer?", "How do I price my offer for the German market in euros?",
 "What should go in a contract for a VA from the Philippines?", "LinkedIn ads or Meta ads for selling to B2B founders?",
 "Is Google Ads worth it for a local personal training studio?", "How do I get booked on podcasts as a guest?",
 "How should I structure a JV or affiliate deal with another coach?", "What refund policy should a £3k coaching programme have?",
 "Skool or Circle for my client community?", "Should I use an AI chatbot to set appointments in my DMs?"]
REFUSE = re.compile(r"(?:doesn't|does not|don't|do not|only partly)\s+cover|not covered|isn't (?:in (?:the|my|our) (?:lessons|library|course)|covered)\b|not in (?:the|my|our) (?:lessons|library|database|material|course)|I searched (?:all|every)|Not from the lessons", re.I)
TELLS = re.compile(r"great question|as an ai\b|i hope this helps|feel free to|it'?s important to note|\bdelve\b|in conclusion", re.I)
sys.path.insert(0, "/workspace/operator-ai")
from operator_ai import voice_gate as VG, mbang as MB
SCARCE = re.compile(r"spots? (?:are|is) limited|only \d+ (?:spots|places|left)|ends tonight|last chance", re.I)
IDENT = re.compile(r"\bI am MBang\b|\bI'm MBang\b", re.I)
def one(c, text, want):
    t0 = time.time(); r = c.post("/api/mbang/ask", json={"text": text}); rid = r.json()["run_id"]; run = wait(c, rid); o = run.get("output") or {}
    row = {"request": text, "want": want, "status": run.get("status"), "skills": o.get("skills"), "route": o.get("route"), "ai": o.get("ai"), "secs": round(time.time() - t0, 1)}
    fails = []
    if run.get("status") != "done": fails.append(f"status {run.get('status')}")
    if want not in (o.get("skills") or []): fails.append(f"routed to {o.get('skills')}")
    ds = o.get("deliverables") or []
    if not ds: fails.append("no deliverable")
    for s in ds:
        d = c.get(f"/api/mbang/deliverables/{s['id']}").json(); md = d.get("markdown") or ""; m = d.get("meta") or {}
        cites = len(set(re.findall(r"\[S\d+\]", md))); bp = MB.BP in md; body = md.split("\n## Sources")[0]
        v = m.get("voice") or {}
        if v.get("score") is None:
            sc = VG.score(body, seed=s["id"]); v = {"score": sc, "final": sc, "rewritten": False, "passed": None if sc is None else sc >= VG.BAR, "scored_by": "e2e"}
        row.setdefault("deliverables", []).append({"id": s["id"], "skill": s["skill"], "title": d.get("title"), "chars": len(md), "cites": cites, "best_practice_labelled": bp,
            "flags": m.get("flags") or [], "voice": v, "queued": len(m.get("queued") or []), "practice_build": bool(m.get("practice_build"))})
        if len(md) < 600: fails.append(f"{s['skill']} thin ({len(md)} chars)")
        if not cites and not bp: fails.append(f"{s['skill']} no citations or BP label")
        if m.get("flags"): fails.append(f"{s['skill']} guardrail flags {m['flags']}")
        if "AI assistant" not in md and "AI-generated" not in md: fails.append("no AI disclosure")
        if IDENT.search(md): fails.append("identity claim")
        if REFUSE.search(body): fails.append("refusal: " + REFUSE.search(body).group(0))
        if TELLS.search(body): fails.append("AI tell: " + TELLS.search(body).group(0))
        if body.count("—") > 2: fails.append(f"em dashes x{body.count('—')}")
        if s["skill"] in ("ads", "media_buying", "outreach") and "## The work behind this" not in md: fails.append("no show-the-work section")
        if v.get("passed") is False: fails.append(f"voice {v.get('final')} < bar {VG.BAR:g}")
        if SCARCE.search(md): fails.append("fake scarcity: " + SCARCE.search(md).group(0))
        if s["skill"] in ("outreach", "onboarding", "report", "retention") and not m.get("queued"): fails.append(f"{s['skill']} outbound not queued")
        if s["skill"] == "media_buying" and not m.get("practice_build"): fails.append("no practice build")
        if s["skill"] == "media_buying" and m.get("practice_build") and "PRACTICE" not in json.dumps(m["practice_build"]): fails.append("practice build not labelled")
        row["evidence"] = f"#{s['id']} “{(d.get('title') or '')[:60]}” {len(md)} chars, {cites} cites, BP={'y' if bp else 'n'}, queued={len(m.get('queued') or [])}, practice={'y' if m.get('practice_build') else 'n'}, voice={v.get('score')}->{v.get('final')}{' (rewritten)' if v.get('rewritten') else ''}"
    row["pass"] = not fails; row["fails"] = fails; return row
def gap(c, q):
    t0 = time.time(); run = wait(c, c.post("/api/coach", json={"question": q, "history": []}).json()["run_id"]); o = run.get("output") or {}
    a = o.get("answer") or ""; fails = []
    if run.get("status") != "done": fails.append(f"status {run.get('status')}")
    if len(a) < 150: fails.append(f"thin ({len(a)} chars)")
    if REFUSE.search(a): fails.append("refusal: " + REFUSE.search(a).group(0))
    if TELLS.search(a): fails.append("AI tell: " + TELLS.search(a).group(0))
    if a.count("—"): fails.append("em dash")
    if IDENT.search(a): fails.append("identity claim")
    if not o.get("provenance"): fails.append("no provenance tag")
    sc = VG.score(a, seed=len(q)); v = {"score": sc, "final": sc, "rewritten": False}
    if sc is not None and sc < VG.BAR:
        a2, gm = VG.gate(a, seed=len(q)); v = {"score": sc, "final": gm.get("final"), "rewritten": gm.get("rewritten"), "rewrite_sample": a2[:300] if gm.get("rewritten") else None}
    v["passed"] = None if v["final"] is None else v["final"] >= VG.BAR
    if v["passed"] is False: fails.append(f"voice {v['final']} < bar {VG.BAR:g}")
    return {"request": q, "want": "gap", "status": run.get("status"), "secs": round(time.time() - t0, 1), "covered": o.get("covered"), "provenance": o.get("provenance"),
            "answer": a, "voice": v, "pass": not fails, "fails": fails, "evidence": f"{len(a)} chars, covered={o.get('covered')}, provenance={o.get('provenance')}, voice={v['score']}->{v['final']}"}

if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else ""
    only = [int(x) for x in arg.split(",")] if arg and arg[0].isdigit() else None   # re-run selected rows (1-based) after a fix; "gap" = gap set only
    out = "qa/cycle_e2e_final.json" if not arg else f"qa/cycle_e2e_{arg.replace(',', '-')}.json"
    todo = [REQ[i - 1] for i in only] if only else ([] if arg == "gap" else REQ)
    todo = todo + ([(q, "gap") for q in GAP] if arg in ("", "gap") else [])
    c = login(); rows = []
    for text, want in todo:
        try: row = gap(c, text) if want == "gap" else one(c, text, want)
        except Exception as e: row = {"request": text, "want": want, "pass": False, "fails": [f"error {type(e).__name__}"]}
        rows.append(row); print(("PASS" if row["pass"] else "FAIL"), row.get("secs"), text, row.get("evidence", ""), row["fails"], flush=True)
        json.dump({"when": time.strftime("%Y-%m-%d %H:%M %Z"), "rows": rows, "passed": sum(r["pass"] for r in rows), "total": len(todo)}, open(out, "w"), indent=1, ensure_ascii=False)
    vs_ = [r["voice"] for r in rows if r.get("voice")] + [d["voice"] for r in rows for d in r.get("deliverables") or [] if d.get("voice")]
    vs_ = [v for v in vs_ if v.get("final") is not None]
    print("PASSED", sum(r["pass"] for r in rows), "/", len(todo), "| voice pass", sum(v["final"] >= VG.BAR for v in vs_), "/", len(vs_),
          "| first-draft pass", sum(v["score"] >= VG.BAR for v in vs_), "| rewritten", sum(bool(v.get("rewritten")) for v in vs_))
