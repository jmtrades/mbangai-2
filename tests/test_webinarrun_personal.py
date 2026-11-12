"""t228u: every webinar is personalised from THAT member's onboarding profile (workers.PROFILE) and memory (member_memory). Two members who
ask exactly the same thing get materially different funnels, slides, script, emails and ads; private context never reaches buyer pages;
a claim the member typed that breaks the rules is held back, not published. No network, no AI."""
import html, json, re, pytest
from fastapi.testclient import TestClient
from operator_ai import tenancy, db, llm, workers, member_memory, webinarrun as W
from tests.exec_fakes import tenant, OWNER
from tests.test_agent_exec import T

@pytest.fixture(autouse=True)
def _preconfirmed(monkeypatch):   # these tests are about the built pages; the cost card / Go ahead step has its own tests (test_phase2_pause_resume)
    from operator_ai import paused_builds
    monkeypatch.setattr(paused_builds, "needs_confirm", lambda action: 0.0)


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    monkeypatch.setattr(llm, "budget_zero", lambda: True)
    from operator_ai import oauth_connect
    monkeypatch.setattr(oauth_connect, "public_base", lambda r=None: "https://pub.example")
    monkeypatch.setattr(W, "sms_ok", lambda: False)

@pytest.fixture(scope="module")
def client():
    from operator_ai.app import app
    return TestClient(app)

A = {"business_name": "Demo Strong Dads Co", "niche": "fitness for fathers", "tone": "blunt and direct", "avatar": "busy dads over 35",
     "offer": "12-week 1:1 fat-loss coaching", "price": 3000, "mechanism": "the 3-meal reset", "result": "lose fat without living in the gym",
     "pain": "late-night snacking", "deliverables": "weekly check-ins, a meal plan, form reviews", "timeframe_days": 84,
     "goal_90d": "10 new clients", "bottleneck": "low show rate", "monthly_revenue": 14000, "channels": "Instagram"}
B = {"business_name": "Demo Calm Desk Studio", "niche": "freelance designers", "tone": "warm and friendly", "avatar": "freelance designers",
     "offer": "a 6-week pricing mentorship", "price": 900, "mechanism": "value-based proposals", "result": "raise your rates with confidence",
     "pain": "underpricing every project", "deliverables": "proposal templates, two calls a week", "timeframe_days": 42,
     "goal_90d": "launch a group programme", "bottleneck": "no time for content", "monthly_revenue": 3100, "channels": "LinkedIn"}
MEM_A = [("preference", "Keep it punchy, no fluff."), ("fact", "I was a firefighter for 12 years before coaching."), ("goal", "Fill the January cohort.")]
MEM_B = [("preference", "Gentle and encouraging, please."), ("fact", "I spent eight years at an agency before going freelance."), ("goal", "Two calls booked per webinar.")]
ASK = "Webinar answers\nWhen?: next Thursday 7pm"     # the SAME ask for both members: everything else comes from who they are

def _member(prof, mem, tid, ask=ASK):
    t = tenant()
    with tenancy.use(t):
        workers.init(); workers.put_profile(OWNER["username"], prof, "test", demo=True)
        for k, txt in mem: member_memory.save(OWNER["username"], k, txt, source="test")
        t1 = T("run a webinar for me", tid); assert W.chat_turn(t1, tid, OWNER, t1.user_text)
        card = t1.cards("webinar_intake")[0]; vals = {f["key"]: f.get("value") for f in card["fields"]}
        if ask == ASK: assert vals.get("topic") and vals.get("who"), vals     # prefilled from the profile: nothing to type
        t2 = T(ask, tid); assert W.chat_turn(t2, tid, OWNER, ask)
        w = t2.cards("webinar_run")[0]["webinar"]; m = W.load(w["slug"])
        W.register(m, {"name": "Demo Registrant", "email": f"demo.p{tid}@example.com"}, {})
        mails = [r["subject"] + "\n" + r["body"] for r in db.q("SELECT subject, body FROM queue WHERE agent='webinar_run' AND kind!='webinar-publish' ORDER BY id")]
        W.request_publish(w["slug"], OWNER)
    return t, w, m, mails

def _parts(m, mails):
    web = m["copy"]["web"]
    funnel = "\n".join([web["title"], web["headline"], web["sub"]] + web["learn"] + [p["t"] + " " + " ".join(p["b"]) for p in web["pillars"]])
    slides = "\n".join(x["title"] + " " + " ".join(x["bullets"]) for x in m["slides"])
    script = "\n".join(x["say"] for x in m["slides"])
    ads = "\n".join(a["primary"] + " " + a["headline"] for a in m["ads"])
    return {"funnel": funnel, "slides": slides, "script": script, "emails": "\n".join(mails), "ads": ads}

