"""S1 [BLOCKER] (sandbox wiring run, 1 Dec 2026): one GoHighLevel HTTP chokepoint with a sandbox location allowlist.

At 596beae5 the card save stored the production Alderstone location id and the card's Test button sent
GET /locations/c50h278bZfa5sMg0Lo58; five call sites each built the LeadConnector URL with their own guard or none."""
import re
from pathlib import Path
import pytest
from operator_ai import db, connections, exec_hub as hub, test_accounts as TA
from tests import sbx_kit as K
from tests.sbx_kit import SANDBOX_LOC, ALDERSTONE, TOKEN

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def env(monkeypatch, standins):
    K.sandbox_env(monkeypatch); K.real_owner()   # boots the app (tables exist) in the owner workspace
    yield standins


def _ghl():
    import importlib
    return importlib.import_module("operator_ai.live.ghl_http")


def test_ghl_guard_single_chokepoint(env, monkeypatch):
    # 1) no module other than live/ghl_http.py names the LeadConnector API host
    hits = []
    for p in list((ROOT / "operator_ai").rglob("*.py")) + list((ROOT / "scripts").rglob("*.py")):
        if p.name == "ghl_http.py" and p.parent.name == "live": continue
        for i, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if re.search(r"services\.leadconnectorhq", line): hits.append(f"{p.relative_to(ROOT)}:{i}")
    assert hits == [], hits
    G = _ghl()
    # 2) the chokepoint refuses Alderstone wherever the request names it: path, query, body, or the stored location
    for u, params, body, stored in ((G.url(f"/locations/{ALDERSTONE}"), None, None, SANDBOX_LOC),
                                    (G.url(f"/locations/{ALDERSTONE}/customFields"), None, None, SANDBOX_LOC),
                                    (G.url("/contacts/"), {"locationId": ALDERSTONE}, None, SANDBOX_LOC),
                                    (G.url("/opportunities/search") + f"?location_id={ALDERSTONE}", None, None, SANDBOX_LOC),
                                    (G.url("/contacts/upsert"), None, {"locationId": ALDERSTONE, "email": "test+1@example.invalid"}, SANDBOX_LOC),
                                    (G.url("/contacts/ctX/notes"), None, {"body": "x"}, ALDERSTONE),
                                    (G.url("/contacts/ctX"), None, None, None)):           # names no location at all: fail closed
        with pytest.raises(G.Refused): G.check(u, params, body, stored)
    G.check(G.url(f"/locations/{SANDBOX_LOC}"), None, None, SANDBOX_LOC)                 # the sandbox itself passes
    # 3) hard deny: Alderstone stays refused even if someone puts it in the env; and it fails closed with no env at all
    monkeypatch.setenv(TA.GHL_LOCATION, ALDERSTONE)
    with pytest.raises(G.Refused): G.check(G.url(f"/locations/{ALDERSTONE}"), None, None, ALDERSTONE)
    monkeypatch.setenv(TA.GHL_LOCATION, SANDBOX_LOC); monkeypatch.setenv(TA.GHL_ALLOWLIST, f"otherSandbox01, {ALDERSTONE}")
    G.check(G.url("/locations/otherSandbox01"), None, None, "otherSandbox01")
    with pytest.raises(G.Refused): G.check(G.url(f"/locations/{ALDERSTONE}"), None, None, ALDERSTONE)
    monkeypatch.delenv(TA.GHL_LOCATION); monkeypatch.delenv(TA.GHL_ALLOWLIST)
    with pytest.raises(G.Refused): G.check(G.url(f"/locations/{SANDBOX_LOC}"), None, None, SANDBOX_LOC)
    monkeypatch.setenv(TA.GHL_LOCATION, SANDBOX_LOC)
    # 4) every entry point goes through it
    from operator_ai.adapters import ghl as AG
    with pytest.raises(AG.GHLDisabled): AG.LiveGHL({"private_token": TOKEN, "location_id": ALDERSTONE})
    a = AG.LiveGHL({"private_token": TOKEN, "location_id": SANDBOX_LOC})
    with pytest.raises(AG.GHLDisabled): a._req("GET", f"/locations/{ALDERSTONE}")
    with pytest.raises(AG.GHLDisabled): a._req("GET", "/contacts/", params={"locationId": ALDERSTONE})
    with pytest.raises(AG.GHLDisabled): a._req("POST", "/contacts/", json={"locationId": ALDERSTONE, "firstName": "x"})
    assert a.verify()["location"] == "MBang AI Sandbox"
    hub.load_areas()
    h = hub.Http("ghl_full", "live")
    from operator_ai.areas import ghl_full as GF
    with pytest.raises(hub.ExError): GF.api(h, {"token": TOKEN, "location_id": ALDERSTONE}, "GET", f"/locations/{ALDERSTONE}")
    with pytest.raises(hub.ExError): GF.api(h, {"token": TOKEN, "location_id": SANDBOX_LOC}, "POST", "/contacts/upsert", {"locationId": ALDERSTONE})
    with pytest.raises(hub.ExError): h.req("GET", G.url("/contacts/"), params={"locationId": ALDERSTONE})   # a raw hub call is checked too
    from operator_ai import connectors
    K.vault_put("ghl", {"private_token": TOKEN, "location_id": ALDERSTONE})
    with db.use(db.DB):
        with pytest.raises(ValueError): connectors.GHLLive().verify()
        connections.clear("ghl", "test")
    assert [r for r in env.ghl.requests if ALDERSTONE in str(r)] == [] and env.violations == []


