"""Usage metering on every action (W6): tokens, tool calls, browser pages, media renders, sends and API changes are counted per
workspace and per user; limits are enforced with a plain 429; a workspace can't raise its own limits; owner sees every workspace."""
import pytest
from pathlib import Path
from fastapi.testclient import TestClient

PW = "usage-test-password-1"

@pytest.fixture(scope="module")
def env():
    from operator_ai import db, auth, buyer
    db.DEMO_DB = Path(db.DB).with_name("demo_usage.db")
    from operator_ai.app import app
    TestClient(app).__enter__()
    with db.use(db.DB): auth.create_user("owner-u", "owner", "Owner", pw="owner-usage-password-1", demo=False)
    o = TestClient(app, raise_server_exceptions=False); o.__enter__()
    assert o.post("/api/auth/login", json={"username": "owner-u", "password": "owner-usage-password-1"}).status_code == 200
    out = {"app": app, "owner": o}
    for k, biz, un in (("a", "Usage Alpha", "usage-alpha"), ("b", "Usage Beta", "usage-beta")):
        buyer._RL.clear(); code = buyer.new_invite("usage", 7, "test")
        c = TestClient(app, raise_server_exceptions=False); c.__enter__()
        r = c.post("/api/signup", json={"invite": code, "business": biz, "display": biz, "username": un, "password": PW, "accept_terms": True})
        assert r.status_code == 200, r.text
        out[k], out["t" + k] = c, r.json()["tenant"]["id"]
    return out

def test_record_is_per_workspace_and_user(env):
    from operator_ai import tenancy, usage, llm
    with tenancy.use(env["ta"]):
        h = usage.begin(); usage.set_user("usage-alpha")
        llm._add_usage({"prompt_tokens": 120, "completion_tokens": 30, "total_tokens": 150})
        usage.record("tool_call", 1, "kb_search"); usage.record("browser_page"); usage.record("media_render"); usage.record("send")
        usage.end(h[0])
        s = usage.summary(1)
    assert s["totals"]["tokens"] == 150 and s["totals"]["llm_call"] == 1
    for k in ("tool_call", "browser_page", "media_render", "send"): assert s["totals"][k] == 1
    assert s["by_user"]["usage-alpha"]["tokens"] == 150
    with tenancy.use(env["tb"]): assert usage.summary(1)["totals"].get("tokens", 0) == 0

def test_api_changes_counted_and_attributed(env):
    a = env["a"]
    before = a.get("/api/usage").json()["today"]["api_action"]
    r = a.post("/api/memories", json={"fact": "Usage test: prefers email"})
    assert r.status_code < 400, r.text
    s = a.get("/api/usage").json()
    assert s["today"]["api_action"] == before + 1
    assert "usage-alpha" in s["by_user"] and s["clock"] == "UTC"
    assert env["b"].get("/api/usage").json()["today"]["api_action"] == 0

def test_client_defaults_and_owner_unlimited(env):
    from operator_ai import tenancy, usage
    with tenancy.use(env["ta"]): assert usage.limits()["tool_call"] == usage.DEFAULT_CLIENT_LIMITS["tool_call"]
    assert usage.limits() == {}

def test_limit_enforced_with_plain_429(env):
    o, a, ta = env["owner"], env["a"], env["ta"]
    r = o.post(f"/api/owner/usage/limits/{ta}", json={"api_action": 0}); assert r.status_code == 200, r.text
    r = a.post("/api/memories", json={"fact": "should be refused"})
    assert r.status_code == 429 and "limit" in r.json()["detail"].lower()
    assert a.get("/api/usage").status_code == 200          # reads still work
    assert o.post(f"/api/owner/usage/limits/{ta}", json={"reset": True}).status_code == 200
    assert a.post("/api/memories", json={"fact": "allowed again"}).status_code < 400

def test_tool_and_browser_limits(env):
    from operator_ai import tenancy, usage, browse, settings
    with tenancy.use(env["tb"]):
        settings.put("usage_limits", {"tool_call": 0, "browser_page": 0}); usage._cache.clear()
        with pytest.raises(usage.UsageLimit): usage.record("tool_call", 1, enforce=True)
        orig, ochk = browse.enabled, browse.check; browse.enabled = lambda: True
        browse.check = lambda url: None   # the limit is under test, not the box's DNS (a sandbox resolver can answer 198.18.x)
        try:
            with pytest.raises(browse.BrowseError, match="limit"): browse.read("https://example.com", shots=False)
        finally: browse.enabled, browse.check = orig, ochk
        settings.put("usage_limits", {}); usage._cache.clear()

def test_token_limit_turns_ai_off_not_crash(env):
    from operator_ai import tenancy, usage, llm, settings
    with tenancy.use(env["tb"]):
        settings.put("usage_limits", {"tokens": 0}); usage._cache.clear()
        assert llm._meter_over() is True and llm._off() is True
        settings.put("usage_limits", {}); usage._cache.clear()
        assert llm._meter_over() is False

def test_workspace_cannot_raise_own_limits(env):
    a = env["a"]
    r = a.post("/api/settings", json={"usage_limits": {"api_action": 10**9}})
    assert r.status_code in (400, 403, 422) or "usage_limits" not in (r.json().get("saved") or r.json())
    assert a.post(f"/api/owner/usage/limits/{env['ta']}", json={"api_action": 10**9}).status_code in (401, 403, 404)
    assert a.get("/api/owner/usage").status_code in (401, 403, 404)
    from operator_ai import tenancy, usage
    with tenancy.use(env["ta"]): assert usage.limits()["api_action"] == usage.DEFAULT_CLIENT_LIMITS["api_action"]

def test_owner_sees_every_workspace_and_budgets_untouched(env):
    from operator_ai import settings
    before = settings.get("ai_token_budget", 0)
    r = env["owner"].get("/api/owner/usage"); assert r.status_code == 200, r.text
    ids = {w["tenant"] for w in r.json()["workspaces"]}
    assert {"owner", env["ta"], env["tb"]} <= ids
    assert settings.get("ai_token_budget", 0) == before
    assert env["owner"].post("/api/owner/usage/limits/owner", json={"bogus": 1}).status_code == 400
