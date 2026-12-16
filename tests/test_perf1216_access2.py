"""Perfection round (16 Dec 2026), section 6 security pass, second round: the routes the first pass did not open.

Each gap was confirmed in the code and is fixed in this change:
  1. /d/<domain>/<page> served a funnel without the gate /s/<slug> uses, so a draft, unpublished or archived funnel was public
     on its domain. It now goes through sites.draft_gate, the one place that decides who may see a hosted page.
  2. The approval queue list shows each role its own lane, but the by-number routes (revise, decide, cancel-send, retry-delivery)
     did not: a setter, closer or coach could read, rewrite, approve or reject a draft from another lane.
  3. Own domains: any role could attach, re-point, approve or remove a domain on another member's page.
  4. Any role could download another member's funnel as a zip, or raise a publish card for it, through its domain.
  5. Leads by number ignored the setter / closer routing the list applies.
CONTROLLED: TestClient, no network, no AI. All data is fictional and marked DEMO."""
import json
import time

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from operator_ai import api_custom_domains as ACD
from operator_ai import api_webapps as AW
from operator_ai import autofunnel, db, domain_routes as DR, domains, sites, tenancy
from operator_ai import domain_agent as da
from tests.exec_fakes import tenant
from tests.test_parity_v3 import client


# ------------------------------------------------------------------ 2. approval queue lanes
LANES = [  # agent, kind, who may act on it besides the owner
    ("sales", "reply", {"setter"}),
    ("sales", "follow-up-day3", {"setter"}),
    ("sales", "booking", {"closer"}),
    ("webinar_ops", "reminder", {"closer"}),
    ("accountability", "message", {"coach"}),
    ("onboarding", "welcome", {"coach"}),
    ("fulfilment", "update", {"coach"}),
    ("email", "message", set()),
]


@pytest.mark.parametrize("agent,kind,who", LANES)
def test_the_lane_rule_matches_the_list_filter(agent, kind, who):
    from operator_ai.app import queue_lane_ok
    row = {"agent": agent, "kind": kind}
    assert queue_lane_ok(row, "owner") is True
    for role in ("setter", "closer", "coach"):
        assert queue_lane_ok(row, role) is (role in who), (agent, kind, role)


def _draft(agent, kind):
    return db.enqueue(None, agent, kind, "email", "demo.person@example.com", "DEMO subject", "DEMO body, nothing is sent")


@pytest.mark.parametrize("role,agent,kind", [("setter", "accountability", "message"), ("closer", "sales", "reply"), ("coach", "sales", "booking")])
def test_a_draft_from_another_lane_cannot_be_reached_by_its_number(role, agent, kind):
    c = client(role)
    if c.get("/api/queue").status_code == 403: pytest.skip(f"{role} has no approval queue")
    qid = _draft(agent, kind)
    before = db.q("SELECT status, body FROM queue WHERE id=?", (qid,), one=True)      # the house rules may hold a draft; either way it must not move
    assert qid not in [r["id"] for r in c.get("/api/queue").json()]
    r = c.post(f"/api/queue/{qid}/decide", json={"decision": "approved", "body": "changed"})
    assert r.status_code == 403 and "not in your queue" in r.json()["detail"] and "DEMO body" not in r.text
    assert c.post(f"/api/queue/{qid}/decide", json={"decision": "rejected"}).status_code == 403
    assert c.post(f"/api/queue/{qid}/revise", json={"instruction": "shorter"}).status_code == 403
    assert c.post(f"/api/queue/{qid}/cancel-send").status_code == 403
    assert c.post(f"/api/queue/{qid}/retry-delivery").status_code == 403
    assert db.q("SELECT status, body FROM queue WHERE id=?", (qid,), one=True) == before and before["body"] == "DEMO body, nothing is sent"


@pytest.mark.parametrize("role,agent,kind", [("setter", "sales", "reply"), ("coach", "accountability", "message")])
def test_a_role_still_decides_a_draft_in_its_own_lane(role, agent, kind):
    c = client(role)
    if c.get("/api/queue").status_code == 403: pytest.skip(f"{role} has no approval queue")
    qid = _draft(agent, kind)
    assert qid in [r["id"] for r in c.get("/api/queue").json()]
    r = c.post(f"/api/queue/{qid}/decide", json={"decision": "rejected"})
    assert r.status_code == 200, r.text
    assert db.q("SELECT status FROM queue WHERE id=?", (qid,), one=True)["status"] == "rejected"


def test_the_owner_decides_any_lane_and_a_missing_number_is_still_not_found():
    c = client("owner")
    qid = _draft("accountability", "message")
    assert c.post(f"/api/queue/{qid}/decide", json={"decision": "rejected"}).status_code == 200
    assert c.post("/api/queue/99999999/cancel-send").status_code == 404


# ------------------------------------------------------------------ 5. lead routing
@pytest.mark.parametrize("status,setter,closer", [("new", True, False), ("qualified", True, False), ("routed:setter", True, False),
                                                  ("routed:closer", False, True), ("routed:closer:hot", False, True), ("suggested", True, True)])
