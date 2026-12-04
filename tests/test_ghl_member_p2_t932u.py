"""OAB-57 P2 (t932u): member GoHighLevel client on the existing OAuth wiring (oauth_connect leadconnector -> ghl card -> ghl_full.api).
Mocked transport only: no network, no credentials."""
import datetime as dt

import pytest

from operator_ai import ghl_member as G
from tests.test_api_exec import app  # noqa: F401


class Fake:
    def __init__(self): self.calls = []

    def __call__(self, method, path, body=None, params=None):
        self.calls.append((method, path, body, params))
        if path == "/contacts/search":
            return {"contacts": [{"id": "c1", "firstName": "Ann", "email": "ann@example.com", "tags": ["webinar"]}], "total": 1}
        if path == "/opportunities/pipelines":
            return {"pipelines": [{"id": "p1", "name": "Sales", "stages": [{"id": "s1", "name": "New"}, {"id": "s2", "name": "Booked"}]}]}
        if path == "/opportunities/search":
            return {"opportunities": [{"id": "o1", "name": "Ann deal", "pipelineId": "p1", "pipelineStageId": "s1", "status": "open", "contactId": "c1"}]}
        if path == "/calendars/":
            return {"calendars": [{"id": "cal1", "name": "Strategy calls"}]}
        if path.endswith("/free-slots"):
            return {"2026-12-07": {"slots": ["2026-12-07T10:00:00+00:00"]}, "traceId": "x"}
        if path == "/calendars/events":
            return {"events": [{"id": "e1", "contactId": "c1", "appointmentStatus": "noshow", "startTime": "2026-12-07T10:00:00Z"}]}
        if path == "/workflows/":
            return {"workflows": [{"id": "w1", "name": "No-show follow-up", "status": "published"}]}
        return {}


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setenv(G.FLAG, "1")


def test_off_by_default(monkeypatch):
    monkeypatch.delenv(G.FLAG, raising=False)
    f = Fake()
    with pytest.raises(G.Disabled): G.GHLMember(transport=f).contacts()
    with pytest.raises(G.Disabled): G.GHLMember(transport=f).propose_write("tag", {}, {"username": "x"})
    assert f.calls == []


def test_reads_contacts_pipelines_opportunities(on):
    f = Fake(); g = G.GHLMember(transport=f, conn={"location_id": "LOCSANDBOX"})
    assert g.contacts("ann")[0]["email"] == "ann@example.com"
    assert f.calls[-1][2]["locationId"] == "LOCSANDBOX" and f.calls[-1][2]["query"] == "ann"
    p = g.pipelines(); assert p[0]["stages"][1]["name"] == "Booked"
    o = g.opportunities("p1"); assert o[0]["stage_id"] == "s1" and f.calls[-1][3]["pipeline_id"] == "p1"


def test_reads_calendars_slots_appointments_workflows(on):
    f = Fake(); g = G.GHLMember(transport=f, conn={"location_id": "LOCSANDBOX"})
    assert g.calendars() == [{"id": "cal1", "name": "Strategy calls"}]
    fs = g.free_slots("cal1", now=dt.datetime(2026, 12, 5, tzinfo=dt.timezone.utc))
    assert fs == [{"day": "2026-12-07", "slots": ["2026-12-07T10:00:00+00:00"]}]   # traceId is not a day
    a = g.appointments("cal1", dt.datetime(2026, 12, 7, tzinfo=dt.timezone.utc), dt.datetime(2026, 12, 8, tzinfo=dt.timezone.utc))
    assert a[0]["status"] == "noshow"
    assert g.workflows()[0]["name"] == "No-show follow-up"


def test_writes_go_through_approval_hub_never_direct(on, monkeypatch):
    from operator_ai import exec_hub as hub
    seen = []
    monkeypatch.setattr(hub, "propose", lambda aid, op, payload, user, thread_id=None: seen.append((aid, op, payload)) or {"status": "awaiting"})
    f = Fake(); g = G.GHLMember(transport=f)
    r = g.propose_write("enroll_workflow", {"contact_ids": ["c1"], "workflow_id": "w1"}, {"username": "m"})
    assert r["status"] == "awaiting" and seen == [("ghl_full", "enroll", {"contact_ids": ["c1"], "workflow_id": "w1"})]
    assert f.calls == []
    with pytest.raises(ValueError): g.propose_write("send_sms", {}, {"username": "m"})


def test_default_transport_uses_ghl_full_guarded_path(on, monkeypatch):
    from operator_ai.areas import ghl_full
    seen = []
    monkeypatch.setattr(ghl_full, "api", lambda h, c, method, path, body=None, params=None: seen.append((method, path, c.get("location_id"))) or {"workflows": []})
    g = G.GHLMember(conn={"location_id": "LOCSANDBOX", "private_token": "x"})
    assert g.workflows() == [] and seen == [("GET", "/workflows/", "LOCSANDBOX")]


def test_status_reports_flag_and_redirect_without_secrets(monkeypatch):
    monkeypatch.delenv(G.FLAG, raising=False)
    s = G.status()
    assert s["enabled"] is False and s["redirect"] == "https://mbangai.com/oauth/crm/callback"
    assert not any("secret" in str(k).lower() and v not in (None, True, False) for k, v in s.items())
