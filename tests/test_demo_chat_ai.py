"""Launch v2 (12 Nov): the chat on the pitch DEMO database ("Owner (DEMO)") gets the DEMO AI pass on the owner's budget, carried to every
worker thread of the turn; and a coaching question that names a webinar/VSL is coached, never hijacked into a build intake. Offline."""
import contextvars, threading
import pytest
from operator_ai import agent, db, llm, webinarrun, vslfunnel
from tests.test_agent import turn, kinds
from tests.test_parity_v3 import client, _no_ai

COACHING = ["My webinar show-up rate is 22%. How do I get it above 40%?", "How do I run a webinar?", "Why is my webinar attendance so low?",
            "Just coach me on webinars", "What should my webinar title be?"]
BUILDS = ["Build my webinar", "Run a webinar for me", "Plan a webinar for my dog training offer", "Can you run my webinar next Thursday?",
          "I want a webinar", "My show-up rate is 22%, build me a webinar that fixes it"]

def test_coaching_questions_are_not_webinar_or_vsl_builds():
    for q in COACHING: assert not webinarrun.wants_webinar(q), q
    for q in BUILDS: assert webinarrun.wants_webinar(q), q
    assert not vslfunnel.wants_funnel("How do I get more people to watch my VSL?")
    assert vslfunnel.wants_funnel("Build my VSL funnel") and vslfunnel.wants_funnel("Can you build my VSL funnel?")

def test_rules_fallback_coaches_a_question_that_names_a_skill():
    client("owner")
    with db.use(db.DB):
        for q in ("My webinar show-up rate is 22%. How do I get it above 40%?", "Just coach me: what does the programme teach about fixing a low show-up rate?"):
            assert agent.plan_rules(q, 0, True)["calls"][0]["tool"] == "coach", q
        assert agent.plan_rules("Build my webinar", 0, True)["calls"][0] == {"tool": "build", "skill": "webinar", "request": "Build my webinar"}
        assert agent.plan_rules("Find my bottleneck", 0, True)["calls"][0]["skill"] == "optimise"

def test_show_up_question_in_chat_is_coached_not_the_webinar_intake(monkeypatch):
    calls = _no_ai(monkeypatch); o = client("owner")
    tid, m = turn(o, "My webinar show-up rate is 22%. How do I get it above 40%?")
    k = kinds(m)
    assert "card:webinar_intake" not in k and not any(e["t"] == "deliverable" for e in m["meta"]["events"]), k
    assert m["text"].strip() and not calls

def test_demo_pass_reaches_worker_threads_and_never_loops(monkeypatch):
    from operator_ai import demo_ai, config
    monkeypatch.setattr(demo_ai, "on", lambda: True); monkeypatch.setattr(config, "DISABLE_LLM", False)
    calls = _no_ai(monkeypatch)
    seen = {}
    def child(): seen["proxied"] = llm._proxied(); seen["available"] = llm.available()
    with llm.demo_pass(5.0):
        th = threading.Thread(target=contextvars.copy_context().run, args=(child,)); th.start(); th.join()
        assert seen == {"proxied": True, "available": True}
        # the real call runs in a fresh context (not proxied again): with no budget on the real test DB it is refused, it does not recurse
        with pytest.raises(llm.LLMError) as e: llm.chat("s", "u", max_tokens=5)
        assert "disabled" in str(e.value).lower() or "budget" in str(e.value).lower()
    assert not llm._proxied() and not calls
    plain = {}
    th = threading.Thread(target=lambda: plain.setdefault("p", llm._proxied())); th.start(); th.join()
    assert plain["p"] is False

def test_chat_turn_takes_the_demo_pass_only_on_the_demo_db(monkeypatch):
    from operator_ai import demo_ai
    monkeypatch.setattr(demo_ai, "on", lambda: True)
    client("owner")
    with db.use(db.DEMO_DB): assert agent._demo_ai_pass() is db.is_demo_db()
    with db.use(db.DB):
        if not db.is_demo_db(): assert agent._demo_ai_pass() is False
    monkeypatch.setattr(demo_ai, "on", lambda: False)
    with db.use(db.DEMO_DB): assert agent._demo_ai_pass() is False


