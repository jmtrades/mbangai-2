"""PR 71. Isolated buyer HTTP responses, real planner and funnel assembly."""
import asyncio
import json
import re
import secrets

import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request
from starlette.responses import StreamingResponse

from operator_ai import agent, buyer, mbang, member_surface
from tests.audit596_kit import model_off, turn


BAD = "Programme SOP [E1][S2][X3][SCORE] [method] Claude ffmpeg same SOP"
LEAK = re.compile(r"(?i)\bsops?\b|programmes?|\[(?:[esx]\d+|score|method)\]|Claude|ffmpeg|bottleneck lesson")
ADS = {"ads": {"clicks": 50, "impressions": 4000, "spend": 100}}


@pytest.fixture(scope="module")
def workspace():
    from operator_ai.app import app
    from operator_ai import owner_signup_alert
    with pytest.MonkeyPatch.context() as patch, TestClient(app) as c:
        patch.setattr(owner_signup_alert, "notify", lambda *args, **kwargs: None)
        invite = buyer.new_invite("DEMO diagnostic", 7, "DEMO")
        response = c.post("/api/signup", json={
            "invite": invite, "business": "DEMO Studio", "display": "DEMO Owner",
            "username": "buyer-demo-eval-v13-" + secrets.token_hex(4),
            "password": secrets.token_urlsafe(24), "accept_terms": True,
        })
        assert response.status_code == 200
        assert c.get("/api/me").json()["user"]["role"] == "owner"
        yield c


def test_buyer_diagnostics(workspace):
    result = workspace.post("/api/diagnostic", json=ADS)
    demo = workspace.get("/api/diagnostic/demo")
    for response in (result, demo):
        assert response.status_code == 200
        assert not LEAK.search(response.text)
        assert not re.search(r'(?i)sops/|course/transcripts|line 49|quote|cite', response.text)
    data = result.json()
    assert "2%" in data["bottleneck"]["benchmark"]["context"]
    ctr = next(row for row in data["stages"] if row["key"] == "ctr")
    assert (ctr["numerator"], ctr["denominator"]) == (50, 4000)
    assert ctr["rate_pct"] == round(100 * 50 / 4000, 1)
    assert data["bottleneck"]["benchmark"] == ctr["benchmark"]
    assert demo.json()["demo"] is False


def test_buyer_profile_preserves_typed_values(workspace):
    values = {"offer": "DEMO Claude workshops", "niche": "DEMO SOP audits"}
    result = workspace.put("/api/profile", json={"data": values})
    assert result.status_code == 200
    onboard = workspace.get("/api/tenant/onboard")
    assert onboard.status_code == 200
    assert onboard.json()["answers"]["offer"] == values["offer"]
    for response in (result, workspace.get("/api/profile")):
        assert response.status_code == 200
        assert all(response.json()["data"][key] == value for key, value in values.items())


def test_operator_retains_diagnostic_evidence():
    from operator_ai.app import app
    with TestClient(app) as c:
        assert c.post("/api/auth/demo", json={"role": "owner"}).status_code == 200
        response = c.post("/api/diagnostic", json=ADS)
        assert response.status_code == 200
        evidence = response.json()["bottleneck"]["benchmark"]["cite"]
        assert evidence and evidence[0]["quote"] and evidence[0]["file"]


def test_buyer_studio(workspace):
    response = workspace.get("/api/studio")
    assert response.status_code == 200
    rules = [rule for domain in response.json()["domains"] for rule in domain["rules"]]
    assert any("weakest stage" in rule for rule in rules)
    assert not LEAK.search(str(rules))


