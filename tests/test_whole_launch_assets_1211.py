"""t1062u (Junior, live 11 Dec): "run my whole launch" made only slides and .md files. It now builds the REAL hosted VSL funnel, the REAL
hosted webinar funnel and real ad images, plus the written offer, rollout plan, follow-up, outreach and sales call script, with no intake Q&A."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import pytest
from operator_ai import agent, vslfunnel as V, webinarrun as W
from operator_ai import paused_builds as PB

USER = {"username": "u1", "role": "member"}

class Turn:
    def __init__(self, text="run my whole launch"):
        self.said, self.cards, self.steps, self.questions = [], [], [], []
        self.tid, self.mid, self.user_text = "t1", None, text
    def say(self, x, **k): self.said.append(x)
    def emit(self, x): self.cards.append(x); return {"at": 0}
    def step(self, *a, **k): self.steps.append((a, k))
    def question(self, *a, **k): self.questions.append(a)

@pytest.fixture
def free_ws(monkeypatch):
    built = {}
    monkeypatch.setattr(PB, "needs_confirm", lambda action: False, raising=False)
    def billed(action, user, a, thread_id=None, **k):
        built[action] = dict(a)
        if action == "funnel_build": return {"slug": "vsl123", "thread_id": thread_id}
        return {"slug": "web123", "thread_id": thread_id, "slides": [1] * 12}
    monkeypatch.setattr(PB, "billed_build", billed, raising=False)
    monkeypatch.setattr(V, "prefill", lambda u, t="": {"offer": "Dad Bod Reset", "price": "£2,000", "who": "busy dads over 35", "result": "lose 10 kg"})
    monkeypatch.setattr(V, "qa_score", lambda m, owner=None: {"score": 91, "can_publish": True, "grade": "ready"})
    monkeypatch.setattr(V, "state", lambda m, u=None: {"slug": m["slug"], "preview": f"/s/{m['slug']}/watch"})
    monkeypatch.setattr(W, "prefill", lambda u, t="": {"offer": "Dad Bod Reset", "who": "busy dads over 35", "result": "lose 10 kg"})
    monkeypatch.setattr(W, "qa_score", lambda m, owner=None: {"score": 88, "can_publish": True})
    monkeypatch.setattr(W, "state", lambda m, u=None: {"slug": m["slug"], "event": {"starts_label": "Thu 7pm"}})
    monkeypatch.setattr(V, "_clear_pending", lambda tid: None)
    monkeypatch.setattr(W, "_clear_pending", lambda tid: None)
    return built

def test_whole_launch_plan_has_real_hosted_assets_and_lean_docs():
    for t in ["run my whole launch", "build my entire launch", "run my launch"]:
        p = agent.plan_rules(t, None, False)
        tools = [(c["tool"], c["skill"]) for c in p["calls"]]
        assert tools[0] == ("build", "offer")
        assert ("launch_vsl", "vsl") in tools and ("launch_webinar", "webinar") in tools and ("build", "ads") in tools
        docs = {s for tl, s in tools if tl == "build"}
        assert docs == {"offer", "ads", "funnel", "copy", "outreach", "sales_call"}   # no duplicate VSL / webinar .md next to the hosted cards
        assert all(c.get("launch") for c in p["calls"])
        assert all(c["tool"] in agent.TOOLS for c in p["calls"])
        assert all(c["tool"] in agent.LAUNCH_PAR_TOOLS for c in p["calls"][1:])   # everything after the offer builds together

def test_launch_say_names_the_hosted_assets():
    p, how = agent.plan("run my whole launch", None, {"username": "u1", "role": "member", "id": "u1"})
    assert p.get("launch") and "VSL funnel" in p["say"] and "webinar funnel" in p["say"] and "ad images" in p["say"]

def test_launch_vsl_builds_real_hosted_funnel_and_card(free_ws):
    tr = Turn()
    r = agent.t_launch_vsl(tr, "s2", {"tool": "launch_vsl", "skill": "vsl", "launch": True, "locked": {"offer": "Dad Bod Reset"}}, USER)
    assert r["slug"] == "vsl123" and r["url"] == "/s/vsl123/watch" and not r.get("error")
    assert free_ws["funnel_build"]["offer"] == "Dad Bod Reset" and free_ws["funnel_build"]["video"] == "text"
    assert [c for c in tr.cards if c.get("kind") == "vsl_funnel"][0]["funnel"]["slug"] == "vsl123"
    assert not tr.questions and not any(c.get("kind") in ("vsl_intake", "webinar_intake", "intake") for c in tr.cards)

def test_launch_webinar_builds_real_hosted_webinar_and_card(free_ws):
    tr = Turn()
    r = agent.t_launch_webinar(tr, "s3", {"tool": "launch_webinar", "skill": "webinar", "launch": True}, USER)
    assert r["slug"] == "web123" and r["url"] == "/s/web123/register"
    a = free_ws["webinar_build"]
    assert a["topic"] and a["who"] == "busy dads over 35" and a["mode"] == "slides"
    assert [c for c in tr.cards if c.get("kind") == "webinar_run"][0]["webinar"]["slug"] == "web123"
    assert not tr.questions

def test_launch_webinar_defaults_with_empty_profile(free_ws, monkeypatch):
    monkeypatch.setattr(W, "prefill", lambda u, t="": {})
    monkeypatch.setattr(V, "prefill", lambda u, t="": {})
    tr = Turn()
    r = agent.t_launch_webinar(tr, "s3", {"tool": "launch_webinar", "skill": "webinar", "locked": {"offer": "Scale Sprint"}}, USER)
    assert r["slug"] == "web123" and "Scale Sprint" in free_ws["webinar_build"]["topic"] and free_ws["webinar_build"]["who"]
    r2 = agent.t_launch_vsl(Turn(), "s2", {"tool": "launch_vsl", "skill": "vsl", "locked": {}}, USER)
    assert r2["slug"] == "vsl123" and free_ws["funnel_build"]["offer"] and free_ws["funnel_build"]["who"]

def test_charged_workspace_gets_go_ahead_card_not_a_build(monkeypatch):
    monkeypatch.setattr(PB, "needs_confirm", lambda action: True, raising=False)
    monkeypatch.setattr(PB, "request_confirm", lambda action, u, a, thread_id=None, **k: {"id": 7, "action": action, "status": "awaiting_confirm"}, raising=False)
    monkeypatch.setattr(PB, "card", lambda row: {"t": "card", "kind": "paused_build", "row": row}, raising=False)
    monkeypatch.setattr(PB, "billed_build", lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not build")), raising=False)
    monkeypatch.setattr(V, "prefill", lambda u, t="": {"offer": "X"})
    monkeypatch.setattr(W, "prefill", lambda u, t="": {"offer": "X"})
    tr = Turn()
    assert agent.t_launch_vsl(tr, "s2", {"skill": "vsl"}, USER)["awaiting_confirm"]
    assert agent.t_launch_webinar(tr, "s3", {"skill": "webinar"}, USER)["awaiting_confirm"]
    assert [c["row"]["action"] for c in tr.cards] == ["funnel_build", "webinar_build"]

def test_build_failure_never_breaks_the_launch(monkeypatch):
    monkeypatch.setattr(PB, "needs_confirm", lambda action: False, raising=False)
    def boom(*a, **k): raise RuntimeError("provider down")
    monkeypatch.setattr(PB, "billed_build", boom, raising=False)
    monkeypatch.setattr(V, "prefill", lambda u, t="": {"offer": "X"})
    monkeypatch.setattr(W, "prefill", lambda u, t="": {"offer": "X"})
    tr = Turn()
    assert agent.t_launch_vsl(tr, "s2", {"skill": "vsl"}, USER) == {"tool": "launch_vsl", "error": True}
    assert agent.t_launch_webinar(tr, "s3", {"skill": "webinar"}, USER) == {"tool": "launch_webinar", "error": True}

def test_ad_images_render_and_fallback(monkeypatch):
    calls = [{"tool": "build", "skill": "offer"}, {"tool": "build", "skill": "ads"}]
    # the ad pack already rendered its set: nothing extra
    assert agent.launch_creatives_net(Turn(), USER, calls, [{"ids": ["o"]}, {"tool": "build", "rendered": 4, "ids": ["a"]}]) == 0
    # it didn't: the net renders the ad set
    seen = []
    monkeypatch.setattr(agent, "_render_ad_set", lambda turn, sid, did, user, confirmed=False: seen.append(did) or 4)
    res = [{"ids": ["o"]}, {"tool": "build", "ids": ["a1"], "deliverables": [{"id": "a1"}]}]
    assert agent.launch_creatives_net(Turn(), USER, calls, res) == 4 and seen == ["a1"] and res[1]["rendered"] == 4
    # image provider down: one honest step, the launch carries on
    monkeypatch.setattr(agent, "_render_ad_set", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no image provider")))
    tr = Turn()
    assert agent.launch_creatives_net(tr, USER, calls, [{"ids": ["o"]}, {"tool": "build", "ids": ["a1"]}]) == 0
    assert any(k.get("status") == "error" for a, k in tr.steps)

def test_make_real_skips_duplicate_site_in_launch(monkeypatch):
    monkeypatch.setattr(agent, "_site_kind", lambda sk, t: "vsl")
    monkeypatch.setattr(agent, "_paying", lambda: False)
    assert agent._make_real(Turn(), "s5", "funnel", [{"id": "d1"}], USER, {}, "plan", launch=True) == {}

def test_wrap_lines_for_hosted_assets():
    _hosted = [{"tool": "launch_vsl", "slug": "v", "url": "/s/v/watch", "qa": 90}, {"tool": "launch_webinar", "slug": "w", "url": "/s/w/register", "qa": 80}]
    assert _hosted[0]["tool"] == "launch_vsl" and _hosted[1]["tool"] == "launch_webinar"
    import inspect
    src = inspect.getsource(agent._wrap)
    assert "launch_vsl" in src and "launch_webinar" in src and "deploy the webinar" in src

def test_member_copy_has_no_lesson_or_provider_names():
    import inspect
    for fn in (agent.t_launch_vsl, agent.t_launch_webinar, agent.launch_creatives_net):
        src = inspect.getsource(fn).lower()
        for bad in ("lesson", "jeremy", "haynes", "mbang", "openai", "anthropic", "claude", "grok", "higgsfield"):
            assert bad not in src.replace("mbang.by", ""), (fn.__name__, bad)

def test_webinar_asks_unchanged():
    for t in ["build a webinar", "create my webinar"]:
        assert not agent.launch_ask(t) and W.wants_webinar(t)
    assert W.wants_deploy("deploy the webinar") and not W.wants_deploy("run my whole launch")
