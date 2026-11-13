"""Fix prompt v2 + launch I-12: a member workspace never hits a raw 403 or 405 on an advertised area, the command centre API agrees with
the screen, rates are 0-100%, the greeting never says TEST, a missing kit is an honest page, and the Meta POST honours access=write."""
from fastapi.testclient import TestClient
from operator_ai import app as A, office
from tests.exec_fakes import net  # noqa: F401
from tests.test_api_exec import app, owner  # noqa: F401


def test_member_integrations_plan_fulfillment_are_honest(app, net):
    c, _ = owner(app)
    for p in ("/api/integrations", "/api/plan", "/api/fulfillment"):
        r = c.get(p); assert r.status_code == 200, (p, r.status_code, r.text[:200])
        assert "Not available in your workspace" not in r.text


def test_member_command_api_matches_the_screen(app, net):
    c, _ = owner(app)
    r = c.get("/api/command"); assert r.status_code == 200 and "kpis" in r.json()           # the same data #/command renders
    k = r.json()["kpis"]; assert 0 <= k["show_rate"] <= 1
    assert all(s["risk"] > 0 for s in r.json()["students_top_risk"])                        # no "risk 30, no check-ins yet" for a new owner


def test_footage_upload_and_voice_post_are_not_405(app, net):
    c, _ = owner(app)
    r = c.post("/api/mbang/footage/upload", content=b"x"); assert r.status_code == 200 and r.json()["charged"] == 0 and "isn't available yet" in r.json()["message"]
    r = c.post("/api/mbang/agent/voice", json={}); assert r.status_code == 200 and "mic" in r.json()["how"]


def test_rate_is_capped():
    assert A._rate(11, 1) == 1.0 and A._rate(0, 0) == 0.0 and A._rate(1, 2) == 0.5 and A._rate(None, None) == 0.0


def test_greeting_never_says_test():
    assert office.given_name({"display": "TEST"}) == "there" and office.given_name({"display": "Sam Jones"}) == "Sam"
    assert office.given_name({"username": "stress12b-fitness"}) == "there"


def test_missing_kit_is_an_honest_page(app):
    r = TestClient(app).get("/p/k000000000000/")
    assert r.status_code == 404 and "isn't available" in r.text and "noindex" in r.headers.get("x-robots-tag", "")


def test_meta_post_honours_access_write(app, net, monkeypatch):
    from operator_ai import meta_ads
    seen = {}
    monkeypatch.setattr(meta_ads, "oauth_start", lambda uri, by, write=False: seen.setdefault("write", write) or "https://example.invalid/oauth")
    c, _ = owner(app)
    r = c.post("/api/oauth/meta/start", json={"access": "write"})
    assert r.status_code == 200, r.text
    assert seen["write"] is True and r.json()["access"] == "write"


def test_workspace_owner_sees_honest_higgsfield_state(app, net):
    c, _ = owner(app)
    r = c.get("/api/mbang/higgsfield/panel"); assert r.status_code == 200, r.text
    j = r.json(); assert j["configured"] is False and "in-house" in j["message"] and "HIGGSFIELD_API_KEY" in j["setup_for_platform_owner"]
    assert "keys_present" not in j and "platform_spent" not in j                           # never the platform's keys or spend
