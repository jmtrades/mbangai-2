"""Growth-cycle E2E (29 Oct): 26 realistic requests through Ask (/api/mbang/ask) on the isolated E2E instance (:8871), real AI within the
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
 ("Plan 2 weeks of content for my brand", "content")]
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
        cites = len(set(re.findall(r"\[S\d+\]", md))); bp = "Not from the lessons" in md
        row.setdefault("deliverables", []).append({"id": s["id"], "skill": s["skill"], "title": d.get("title"), "chars": len(md), "cites": cites, "best_practice_labelled": bp,
            "flags": m.get("flags") or [], "queued": len(m.get("queued") or []), "practice_build": bool(m.get("practice_build"))})
        if len(md) < 600: fails.append(f"{s['skill']} thin ({len(md)} chars)")
        if not cites and not bp: fails.append(f"{s['skill']} no citations or BP label")
        if m.get("flags"): fails.append(f"{s['skill']} guardrail flags {m['flags']}")
        if "AI assistant" not in md and "AI-generated" not in md: fails.append("no AI disclosure")
        if IDENT.search(md): fails.append("identity claim")
        if SCARCE.search(md): fails.append("fake scarcity: " + SCARCE.search(md).group(0))
        if s["skill"] in ("outreach", "onboarding", "report", "retention") and not m.get("queued"): fails.append(f"{s['skill']} outbound not queued")
        if s["skill"] == "media_buying" and not m.get("practice_build"): fails.append("no practice build")
        if s["skill"] == "media_buying" and m.get("practice_build") and "PRACTICE" not in json.dumps(m["practice_build"]): fails.append("practice build not labelled")
        row["evidence"] = f"#{s['id']} “{(d.get('title') or '')[:60]}” {len(md)} chars, {cites} cites, BP={'y' if bp else 'n'}, queued={len(m.get('queued') or [])}, practice={'y' if m.get('practice_build') else 'n'}"
    row["pass"] = not fails; row["fails"] = fails; return row
if __name__ == "__main__":
    only = [int(x) for x in sys.argv[1].split(",")] if len(sys.argv) > 1 else None   # re-run selected rows (1-based) after a fix
    out = "qa/cycle_e2e.json" if not only else "qa/cycle_e2e_rerun.json"; todo = [REQ[i - 1] for i in only] if only else REQ
    c = login(); rows = []
    for text, want in todo:
        try: row = one(c, text, want)
        except Exception as e: row = {"request": text, "want": want, "pass": False, "fails": [f"error {type(e).__name__}"]}
        rows.append(row); print(("PASS" if row["pass"] else "FAIL"), row.get("secs"), text, row.get("evidence", ""), row["fails"], flush=True)
        json.dump({"when": time.strftime("%Y-%m-%d %H:%M %Z"), "rows": rows, "passed": sum(r["pass"] for r in rows), "total": len(todo)}, open(out, "w"), indent=1, ensure_ascii=False)
    print("PASSED", sum(r["pass"] for r in rows), "/", len(todo))
