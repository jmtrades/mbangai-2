"""t988u live tester items (17:40 UK): multi-turn call review, consent in one turn, challenge asks, landing-page headline edits, pause autopilot."""
import pytest
from tests import audit596_kit as K

TR9 = "\n".join(["Rep: Hey Sam, thanks for hopping on. How's the studio going?", "Sam: Good but slow. I want 100 members by summer.",
                 "Rep: Where are you now?", "Sam: About 40. Mostly referrals, nothing steady.", "Rep: What have you tried?",
                 "Sam: Boosted posts. Wasted money.", "Rep: Our coaching is $2,500 for 12 weeks and we build your lead system.",
                 "Sam: Sounds good but I need to talk to my wife.", "Rep: Sure, I'll follow up Friday."])


def _card(m, kind="call"): return [e for e in m["meta"].get("events") or [] if e.get("t") == "card" and e.get("kind") == kind]


def _tools(m): return [e.get("tool") for e in m["meta"].get("events") or [] if e.get("t") == "step" and e.get("tool")]


def test_ask_then_paste_then_yes_reviews_the_pasted_call(monkeypatch):
    K.model_off(monkeypatch)
    c = K.client("owner")
    tid, m1 = K.turn(c, "Can you review a sales call for me?")
    assert "review_call" in _tools(m1) and not _card(m1, "deliverable")
    tid, m2 = K.turn(c, TR9, tid)
    assert "review_call" in _tools(m2), (_tools(m2), m2.get("text"))
    assert "by when" not in (m2.get("text") or "").lower() and "ads" not in _tools(m2)
    if not _card(m2):   # the consent gate (spec 21 Oct): asked in the SAME reply that confirms the transcript arrived
        assert "agree" in (m2.get("text") or "").lower() and "transcript" in (m2.get("text") or "").lower()
        tid, m3 = K.turn(c, "yes they agreed", tid)
        assert _card(m3), m3.get("text")
        assert "paste" not in (m3.get("text") or "").lower()[:200]


@pytest.mark.parametrize("q", ["Build me a 5-day challenge", "build me a 5 day challenge funnel", "pls create a 7-day challenge for my gym"])
def test_challenge_asks_build_the_challenge_first_time(q, monkeypatch):
    from operator_ai import agent as A, llm
    monkeypatch.setattr(llm, "available", lambda: True)   # the planner is never reached
    monkeypatch.setattr(llm, "chat", lambda *a, **k: ({"action": "reply", "reply": "By when do you want this?"}, None))
    p, how = A.plan(q, None, {"username": "t988u", "role": "member"})
    assert p["calls"][0]["tool"] == "challenge_build", (q, p, how)


def test_headline_edit_on_a_built_page_edits_it_not_a_new_build(monkeypatch):
    from operator_ai import agent as A, sites
    monkeypatch.setattr(sites, "mine", lambda user: [{"slug": "t988u-page"}])
    for q in ["Make the headline on my landing page punchier", "change the headline on my funnel to 'Get 20 members in 30 days'"]:
        p, how = A.plan(q, None, {"username": "t988u", "role": "member"})
        assert p["calls"][0]["tool"] == "funnel_edit", (q, p, how)
    monkeypatch.setattr(sites, "mine", lambda user: [])
    p, _ = A.plan("Make the headline on my landing page punchier", None, {"username": "t988u", "role": "member"})
    assert p["calls"][0]["tool"] != "funnel_edit"


def test_pause_autopilot_pauses_a_goal_just_started(monkeypatch):
    from operator_ai import goals, db
    K.model_off(monkeypatch)
    c = K.client("owner"); u = K.me(c)
    with db.use(db.DB):
        r = goals.start(u, "Find me 10 gym owner prospects and draft openers", test=True)
    rid = r["id"]
    tid, m = K.turn(c, "pause autopilot")
    assert "nothing to pause" not in (m.get("text") or "").lower(), m.get("text")
    with db.use(db.DB):
        assert db.q("SELECT status FROM goal_runs WHERE id=?", (rid,), one=True)["status"] == "paused"
    tid, m = K.turn(c, "resume autopilot")
    with db.use(db.DB):
        assert db.q("SELECT status FROM goal_runs WHERE id=?", (rid,), one=True)["status"] == "running"


def test_challenge_funnel_full_turn_never_opens_the_vsl_intake(monkeypatch):
    K.model_off(monkeypatch)
    c = K.client("owner")
    tid, m = K.turn(c, "build me a 5 day challenge funnel")
    assert "vsl" not in (m.get("text") or "").lower(), m.get("text")
    assert "challenge_build" in _tools(m), (_tools(m), m.get("text"))


def test_headline_edit_full_turn_is_not_a_new_priced_build(monkeypatch):
    from operator_ai import sites
    K.model_off(monkeypatch)
    monkeypatch.setattr(sites, "mine", lambda user: [{"slug": "t988u-page"}])
    c = K.client("owner")
    tid, m = K.turn(c, "Make the headline on my landing page punchier")
    assert "site_build" not in _tools(m) and "1,100" not in (m.get("text") or ""), (_tools(m), m.get("text"))
    assert "funnel_edit" in _tools(m) and "vsl funnel" not in (m.get("text") or "").lower(), (_tools(m), m.get("text"))


def test_strategist_open_in_another_thread_never_swallows_a_new_question(monkeypatch):
    K.model_off(monkeypatch)
    c = K.client("owner")
    tid_a, m = K.turn(c, "walk me through my offer")
    assert "strategist" in _tools(m), (_tools(m), m.get("text"))
    tid_b, m2 = K.turn(c, "what should i charge for a 12 week program")
    assert tid_b != tid_a
    assert "strategist" not in _tools(m2) and "checkpoints answered" not in (m2.get("text") or ""), (_tools(m2), m2.get("text"))
    tid_a2, m3 = K.turn(c, "Gym owners who want 20 more members in 90 days", tid_a)   # the open thread still takes its answer
    assert "strategist" in _tools(m3), (_tools(m3), m3.get("text"))
