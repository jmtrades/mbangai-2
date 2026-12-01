"""Ask MBang AI (operator_ai/mbang.py): router, cycle coverage, grounded deliverables with labelled best practice, approval-queue only for
outward items, PRACTICE media-buying build (paused, mock), Deliverables library + exports, role scoping. Zero AI calls without AI."""
from operator_ai import mbang, db, llm
from tests.test_parity_v3 import client, wait, _no_ai

def test_router_sends_plain_english_to_the_right_skills():
    r = lambda t: mbang.route_rules(t)[0]
    assert r("make me an ad for this") == ["ads"]
    assert r("do the media buying for my offer, £50/day") == ["media_buying"]
    assert r("write the copy for my sales page") == ["copy"]
    assert r("build the funnel") == ["funnel"]
    assert r("plan the webinar") == ["webinar"]
    assert r("find me clients") == ["outreach"]
    assert r("write my VSL script") == ["vsl"]
    assert r("how do I handle the objection 'too expensive' on the closing call") == ["sales_call"]
    assert r("who should I hire first") == ["hiring"]
    assert r("write the ad copy and build the funnel") == ["ads", "funnel"]
    assert len(r("launch my offer from scratch, do everything")) >= 5

def test_every_cycle_stage_has_a_skill_with_sources_and_starters():
    stages = {s["stage"] for s in mbang.SKILLS}
    for need in ("Niche & ICP", "Offer & mechanism", "Client acquisition & outreach", "Sales calls", "Onboarding", "Ad strategy & creative", "Copywriting",
                 "VSL", "Webinar", "Funnel & landing pages", "Media buying & scaling", "Tracking & KPIs", "Optimisation & bottlenecks", "Fulfilment",
                 "Reporting", "Retention & upsell", "Team & hiring"):
        assert need in stages
    for s in mbang.SKILLS: assert s["sops"] and s["starters"] and s["sections"] and s["bp"]

def test_rules_only_deliverable_is_cited_saved_and_exportable(monkeypatch):
    calls = _no_ai(monkeypatch); o = client("owner")
    rid = o.post("/api/mbang/ask", json={"text": "When do I kill or scale an ad? Do the media buying, £40/day"}).json()["run_id"]
    run = wait(o, rid)
    assert run["status"] == "done", run
    out = run["output"]; assert out["skills"] == ["media_buying"] and out["deliverables"]
    d = o.get(f"/api/mbang/deliverables/{out['deliverables'][0]['id']}").json()
    md = d["markdown"]
    assert "built by MBang AI on the programme's method" in md and "MBang's method" not in md and "Not MBang" not in md and "[course author]" not in md and not d["meta"]["flags"]   # addendum s.1 byline
    assert "[S" in md and "## Sources" in md and mbang.BP in md and "Practice build (mock account)" in md
    pb = d["meta"]["practice_build"]
    assert pb["account"]["adapter"] == "mock" and pb["campaign"]["status"] == "PAUSED" and all(a["status"] == "PAUSED" and a["daily_budget"] <= 40 for a in pb["adsets"])
    [p["step"] for p in run["trace"]["plan"]] if run.get("trace") else []
    lib = o.get("/api/mbang/deliverables").json()["items"]; assert lib[0]["id"] == d["id"] and lib[0]["practice"]
    assert o.get(f"/api/mbang/deliverables/{d['id']}/md").text.startswith("# ")
    h = o.get(f"/api/mbang/deliverables/{d['id']}/print").text; assert "<h1>" in h and "Save as PDF" in h
    assert calls == []

def test_outward_items_only_reach_the_approval_queue(monkeypatch):
    _no_ai(monkeypatch)
    fake = {"title": "Outreach plan", "summary": "Volume first. [S1]", "sections": [{"heading": "Opener scripts", "body": "- Lead with their page. [S1]"}],
            "best_practice": "- Track replies daily.", "next_steps": ["Send 20 today"],
            # audit 596beae5 item 3: a draft addressed to "[prospect first name]" is no longer queued (tests/test_audit_596_claims.py);
            # this test is about a real outward item reaching ONLY the approval queue, so it names a real handle.
            "outbound": [{"channel": "instagram_dm", "to": "@janesmith_physio", "subject": "Quick one", "body": "Hey [first name], saw your last post on [topic]. Open to a quick idea?"}]}
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "chat", lambda *a, **k: (fake, 0.01))
    o = client("owner")
    run = wait(o, o.post("/api/mbang/ask", json={"text": "find me clients", "skills": ["outreach"]}).json()["run_id"])
    assert run["status"] == "done", run
    d = o.get(f"/api/mbang/deliverables/{run['output']['deliverables'][0]['id']}").json()
    assert d["meta"]["queued"] and run["output"]["queued"] == 1
    q = o.get("/api/queue").json()
    items = q["items"] if isinstance(q, dict) else q
    mine = [i for i in items if i.get("agent") == "mbang_ai"]
    assert mine and mine[0]["status"] in ("pending", "blocked_guardrail")
    # best practice is never attributed; refs that don't exist are stripped
    assert "Track replies daily" in d["markdown"] and mbang.BP in d["markdown"]

