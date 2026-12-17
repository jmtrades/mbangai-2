"""K-11 (round on 0811935b): the connect / test / disconnect sweep stays green. Every vault card and every exec area goes through
save -> test -> remove as the real owner (200 each), the owner-only routes refuse a signed-in non-owner (403) and an anonymous caller
(401). No internet in this file (the K-2..K-7 owner fixture): tests answer with a plain error, which is still a 200 for the route."""
import pytest
from fastapi.testclient import TestClient
from operator_ai import connections, db, exec_hub as hub, auth
from tests.test_botfix_connections import owner, _value  # noqa: F401  (no-internet owner fixture, realistic card values)
from tests import sbx_kit as K


def _vals(cid):
    return {f["id"]: _value(cid, f) for f in connections.CONN[cid]["fields"] if f.get("required", True)}


def _other(role):
    from operator_ai.app import app
    name = f"k11-{role}"
    with db.use(db.DB):
        if not db.q("SELECT 1 FROM users WHERE username=?", (name,), one=True): auth.create_user(name, role, "K11", pw=K.PW, demo=False)
    c = TestClient(app); c.__enter__()
    assert c.post("/api/auth/login", json={"username": name, "password": K.PW}).status_code == 200
    return c


def test_k11_owner_sweeps_every_card_and_area(owner, monkeypatch):
    from operator_ai.live import net
    monkeypatch.setattr(hub, "SLEEP", lambda s: None); monkeypatch.setattr(net, "_SLEEP", lambda s: None)
    monkeypatch.setattr(connections, "TEST_DEADLINE_S", 3.0)
    cards = list(connections.CONN)
    assert len(cards) >= 58, len(cards)
    bad = []
    for cid in cards:
        s = owner.post(f"/api/owner/connections/{cid}", json={"values": _vals(cid)})
        t = owner.post(f"/api/owner/connections/{cid}/test", json={})
        d = owner.delete(f"/api/owner/connections/{cid}")
        if (s.status_code, t.status_code, d.status_code) != (200, 200, 200): bad.append((cid, s.status_code, s.text[:100], t.status_code, d.status_code))
    assert bad == [], bad
    with db.use(db.DB): hub.load_areas(); areas = [a for a, v in hub.AREAS.items() if not v.get("hidden") and v["conn"] is not None]
    assert len(areas) >= 48, len(areas)
    bad = []
    for aid in areas:
        cid = hub.AREAS[aid]["conn"]
        c = owner.post(f"/api/mbang/exec/areas/{aid}/connect", json={"values": _vals(connections.canon(cid)), "test": True})
        d = owner.delete(f"/api/mbang/exec/areas/{aid}/connect")
        if (c.status_code, d.status_code) != (200, 200): bad.append((aid, c.status_code, c.text[:100], d.status_code))
    assert bad == [], bad


@pytest.mark.parametrize("role", ["coach", "student"])
def test_k11_non_owner_is_refused_on_owner_routes(owner, role):
    c = _other(role)
    for cid in ("ghl", "stripe_pay", "notion", "square_pay", "twilio"):
        assert c.post(f"/api/owner/connections/{cid}", json={"values": _vals(cid)}).status_code == 403
        assert c.post(f"/api/owner/connections/{cid}/test", json={}).status_code == 403
        assert c.delete(f"/api/owner/connections/{cid}").status_code == 403
    assert c.get("/api/owner/connections").status_code == 403
    for aid in ("notion", "square_pay", "pipedrive"):
        r = c.post(f"/api/mbang/exec/areas/{aid}/connect", json={"values": {}})
        assert r.status_code in (401, 403), (aid, r.status_code)
        assert c.delete(f"/api/mbang/exec/areas/{aid}/connect").status_code in (401, 403)
    with db.use(db.DB): assert not connections.has("notion")


def test_k11_anonymous_gets_401(owner):
    from operator_ai.app import app
    with TestClient(app) as anon:
        assert anon.get("/api/owner/connections").status_code == 401
        for cid in ("ghl", "notion", "square_pay"):
            assert anon.post(f"/api/owner/connections/{cid}", json={"values": _vals(cid)}).status_code == 401
            assert anon.post(f"/api/owner/connections/{cid}/test", json={}).status_code == 401
            assert anon.delete(f"/api/owner/connections/{cid}").status_code == 401
        for aid in ("notion", "square_pay"):
            assert anon.post(f"/api/mbang/exec/areas/{aid}/connect", json={"values": {}}).status_code == 401
            assert anon.get("/api/mbang/exec/areas").status_code == 401


def test_every_card_handles_success_outage_recovery_and_disconnect(owner, monkeypatch):
    """Walk the owner API with provider check outcomes supplied at the adapter boundary."""
    passed = []
    for cid, card in list(connections.CONN.items()):
        url = f"/api/owner/connections/{cid}"
        record = owner.post(url, json={"values": _vals(cid)})
        assert record.status_code == 200 and record.json()["ready"], cid
        for ok in (True, False, True):
            monkeypatch.setitem(card, "test", lambda values, ok=ok: (ok, "Account verified." if ok else "HTTP 503"))
            check = owner.post(url + "/test", json={})
            assert check.status_code == 200, cid
            state = check.json()
            assert state["ran"] and state["ok"] is ok, cid
            assert (state["badge"]["state"] == "connected") is ok, cid
        cleared = owner.delete(url)
        assert cleared.status_code == 200 and not cleared.json()["ready"], cid
        assert not owner.post(url + "/test", json={}).json()["ran"], cid
        passed.append(cid)
    assert len(passed) >= 58