@pytest.mark.parametrize("path", ["diagnostic", "studio", "voice/agent", "sales", "webinar", "goals", "clients", "reviewer"])
def test_member_json(path, monkeypatch):
    monkeypatch.setattr(member_surface, "_member", lambda: True)
    monkeypatch.setattr(member_surface, "own_values", set)
    keep = {"download": "https://demo.invalid/Grok", "folder": "/demo/GHL",
            "id": "Claude", "file_id": "SOP", "channel": "GHL", "key": "Claude",
            "photo_url": "https://demo.invalid/Claude", "asset_path": "/demo/SOP",
            "name": "DEMO Claude", "business_name": "DEMO Programme",
            "turn": {"role": "user", "text": BAD + " Grok"}}
    keep["profile"] = {"offer": {"user": "DEMO coaching programme"}}
    payload = {"context": BAD, "rules": [BAD, "Check replies (bottleneck lesson)"],
               "reading": BAD, "text": BAD, "future_field": [{"description_of_work": BAD}], "keep": keep}

    async def reply(_):
        return StreamingResponse(iter([json.dumps(payload).encode()]), media_type="application/json")

    req = Request({"type": "http", "method": "GET", "path": "/api/" + path, "headers": []})
    body = json.loads(asyncio.run(member_surface.middleware(req, reply)).body)
    assert body.pop("keep") == keep
    assert not LEAK.search(str(body))
    assert "Check replies" in body["rules"][1]


def test_buyer_autopilot_hides_internal_rule_identifiers(workspace):
    rules = workspace.get("/api/autopilot/rules")
    assert rules.status_code == 200
    assert "ap.j." not in rules.text
    assert "wording" in rules.text


@pytest.mark.parametrize("q", [
    "Write a 1-paragraph pitch for my coaching offer plus a 3-bullet recap",
    "Write a 1-paragraph pitch plus a 3-bullet recap.",
    "Draft a pitch for my offer and a recap of the benefits",
    "Write a short client update with a 3-bullet recap of our wins.",
    "Give me an example report template for a discovery call",
    "Write a recap of the benefits of joining my DEMO workshop for busy founders who are new to the topic and have little time",
])
def test_recap_copy(q, monkeypatch):
    model_off(monkeypatch)
    plan, _ = agent.plan(q, None, {"username": "demo-eval-writer", "role": "owner"})
    assert "report" not in mbang.route_rules(q)[0]
    assert "client report" not in str(plan).lower() and "report_now" not in str(plan)
    assert plan["calls"] and all(c["tool"] == "coach" or c.get("skill") == "copy" for c in plan["calls"])


@pytest.mark.parametrize("q", ["Give me my weekly report", "Write this week's client report", "Give me a recap of last week"])
def test_real_reports(q, monkeypatch):
    model_off(monkeypatch)
    plan, _ = agent.plan(q, None, {"username": "demo-eval-writer", "role": "owner"})
    assert any(c["tool"] == "report_now" or c.get("skill") == "report" for c in plan["calls"])


def test_buyer_recap_stays_in_chat(workspace, monkeypatch):
    model_off(monkeypatch)
    for q in ("Write a 1-paragraph pitch plus a 3-bullet recap.",
              "Write a short client update with a 3-bullet recap of our wins."):
        _, message = turn(workspace, q)
        assert message["meta"]["status"] == "done"
        assert "client report" not in message["text"].lower()
        assert not message["meta"].get("deliverables")
        assert "report_now" not in str(message["meta"].get("tools"))


def test_page_evidence_on_retry(monkeypatch):
    from operator_ai.funnel_engine import blueprint, generate
    intake = {"demo": True, "brand": "DEMO workshop", "offer": "DEMO ceramics"}
    bp = blueprint.build({}, intake=intake, tenant_id="demo-eval-funnel")
    bp["pages"] = [{"role": "register", "sections": [{"type": "challenge_close", "variant": 0}]}]
    calls = []

    def writer(role, secs, facts, blueprint, voice="", *, evidence):
        calls.append(evidence)
        return {0: {}}

    monkeypatch.setattr(generate, "_llm_page", writer)
    assert generate.build(bp, intake)["pages"]["register"]
    assert len(calls) == 2 and calls[0] is calls[1] and calls[0][0] is intake
