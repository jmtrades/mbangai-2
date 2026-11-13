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


def test_workspace_owner_sees_honest_render_state(app, net):
    c, _ = owner(app)
    for p in ("/api/mbang/higgsfield/panel", "/api/mbang/render/panel"):
        r = c.get(p); assert r.status_code == 403, (p, r.text)
        assert "in-house" in r.text and "keys_present" not in r.text and "platform_spent" not in r.text   # never the platform's keys or spend
        assert "iggsfield" not in r.text and "HIGGSFIELD" not in r.text                         # master I-4: no vendor names


def test_whitelabel_rules():
    from operator_ai import whitelabel as W
    t = W.text("Higgsfield's render failed; set HIGGSFIELD_API_KEY. Sent via SendGrid with OpenAI and ElevenLabs on LiveKit. job hf1731000000123")
    for bad in ("iggsfield", "HIGGSFIELD", "SendGrid", "OpenAI", "ElevenLabs", "LiveKit", "hf17"): assert bad not in t, (bad, t)
    assert t.startswith("The professional renderer") and "ad-1731000000123" in t and "a server setting" in t
    j = W.json_text('{"higgsfield_job": "hf1731000000123", "msg": "gpt_image_2 via OpenAI"}')
    assert '"higgsfield_job"' in j and "ad-1731000000123" in j and "OpenAI" not in j and "gpt_image" not in j   # keys untouched, values scrubbed
    assert W.legacy_id("ad-1731000000123") == "hf1731000000123" and W.legacy_id("ad-1731000000123.png") == "hf1731000000123.png"
    assert W.legacy_id("x1") == "x1" and W.text("plain words") == "plain words"


def test_ugc_refusal_has_no_footage_page():
    from operator_ai import creative_jobs
    assert "Footage page" not in creative_jobs.NOT_OFFERED.get("ugc", str(creative_jobs.NOT_OFFERED))