def test_ghl_card_refuses_alderstone(env, monkeypatch):
    o = K.real_owner()
    with db.use(db.DB):
        for cid in ("ghl", "ghl_full"): connections.clear(cid, "test")
    for cid, tok in (("ghl", "private_token"), ("ghl_full", "token")):
        r = o.post(f"/api/owner/connections/{cid}", json={"values": {tok: TOKEN, "location_id": ALDERSTONE}})
        assert r.status_code in (400, 409), r.text
        assert "MBang AI Sandbox" in r.json()["detail"] and ALDERSTONE not in r.text
        with db.use(db.DB): assert connections.get(cid, "location_id") != ALDERSTONE        # the production id was not stored (S9: both names are the one card)
        r = o.post(f"/api/owner/connections/{cid}", json={"values": {tok: TOKEN, "location_id": SANDBOX_LOC}}); assert r.status_code == 200, r.text
        t = o.post(f"/api/owner/connections/{cid}/test").json(); assert t["ok"] is True, t
    # a location that was stored before the guard existed is refused at Test, before any request
    for cid, tok in (("ghl", "private_token"), ("ghl_full", "token")):
        K.vault_put(cid, {tok: TOKEN, "location_id": ALDERSTONE})
        t = o.post(f"/api/owner/connections/{cid}/test").json()
        assert t["ok"] is False and t["ran"] is True, t
    # ... and by every executor op, read or write, before it is queued
    with db.use(db.DB):
        hub.load_areas()
        from operator_ai import settings
        settings.put("ex_live_ghl_full", True, "test")
        for op, payload in (("pipeline", {}), ("upsert_contact", {"email": "test+1@example.invalid"}), ("tag", {"contact_id": "c1", "tags": ["x"]}),
                            ("note", {"contact_id": "c1", "body": "x"}), ("message", {"contact_id": "c1", "type": "SMS", "message": "hi"}),
                            ("book", {"calendar_id": "cal", "contact_id": "c1", "start": "2026-12-03T10:00:00+00:00"}),
                            ("enroll", {"contact_ids": ["c1"], "workflow_id": "w1"}),
                            ("opportunity", {"pipeline_id": "p", "stage_id": "s", "name": "n", "contact_id": "c1"})):
            a = hub.propose("ghl_full", op, payload, K.OWNER)
            assert a["status"] == "failed", (op, a)
        assert not db.q("SELECT 1 FROM ex_actions WHERE status='awaiting'")
    # ... and by the OAuth callback (the token exchange names no location; the location it returns is checked before anything is saved)
    from operator_ai import oauth_connect as oc
    monkeypatch.setattr(oc, "_post", lambda *a, **k: {"access_token": "tok-TEST-NOT-REAL", "locationId": ALDERSTONE, "refresh_token": "rt-TEST"})
    with db.use(db.DB):
        with pytest.raises(oc.OAuthError): oc._ghl("code", "cid", "sec", "https://x/oauth/crm/callback", {}, "ghl_full", "sbx-owner")
    # the stand-in saw ZERO requests naming Alderstone, on any route
    assert [r for r in env.ghl.requests if ALDERSTONE in str(r)] == []
    assert env.violations == []
    # every refusal was audited with a digest of the location, never the id itself
    rows = K.audit_rows("ghl_location_refused")
    assert rows and all(ALDERSTONE not in (r["target"] + r["detail"]) for r in rows)


def test_a_member_workspace_keeps_its_own_location(env):
    from operator_ai import tenancy
    from tests.exec_fakes import tenant
    G = _ghl()
    with tenancy.use(tenant()):
        assert G.reason(G.url("/locations/membersOwnLoc01"), None, None, "membersOwnLoc01") is None
        connections.save("ghl_full", {"token": TOKEN, "location_id": "membersOwnLoc01"}, "test")
