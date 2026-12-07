"""Sweep t981u, security pass. Offline. Each test fails on the code before the sweep.
- The /t/<workspace> door keeps the owner's read-only "view as member" rules (no writes, ends on time) and the membership paywall,
  whichever way the session token is sent.
- A call-consent record and a drill belong to the people on that call: another rep gets 404.
- Follow-up systems (leads' contact details, and the address they are delivered to) are not open to students; only the owner sets the address.
- The session cookie is Secure on the hosted app even if the public URL setting is ever missing.
- Platform-only routes outside /api/owner/ refuse a paid member and every team role."""
import time

import pytest
from fastapi.testclient import TestClient

from operator_ai import auth, buyer, db, paywall, tenancy, view_as
from tests.test_api_exec import PW, app, owner  # noqa: F401
from tests.test_owner_route_matrix_20261204 import _team_member
from tests.test_paywall_t909u import _all_routes, _call, _fill, gate  # noqa: F401
from tests.test_whop_billing_20261203 import _pay, _post


def _token(tid, prefix):
    ten = tenancy.get(tid)
    with tenancy.use(ten):
        u = db.q("SELECT * FROM users WHERE role='owner' ORDER BY id LIMIT 1", one=True)
        return auth._session(u, prefix=prefix)


# ---------------------------------------------------------------- the /t/<workspace> door
def test_view_as_token_stays_read_only_on_the_tenant_door(app):  # noqa: F811
    _c, tid = owner(app)
    tok = _token(tid, f"T.{tid}.V{int(time.time()) + 600}.")
    assert view_as.is_view(tok)
    for how in ({"headers": {"x-tenant-session": tok}}, {"cookies": {f"opai_t_{tid}": tok}}):
        c = TestClient(app, raise_server_exceptions=False, **({"cookies": how["cookies"]} if "cookies" in how else {}))
        h = how.get("headers") or {}
        assert c.get(f"/t/{tid}/me", headers=h).status_code == 200                      # reading is allowed
        for m, p in (("POST", f"/t/{tid}/chain/process"), ("POST", f"/t/{tid}/leads/1/reply"), ("POST", f"/t/{tid}/queue/1/decide"),
                     ("POST", f"/t/{tid}/connections/calendly")):
            r = c.request(m, p, json={}, headers=h)
            assert r.status_code == 403 and "read-only" in r.json()["detail"], (m, p, r.status_code, r.text[:120])


def test_expired_view_as_token_is_signed_out_on_the_tenant_door(app):  # noqa: F811
    _c, tid = owner(app)
    tok = _token(tid, f"T.{tid}.V{int(time.time()) - 5}.")
    r = TestClient(app, raise_server_exceptions=False).get(f"/t/{tid}/me", headers={"x-tenant-session": tok})
    assert r.status_code == 401


def test_unpaid_member_is_refused_on_the_tenant_door(app, gate):  # noqa: F811
    boss, tid = owner(app)
    tok = _token(tid, f"T.{tid}.")
    c = TestClient(app, raise_server_exceptions=False)
    h = {"x-tenant-session": tok}
    for p in (f"/t/{tid}/me", f"/t/{tid}/leads", f"/t/{tid}/queue", f"/t/{tid}/report", f"/t/{tid}/connections"):
        r = c.get(p, headers=h)
        assert r.status_code == 402 and r.json()["detail"] == paywall.MSG, (p, r.status_code, r.text[:120])
    ev, _ = _pay(tid=tid)
    assert _post(TestClient(app), ev).json()["plan"] == "membership"
    paywall.invalidate()
    assert c.get(f"/t/{tid}/me", headers=h).status_code == 200                           # paid: the door opens


# ---------------------------------------------------------------- call consent and drills
def _staff(role, name):
    from operator_ai.app import app as A
    with db.use(db.DB):
        if not db.q("SELECT 1 FROM users WHERE username=?", (name,), one=True): auth.create_user(name, role, name, pw=PW, demo=False)
    auth._FAILS.clear()
    c = TestClient(A, raise_server_exceptions=False); c.__enter__()
    assert c.post("/api/auth/login", json={"username": name, "password": PW}).status_code == 200
    return c


PARTIES = [{"name": "Rep", "consented": True, "method": "verbal", "at": "2026-12-01 10:00"},
           {"name": "Prospect", "consented": True, "method": "verbal", "at": "2026-12-01 10:00"}]


def test_call_consent_and_drills_belong_to_the_people_on_the_call(app):  # noqa: F811
    from operator_ai import call_review
    a, b, boss = _staff("setter", "sw-sec-setter-a"), _staff("closer", "sw-sec-closer-b"), _staff("owner", "sw-sec-owner")
    method = sorted(call_review.METHODS)[0]
    parties = [dict(p, method=method) for p in PARTIES]
    r = a.post("/api/calls/consent", json={"call_ref": "Sweep call A", "parties": parties})
    assert r.status_code == 200, r.text
    cid = r.json()["consent_id"]
    assert a.get(f"/api/calls/consent/{cid}").status_code == 200
    assert b.get(f"/api/calls/consent/{cid}").status_code == 404                          # another rep can't read who was on the call
    assert b.post(f"/api/calls/consent/{cid}/withdraw").status_code == 404                # ...or withdraw it (which deletes transcripts)
    with db.use(db.DB):
        assert call_review.consent(cid)["withdrawn"] is None
        did = db.x("INSERT INTO drills(rep,call_id,objection,drill,status,created) VALUES(?,?,?,?,?,?)", ("sw-sec-setter-a", 0, "price", "{}", "open", time.time()))
    assert b.post(f"/api/calls/drills/{did}/done").status_code == 404
    with db.use(db.DB):
        assert db.q("SELECT status FROM drills WHERE id=?", (did,), one=True)["status"] == "open"
    assert boss.get(f"/api/calls/consent/{cid}").status_code == 200                       # the owner still sees everything
    assert a.post(f"/api/calls/drills/{did}/done").status_code == 200
    assert a.post(f"/api/calls/consent/{cid}/withdraw").status_code == 200