# ---- 12 Nov 14:00 live report: DEMO chat still rules-only in 1.5s. Cause: the spend ledger refuses every paid call until the xAI key
# has answered since the last failure, and that key check only ran from the status line, which never probes when the request's own
# database has budget 0 (the DEMO database) - so after each deploy nothing ever verified the key. Now the first real call runs it.
import httpx
from operator_ai import config, settings
from tests import _spend_fixture as SF

ANS = {"answer": "Fix the reminder sequence first [S1].", "covered": "yes", "parts": [], "citations": ["S1"]}

def _fake_xai(monkeypatch):
    calls = []
    def post(url, json=None, **k):
        calls.append((json or {}).get("max_tokens"))
        content = __import__("json").dumps(ANS) if (json or {}).get("response_format") else "OK"
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}], "usage": {"prompt_tokens": 10, "completion_tokens": 10, "total_tokens": 20}},
                              request=httpx.Request("POST", url))
    monkeypatch.setattr(llm.httpx, "post", post)
    return calls

def test_first_real_call_verifies_the_key_itself(tmp_path, monkeypatch):
    client("owner")
    SF.setup(tmp_path, monkeypatch); SF.llm_reachable(monkeypatch); monkeypatch.setitem(llm._sup, "at", 0.0)
    from operator_ai import ai_ledger
    assert not ai_ledger.supplier()["verified"]
    calls = _fake_xai(monkeypatch)
    out, _ = llm.chat("s", "u", max_tokens=50)
    assert out == "OK" and calls == [1, 50] and ai_ledger.supplier()["verified"]   # 1-token key check, then the real call
    llm.chat("s", "u", max_tokens=50); assert calls == [1, 50, 50]                # verified: no second check

def test_failed_key_check_is_throttled_and_the_call_is_refused_not_sent(tmp_path, monkeypatch):
    client("owner")
    SF.setup(tmp_path, monkeypatch); SF.llm_reachable(monkeypatch); monkeypatch.setitem(llm._sup, "at", 0.0)
    calls = []
    monkeypatch.setattr(llm.httpx, "post", lambda url, json=None, **k: calls.append(1) or httpx.Response(401, json={"error": "bad key"}, request=httpx.Request("POST", url)))
    for _ in range(3):
        with pytest.raises(llm.LLMError): llm.chat("s", "u", max_tokens=50)
    assert len(calls) == 1   # one key check; the real calls were refused before any I/O, and the re-check waits SUPPLIER_RECHECK seconds

def test_demo_database_coach_answers_with_ai_on_the_owner_budget(tmp_path, monkeypatch):
    client("owner")
    SF.setup(tmp_path, monkeypatch); SF.llm_reachable(monkeypatch); monkeypatch.setitem(llm._sup, "at", 0.0)
    monkeypatch.setattr(llm, "budget_zero", lambda: int(settings.get("ai_token_budget", 0) or 0) <= 0)   # the real per-database gate
    monkeypatch.setenv("OPERATOR_VOICE_DEMO_AI", "force")
    with db.use(db.DB): settings.put("ai_token_budget", 500000, by="test")
    demo = tmp_path / "demo.db"; monkeypatch.setattr(db, "DEMO_DB", demo)
    with db.use(demo):
        db.init(); settings._init()
        assert db.is_demo_db() and settings.get("ai_token_budget") is None and llm.budget_zero() and agent._demo_ai_pass()   # None counts as 0
    calls = _fake_xai(monkeypatch)
    from operator_ai.agents import coach
    box = {}
    def go():
        with db.use(demo), llm.demo_pass(30):
            box["r"] = coach.run("Coach me: my webinar show-up rate is 22%. What should I fix first?", no_budget=llm.budget_zero())
    th = threading.Thread(target=contextvars.copy_context().run, args=(go,)); th.start(); th.join()
    assert calls and calls[0] == 1, calls
    assert "Pulled straight from the lessons" not in str(box["r"].get("answer")) and "DEMO workspace" in box["r"].get("budget_note", "")