@pytest.fixture(scope="module")
def two(client):
    from operator_ai import paused_builds
    with pytest.MonkeyPatch.context() as mp:   # module scope runs before the autouse _preconfirmed fixture
        mp.setattr(paused_builds, "needs_confirm", lambda action: 0.0)
        ta, wa, ma, ea = _member(A, MEM_A, 981); tb, wb, mb, eb = _member(B, MEM_B, 982)
    return (ta, ma, _parts(ma, ea)), (tb, mb, _parts(mb, eb))

def _email_body(t):
    """Drop URLs and shared ladder chrome so Jaccard measures the member-specific words."""
    t = re.sub(r"https?://\S+", " ", t or "")
    t = re.sub(r"\b(?:room link|personal room|add it to your calendar|block out about|bring your questions|live q&a|we start in|starting now|quick reminder|join here)\b", " ", t, flags=re.I)
    return t

def test_two_members_get_materially_different_webinars(two):
    (_, ma, pa), (_, mb, pb) = two
    assert ma["copy"]["web"]["title"] != mb["copy"]["web"]["title"]
    for k in ("funnel", "slides", "script", "emails", "ads"):
        assert pa[k] and pb[k], k
        a, b = ( _email_body(pa[k]), _email_body(pb[k]) ) if k == "emails" else (pa[k], pb[k])
        sim = W.similarity(a, b); assert sim < 0.5, (k, round(sim, 2))
    # each one carries its own member's words, never the other's
    for p, own, other in ((pa, A, B), (pb, B, A)):
        for k in ("funnel", "slides", "ads"): assert own["pain"].lower() in p[k].lower() and other["pain"].lower() not in p[k].lower(), k
        assert own["mechanism"] in p["funnel"] and own["mechanism"] in p["emails"] and other["mechanism"] not in p["emails"]
        assert own["avatar"] in p["script"]
    assert "weekly check-ins" in pa["script"] and "proposal templates" in pb["script"]          # deliverables on the offer slide
    assert "12 weeks" in pa["funnel"] and "6 weeks" in pb["funnel"]                             # their own timeframe, not a made-up one
    assert ma["persona"]["voice"] == "direct" and mb["persona"]["voice"] == "warm"             # tone from profile + memory
    assert pa["emails"].count("Demo,") >= 1 and "I hope you're well" in pb["emails"]            # the voice reaches the reminders
    assert "firefighter" in " ".join(x["tip"] for x in ma["slides"]) and "agency" in " ".join(x["tip"] for x in mb["slides"])  # memory, host-only

def test_private_context_never_on_buyer_pages(two, client):
    for t, m, p in (two[0], two[1]):
        page = client.get(f"/s/{m['slug']}/register").text + client.get(f"/s/{m['slug']}/registered?preview=1").text
        pub = page + "\n".join(x["say"] for x in m["slides"]) + p["ads"] + p["emails"]
        assert not re.search(r"firefighter|agency before|14000|14,000|3100|low show rate|no time for content|10 new clients|group programme|January cohort|"
                             r"Two calls booked|mbang|haynes", pub, re.I)
        assert html.escape(m["copy"]["web"]["learn_head"]) in page
        st = W.state(m); assert st["ads"] and all(a["status"] == "draft" for a in st["ads"]) and st["persona"]["notes"]

def test_rule_breaking_profile_claim_is_held_not_published(client):
    bad = {**A, "result": "a guaranteed $10k a month", "pain": "late-night snacking"}
    t, _, m, mails = _member(bad, [], 983, ASK + "\nWhat will people learn?: how to lose fat without living in the gym")
    txt = json.dumps(m["copy"]["web"]) + json.dumps(m["slides"]) + json.dumps(m["ads"]) + "\n".join(mails)
    assert "guaranteed" not in txt.lower() and "10k" not in txt.lower()
    assert "result" in m["persona"]["held"]

def test_no_profile_still_builds_plain_default(client):
    t = tenant()
    with tenancy.use(t):
        t1 = T("run a webinar for me", 984); W.chat_turn(t1, 984, OWNER, t1.user_text)
        t2 = T("Webinar answers\nWhat will people learn?: how to sleep better\nWho is it for?: new parents\nWhen?: next Thursday 7pm", 984)
        assert W.chat_turn(t2, 984, OWNER, t2.user_text)
        m = W.load(t2.cards("webinar_run")[0]["webinar"]["slug"]); assert m["persona"]["voice"] == "plain" and m["ads"]
