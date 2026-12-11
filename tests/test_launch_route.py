"""Live fix 11 Dec 2026 (Junior t1057u / t1052u): 'run my whole launch' runs the WHOLE launch (not only the webinar), 'build a webinar'
still goes to the webinar builder, and 'deploy / publish the webinar' runs the real publish and answers with the live link + Leads note."""
import inspect
import sys
import types

import pytest

import operator_ai
from operator_ai import launch_route as LR


@pytest.mark.parametrize("ask", ["run my whole launch", "Run my entire launch", "build my whole launch", "do my full launch",
                                 "run my launch", "launch everything", "we are live, run my whole launch now", "run the complete launch for my offer"])
def test_whole_launch_is_the_full_multi_asset_launch(ask):
    assert LR.is_full_launch(ask)
    p = LR.launch_plan(ask)
    assert p["action"] == "tools" and p["launch"] is True
    skills = [c["skill"] for c in p["calls"]]
    assert skills[0] == "offer"   # the offer locks the names first
    assert {"offer", "funnel", "webinar", "ads", "outreach", "sales_call"} <= set(skills)
    assert skills != ["webinar"] and len(skills) >= 6
    assert all(c["tool"] == "build" and c["request"] == ask and c.get("answered") for c in p["calls"])   # never stops after one question
    assert LR.publish_kind(ask) is None


@pytest.mark.parametrize("ask", ["build a webinar", "create my webinar", "build me a webinar for busy dads", "run a webinar", "make my webinar",
                                 "how do I run my whole launch?", "review my launch plan"])
def test_webinar_only_and_questions_are_not_the_whole_launch(ask):
    assert not LR.is_full_launch(ask)
    assert LR.publish_kind(ask) is None


@pytest.mark.parametrize("ask,kind", [("deploy the webinar", "webinar"), ("publish the webinar", "webinar"), ("make the webinar live", "webinar"),
                                      ("Publish my webinar now", "webinar"), ("deploy my funnel", "funnel"), ("push the funnel live", "funnel")])
def test_publish_asks(ask, kind):
    assert LR.publish_kind(ask) == kind
    assert not LR.is_full_launch(ask)


def test_rollout_plan_has_days_and_no_sends():
    t = LR.rollout_plan()
    assert "Day 1" in t and "Day 2" in t and "approval" in t
    assert "$" not in t and "£" not in t


class _Turn:
    def __init__(self): self.events, self.text, self.steps = [], "", []
    def emit(self, ev): self.events.append(ev)
    def say(self, x, **kw): self.text += x
    def step(self, sid, **kw): self.steps.append((sid, kw))


def _fake_webinarrun(published=False, fail=None):
    calls = []
    m = {"slug": "acme-webinar", "thread_id": 7, "published": {"url": "https://mbangai.com/s/acme-webinar/register"} if published else None}
    st = {"live_url": "https://mbangai.com/s/acme-webinar/register", "slug": "acme-webinar"}
    def request_publish(slug, u):
        calls.append((slug, u["username"]))
        if fail: raise Exception(fail)
        return st
    mod = types.SimpleNamespace(_latest=lambda user, tid=None: m, request_publish=request_publish, state=lambda m, u=None: st, load=lambda slug: m)
    return mod, calls


def _install(monkeypatch, name, mod):
    monkeypatch.setitem(sys.modules, f"operator_ai.{name}", mod)
    monkeypatch.setattr(operator_ai, name, mod, raising=False)


def test_deploy_the_webinar_runs_the_real_publish_and_returns_the_live_link(monkeypatch):
    mod, calls = _fake_webinarrun()
    _install(monkeypatch, "webinarrun", mod)
    for ask in ("deploy the webinar", "publish the webinar"):
        t = _Turn()
        assert LR.publish_turn(t, 7, {"username": "junior", "role": "owner"}, ask) is True
        assert calls[-1] == ("acme-webinar", "junior")   # the same QA-gated publish the card's Publish live button calls
        assert "https://mbangai.com/s/acme-webinar/register" in t.text
        assert "Registrations save straight to your Leads automatically" in t.text
        assert "/api/mbang/webinarrun/acme-webinar/page.html" in t.text   # connected HTML download
        assert any(e.get("kind") == "webinar_run" for e in t.events)


def test_blocked_publish_says_the_exact_fix(monkeypatch):
    mod, calls = _fake_webinarrun(fail="Not ready to go live yet: add your business name. Fix the items in the card first.")
    _install(monkeypatch, "webinarrun", mod)
    t = _Turn()
    assert LR.publish_turn(t, 7, {"username": "junior", "role": "owner"}, "deploy the webinar")
    assert calls and "add your business name" in t.text and "Publish live" in t.text and "is live" not in t.text


def test_deploy_my_funnel_publishes_the_vsl_funnel(monkeypatch):
    calls = []
    m = {"slug": "acme-vsl", "published": None}; st = {"live_url": "https://mbangai.com/s/acme-vsl/watch"}
    mod = types.SimpleNamespace(_latest_vslf=lambda user, tid=None: m, request_publish=lambda slug, u: calls.append(slug) or st,
                                state=lambda m, u=None: st, load=lambda slug: m)
    _install(monkeypatch, "vslfunnel", mod)
    t = _Turn()
    assert LR.publish_turn(t, 3, {"username": "junior", "role": "owner"}, "deploy my funnel")
    assert calls == ["acme-vsl"] and "https://mbangai.com/s/acme-vsl/watch" in t.text and "Leads" in t.text and "download.zip" in t.text


def test_agent_decides_launch_and_publish_before_the_webinar_intake():
    agent = pytest.importorskip("operator_ai.agent")
    assert {"offer", "funnel", "webinar", "ads", "outreach", "sales_call"} <= set(agent.LAUNCH_SKILLS)
    assert agent._full_launch("run my whole launch") and not agent._full_launch("build a webinar")
    src = inspect.getsource(agent.run_turn)
    hook = src.index("_lrt.is_full_launch(text)")
    assert hook < src.index("webinarrun.chat_turn(") and hook < src.index("vslfunnel.chat_turn(") and src.index("_lrt.publish_kind(text)") < src.index("SEND_NOW.search(text)")
    assert "_execute(turn, tid, user, text, _lrt.launch_plan(text), \"launch\")" in src
