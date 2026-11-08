"""methodgap-v1: method lab cores, chat routing and tools, HTTP surface. Deterministic; no AI, no network."""
import re, pytest
from operator_ai import ad_compliance as AC, hook_lab as H, market_psych as M, convo_audit as CA, sop_builder as S, prompt_library as P, skill_export as K

BANNED = re.compile(r"\b(?:jeremy|haynes|mbang|m bang)\b", re.I)

def test_prompt_library_locked_and_clean():
    assert P.verify_lock() == []
    ps = P.all_prompts(); assert len(ps) >= 11
    for p in ps:
        for k in ("id", "version", "role", "desired_output", "constraints", "formatting", "user_template"): assert p[k], (p["id"], k)
        assert not BANNED.search(P.system_of(p) + p["user_template"])
    s, u, p = P.render("hooks.generate", brief="dental implants")
    assert "dental implants" in u and p["id"] == "hooks.generate"
    with pytest.raises(KeyError): P.get("nope.nothing")
    g = P.guide_90(); assert len(g) == 4 and all(x["ask"] for x in g)

def test_ad_compliance_flags_and_rewrites():
    r = AC.check("Make $5k a month on TikTok. Guaranteed.")
    assert r["score"] < 50 and r["verdict"] == "high_risk"
    assert "$" not in r["rewrite"] and "guarantee" not in r["rewrite"].lower() and AC.check(r["rewrite"])["score"] >= 85
    assert AC.check("Book a free call to see if our programme fits your clinic.")["score"] == 100
    assert "60k" in AC.rewrite("Hiring: setter role, salary 60k plus commission.")
    r = AC.check("Are you over 50 and struggling with weight?")
    assert any(i["area"] for i in r["issues"]) and "are you over 50" not in r["rewrite"].lower()

def test_hooks_fifty_ish_all_pass_qc():
    r = H.hooks({"topic": "dental implant patients", "audience": "private dental clinics", "outcome": "a full diary", "mechanism": "a 3-step recall system"})
    assert r["count"] >= 40 and r["angles"] == 10
    lines = [h["hook"] for h in r["hooks"]]
    assert len(set(x.lower() for x in lines)) == len(lines)
    for h in lines:
        assert 8 <= len(h.split()) <= 14 and "{" not in h and "[" not in h and not re.search(r"\b(?:the|a) (?:a|an)\b", h, re.I)
        assert AC.check(h)["score"] >= 85
    assert r["skipped_structures"]                    # proof/stat/authority structures need real proof
    with pytest.raises(ValueError): H.hooks({})

def test_headlines_scored():
    r = H.headlines({"topic": "dental implants", "audience": "busy dentists", "outcome": "more booked consults"})
    assert len(r["headlines"]) >= 5 and all(0 <= h["score"] <= 100 for h in r["headlines"])
    s = H.score_headline("Stuff", H.brief_from({"topic": "dental implants", "audience": "busy dentists"}))
    assert s["score"] < 60 and s["fixes"]

def test_market_stage_and_persona():
    r = M.stages({"knows_problem": "yes", "knows_solutions": "yes", "knows_you": "no", "wants_it": "no", "competitors": "40", "tired_of_claims": "yes"})
    assert 1 <= r["awareness"]["stage"] <= 5 and r["sophistication"]["stage"] >= 3
    assert "Awareness" in M.markdown_stages(r) or "awareness" in M.markdown_stages(r).lower()
    mh = M.majority_hook([("No leads", 6), ("no time", 2), ("no leads", 3)])
    assert mh["majority_pain"] == "no leads" and mh["share"] > 0.7
    with pytest.raises(ValueError): M.majority_hook([])
    p = M.persona({"offer": "strength coaching", "audience": "gym owners"})
    assert p["missing"] and p["step2_persona"]["who"]
    assert all(b.get("never") for b in M.biases())

GOOD = """Me: Hey Sam, thanks for reaching out. What made you look into this now?
Sam: Leads have dried up since summer
Me: That's tough. What are you hoping to hit in the next 90 days?
Sam: 20 new clients
Me: What have you tried so far?
Sam: Boosted posts mostly
Me: Got it. Who else is involved in the decision?
Sam: Just me"""
BAD = """Me: Hey! We help gyms get 50 clients guaranteed. Buy now, only 2 spots left!!
Sam: how much?
Me: 3k. Want to hop on a call? Book here
Me: ??
Me: last chance"""

