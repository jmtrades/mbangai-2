"""Launch pass: setup wizard stays off Billing/Credits, CRM copy has no provider names,
coach 'make ads' goes to the ads builder, and a web-task quote equals the hold."""
from pathlib import Path

import pytest

from operator_ai import ads_intent, agent, chat_quote, credits, tenancy
from operator_ai.agents import coach
from operator_ai.agentpc import web_agent as WA
from tests.test_api_exec import app, owner  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web" / "src"


def _src(*parts):
    return (WEB.joinpath(*parts)).read_text(encoding="utf-8")


def test_onboard_gate_is_home_only_and_remembers_dismissal():
    w = _src("components", "Welcome.tsx")
    assert "HOME_HASH" in w and "BILLING_OR_CREDITS" in w
    # only the home screens, never #/crm or #/billing (the earlier looser pattern matched every #/… route)
    assert r"/^#\/?$|^#\/(agent|start|home)(?:[/?]|$)/" in w
    assert "localStorage.setItem" in w and 'sessionStorage.setItem(LATER_KEY' in w
    assert "showWelcome" in w and "money" in w
    assert "BILLING_OR_CREDITS.test(h)" in w
    assert 'new Event("open-setup-wizard")' in w and "WIZARD_HASH" in w and 'addEventListener("hashchange", onHash)' in w
    assert "reopen ? 0 :" in w
    assert "if (reopen) { onClose(); return; }" in w
    assert 'api<OnboardState>("/api/tenant/onboard")' in w and "tries++ < 4" in w   # retry a just-paid first read
    assert "s?.needed && !hide && home && !money" in w


def test_member_crm_copy_has_no_provider_names():
    app = _src("App.tsx")
    assert 'label: "CRM"' in app and "CRM (GoHighLevel)" not in app
    for rel in (
        ("views", "Crm.tsx"),
        ("components", "AgentPlus.tsx"),
        ("components", "VslFunnelCard.tsx"),
        ("views", "Settings.tsx"),
    ):
        src = _src(*rel)
        assert "GoHighLevel" not in src, rel
        assert "HubSpot" not in src and "Salesforce" not in src, rel


def test_ads_intent_detects_build_asks_not_how_tos():
    assert ads_intent.wants("Make ads for my main offer. I want a finished ad set with images.")
    assert ads_intent.wants("make me ads")
    assert ads_intent.wants("Create ad creative for my webinar")
    assert ads_intent.wants("build me an ad set with images")
    assert not ads_intent.wants("How do I make ads that convert?")
    assert not ads_intent.wants("What is a good hook?")
    assert not ads_intent.wants("review my ads from last week")
    assert not ads_intent.wants("make me ads and run them")
    assert not ads_intent.wants("make me ads based on what's working in my niche")


def test_agent_plan_routes_make_ads_to_the_ads_builder():
    text = "Make ads for my main offer. I want a finished ad set with images."
    out = agent.plan(text, None, {"username": "m", "role": "student"})
    plan, kind = out if isinstance(out, tuple) else (out, None)
    assert plan["action"] == "tools"
    assert any(c.get("tool") == "build" and c.get("skill") == "ads" for c in plan["calls"])
    assert kind == "fast"


def test_coach_make_ads_does_not_fall_through_to_a_how_to(monkeypatch):
    launched = []

    def fake_launch(fn, *a, **k):
        launched.append((fn, a, k))
        return "run-ads-1"

    monkeypatch.setattr("operator_ai.runtime.launch", fake_launch)
    out = coach._ads_from_chat("Make ads for my main offer. I want a finished ad set with images.", "m")
    assert out and out.get("skill") == "ads" and out.get("run_id") == "run-ads-1"
    assert "how-to" in (out.get("answer") or "").lower() or "Deliverables" in (out.get("answer") or "")
    assert launched
    assert coach._ads_from_chat("How do I make ads that convert?", "m") is None


def test_research_task_without_a_url_is_seeded(monkeypatch):
    said = []

    class T:
        raw_text = ""
        def step(self, *a, **k): pass
        def say(self, t, **k): said.append(t)

    hits = [{"title": "Coach One", "url": "https://coach-one.example/about", "snippet": "UK business coach"}]
    monkeypatch.setattr(WA, "seed_research", lambda text: ("https://coach-one.example/about", hits, "find 5 UK business coaches websites"))
    monkeypatch.setattr(WA, "submit", lambda *a, **k: ("queued", 1))
    monkeypatch.setattr(WA.BS.MANAGER, "current", lambda *a: None)
    out = WA.t_web_task(T(), "s1", {"request": "use my browser to find 5 UK business coaches websites"}, {"username": "m"})
    assert out["status"] == "queued"
    # a form-without-a-site still asks for the address
    said.clear()
    out = WA.t_web_task(T(), "s1", {"request": "fill in my form please"}, {"username": "m"})
    assert out["status"] == "need_url" and "Which website" in said[0]


def test_google_search_gotos_are_rewritten_to_bing():
    url = WA._rewrite_search_url("https://www.google.com/search?q=uk+business+coaches", "uk business coaches")
    assert url.startswith("https://www.bing.com/search?q=")
    assert "google." not in url


def test_composer_quote_equals_the_web_task_hold(app):
    _c, tid = owner(app)
    text = "use my browser to find 5 UK business coaches websites"
    with tenancy.use(tid):
        assert credits._charged() and WA.wants(text)
        q = chat_quote.quote(text)
        price = WA.task_price()
        mins = WA.billable_minutes()
        assert q.get("web_task") and q["credits_max"] == pytest.approx(price) and price > 0
        assert q["credits_max"] == pytest.approx(float(credits.cost("browser_minute", mins)))
        run = WA._meter(text)
        try:
            assert run.held_minutes == mins
            assert float(credits.cost("browser_minute", run.held_minutes)) == pytest.approx(q["credits_max"])
        finally:
            run.void("test quote vs hold")


def test_home_hash_does_not_match_crm_or_billing():
    import re
    home = re.compile(r"^#/?$|^#/(agent|start|home)(?:[/?]|$)")
    money = re.compile(r"^#/(billing|credits)(?:[/?]|$)")
    for h in ("#", "#/", "#/agent", "#/agent?x", "#/start", "#/home"):
        assert home.search(h), h
    for h in ("#/crm", "#/billing", "#/credits", "#/settings", "#/connections", "#/deliverables"):
        assert not home.search(h), h
    assert money.search("#/billing") and money.search("#/credits") and not money.search("#/crm")