# ---------------------------------------------------------------- follow-up systems
def test_follow_up_systems_are_closed_to_students_and_the_address_is_owner_only(app):  # noqa: F811
    stu, setter = _staff("student", "sw-sec-student"), _staff("setter", "sw-sec-setter-a")
    assert stu.get("/api/growth/followup").status_code == 403
    for m, p in (("GET", "/api/growth/followup/x"), ("GET", "/api/growth/followup/x/export.csv"), ("POST", "/api/growth/followup/x/enroll"),
                 ("POST", "/api/growth/followup/x/webhook")):
        assert stu.request(m, p, json={} if m == "POST" else None).status_code == 403, (m, p)
    assert setter.get("/api/growth/followup").status_code == 200
    assert setter.post("/api/growth/followup/x/webhook", json={"url": "https://hooks.example/x"}).status_code == 403
    c, _tid = owner(app)                                                                  # a member is the owner of their own workspace
    assert c.get("/api/growth/followup").status_code == 200


# ---------------------------------------------------------------- cookie
@pytest.mark.parametrize("env,want", [({"RENDER": "true"}, True), ({"RENDER": "1"}, True), ({}, False),
                                      ({"RENDER": "true", "OPERATOR_COOKIE_SECURE": "0"}, True)])
def test_session_cookie_is_secure_on_the_hosted_app(monkeypatch, env, want):
    for k in ("OPERATOR_ENV", "OPERATOR_PUBLIC_URL", "OPERATOR_COOKIE_SECURE", "RENDER"): monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(auth, "_env", lambda n, d="": env.get(n, d))
    assert auth.cookie_secure_default() is want


# ---------------------------------------------------------------- platform-only routes outside /api/owner/
PLATFORM_ONLY = ("/api/workers/tick", "/api/connectors", "/api/mcp/tokens", "/api/integrations", "/api/ops/errors", "/api/kb", "/api/demo/",
                 "/api/burst", "/api/evalset", "/api/evals", "/api/handover", "/api/capacity", "/api/office/deletion-requests",
                 "/api/credits/orders/{oid}/test-complete", "/api/audit", "/api/voice/clone")
# Under those prefixes but answering a member with their OWN workspace's data on purpose (read 6 Dec 2026): their own connection cards
# (no platform-only cards), their own workspace's activity log, and a fixed "handled by the platform team" note with an empty list.
OWN_WORKSPACE = {("GET", "/api/connectors"), ("GET", "/api/integrations"), ("GET", "/api/audit"), ("GET", "/api/office/deletion-requests")}


def test_platform_only_routes_refuse_a_paid_member_and_every_team_role(app, gate):  # noqa: F811
    boss, tid = owner(app)
    ev, _ = _pay(tid=tid)
    assert _post(TestClient(app), ev).json()["plan"] == "membership"
    assert boss.get("/api/threads").status_code == 200
    routes = [(m, p) for m, p in _all_routes(app) if p.startswith(PLATFORM_ONLY)]
    assert len(routes) >= 15, routes
    callers = {"workspace owner (paid)": TestClient(app, raise_server_exceptions=False, cookies=boss.cookies)}
    for i, role in enumerate(buyer.TEAM_ROLES): callers[role] = _team_member(app, boss, role, 50 + i)
    bad = {}
    for who, c in callers.items():
        for m, p in routes:
            r = _call(c, m, _fill(p))
            if (m, p) in OWN_WORKSPACE and r.status_code == 200:
                if p == "/api/office/deletion-requests": assert r.json()["requests"] == [] and r.json()["available"] is False
                continue
            if r.status_code not in (401, 403, 404): bad.setdefault(who, []).append((m, p, r.status_code))
    print(f"platform-only matrix: {len(routes)} routes x {len(callers)} member roles")
    assert not bad, {k: v[:30] for k, v in bad.items()}


# ---------------------------------------------------------------- owner pages on a fresh install
def test_no_owner_read_route_answers_5xx_on_an_empty_install(app):  # noqa: F811
    """Every GET under /api/owner/ (and the owner's Members / credits / audit lists) is opened as the platform owner on a database with
    no members, no payments and no usage. Any answer is fine except a server error."""
    boss = _staff("owner", "sw-sec-owner")
    routes = [(m, p) for m, p in _all_routes(app) if m == "GET" and (p.startswith("/api/owner") or p in ("/api/buyers", "/api/audit", "/api/usage", "/api/credits"))]
    assert len(routes) > 40, len(routes)
    bad = []
    for m, p in routes:
        r = _call(boss, m, _fill(p))
        if r.status_code >= 500: bad.append((p, r.status_code, r.text[:80]))
    print(f"owner empty-data sweep: {len(routes)} GET routes")
    assert not bad, bad[:20]