def test_convo_audit():
    g, b = CA.audit(GOOD), CA.audit(BAD)
    assert g["score"] > b["score"] and b["early_pitch"] and b["pressure_lines"]
    assert g["rep"].lower() == "me" and g["next_message"]
    assert f"{g['score']}/100" in CA.markdown(g)
    # Package 34: coverage means the prospect ANSWERED (Sam answered goals and decision maker); a question merely asked is not coverage
    assert g["coverage"]["goals"] and g["coverage"]["decision_maker"] and g["qualification"]["goals"]["said"] == "20 new clients"
    assert g["basis"] == "rules" and g["model_judgment"] is None and not g["opted_out"] and CA.verify_quotes(g, GOOD) == [] and CA.verify_quotes(b, BAD) == []

TRANSCRIPT = ("Okay so in this video I'm going to show you how we onboard a new client. First open the CRM and create the client record. "
              "Then send the welcome email from the template. Next book the kickoff call within 48 hours. Always confirm the ad account access before the call. "
              "Then build the tracking sheet and check the pixel is firing. Finally post in the team channel that onboarding is done.")

def test_sop_build_and_update():
    s = S.build("Client onboarding", TRANSCRIPT)
    assert len(s["steps"]) >= 4 and "in this video" not in s["purpose"].lower()
    md = S.markdown(s); u = S.update(md, "Also, record a Loom walkthrough for the client after the kickoff call.")
    assert u["changes"]["steps_added"] >= 1 and u["changes"]["kept"] == len(s["steps"])
    with pytest.raises(ValueError): S.build("x", "too short")

def test_skill_export_member_gets_worksheet_only():
    x = K.prompt_skill("hooks.generate")
    assert x["markdown"].startswith("---\nname: ") and "## Instructions" in x["markdown"] and not BANNED.search(x["markdown"])

# ------------------------------------------------------------------ routing + tools
from operator_ai import agent, agent_methodlab as ML

ROUTES = {
    "ad_check": ["Is this ad compliant? Make 10k a month guaranteed", "check my ad copy for policy issues before it gets rejected", "will this get disapproved by Meta?"],
    "hooks": ["write me 50 hooks for my dental implant offer", "give me video ad hooks for my coaching programme", "50 hooks for gym owners"],
    "headlines": ["write headlines for my landing page", "score this headline: Get More Patients", "give me 10 headlines for my webinar"],
    "market_stage": ["what awareness stage is my market at?", "how sophisticated is my market? market sophistication check"],
    "persona": ["build me a buyer persona for my agency", "create my ideal customer avatar"],
    "convo_audit": ["audit my setter's DMs: Me: hi\nSam: hey", "review this whatsapp chat with a lead"],
    "sop": ["turn this transcript into an SOP: first do x", "write an SOP from this walkthrough"],
    "copy_check": ["review my ad copy: Struggling to fill your diary? Book a free call.", "critique this sales page copy"],
    "ad_script": ["write a cold traffic script for my dental clinic", "write a 2-minute video ad script for cold traffic", "write an expert ad script for my clinic"],
    "angles": ["give me message angles for my ads", "what angles should I test in my ads"],
    "creative_plan": ["make a creative and placement plan for my ads", "build me a creative testing tracker"],
    "media_check": ["check my media buying rules: frequency 3.4 ctr 0.8", "is my ad set structure right?"],
    "prompts": ["show me your prompt library", "what should I ask you in my first 90 days? 90-day prompt guide", "export hooks.generate as a skill"],
}

@pytest.mark.parametrize("tool,texts", list(ROUTES.items()))
def test_fast_routes(tool, texts):
    for t in texts:
        r = ML.fast(t, 0, {"username": "m", "role": "student"})
        assert r and r[0]["calls"][0]["tool"] == tool, (t, r)