def test_best_practice_never_attributed_and_fake_refs_stripped():
    ev = [{"ref": "S1", "quality": "ok"}]
    out = mbang._clean("Do this [S1]. And this [S9].", ev)
    assert "[S1]" in out and "[S9]" not in out
    assert "he says" not in mbang._bp_clean("MBang says post daily").lower()

def test_student_sees_only_own_deliverables(monkeypatch):
    _no_ai(monkeypatch)
    o = client("owner"); s = client("student")
    run = wait(s, s.post("/api/mbang/ask", json={"text": "plan the webinar"}).json()["run_id"])
    did = run["output"]["deliverables"][0]["id"]
    assert s.get(f"/api/mbang/deliverables/{did}").status_code == 200
    od = wait(o, o.post("/api/mbang/ask", json={"text": "write my VSL script"}).json()["run_id"])["output"]["deliverables"][0]["id"]
    assert s.get(f"/api/mbang/deliverables/{od}").status_code == 404
    assert all(i["owner"] == s.get("/api/me").json()["user"]["username"] for i in s.get("/api/mbang/deliverables").json()["items"])

def test_capabilities_cover_the_cycle_in_order():
    o = client("owner")
    c = o.get("/api/mbang/capabilities").json()
    assert c["brand"] == "MBang AI" and [x["key"] for x in c["capabilities"]] == mbang.CYCLE

def test_every_starter_prompt_routes_to_its_own_skill():
    bad = [(p, mbang.route_rules(p)[0], s["key"]) for s in mbang.SKILLS for p in s["starters"] if mbang.route_rules(p)[0] != [s["key"]]]
    assert not bad, bad

def test_practice_build_works_next_to_the_seeded_demo_ad_account():
    """Regression (29 Oct): the practice account must not re-seed the DEMO account's fixed ids (UNIQUE constraint failed: mock_ads.id)."""
    from operator_ai.adapters.ads import MockAdsAdapter
    client()
    MockAdsAdapter()   # seeds act_DEMO_0001 with its fixed ids
    b = mbang.practice_build({"campaign": {"name": "Thunder Dome test", "adsets": [{"name": "A"}, {"name": "B"}]}}, "media buying on £40/day")
    assert b["campaign"]["status"] == "PAUSED" and len(b["adsets"]) == 2 and all(a["status"] == "PAUSED" for a in b["adsets"])
    assert sum(a["daily_budget"] for a in b["adsets"]) <= 40 and "PRACTICE" in b["note"]
    assert not db.q("SELECT 1 FROM mock_ads WHERE account='act_PRACTICE_MBANGAI' AND id LIKE '%_td01'")

def test_income_claims_and_last_chance_never_ship():
    ev = []
    t = mbang._clean("Hook: one house could give you 5-figure profit every month\nSubject: Last chance to watch the replay\nKeep it simple.", ev)
    assert "5-figure" not in t and "Last chance" not in t and "Final reminder" in t and "Keep it simple." in t


def test_replies_type_like_him_and_never_refuse():
    from operator_ai import voice_style as v
    out = v.human("Great question! The course material doesn't cover this. Run 3 ads — then cut losers.\nI hope this helps!")
    assert "Great question" not in out and "doesn't cover" not in out and "—" not in out and "hope this helps" not in out.lower()
    assert "Run 3 ads" in out
    assert v.human("_Not from the lessons — best practice._\n\nDo the math first.") == "Do the math first."


def test_fake_scarcity_is_scrubbed_from_headings_and_copy():
    from operator_ai import mbang
    assert "limited" not in mbang._deurge("CTA: Save your seat now – spots are limited for this live session. [real deadline]").lower()
    assert "last chance" not in mbang._deurge("## Email 5: Post-Webinar / Last Chance").lower()
    assert "left" not in mbang._deurge("Only 3 spots left. Book now.").lower()


