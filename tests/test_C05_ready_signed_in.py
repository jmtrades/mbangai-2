"""CORRECTIONS 3a6585c7 C-05 / 1181be36 B-5 (E-12 / NEW-34): /ready was 503 for a signed-in member and 200 signed out.

Cause: /ready ran inside the request's tenant binding, so index.get_index() returned the member's own (empty) index and N == 0.
Readiness is a property of the process, not of the caller: the answer must be the same signed in or signed out, and it must not
depend on the request's tenant binding. CONTROLLED: TestClient, no network, no AI."""
import json
import pytest
from fastapi.testclient import TestClient
from tests.store_ready import expected_hydration, unhydrated

PW = "ready-test-password-1"


@pytest.fixture(scope="module")
def member():
    from operator_ai import buyer
    from operator_ai.app import app
    boot = TestClient(app); boot.__enter__()
    buyer._RL.clear(); code = buyer.new_invite("c05", 7, "test")
    c = TestClient(app, raise_server_exceptions=False); c.__enter__()
    r = c.post("/api/signup", json={"invite": code, "business": "QA TEST Ready Gym", "display": "QA TEST", "username": "qa-c05",
                                    "password": PW, "accept_terms": True})
    assert r.status_code == 200, r.text
    return {"app": app, "c": c, "anon": boot}


def test_C05_ready_same_signed_in_and_out(member):
    anon = member["anon"].get("/ready")
    for _ in range(10):
        r = member["c"].get("/ready")
        assert r.status_code == anon.status_code, r.text
        assert r.json()["ready"] == anon.json()["ready"] and r.json().get("index") == anon.json().get("index")
        assert r.json().get("ks_hydration") == anon.json().get("ks_hydration")
    if unhydrated():
        assert anon.status_code == 503 and anon.json()["ready"] is False and anon.json().get("ks_hydration") == expected_hydration(), anon.text
    else:
        assert anon.status_code == 200 and anon.json()["ready"] is True and anon.json()["index"] is True, anon.text


def test_C05_ready_does_not_depend_on_tenant_binding(member):
    """Call the handler directly inside a client tenant's binding: the answer must still be the process's readiness."""
    from operator_ai import app as appmod, tenancy
    outside = appmod.ready()
    t = next(x for x in tenancy.all_tenants() if x.get("kind") == "client" and x.get("status") == "active")
    with tenancy.use(t):
        r = appmod.ready()
        assert tenancy.current()["id"] == t["id"]   # the binding is restored for the rest of the request
    assert r.status_code == outside.status_code
    assert json.loads(r.body)["ready"] == json.loads(outside.body)["ready"]
    if not unhydrated():
        assert r.status_code == 200, r.body


@pytest.mark.parametrize("state", ["missing_files", "pointer_files", "unknown", "ok"])
def test_readiness_checks_required_files_even_after_a_good_probe(member, monkeypatch, state):
    from types import SimpleNamespace
    from operator_ai import app, lfs_check
    def status():
        if state == "unknown":
            raise OSError("unavailable")
        return dict(required=8, missing=int(state == "missing_files"), pointers=int(state == "pointer_files"),
                    filters_installed=None, ok=state == "ok")
    monkeypatch.setattr(lfs_check, "state", status)
    monkeypatch.setattr(app, "_READY", dict(app._READY, body={"ready": True}, code=200))
    monkeypatch.setattr(app.index, "get_index", lambda: SimpleNamespace(N=5))
    monkeypatch.setattr(app, "_job_workers", lambda: (1, "test"))
    monkeypatch.setattr(app, "_leader_blip", lambda *_: True)
    code, body = app._ready_compute()
    assert body["ks_hydration"] == state
    assert code == (200 if state == "ok" else 503)
    assert body["ready"] is (state == "ok")
    if state != "ok":
        assert body["reason"]
