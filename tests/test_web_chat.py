"""w5: web_tools registry + agent_web chat wiring (offline: search/fetch stubbed)."""
import pytest
from operator_ai import db, web_tools, agent, agent_web, hiring, prospect_finder as pf, research
pytestmark = pytest.mark.usefixtures("lead_auto_add_on")   # JI-04: these tests cover leads already in Leads (owner auto-add on); the default is tests/test_ji04_lead_auto_add_off.py

OWNER = {"username": "owner", "role": "owner"}

@pytest.fixture(autouse=True)
def _db(): db.init()

class FakeTurn:
    def __init__(self, text): self.user_text, self.events, self.text, self.tid = text, [], "", 1
    def emit(self, ev): self.events.append(ev); return ev
    def step(self, sid, **kw): return self.emit({"t": "step", "id": sid, **kw})
    def say(self, t, pace=True): self.text += t + "\n"
    def question(self, t, opts): self.text += t; self.emit({"t": "question", "text": t, "options": opts})
    def cards(self, kind): return [e for e in self.events if e.get("t") == "card" and e.get("kind") == kind]

ROW = {"platform": "instagram", "handle": "dadfit.sam", "name": "Sam Rivers", "url": "https://www.instagram.com/dadfit.sam/", "niche": "fitness for busy dads",
       "followers": 12000, "offer": "coaching", "fit": 82, "reasons": "fitness coach for busy dads; sells coaching", "verified": False, "snippet": "Fitness coach for busy dads"}

def test_specs_shape():
    s = {x["name"]: x for x in web_tools.specs()}
    assert {"browse", "research", "find_prospects", "draft_job", "find_candidates", "screen_applicants"} <= set(s)
    for x in s.values(): assert x["parameters"]["type"] == "object" and x["description"]
    assert s["find_prospects"]["side_effects"] == "crm_write+queue_draft" and s["browse"]["side_effects"] == "none"

def test_call_validation_and_draft_job():
    with pytest.raises(ValueError): web_tools.call("draft_job", OWNER)
    with pytest.raises(KeyError): web_tools.call("send_dm", OWNER, to="x")
    jd = web_tools.call("draft_job", OWNER, role="appointment setter", evil_arg=1)
    assert jd["posted"] is False and jd["queue_id"]
    q = db.q("SELECT * FROM queue WHERE id=?", (jd["queue_id"],))[0]
    assert q["status"] == "pending" and "not posted" in q["channel"]

def test_call_screen():
    r = web_tools.call("screen_applicants", OWNER, role="appointment setter",
                       applicants="Ana: 2 years setting for a coaching offer, 80 dials a day, booked 40 calls a month, CRM notes daily.\nBo: I like people.")
    assert r["results"][0]["name"] == "Ana" and r["results"][0]["score"] > r["results"][1]["score"]

def test_fast_routing():
    assert agent_web.fast("find 10 fitness coaches for busy dads on instagram", 1, OWNER)[0]["calls"][0]["tool"] == "prospect_find"
    assert agent_web.fast("help me hire an appointment setter", 1, OWNER)[0]["calls"][0]["tool"] == "hire"
    assert agent_web.fast("screen these applicants: Ana: x", 1, OWNER)[0]["calls"][0]["tool"] == "screen_applicants"
    assert agent_web.fast("find 20 leads", 1, OWNER) is None                 # existing find_leads path stays
    assert agent_web.fast("find 10 coaches on instagram", 1, {"role": "client"}) is None
    assert agent_web.fast("write me a hook", 1, OWNER) is None
    assert agent.plan_rules("research what fitness coaches charge for online coaching", 1, True)["calls"][0]["tool"] == "research"

def test_icp_parse():
    icp, n = agent_web.icp_from("find 12 fitness coaches for busy dads on instagram with 5k-50k followers")
    assert n == 12 and icp["min_followers"] == 5000 and icp["max_followers"] == 50000 and "fitness coaches for busy dads" in icp["niche"]
    assert agent_web.platforms_in("on tiktok and youtube") == ["tiktok", "youtube"]

def test_registered():
    assert agent.TOOLS["research"] is agent_web.t_research and agent.TOOLS["prospect_find"] is agent_web.t_prospect_find

def test_chat_prospects_labelled_and_drafts(monkeypatch):
    # fix-all P0-5: the chat intent runs the ONE lead-search path (lead_search.find over the configured search API)
    import time
    from operator_ai import lead_search as LS, member_context as MC
    monkeypatch.setenv("OPERATOR_SEARCH_PROVIDER", "brave"); monkeypatch.setenv("BRAVE_SEARCH_API_KEY", "test-not-real")
    url = f"https://www.instagram.com/dadfit{time.time_ns()}/"
    monkeypatch.setattr(pf, "find", lambda icp, plats, limit=10, *a, **k: [dict(ROW, url=url, niche_match=True)])
    monkeypatch.setattr(MC, "profile", lambda *a, **k: {"offer": "a 12-week strength plan", "avatar": "busy dads"})
    t = FakeTurn("find 5 fitness coaches for busy dads on instagram")
    out = agent_web.t_prospect_find(t, "s1", {}, OWNER)
    assert out["final"] and out["count"] == 1 and out["queued"], out
    card = t.cards("leads")[0]; assert card["label"] == LS.LABEL and "not contacted" in card["label"] and card["items"][0]["fit"] == 82
    q = db.q("SELECT * FROM queue WHERE id=?", (out["queued"][0],))[0]
    assert q["status"] in ("pending", "blocked_guardrail") and "approval needed" in q["channel"] and "?" not in q["body"] and "[your name]" not in q["body"]
    assert "Nobody has been contacted" in t.text and "$" not in t.text

def test_chat_research_cited(monkeypatch):
    fake = {"goal": "g", "queries": ["g"], "results": [], "skipped": [], "blocked": [], "mode": "extractive", "secs": 0.1, "summary": "Coaches charge monthly retainers [1].",
            "sources": [{"n": 1, "title": "Pricing guide", "url": "https://example.org/p", "snippet": "s", "text": "a b c", "shots": None, "wall": None}]}
    monkeypatch.setattr(research, "run", lambda *a, **k: fake)
    t = FakeTurn("research what fitness coaches charge")
    out = agent_web.t_research(t, "s1", {}, OWNER)
    assert out["final"] and t.cards("web")[0]["items"][0]["title"].startswith("[1]") and "Sources:\n[1] [Pricing guide](https://example.org/p)" in t.text   # system-builder: sources are clickable markdown links

def test_chat_hire_and_screen(monkeypatch):
    monkeypatch.setattr(hiring, "find_candidates", lambda jd, n=8, **k: [{"name": "Lee", "url": "https://www.upwork.com/freelancers/~01", "why": "setter", "source": "upwork.com", "fit": 60}])
    t = FakeTurn("help me hire an appointment setter")
    out = agent_web.t_hire(t, "s1", {}, OWNER)
    assert out["final"] and out["queue_id"] and t.cards("ex_table")[0]["tag"].startswith("DRAFT") and "haven't posted" in t.text
    t2 = FakeTurn("screen these applicants: Ana: 2 years appointment setting, booked 40 calls a month, CRM daily.\nBo: hi")
    out2 = agent_web.t_screen(t2, "s2", {}, OWNER)
    assert out2["count"] == 2 and t2.cards("ex_table")[0]["rows"][0]["name"] == "Ana"

def test_chat_hire_asks_role():
    t = FakeTurn("I want to start hiring")
    assert agent_web.t_hire(t, "s1", {}, OWNER).get("needs") == "role"
