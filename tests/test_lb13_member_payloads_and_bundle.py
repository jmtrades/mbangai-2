"""LB-13 (launch prompt B-07): a member never sees an internal label or a provider/model name, in any API payload or JS bundle string.

The prompt's list: "mock", "mock_delivered", "delivered_mock", "uncollected", "OPERATOR_", "live_web_read_enabled", "AI budget", "Grok",
"xAI", provider/model names; the payloads named: /api/credits, /api/config, /api/crm/ghl, /api/outreach, /api/office/workspace-data,
/api/settings (member views). test_next_da246_lb13_member_crawl covers the creative/kit/deliverable side with a shorter list; this one
crawls the named routes with the full list, and scans the built web bundle when one is present (the web CI job builds it; check.mjs
runs the same scan there).
CONTROLLED: a real member workspace made through the invite + signup routes, no network, no AI."""
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
BANNED = re.compile(r"(?<![-\w])mock(?![-\w])|mock_delivered|delivered_mock|\buncollected\b|OPERATOR_|live_web_read_enabled|\bAI budget\b"
                    r"|\bGrok\b|\bxAI\b|\bOpenAI\b|\bAnthropic\b|\bClaude\b|\bgpt-\d|\bgrok-\d|\bclaude-\w|\bGemini\b|\bElevenLabs\b|\bHiggsfield\b",
                    re.I)
ROUTES = ("/api/credits", "/api/config", "/api/crm/ghl", "/api/outreach", "/api/office/workspace-data", "/api/settings",
          "/api/me", "/api/billing/summary", "/api/connections", "/api/credits/history")


@pytest.fixture(scope="module")
def member():
    from operator_ai.app import app
    from operator_ai import auth, buyer, db
    boot = TestClient(app); boot.__enter__()
    with db.use(db.DB): auth.create_user("owner-lb13b", "owner", "Owner", pw="owner-lb13b-pw-1", demo=False)
    owner = TestClient(app); owner.__enter__()
    assert owner.post("/api/auth/login", json={"username": "owner-lb13b", "password": "owner-lb13b-pw-1"}).status_code == 200
    code = owner.post("/api/buyers/community", json={"max_uses": 5, "days": 7}).json()["code"]
    buyer._RL.clear(); mem = TestClient(app); mem.__enter__()
    r = mem.post("/api/signup", json={"invite": code, "business": "Northside Fitness Coaching", "display": "lb13b", "username": "lb13b-member",
                                      "password": "lb13b-member-pw-1", "accept_terms": True})
    assert r.status_code == 200, r.text
    return mem


def test_lb13_named_member_payloads_are_clean(member):
    got = {}
    for path in ROUTES:
        r = member.get(path)
        got[path] = r.status_code
        if r.status_code >= 500: pytest.fail(f"{path} -> {r.status_code}")
        m = BANNED.search(r.text)
        assert not m, (path, m.group(0), r.text[max(0, m.start() - 140):m.end() + 140])
    assert sum(1 for c in got.values() if c == 200) >= 5, got   # the crawl really read member payloads, not a wall of 403s


def test_lb13_backstop_rewrites_the_full_list():
    from operator_ai import member_surface as ms
    for raw in ["Rules-only (needs AI budget).", "Answered by Claude", "model: gpt-4o-mini", "grok-4 is busy", "OpenAI quota hit",
                "status delivered_mock", "mode mock", "uncollected 3: balance empty", "OPERATOR_GROK_WEB is off",
                "owner switch live_web_read_enabled is OFF", "Gemini 2.5 Flash", "Anthropic API error"]:
        out = ms.text(raw)
        assert not BANNED.search(out), (raw, out)


def test_lb13_built_bundle_is_clean():
    dist = ROOT / "web" / "dist" / "assets"
    if not dist.is_dir(): pytest.skip("no web build here (the web CI job runs the same scan in check.mjs)")
    bad = []
    for f in dist.glob("*.js"):
        t = f.read_text(encoding="utf-8", errors="replace")
        for m in BANNED.finditer(t): bad.append((f.name, t[max(0, m.start() - 60):m.end() + 60]))
    assert not bad, bad[:10]


def test_lb13_check_mjs_runs_the_bundle_scan():
    s = (ROOT / "web" / "scripts" / "check.mjs").read_text(encoding="utf-8")
    assert "LB-13" in s and "live_web_read_enabled" in s and "AI budget" in s