def test_no_false_routes():
    for t in ["hook up my calendar", "what's a good headline font?", "tell me about my ads", "how are you", "write my VSL script", "pause my ads"]:
        r = ML.fast(t, 0, {"username": "m", "role": "student"})
        assert r is None, (t, r)   # none of these is a method-lab ask: the fast router must leave them to the agent
    assert ML.fast("what are members asking?", 0, {"username": "m", "role": "student"}) is None
    assert ML.fast("what are members asking?", 0, {"username": "o", "role": "owner"})[0]["calls"][0]["tool"] == "insights"

def test_registered_and_documented():
    agent._register_plus()
    for k in ML.TOOLS: assert agent.TOOLS[k].__module__ == ML.__name__
    assert "hooks:" in agent._ops_doc_methodlab()

class FakeTurn:
    def __init__(self, text): self.user_text = text; self.tid = 0; self.events = []; self.said = []; self.deliverables = []; self.text = ""
    def step(self, sid, **kw): self.events.append(("step", kw))
    def say(self, t): self.said.append(t); self.text += t
    def emit(self, e): self.events.append(("emit", e))

@pytest.fixture
def saved(monkeypatch):
    out = []
    monkeypatch.setattr(ML, "_save", lambda turn, user, title, md, meta, request=None: out.append((title, md, meta)) or 1)
    monkeypatch.setattr(ML, "_ai_variants", lambda *a, **k: [])
    return out

U = {"username": "m", "role": "student"}

@pytest.mark.parametrize("tool,text", [
    ("ad_check", "Check this ad: Make $10k a month in 30 days. Results guaranteed!"),
    ("hooks", "write 50 hooks for dental implant patients for private dental clinics"),
    ("headlines", "write headlines\ntopic: dental implants\naudience: busy dentists"),
    ("headlines", "score this headline: Busy dentists: fill your diary with implant consults"),
    ("market_stage", "what awareness stage is my market? topic: gym coaching. there are 40 competitors and buyers are sceptical"),
    ("persona", "build a buyer persona\noffer: strength coaching\naudience: gym owners"),
    ("convo_audit", "audit my DMs:\n" + BAD),
    ("sop", "turn this into an SOP: " + TRANSCRIPT),
    ("prompts", "show me the prompt library"),
    ("prompts", "export hooks.generate as a skill"),
    ("copy_check", "review my ad copy:\nStruggling to fill your diary? Our 3-step recall system fills midweek chairs. Book a free call today."),
    ("ad_script", "write a cold traffic script\ntopic: dental implant patients\naudience: private dental clinics\nproblem: empty chairs midweek\nmechanism: recall system"),
    ("angles", "give me message angles\ntopic: dental implants\naudience: clinic owners\nproblem: empty chairs midweek"),
    ("creative_plan", "make a creative and placement plan for meta and youtube\ntopic: dental implants\naudience: clinic owners\nproblem: empty chairs"),
    ("media_check", "check my media rules: meta £900, google £50. brand ads 40% of budget. frequency 3.6, ctr from 1.8 to 0.9"),
])
def test_tools_produce_member_safe_deliverables(saved, tool, text):
    t = FakeTurn(text)
    r = ML.TOOLS[tool][0](t, "s1", {}, U)
    assert r["final"] and not r.get("needs"), (tool, t.said)
    title, md, meta = saved[-1]
    assert md and not BANNED.search(md + title), (tool, BANNED.search(md + title))
    assert not re.search(r"\{[a-z_]+\}", md)

def test_tools_ask_when_missing(saved):
    for tool, text in [("ad_check", "check my ad"), ("hooks", "write hooks"), ("sop", "make an sop"), ("copy_check", "review my copy"), ("media_check", "check my media rules")]:
        t = FakeTurn(text); r = ML.TOOLS[tool][0](t, "s", {}, U)
        assert r.get("needs") and t.said and not saved

