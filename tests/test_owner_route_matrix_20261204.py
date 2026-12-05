"""Final prompt 3 Dec 2026, 1.2.4: server-side checks on EVERY platform-owner route, never UI-only.

Every /api/owner/* route is enumerated from the router at test time (a new route can't be missed) and tried as:
  signed out, a PAID member's workspace owner (past the paywall: the strongest non-platform account), and each team role
  (coach, setter, closer, student) in that paid workspace.
Expected: a refusal (401 / 403, or 404 for an id that names no client workspace). Never a 2xx, never a redirect into the app,
never a 5xx, and never a 400 / 409 / 422 (those mean the handler ran past the auth check).
CONTROLLED: no network."""
import re

import pytest
from fastapi.testclient import TestClient

from operator_ai import buyer
from tests.test_api_exec import PW, app, owner  # noqa: F401
from tests.test_paywall_t909u import _all_routes, _call, _fill, gate  # noqa: F401
from tests.test_whop_billing_20261203 import _pay, _post

OWNER_ROUTE = re.compile(r"^/api/owner(/|$)")
REFUSED = {401, 403, 404}
# Under /api/owner/ but serving the member's OWN workspace on purpose (reviewed 4 Dec 2026). Nothing else may answer a member.
OWN_WORKSPACE = {
    ("GET", "/api/owner/connections"): "the member's own Connections screen; platform-only cards are left out (connections.status)",
    ("GET", "/api/owner/judgement"): "the workspace's own judgement rules, read from its own database (judgement.py L-09)",
    ("GET", "/api/owner/personality"): "name-only short view: the platform's voice instructions never reach a member workspace",
}
SHORT_PERSONALITY = {"owner_display_name", "assistant_name"}


def _owner_routes(app):  # noqa: F811
    out = [(m, p) for m, p in _all_routes(app) if OWNER_ROUTE.match(p)]
    assert len(out) > 50, f"only {len(out)} owner routes found: enumeration broke"
    return out


def _sweep(c, routes, member=False):
    bad = []
    for m, p in routes:
        r = _call(c, m, _fill(p))
        if r.status_code in REFUSED: continue
        if member and (m, p) in OWN_WORKSPACE and r.status_code == 200:
            if p == "/api/owner/personality" and set(r.json()) != SHORT_PERSONALITY: bad.append((m, p, "full personality"))
            continue
        bad.append((m, p, r.status_code))
    return bad


def _team_member(app, boss, role, n):  # noqa: F811
    code = boss.post("/api/tenant/team/invite", json={"role": role, "display": f"T {role}"}).json()["code"]
    buyer._RL.clear()
    c = TestClient(app, raise_server_exceptions=False); c.__enter__()
    r = c.post("/api/join", json={"code": code, "username": f"mx-{role}-{n}", "password": PW, "display": role, "accept_terms": True})
    assert r.status_code == 200, (role, r.text)
    return c


def test_signed_out_is_refused_on_every_owner_route(app, gate):  # noqa: F811
    routes = _owner_routes(app)
    bad = _sweep(TestClient(app, raise_server_exceptions=False), routes)
    assert not bad, f"{len(bad)} of {len(routes)} owner routes answered a signed-out caller: {bad[:40]}"


def test_paid_member_and_every_team_role_are_refused_on_every_owner_route(app, gate):  # noqa: F811
    boss, tid = owner(app)
    ev, _ = _pay(tid=tid)
    assert _post(TestClient(app), ev).json()["plan"] == "membership"
    assert boss.get("/api/threads").status_code == 200   # really past the paywall
    routes = _owner_routes(app)
    callers = {"workspace owner (paid)": TestClient(app, raise_server_exceptions=False, cookies=boss.cookies)}
    for i, role in enumerate(buyer.TEAM_ROLES):
        callers[role] = _team_member(app, boss, role, i)
    report = {who: _sweep(c, routes, member=True) for who, c in callers.items()}
    print(f"owner-route matrix: {len(routes)} routes x {len(callers)} member roles + signed out")
    assert not any(report.values()), {k: v[:25] for k, v in report.items() if v}
