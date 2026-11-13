"""Fix prompt 13 Nov, P0 member areas: a paying workspace owner can add a lead and draft a follow-up (nothing is sent), and the
area paths they reach for answer with real data or one honest note, never a raw 403 "Not available in your workspace".
Test addresses are @example.invalid only; the fake network must see no call at all."""
from fastapi.testclient import TestClient
from tests.exec_fakes import net  # noqa: F401
from tests.test_api_exec import app, owner  # noqa: F401


def test_member_creates_a_lead_and_a_followup_draft_and_nothing_is_sent(app, net):
    c, tid = owner(app)
    r = c.post("/api/leads", json={"name": "Test Lead", "email": "lead@example.invalid", "source": "TEST"})
    assert r.status_code == 200, r.text
    lead = r.json()["lead"]; assert r.json()["sent"] == 0 and lead["status"] == "new"
    assert any(x["id"] == lead["id"] for x in c.get("/api/leads").json()["rows"])
    d = c.post("/api/inbox/draft", json={"lead_id": lead["id"], "subject": "Quick follow-up", "body": "Hi, thanks for your interest. Want the free class link?"})
    assert d.status_code == 200, d.text
    j = d.json(); assert j["sent"] is False and j["draft"]["status"] in ("pending", "blocked_guardrail") and j["draft"]["recipient"] == "lead@example.invalid"
    assert any(x["id"] == j["draft"]["id"] for x in c.get("/api/inbox/drafts").json()["drafts"])
    assert net.calls == []                                                                        # no provider call: a draft only


def test_do_not_contact_is_honoured(app, net):
    c, _ = owner(app)
    lead = c.post("/api/leads", json={"name": "No Contact", "email": "dnc@example.invalid", "do_not_contact": True}).json()["lead"]
    assert lead["status"] == "do_not_contact"
    r = c.post("/api/inbox/draft", json={"lead_id": lead["id"], "body": "Hello"})
    assert r.status_code == 409 and "do not contact" in r.json()["detail"]
    assert c.post("/api/leads", json={"email": "not-an-email"}).status_code == 400
    assert net.calls == []


def test_area_paths_never_raw_403(app, net):
    c, _ = owner(app)
    for p in ("/api/billing", "/api/channels", "/api/connectors", "/api/reporting", "/api/reports", "/api/command", "/api/command-centre",
              "/api/booking", "/api/growth/followup"):
        r = c.get(p)
        assert r.status_code == 200, (p, r.status_code, r.text[:200])
        assert "Not available in your workspace" not in r.text
    assert c.get("/api/reporting").json()["available"] is False and c.get("/api/reporting").json()["message"]
    r = c.post("/api/growth/followup", json={"to": "someone@example.invalid", "subject": "Hi", "body": "A short follow-up."})
    assert r.status_code == 200 and r.json()["sent"] is False
    o = c.get("/api/owner/brief"); assert o.status_code == 403 and "platform owner" in o.json()["detail"]   # owner console stays closed
    assert c.post("/api/auth/sessions/revoke-others").status_code == 200                               # the sidebar button works
    assert net.calls == []