def test_ad_playbook_cores():
    from operator_ai import ad_playbook as AP
    d = {"topic": "dental implant patients", "audience": "private dental clinics", "problem": "empty chairs midweek", "mechanism": "a recall system"}
    r = AP.copy_check("Make $10k a month guaranteed. Only 3 spots left!", "ad")
    assert r["score"] < 80 and r["compliance"]["score"] < 85 and r["compliance"]["rewrite"]
    with pytest.raises(ValueError): AP.copy_check("", "ad")
    for k in AP.KINDS:
        s = AP.script(d, k)
        txt = " ".join(b["line"] for b in s["beats"])
        assert s["beats"] and "{" not in txt and AC.check(txt)["score"] >= 85, k
        assert not any(b["beat"].lower().startswith("proof") for b in s["beats"])   # no proof given -> no proof beat
    a = AP.angles(d); assert a["count"] >= 8 and not any(x["id"] == "social_proof" for x in a["angles"])
    assert any(x["id"] == "social_proof" for x in AP.angles(dict(d, proof="42 clinics onboarded"))["angles"])
    pl = AP.creative_plan(d, ["meta", "youtube"]); assert pl["distinct_messages"] == pl["concepts"] and pl["csv"].count("\n") == len(pl["rows"]) + 1
    m = AP.media_check({"spend_by_channel": {"meta": 950, "google": 50}, "brand_share": 40, "ad_sets": [{"name": "A", "lengths": [30, 400]}],
                        "domains": [{"domain": "x.com", "priority_events": ["Lead", "Purchase"]}], "ads": [{"name": "V1", "frequency": 4, "ctr": 0.5, "ctr_prev": 1.5}]})
    areas = {f["area"] for f in m["findings"]}
    assert {"Channel risk", "Budget split", "Ad set structure", "Tracking", "Creative fatigue"} <= areas and "approval" in m["approval"]
    assert not re.search(r"\b(?:i (?:have|'ve) )?(?:paused|resumed|increased|decreased)\b", AP.media_markdown(m), re.I)

def test_insights_owner_only(saved):
    t = FakeTurn("what are members asking?")
    assert ML.t_insights(t, "s", {}, U).get("needs")

# ------------------------------------------------------------------ HTTP
@pytest.fixture(scope="module")
def client():
    from pathlib import Path
    from fastapi.testclient import TestClient
    from operator_ai import db, buyer
    db.DEMO_DB = Path(db.DB).with_name("demo_methodlab_api.db")
    from operator_ai.app import app
    TestClient(app).__enter__(); buyer._RL.clear()
    c = TestClient(app); c.__enter__()
    # Package 34: the method lab is exercised through an owner session on the main door. A buyer (client-tenant) session is denied
    # /api/methodlab by app.py's CLIENT_ALLOW list (403 "Not available in your workspace"), which is why the old buyer-signup fixture
    # produced KeyError 'score' here; that policy is asserted in test_http_buyer_workspace_denied, not worked around.
    r = c.post("/api/auth/demo", json={"role": "owner"})
    assert r.status_code == 200, r.text
    return c

@pytest.fixture(scope="module")
def buyer_client():
    from fastapi.testclient import TestClient
    from operator_ai import buyer
    from operator_ai.app import app
    c = TestClient(app); c.__enter__()
    r = c.post("/api/signup", json={"invite": buyer.new_invite("test", 7, "test"), "business": "Methodlab Co", "display": "Boss", "username": "ml-boss-1", "password": "buyer-test-password-1", "accept_terms": True})
    assert r.status_code == 200, r.text
    return c

def test_http_buyer_workspace_denied(buyer_client):
    r = buyer_client.post("/api/methodlab/ad-check", json={"text": "Guaranteed results in 7 days"})
    assert r.status_code == 403 and "workspace" in r.json()["detail"].lower()   # deny-by-default for client tenants (app.CLIENT_ALLOW)