def test_the_lead_rule_matches_the_list_filter(status, setter, closer):
    from operator_ai.app import lead_lane_ok
    assert lead_lane_ok({"status": status}, "setter") is setter and lead_lane_ok({"status": status}, "closer") is closer
    assert lead_lane_ok({"status": status}, "owner") is True and lead_lane_ok({"status": status}, "coach") is True


def _lead(status):
    return db.x("INSERT INTO leads(name,email,source,message,answers,score,tier,status,created,demo) VALUES(?,?,?,?,?,?,?,?,?,0)",
                ("DEMO Lead", "demo.lead@example.com", "added by hand", "DEMO", json.dumps({}), None, None, status, time.time()))


@pytest.mark.parametrize("role,status", [("closer", "new"), ("setter", "routed:closer")])
def test_a_lead_routed_elsewhere_cannot_be_reached_by_its_number(role, status):
    c = client(role)
    if c.get("/api/leads").status_code == 403: pytest.skip(f"{role} has no leads page")
    lid = _lead(status)
    assert c.patch(f"/api/leads/{lid}", json={"do_not_contact": True}).status_code == 404
    assert c.post(f"/api/leads/{lid}/qualify", json={"answers": {}}).status_code == 404
    assert c.post(f"/api/leads/{lid}/propose-time", json={"slots": []}).status_code == 404
    assert c.post(f"/api/leads/{lid}/outreach", json={}).status_code == 404
    assert c.post(f"/api/leads/{lid}/follow-up", json={}).status_code == 404
    assert db.q("SELECT status FROM leads WHERE id=?", (lid,), one=True)["status"] == status


def test_a_role_still_updates_a_lead_routed_to_it():
    c = client("setter")
    if c.get("/api/leads").status_code == 403: pytest.skip("setter has no leads page")
    lid = _lead("new")
    r = c.patch(f"/api/leads/{lid}", json={"do_not_contact": True})
    assert r.status_code == 200, r.text
    assert db.q("SELECT status FROM leads WHERE id=?", (lid,), one=True)["status"] == "do_not_contact"


def test_every_lead_route_that_takes_a_number_uses_the_routing_guard():
    from pathlib import Path
    from operator_ai import api_member_areas
    src = Path(api_member_areas.__file__).read_text(encoding="utf-8")
    import re
    by_number = re.findall(r"def (\w+)\(lid: int[^\n]*\):", src)
    guarded = re.findall(r"def (\w+)\(lid: int[^\n]*u=Depends\(_lead_user\)\):", src)
    assert len(by_number) - 1 == len(guarded) >= 7 and "_lead_user" in by_number      # every one but the guard itself


# ------------------------------------------------------------------ 1 + 4. a funnel on its domain
@pytest.fixture()
def funnel(monkeypatch):
    monkeypatch.setattr(sites.llm, "budget_zero", lambda: True)
    monkeypatch.setattr(domains, "price", lambda d: {"registration": 11.08, "renewal": 11.08, "currency": "USD"})
    t = tenant()
    with tenancy.use(t):
        res = autofunnel.run({"username": "boss", "role": "owner"}, "DEMO Bright Path", "coaching offer", "fitness coaches", checker=lambda d: "available")
    assert res["ok"]
    return t, res["domain"], res["slug"]


def test_an_unpublished_funnel_is_not_public_on_its_domain(funnel, monkeypatch):
    _t, d, _slug = funnel
    from operator_ai import app as A
    c = TestClient(A.app, follow_redirects=False)
    assert c.get(f"/d/{d}/watch").status_code == 200          # the suite's preview switch is on: the page itself works
    monkeypatch.delenv("OPERATOR_DRAFT_PREVIEW_OPEN", raising=False)
    assert c.get(f"/d/{d}/watch").status_code == 404
    assert c.get(f"/d/{d}/").status_code == 404
    assert c.post(f"/d/{d}/submit", data={"name": "DEMO", "email": "demo@example.com"}).status_code == 404


def test_the_domain_page_server_asks_the_one_gate(monkeypatch):
    seen = []
    m = {"pages": ["watch"], "copy": {}}
    monkeypatch.setattr(DR, "_site_for", lambda d: ({"slug": "s1", "domain": d}, m))
    def gate(meta, request): seen.append(meta); raise HTTPException(404, "not found")
    monkeypatch.setattr(sites, "draft_gate", gate)
    with pytest.raises(HTTPException) as e: DR._serve("demo.example", "watch", "/d/demo.example")
    assert e.value.status_code == 404 and seen == [m]


