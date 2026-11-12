"""Phase 4: onboarding is remembered per member, across sign-out and sign-in on a new device, and never leaks to another member.
(Builds personalised per member from that profile: tests/test_webinarrun_personal.py and tests/test_personalise_unique.py.)"""
from fastapi.testclient import TestClient
from tests.test_ux1_onboard import env, _member, A, PW  # noqa: F401


def test_onboarding_remembered_after_signing_back_in_and_isolated(env):
    a = _member(env, "Pat Phase", "pat@phase4.example")
    for step, data in A.items():
        assert a.post("/api/tenant/onboard", json={"step": step, "data": data}).status_code == 200
    assert a.post("/api/tenant/onboard", json={"step": "done"}).json()["done"]
    a.post("/api/auth/logout")

    fresh = TestClient(env["app"]); fresh.__enter__()                 # a new device: no cookie, sign in again
    assert fresh.post("/api/auth/login", json={"username": "pat@phase4.example", "password": PW}).status_code == 200
    s = fresh.get("/api/tenant/onboard").json()
    assert s["done"] and not s["needed"] and s["answers"]["business_name"] == "Northside Physio"
    assert fresh.get("/api/profile").json()["data"]["offer"].startswith("6-week")

    b = _member(env, "Bo Other", "bo@phase4.example")                 # another member: their own blank onboarding
    sb = b.get("/api/tenant/onboard").json()
    assert sb["needed"] and not sb["done"] and sb["answers"]["business_name"] != "Northside Physio"
    assert "Northside" not in str(b.get("/api/profile").json())
