"""P9 #3 + #36: a template / built-in answer costs 0 credits, says plainly it is built-in (no AI), and carries ai:false, on every path:
coach, chat (the turn box), fixed-price builds (usage.billed) and agent runs (Run.finish). Real billing v2 ledger in a TEST DELETE ME
workspace; no model is called."""
import uuid
import pytest
from operator_ai import tenancy, db, credits, price_book, usage, threads, fallback, paused_builds, llm
from operator_ai.runtime import Run

PW = "correct-horse-battery-1"
USER = {"username": "boss", "role": "owner"}


@pytest.fixture
def ws(monkeypatch):
    monkeypatch.delenv("OPERATOR_BILLING_V2", raising=False)
    with db.use(db.DB): db.init()
    t = f"fb{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "Fallback Co (TEST DELETE ME)", "client", owner_username="boss", owner_password=PW)
    with tenancy.use(t):
        assert price_book.v2_enabled() and credits._charged()
        credits.set_plan("growth"); credits._wallet(); threads.init(); db.init()
        credits.grant(5000, by="test", why="TEST DELETE ME")
        yield t


def bal(): return float(credits.balance()["balance"])


def test_label_and_detection():
    t = fallback.label("**Offer**\n1. x")
    assert t.startswith(fallback.MARK) and fallback.label(t) == t
    for s in ("_Built-in method guidance for your question._", "_Quick reply (the full AI writer isn't on...)_",
              "**AI paused today.**\n\n_Built-in method guidance_", "this is the standard webinar template (a fallback). Your forecast"):
        assert fallback.is_template_text(s), s
    assert not fallback.is_template_text("Open on a split-screen first frame.")
    o = fallback.mark({"answer": "x"})
    assert o["ai"] is False and o["cost_credits"] == 0 and o["fallback_label"] == "Built-in version (no AI used, no credits)"


def test_voided_answer_box_debits_nothing(ws):
    b0 = bal()
    with usage.one_charge("coach") as box:
        usage.record("tokens", 40_000)   # a failed AI attempt used tokens
        fallback.void_charge()
        usage.record("tokens", 5_000)    # late tokens in a voided box are absorbed, not a separate debit
    assert box["credits"] == 0 and bal() == pytest.approx(b0)
    with usage.one_charge("coach") as box2:   # control: a real AI answer is still charged
        usage.record("tokens", 40_000)
    assert box2["credits"] > 0 and bal() < b0


def test_coach_template_answer_costs_zero(ws, monkeypatch):
    from operator_ai.agents import coach
    def gated(*a, **k):
        usage.record("tokens", 30_000)   # tokens burnt before the fallback
        return {"answer": coach._client_no_cover_body("Show me an example of a good webinar registration page layout."), "_run_id": None}
    monkeypatch.setattr(coach, "_run_gated", gated)
    b0 = bal()
    out = coach.run("Show me an example of a good webinar registration page layout.")
    assert out["cost_credits"] == 0 and out["ai"] is False and out["answer"].startswith(fallback.MARK)
    assert bal() == pytest.approx(b0)   # the ledger shows no debit for that answer


def test_coach_failsafe_answer_is_labelled(ws, monkeypatch):
    from operator_ai.agents import coach
    monkeypatch.setattr(coach, "_run_gated", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    monkeypatch.setattr(coach, "_run", lambda *a, **k: {"answer": "rules-only text", "mode": "rules"})
    out = coach.run("How do I price my offer?")
    assert out["cost_credits"] == 0 and out["ai"] is False and fallback.LABEL in out["answer"]


def test_chat_turn_box_is_voided_by_a_nested_coach_fallback(ws):
    b0 = bal()
    with usage.one_charge("AI chat", cap=usage.chat_cap()) as turn:
        usage.record("tokens", 20_000)
        with usage.one_charge("coach") as inner:   # nested: the chat turn counts
            assert inner is None
            fallback.mark({"answer": "x"})
    assert turn["credits"] == 0 and bal() == pytest.approx(b0)


@pytest.mark.parametrize("action", ["webinar_build", "funnel_build"])
def test_fixed_price_build_from_the_template_is_not_charged(ws, action):
    b0 = bal()
    with usage.billed(action, detail="TEST build"):
        fallback.void_charge()   # what webinarrun.build / vslfunnel.build do when the AI wrote nothing
    assert bal() == pytest.approx(b0)
    with usage.billed(action, detail="TEST build"):   # control: an AI-written build is charged its price
        pass
    assert bal() < b0


def test_builders_void_when_ai_wrote_nothing():
    for p in ("operator_ai/webinarrun.py", "operator_ai/vslfunnel.py"):
        src = open(p, encoding="utf-8").read()
        assert "if not j:" in src and "_fb.void_charge()" in src, p


AGENT_FALLBACKS = ["webinar_ops", "accountability", "ads_ops", "fulfilment", "onboarding", "reviewer", "sales"]


@pytest.mark.parametrize("name", AGENT_FALLBACKS)
def test_every_agent_fallback_is_labelled_and_free(ws, name):
    """Parametrised over the agents with an LLMError fallback: a run whose model step fell back and none succeeded is ai:false,
    labelled and 0 credits, and the tokens of the failed attempt are not debited."""
    b0 = bal()
    with usage.one_charge(f"agent {name}", cap=1e12):
        r = Run(name, f"TEST {name}", {"x": 1})
        usage.record("tokens", 25_000)
        def boom(): raise llm.LLMError("AI unavailable")
        with pytest.raises(llm.LLMError): r.tool("llm.pack", {}, boom)
        out = r.finish({"answer": "template"})
    assert out["ai"] is False and out["cost_credits"] == 0 and out["fallback_label"] == fallback.LABEL
    assert bal() == pytest.approx(b0)


def test_agent_with_a_successful_model_step_is_not_marked(ws):
    r = Run("sales", "TEST sales", {})
    r.llm_used.append("brief")
    def boom(): raise llm.LLMError("second call failed")
    with pytest.raises(llm.LLMError): r.tool("llm.extra", {}, boom)
    out = r.finish({"answer": "mixed"})
    assert "fallback" not in out


def test_agent_launch_counts_one_box_but_not_for_the_coach():
    import inspect
    from operator_ai import runtime
    src = inspect.getsource(runtime.launch)
    assert 'mod.startswith("operator_ai.agents.") and name != "coach"' in src


def test_member_view_and_ui_show_the_label():
    from operator_ai import app as A
    out = A.member_run_view({"agent": "coach", "output": {"answer": "x", "ai": False, "fallback": True, "fallback_label": fallback.LABEL, "cost_credits": 0}})["output"]
    assert out["fallback"] is True and out["cost_credits"] == 0
    assert "Built-in version (no AI used, no credits)" in open("web/src/components/agent.tsx", encoding="utf-8").read()
    assert "Built-in version (no AI used, no credits)" in open("web/src/views/Coach.tsx", encoding="utf-8").read()
