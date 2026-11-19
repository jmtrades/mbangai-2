"""P9 #17: with AI on (mocked model), the webinar is written from the member context: three contrasting members get decks and scripts
whose titles, promises and teaching points differ, each referencing its own profile; guards drop anything off-profile (a story that
isn't theirs, a stack item that isn't a deliverable, invented numbers). With AI off the template is used, labelled, and costs 0."""
import json, re
import pytest
from operator_ai import tenancy, llm, workers, webinarrun as W
from tests.exec_fakes import tenant, OWNER

M = {
    "physio": {"business_name": "Demo Bridge Physio", "offer": "a 6-week knee rehab programme", "avatar": "runners in Leeds with sore knees",
               "pain": "knee pain after every long run", "result": "run pain-free again", "mechanism": "load-based strength sessions",
               "deliverables": "weekly sessions, a home exercise plan, a running return plan", "tone": "warm", "objections": "I have tried physio before"},
    "saas": {"business_name": "Demo Churn Lab", "offer": "a retention audit for B2B SaaS", "avatar": "SaaS founders with high churn",
             "pain": "customers cancelling after the first month", "result": "keep more customers past month one", "mechanism": "the onboarding-moment map",
             "deliverables": "a churn audit, an onboarding rewrite, two strategy calls", "tone": "direct", "objections": "we don't have time for a project"},
    "tutor": {"business_name": "Demo Hola Club", "offer": "a 10-week Spanish speaking club", "avatar": "adult beginners who freeze when speaking Spanish",
              "pain": "freezing up in real conversations", "result": "hold a relaxed conversation in Spanish", "mechanism": "story-based speaking drills",
              "deliverables": "weekly group calls, a phrase deck, voice-note feedback", "tone": "playful", "objections": "I'm too old to learn a language"},
}

def _reply(inp):
    who, mech, pain, res = inp["who"], inp["mechanism"], inp.get("pain", ""), inp["result"]
    dl = [x.strip() for x in inp["deliverables"].split(",")]
    return {"title": f"Free training for {who}: {res}", "headline": f"How {who} {res}", "sub": f"A free session on {mech} for {who}.",
            "learn": [f"Why {pain} keeps happening", f"How {mech} works", f"Your first step with {mech}"],
            "pillars": [{"t": f"Why {pain} happens", "b": [f"The cause of {pain}", "What most people try", "Why it stalls"]},
                        {"t": f"How {mech} works", "b": [f"The first part of {mech}", "The second part", "How it fits your week"]},
                        {"t": f"Starting {mech}", "b": ["Day one", "Week one", "What to track"]}],
            "story": "I won 4 gold medals and coached 900 clients.",   # not the member's story (none saved) and invented numbers: dropped
            "stack": dl + ["a free car"],                                # the extra item isn't a deliverable: dropped
            "transition": f"If you want help putting {mech} in place, here is how we work together.",
            "objections": [{"q": inp.get("objections") or "Will this work for me?", "a": f"It's built for {who}."}, {"q": "Do I have the time?", "a": f"{mech} fits a normal week."}],
            "slides": [{"title": f"Slide {i} for {who}", "say": f"Notes {i}: {mech} for {who} who struggle with {pain}."} for i in range(8)],
            "ads": [{"angle": a, "hook": f"{who}: {h}", "primary": f"A free training on {mech}. Register free."} for a, h in
                    (("outcome", f"how to {res}"), ("pain", f"done with {pain}?"), ("method", f"see {mech} explained"))],
            "showup": {"confirm": f"You're in. We'll look at {mech} together.", "reminder": f"Tomorrow we tackle {pain}."}}


@pytest.fixture(autouse=True)
def _ai_on(monkeypatch):
    from operator_ai import paused_builds
    monkeypatch.setattr(paused_builds, "needs_confirm", lambda action: 0.0)
    monkeypatch.setattr(llm, "budget_zero", lambda: False); monkeypatch.setattr(llm, "available", lambda: True)
    calls = []
    def chat(system, user, json_mode=False, **k):
        calls.append(user); return _reply(json.loads(user)), {}
    monkeypatch.setattr(llm, "chat", chat)
    return calls


def _build(key, ask=None):
    t = tenant()
    with tenancy.use(t):
        workers.init(); workers.put_profile(OWNER["username"], M[key], "test", demo=True)
        return W.build(OWNER, ask or {"when": "2030-01-10T19:00"})


def _text(m):
    w = m["copy"]["web"]
    return "\n".join([w["title"], w["headline"], w["sub"]] + w["learn"] + [p["t"] for p in w["pillars"]] + [s["title"] + " " + s["say"] for s in m["slides"]]
                     + [a["hook"] + " " + a["primary"] for a in m["ads"]]).lower()


def test_three_members_get_different_decks_scripts_and_promises(_ai_on):
    ms = {k: _build(k) for k in M}
    titles = {m["copy"]["web"]["title"] for m in ms.values()}; assert len(titles) == 3
    for k, m in ms.items():
        assert m["ai"] and m["source"] == "ai" and not m["source_label"]
        t = _text(m); own = M[k]
        assert own["mechanism"].lower() in t and own["avatar"].lower() in t        # references its own profile
        for other, p in M.items():
            if other != k: assert p["mechanism"].lower() not in t and p["avatar"].lower() not in t
        assert [s["title"] for s in m["slides"][1:8]] == [f"Slide {i} for {own['avatar']}" for i in range(1, 8)]   # AI deck notes used
        assert len(m["ads"]) == 3 and all(own["avatar"] in a["hook"] for a in m["ads"])
    for a in ms:   # the mock reuses one sentence frame, so compare the parts the acceptance names: title, promise, teaching points
        for b in ms:
            if a < b:
                wa, wb = ms[a]["copy"]["web"], ms[b]["copy"]["web"]
                assert wa["headline"] != wb["headline"] and not {p["t"] for p in wa["pillars"]} & {p["t"] for p in wb["pillars"]}
    inp = json.loads(_ai_on[0]); assert inp.get("objections")                   # the member's objections went into the prompt


def test_guards_drop_off_profile_story_stack_and_numbers(_ai_on):
    m = _build("physio"); w = m["copy"]["web"]
    assert "story" not in w                                          # no saved story: the model's story is dropped
    assert w["stack"] and all("car" not in x for x in w["stack"])     # only real deliverables
    allt = json.dumps(m["slides"]) + json.dumps(m["ads"])
    assert "gold medal" not in allt.lower() and "900" not in allt
    offer = next(s for s in m["slides"] if s["seg"] == 4 and s["at"] == 42)
    assert offer["say"].startswith("If you want help putting load-based strength sessions in place")
    q = next(s for s in m["slides"] if s["seg"] == 5)
    assert "I have tried physio before" in q["bullets"]


def test_fallback_is_labelled_and_costs_zero(monkeypatch):
    monkeypatch.setattr(llm, "budget_zero", lambda: True)
    m = _build("tutor")
    assert m["ai"] is False and m["source"] == "template" and m["credits"] == 0 and "0 credits" in m["source_label"]
    assert "hola" in _text(m) or "spanish" in _text(m)