def test_http(client):
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    assert TestClient(app).post("/api/methodlab/hooks", json={"topic": "x"}).status_code == 401
    c = client; B = "/api/methodlab"
    assert c.post(B + "/ad-check", json={"text": "Guaranteed results in 7 days"}).json()["score"] < 100
    assert c.post(B + "/ad-check", json={}).status_code == 400
    assert c.post(B + "/hooks", json={"topic": "dental implants", "audience": "dentists"}).json()["count"] >= 30
    assert c.post(B + "/hooks", json={}).status_code == 400
    assert c.post(B + "/headlines", json={"topic": "dental implants", "audience": "dentists"}).json()["headlines"]
    assert "score" in c.post(B + "/headlines", json={"headline": "Dentists: more implant consults", "audience": "dentists"}).json()
    assert c.post(B + "/market-stage", json={"knows_problem": "yes"}).json()["awareness"]
    ca = c.post(B + "/convo-audit", json={"text": GOOD}).json()
    assert ca["score"] > 0 and ca["basis"] == "rules" and "asked_unanswered" in ca and ca["speaker_basis"] == "label"
    assert c.post(B + "/convo-audit", json={"text": GOOD, "rep": "Nobody"}).status_code == 400   # a rep name that is not in the chat is refused, not guessed
    assert c.post(B + "/sop", json={"title": "Onboarding", "text": TRANSCRIPT}).json()["steps"]
    p = c.get(B + "/prompts").json(); assert len(p["prompts"]) >= 11 and p["sha"]
    assert c.get(B + "/prompts/hooks.generate").json()["id"] == "hooks.generate"
    assert c.get(B + "/prompts/nope.x").status_code == 404
    assert c.get(B + "/skill/prompt/hooks.generate").json()["filename"].endswith("SKILL.md")
    assert c.get(B + "/insights").status_code == 200
    for path in ("/prompts", "/skill/prompt/hooks.generate"): assert not BANNED.search(c.get(B + path).text)
    d = {"topic": "dental implants", "audience": "clinic owners", "problem": "empty chairs"}
    # ad_playbook.copy_check (Package 21) now needs a couple of sentences: a one-liner is a 400 with the reason, real copy is scored
    assert c.post(B + "/copy-check", json={"text": "Book a free call today."}).status_code == 400
    copy = "Struggling to fill your diary midweek? Our 3-step recall system brings lapsed patients back. Book a free call today to see if it fits your clinic."
    ok = c.post(B + "/copy-check", json={"text": copy}); assert ok.status_code == 200, ok.text
    cj = ok.json(); assert 0 < cj["score"] <= 100 and cj["checks"] and cj["score"] == round(100 * sum(x["ok"] for x in cj["checks"]) / len(cj["checks"]))
    claim = c.post(B + "/copy-check", json={"text": copy + " We guarantee you'll make $10k a month, results guaranteed or your money back."}).json()
    assert claim["score"] < cj["score"] and not next(x for x in claim["checks"] if x["id"] == "compliance")["ok"]   # a guarantee claim is caught and costs score
    assert c.post(B + "/copy-check", json={}).status_code == 400
    assert c.post(B + "/ad-script", json=dict(d, kind="expert")).json()["beats"]
    assert c.post(B + "/angles", json=d).json()["count"] >= 8
    assert c.post(B + "/creative-plan", json=dict(d, concepts="x")).json()["rows"]
    assert "approval" in c.post(B + "/media-check", json={"brand_share": 60}).json()["approval"]


# ---- Tier C v1 extraction fixes (methodgap)
def test_capacity_parse_ranges_each_and_reps():
    from operator_ai.agent_methodlab import _cap_parse
    assert _cap_parse("4 closers/sales reps booking around 18-22 sales calls per week total")[:2] == (20.0, 4.0)
    assert _cap_parse("a team of 4 closers and they're each handling about 28 booked calls per week")[:2] == (112.0, 4.0)
    assert _cap_parse("about 18 booked calls per week across 3 sales reps")[:2] == (18.0, 3.0)
    assert _cap_parse("two closers and 40 calls a week")[:2] == (40.0, 2.0)