def test_only_the_builder_or_staff_reach_a_funnel_through_its_domain(funnel):
    t, d, _slug = funnel
    with tenancy.use(t):
        assert DR._mine(d, {"username": "boss", "role": "owner"})["domain"] == d
        assert DR._mine(d, {"username": "demo-coach", "role": "coach"})["domain"] == d
        for other in ({"username": "demo-student", "role": "student"}, {"username": "demo-setter", "role": "setter"}):
            with pytest.raises(HTTPException) as e: DR._mine(d, other)
            assert e.value.status_code == 404
    with pytest.raises(HTTPException): DR._mine(d, {"username": "boss", "role": "owner"})          # another workspace: as before


# ------------------------------------------------------------------ 3. own domains
PAGE = {"tenant": "tdemo", "username": "demo-builder", "title": "DEMO page"}


@pytest.fixture()
def own_domains(monkeypatch):
    monkeypatch.setattr(sites, "_tid", lambda: "tdemo")
    monkeypatch.setattr(sites, "_meta", lambda slug: dict(PAGE) if slug == "demo-page" else (_ for _ in ()).throw(KeyError(slug)))
    rows = {"demo-brand.example": {"domain": "demo-brand.example", "tenant": "tdemo", "slug": "demo-page", "state": "live"}}
    monkeypatch.setattr(ACD.CD, "get", lambda d: rows.get(str(d)))
    monkeypatch.setattr(ACD.CD, "limit", lambda: 3)
    calls = []
    for name in ("request", "approve", "request_remove", "retry"):
        monkeypatch.setattr(ACD.CD, name, lambda *a, _n=name, **k: calls.append(_n) or {"ok": True})
    return calls


def test_may_is_the_builder_the_owner_or_a_coach():
    assert ACD._may(PAGE, {"username": "demo-builder", "role": "student"})
    assert ACD._may(PAGE, {"username": "x", "role": "owner"}) and ACD._may(PAGE, {"username": "x", "role": "coach"})
    assert not ACD._may(PAGE, {"username": "demo-other", "role": "student"}) and not ACD._may(None, {"username": "demo-other", "role": "closer"})


def test_another_member_cannot_attach_approve_remove_or_retry_a_domain_on_my_page(own_domains):
    other = {"username": "demo-other", "role": "student"}
    with pytest.raises(HTTPException) as e: ACD.cd_request({"slug": "demo-page", "domain": "new-brand.example"}, other)
    assert e.value.status_code == 404
    for call in (lambda: ACD.cd_approve("demo-brand.example", {"hash": "h"}, other), lambda: ACD.cd_remove("demo-brand.example", other),
                 lambda: ACD.cd_retry("demo-brand.example", other)):
        with pytest.raises(HTTPException) as e: call()
        assert e.value.status_code == 404
    assert own_domains == []


def test_another_member_cannot_re_point_my_live_domain_to_their_own_page(own_domains, monkeypatch):
    theirs = {"tenant": "tdemo", "username": "demo-other", "title": "DEMO other page"}
    monkeypatch.setattr(sites, "_meta", lambda slug: dict(theirs) if slug == "their-page" else dict(PAGE))
    with pytest.raises(HTTPException) as e:
        ACD.cd_request({"slug": "their-page", "domain": "demo-brand.example"}, {"username": "demo-other", "role": "student"})
    assert e.value.status_code == 404 and own_domains == []


@pytest.mark.parametrize("user", [{"username": "demo-builder", "role": "student"}, {"username": "boss", "role": "owner"}, {"username": "c", "role": "coach"}])
def test_the_builder_and_staff_still_manage_the_domain(own_domains, user):
    assert ACD.cd_request({"slug": "demo-page", "domain": "new-brand.example"}, user) == {"ok": True}
    assert ACD.cd_approve("demo-brand.example", {"hash": "h"}, user) == {"ok": True}
    assert ACD.cd_remove("demo-brand.example", user) == {"ok": True} and ACD.cd_retry("demo-brand.example", user) == {"ok": True}
    assert own_domains == ["request", "approve", "request_remove", "retry"]


def test_an_app_domain_already_connected_is_changed_only_by_staff(monkeypatch):
    monkeypatch.setattr(AW, "_tid", lambda: "tdemo")
    monkeypatch.setattr(AW.D, "check_host", lambda h: str(h).lower())
    rows = {"app.demo-brand.example": {"host": "app.demo-brand.example", "tenant": "tdemo", "app": "demo-app", "state": "live"},
            "gone.demo-brand.example": {"host": "gone.demo-brand.example", "tenant": "tdemo", "app": "demo-app", "state": "removed"}}
    monkeypatch.setattr(AW.D, "get", lambda h: rows.get(h))
    student = {"username": "demo-other", "role": "student"}
    with pytest.raises(HTTPException) as e: AW._wa_domain_guard("app.demo-brand.example", student)
    assert e.value.status_code == 404
    AW._wa_domain_guard("app.demo-brand.example", {"username": "boss", "role": "owner"})
    AW._wa_domain_guard("app.demo-brand.example", {"username": "c", "role": "coach"})
    AW._wa_domain_guard("new.demo-brand.example", student)          # a new domain is theirs to connect
    AW._wa_domain_guard("gone.demo-brand.example", student)         # a removed one can be connected again