def test_voice_gate_rewrites_below_bar_and_keeps_citations(monkeypatch):
    from operator_ai import voice_gate, llm
    calls = {"n": 0}
    def fake(system, user, **k):
        if system == voice_gate.RUBRIC:
            calls["n"] += 1; return {"voice": 3 if calls["n"] == 1 else 8}, {}
        return {"text": "Stop guessing. Run 3 ads at £50/day [S1]. Then cut the losers for [your offer]."}, {}
    monkeypatch.setattr(llm, "available", lambda: True); monkeypatch.setattr(llm, "chat", fake)
    d, m = voice_gate.gate_doc({"summary": "It is advisable to run 3 ads at £50/day [S1] for [your offer].", "sections": []})
    assert m["rewritten"] and m["passed"] and "[S1]" in d["summary"] and "Stop guessing" in d["summary"]
    monkeypatch.setattr(llm, "chat", lambda system, user, **k: ({"voice": 2}, {}) if system == voice_gate.RUBRIC else ({"text": "Run ads."}, {}))
    d2, m2 = voice_gate.gate_doc({"summary": "Run 3 ads [S1].", "sections": []})
    assert d2["summary"] == "Run 3 ads [S1]." and not m2["rewritten"]   # a rewrite that drops a citation is thrown away


def test_agentic_asks_show_the_work(monkeypatch):
    calls = _no_ai(monkeypatch); o = client("owner")
    run = wait(o, o.post("/api/mbang/ask", json={"text": "Write ads for my coaching offer", "skills": ["ads"]}).json()["run_id"])
    assert run["status"] == "done", run
    steps = [p["step"] for p in run["trace"]["plan"]]
    assert any("research the client" in s for s in steps) and any("pick the angle" in s for s in steps)
    assert all(p["status"] == "done" for p in run["trace"]["plan"]), run["trace"]["plan"]
    assert any(t["tool"] == "research_client_market" for t in run["trace"]["steps"])
    md = o.get(f"/api/mbang/deliverables/{run['output']['deliverables'][0]['id']}").json()["markdown"]
    assert "## The work behind this" in md and "Angles tested on paper" in md and calls == []


def test_research_never_fetches_internal_addresses():
    from operator_ai import showwork
    assert showwork.fetch_page("http://127.0.0.1:8850/") is None and showwork.fetch_page("http://localhost/") is None
    assert showwork.fetch_page("http://169.254.169.254/latest/meta-data/") is None and showwork.fetch_page("file:///etc/passwd") is None


def test_outbound_drafts_never_carry_unverified_track_record():
    from operator_ai import mbang as m, guardrails as g
    t = m._outbound_clean("I’ve got a short 15-min process that’s worked for independent gyms. We helped a client add 40 members last month.")
    assert "worked for" not in t and "[insert a real, verifiable result]" in t
    assert not [x for x in g.scan(t) if x["group"] == "claims"]
    assert g.scan("I've helped 40 gyms double revenue.") and [x for x in g.scan("I've helped 40 gyms double revenue.") if x["rule"] == "invented past result"]


def test_router_and_claim_scrub_regressions_from_the_e2e():
    from operator_ai import mbang as m, guardrails as g
    assert m.route_rules("Plan a £30/day Meta test for a business coaching webinar")[0] == ["media_buying"]
    assert m.route_rules("Draft my 30-day onboarding check-in messages for new clients")[0] == ["onboarding"]
    assert m.route_rules("Write a LinkedIn connection note and follow-up for agency owners")[0] == ["outreach"]
    out = m._scrub_claims("1. Scale from chaotic 6 figures to predictable 7 figures. They want growth.\n- Use this proven hook [S2].")
    assert not [f for f in g.scan(out) if f["group"] == "claims"] and "They want growth." in out and "[S2]" in out


def test_legacy_saved_docs_lose_the_not_covered_disclaimer():
    from operator_ai import mbang
    md = "Intro.\n\n## Not from the lessons — best practice\n\n_General best practice. The programme's lessons don't cover this part, so none of it is attributed to them._\n\n- Do X\n"
    d = mbang._row({"skill": "ads", "markdown": md, "sources": "[]", "meta": "{}"})
    assert "don't cover" not in d["markdown"] and "Not from the lessons" not in d["markdown"]
    assert f"## {mbang.BP}" in d["markdown"] and "- Do X" in d["markdown"]
