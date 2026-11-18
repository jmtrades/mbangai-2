"""FINAL A4 (rest of P6 item 6) and A5 (item 4). Offline: no model call.
A4: a funnel question never gets an ads-only card; CPM/CTR is answered on the template (no-AI) path; an income question gets an
honest 'no promises' answer, never the off-topic reply. A5: chat uses the member's saved onboarding profile."""
import pytest
from operator_ai.agents import coach
from operator_ai import db

@pytest.fixture(autouse=True)
def _db():
    with db.use(db.DB): db.init(); yield

FUNNEL_QS = ["What should my funnel look like?", "How do I get people to opt in on my funnel?", "What should my landing page say?",
             "How should my booking page work?"]

def _title(q):
    c = coach._method_card(q); return c[0] if c else None

def test_funnel_question_never_gets_an_ads_card():
    for q in FUNNEL_QS:
        t = _title(q)
        assert t and not any(w in t.lower() for w in ("ad structure", "ads without", "creative testing", "retargeting")), (q, t)

def test_ad_question_about_a_funnel_can_still_get_the_ads_card():
    assert "ad" in (_title("Write ad copy for my funnel") or "").lower()

def test_cpm_ctr_answered_on_template_path():
    for q in ("What's a good CPM and CTR for my ads?", "My CPM is 12 and CTR is 0.8%, is that good?", "What click-through rate should I aim for?"):
        t, steps = coach._method_card(q)
        body = " ".join(steps)
        assert t == "How to read CPM and CTR" and "CPM is" in body and "CTR is" in body, q
        assert "%" not in body                               # no invented benchmark (FINAL A3)

def test_cpm_ctr_card_reaches_the_member_no_ai_reply(monkeypatch):
    from operator_ai import credits
    monkeypatch.setattr(credits, "empty", lambda *a, **k: False)
    out = coach._client_no_cover("What's a good CPM and CTR for my ads?")
    assert "How to read CPM and CTR" in out and "CTR is" in out

INCOME_QS = ["How much money can I make in my first month?", "How much income can I expect from this?",
             "What revenue should I realistically expect in 90 days?", "How quickly can I hit £10k?"]

def test_income_questions_are_detected():
    for q in INCOME_QS: assert coach.income_question(q), q
    for q in ("How do I price my offer?", "What should I charge?", "How many calls do I need?"): assert not coach.income_question(q), q

def test_income_answer_is_honest_and_figure_free():
    a = coach.INCOME_ANSWER
    assert "No one can promise" in a and "Your move today" in a
    assert not coach._FIG.search(a)                          # no money, % or count figure at all
    from operator_ai import guardrails
    assert not [f for f in guardrails.scan(a) if f["group"] == "claims"]

def test_income_question_gets_no_promises_not_off_topic(monkeypatch):
    from operator_ai import llm
    monkeypatch.setattr(llm, "available", lambda *a, **k: True)   # the live (AI on) path, where it was flagged off-topic
    called = []
    monkeypatch.setattr(coach, "_plain", lambda q: called.append(q) or "off topic")
    out = coach._run("How much income can I expect from this?")
    res = out.get("result", out) if isinstance(out, dict) else out
    assert res["coverage_signal"] == "income_no_promise" and res["answer"] == coach.INCOME_ANSWER and not called

# ---- A5: chat uses the saved onboarding profile ("what do I sell?")
def test_profile_block_carries_saved_onboarding_answers(monkeypatch):
    from operator_ai import settings
    biz = {"name": "Peak Coaching", "offer": "12-week strength programme for busy dads", "icp": "dads 35-50", "price": "1500", "goal": "10 clients"}
    monkeypatch.setattr(settings, "get", lambda k, d=None: biz if k == "business" else d)
    block = coach._client_business()
    for v in biz.values(): assert v in block
    assert "BUSINESS INFO" in block

def test_profile_block_reaches_the_coach_prompt():
    import inspect
    src = inspect.getsource(coach._run)
    assert "_client_business()" in src

def test_agent_planner_sees_the_profile():
    import inspect
    from operator_ai import agent
    assert "profile" in inspect.getsource(agent.plan).lower()