def test_comment_dm_and_ladder_extraction_and_routes():
    import re
    from operator_ai import agent_methodlab as ML
    class T:
        def __init__(s, t): s.user_text = t; s.said = []; s.tid = 0; s.attachments = []; s.deliverables = []
        def say(s, x): s.said.append(x)
        def __getattr__(s, k): return lambda *a, **kw: None
    U = {"username": "mg-unit", "role": "member"}
    t = T("Set up a comment-to-DM flow. When followers comment the word 'SMILE', they get a DM with our free 15-minute virtual consult.")
    ML.t_comment_dm(t, "s", {}, U); assert "SMILE" in t.said[-1] and "free 15-minute virtual consult" in t.said[-1]
    t = T("Hi, our core offer is 'Complete Roof Restoration Package' priced at £2,850. Can you make an entry offer and ladder?")
    ML.t_offer_ladder(t, "s", {}, U); assert "Offer ladder around: Complete Roof Restoration Package" in t.said[-1]
    t = T("Create a low-ticket entry offer based on our core Freelancer Finance Essentials package which is priced at £197")
    ML.t_offer_ladder(t, "s", {}, U); assert "Freelancer Finance Essentials" in t.said[-1]
    assert ML.R["capacity"].search("I'm wondering if my closers might be overloaded with 45 calls a week")
    assert ML.R["spar"].search("Analyze this pitch for risks please")
    assert ML.R["comment_dm"].search("Instagram automation setup for my studio")

# --- personalised from the onboarding profile (workers.PROFILE), never generic; typed text always wins ---
PROF = {"offer": "Roof Repair Package", "price": 2400, "avatar": "homeowners in Leeds", "niche": "roofing", "team": "2 closers, 1 setter", "show_rate": 70}

def test_profile_personalises_tools(saved, monkeypatch):
    monkeypatch.setattr(ML, "_profile", lambda user: dict(PROF))
    t = FakeTurn("build me an offer ladder"); r = ML.t_offer_ladder(t, "s", {}, U)
    assert r["final"] and not r.get("needs"); md = saved[-1][1]
    assert "Roof Repair Package" in md and "2,400" in md.replace("2400", "2,400")
    t = FakeTurn("set up a comment to dm flow, keyword ROOF"); r = ML.t_comment_dm(t, "s", {}, U)
    assert r["final"] and "ROOF" in saved[-1][1]
    t = FakeTurn("check closer capacity: 60 booked calls a week"); r = ML.t_capacity(t, "s", {}, U)
    assert r["final"] and not r.get("needs")
    b = ML._brief(FakeTurn("write hooks"), {}, U)
    assert b["topic"] == "Roof Repair Package" and b["audience"] == "homeowners in Leeds"

def test_typed_text_beats_profile(saved, monkeypatch):
    monkeypatch.setattr(ML, "_profile", lambda user: dict(PROF))
    t = FakeTurn("offer ladder for my 12-week Strength Coaching Programme at £3,000"); ML.t_offer_ladder(t, "s", {}, U)
    md = saved[-1][1]; assert "Strength Coaching" in md and "Roof Repair" not in md
    b = ML._brief(FakeTurn("write hooks for gym coaching for busy mums"), {}, U)
    assert b["audience"] == "busy mums"

def test_profile_lookup_never_raises():
    assert ML._profile({}) == {} and isinstance(ML._profile({"username": "nobody-xyz"}), dict)

def test_ladder_name_with_lowercase_joiners(saved):
    t = FakeTurn("Can you create a low-ticket entry offer based on the Back to Basics physio package we offer for £49? Something simple that gets people in the door")
    r = ML.t_offer_ladder(t, "s", {}, U)
    assert r["final"] and not r.get("needs") and "Back to Basics physio package" in saved[-1][1]

def test_ladder_honours_member_entry_price(saved):
    t = FakeTurn("Build an offer ladder for my 12-week Strength Coaching Programme at £1,500 with a low-ticket entry offer around £47-£67")
    r = ML.t_offer_ladder(t, "s", {}, U); md = saved[-1][1]
    assert r["final"] and "£47-£67 (your figure)" in md and "£1,500" in md

def test_ladder_affordable_starting_point_is_entry_and_bands_labelled(saved):
    t = FakeTurn("Can you create a low-ticket entry offer based on our new core physio package called 'Movement Reset' which is priced at £197? I'd like a more affordable starting point around £47-£67")
    r = ML.t_offer_ladder(t, "s", {}, U); md = saved[-1][1]
    assert r["final"] and "£47-£67 (your figure)" in md and "| £197 |" in md
    assert "suggested £260" in md and "first assessment or consultation" in md and "inspection or written plan" not in md
