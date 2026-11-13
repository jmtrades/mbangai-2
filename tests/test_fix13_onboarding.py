"""Fix prompt 13 Nov, P1 onboarding: one story. The guided onboarding asks for caps ONCE (step "autonomy", was a 400 "Unknown step") and
saves them through the existing autonomy writer; a member who skips keeps the safe defaults, explained in words; Get started counts
what is already saved, so it never says "0 of 5" while the business answers are there. Nothing is sent anywhere."""
from tests.exec_fakes import net  # noqa: F401
from tests.test_api_exec import app, owner  # noqa: F401

BIZ = {"business_name": "Northstar TEST", "offer": "Product leadership coaching for senior engineers", "price": "2400"}


def test_onboard_answers_make_get_started_not_zero(app, net):
    c, _ = owner(app)
    assert c.post("/api/tenant/onboard", json={"step": "business", "data": BIZ}).status_code == 200
    assert c.post("/api/tenant/onboard", json={"step": "audience", "data": {"avatar": "Senior engineers moving into product leadership"}}).status_code == 200
    s = c.get("/api/tenant/setup").json()
    done = [x["key"] for x in s["steps"] if x["done"]]
    assert "business" in done and len(done) >= 1                                    # never "0 of 5" with the business facts saved
    assert s["business"]["name"] == "Northstar TEST" and "engineers" in s["business"]["offer"]
    assert c.get("/api/tenant/onboard").json()["answers"]["business_name"] == "Northstar TEST"
    assert net.calls == []


def test_autonomy_step_saves_caps_once_via_the_autonomy_writer(app, net):
    c, _ = owner(app)
    a = c.get("/api/mbang/autonomy").json()
    assert a["defaults"] and a["approval_required"] and not a["standing"] and "safe defaults" in a["note"]   # not a silent 0/0
    st = c.get("/api/tenant/onboard").json()
    step = next(x for x in st["steps"] if x["id"] == "autonomy")
    assert {f["id"] for f in step["fields"]} == {"ad_cap_month", "credits_cap", "approval"}
    assert [o["value"] for o in next(f for f in step["fields"] if f["id"] == "approval")["options"]] == ["ask", "standing"]
    r = c.post("/api/tenant/onboard", json={"step": "autonomy", "data": {"ad_cap_month": "150", "credits_cap": "40", "approval": "ask"}})
    assert r.status_code == 200, r.text
    assert next(x for x in r.json()["steps"] if x["id"] == "autonomy")["done"]
    a = c.get("/api/mbang/autonomy").json()
    assert a["ad_cap_month"] == 150 and a["credits_cap"] == 40 and a["approval_required"] and not a["standing"] and not a["defaults"]
    assert r.json()["answers"]["ad_cap_month"] == "150" and r.json()["answers"]["approval"] == "ask"   # shown back, not asked again
    assert c.post("/api/tenant/onboard", json={"step": "autonomy", "data": {"ad_cap_month": "-5"}}).status_code == 400
    assert c.post("/api/tenant/onboard", json={"step": "autonomy", "data": {"approval": "yolo"}}).status_code == 400
    assert c.post("/api/tenant/onboard", json={"step": "nope", "data": {}}).status_code == 400
    assert net.calls == []


def test_skipping_keeps_safe_defaults(app, net):
    c, _ = owner(app)
    assert c.post("/api/tenant/onboard", json={"step": "skip"}).status_code == 200
    a = c.get("/api/mbang/autonomy").json()
    assert a["defaults"] and a["approval_required"] and a["ad_cap_month"] == 0 and a["credits_cap"] == 0 and "nothing is sent or spent" in a["note"]
