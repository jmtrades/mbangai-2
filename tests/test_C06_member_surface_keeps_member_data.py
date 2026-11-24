"""CORRECTIONS 3a6585c7 C-06 / 1181be36 R-1 (NEW-43, regression from L-07): member_surface rewrote the member's OWN data.

On live, /api/me showed "QA Live Test (the AI service Bot)" for a member who typed "QA Live Test (Grok Bot)": the L-07 backstop ran its
provider/course-name rules over every string, user-entered fields included. A lead "Sam Haynes" became "Sam the course", and a member who
loaded and re-saved their profile wrote the rewritten text back.

The member's own values round-trip byte for byte (display name, workspace/business name, business profile, leads, CSV exports), and the
server's own text is still scrubbed. CONTROLLED: TestClient, no network, no AI."""
import json

import pytest
from fastapi.testclient import TestClient

PW = "surface-c06-password-1"
DISPLAY = "Grok Haynes MOCK Ltd"
BUSINESS = "Haynes Fitness"
LEAD = "Sam Haynes"


@pytest.fixture(scope="module")
def member():
    from operator_ai import buyer
    from operator_ai.app import app
    boot = TestClient(app); boot.__enter__()
    buyer._RL.clear(); code = buyer.new_invite("c06", 7, "test")
    c = TestClient(app, raise_server_exceptions=False); c.__enter__()
    r = c.post("/api/signup", json={"invite": code, "business": BUSINESS, "display": DISPLAY, "username": "qa-c06",
                                    "password": PW, "accept_terms": True})
    assert r.status_code == 200, r.text
    return {"app": app, "c": c, "tid": r.json()["tenant"]["id"]}


def test_C06_me_keeps_display_and_workspace_name(member):
    me = member["c"].get("/api/me").json()
    assert me["user"]["display"] == DISPLAY, me["user"]
    assert me["tenant"]["name"] == BUSINESS, me["tenant"]


def test_C06_profile_round_trips(member):
    c = member["c"]
    r = c.put("/api/profile", json={"data": {"business_name": BUSINESS, "offer": "Grok-proof coaching by Haynes", "niche": "MOCK trials"}})
    assert r.status_code == 200, r.text
    d = c.get("/api/profile").json()["data"]
    assert d["business_name"] == BUSINESS and d["offer"] == "Grok-proof coaching by Haynes" and d["niche"] == "MOCK trials", d
    # load and re-save: nothing is rewritten on the way back
    assert c.put("/api/profile", json={"data": d}).status_code == 200
    assert c.get("/api/profile").json()["data"]["business_name"] == BUSINESS


def test_C06_lead_round_trips(member):
    c = member["c"]
    r = c.post("/api/leads", json={"name": LEAD, "email": "sam.haynes@example.test", "company": "Haynes Gym"})
    assert r.status_code == 200, r.text
    assert r.json()["lead"]["name"] == LEAD
    body = c.get("/api/leads").text
    assert LEAD in body and "Sam the course" not in body


def test_C06_csv_exports_are_not_rewritten():
    """CSV bodies are the member's own data: the middleware never touches them."""
    import asyncio
    from starlette.requests import Request
    from starlette.responses import Response
    from operator_ai import member_surface as ms
    csv = f"name,email\n{LEAD},sam.haynes@example.test\n{DISPLAY},x@example.test\n".encode()
    req = Request({"type": "http", "method": "GET", "path": "/api/x/leads.csv", "headers": [], "query_string": b""})

    async def nxt(_):
        return Response(csv, media_type="text/csv")
    old = ms._member; ms._member = lambda: True
    try:
        r = asyncio.run(ms.middleware(req, nxt))
    finally:
        ms._member = old
    assert r.body == csv


def test_C06_member_values_protected_inside_server_text():
    """A server string that quotes a member's own value keeps it; the rest of the string is still scrubbed."""
    from operator_ai import member_surface as ms
    out = ms.clean({"display": DISPLAY, "name": LEAD,
                    "message": f"Draft for {LEAD}: built with Grok (MOCK Instagram delivery only)"}, protect=[LEAD, DISPLAY])
    assert out["display"] == DISPLAY and out["name"] == LEAD
    assert LEAD in out["message"] and "Grok" not in out["message"] and "MOCK" not in out["message"], out


def test_C06_system_strings_still_scrubbed():
    from operator_ai import member_surface as ms
    out = ms.clean({"note": "MOCK Instagram delivery only", "hint": "owner switch live_web_read_enabled is OFF", "why": "xAI credits are used up",
                    "flag": "OPERATOR_VIKTOR_WIPE", "llm_concurrency": 4})
    s = json.dumps(out)
    for bad in ("MOCK", "live_web_read_enabled", "xAI", "OPERATOR_", "llm_concurrency"):
        assert bad not in s, (bad, s)
