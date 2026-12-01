"""HTTP surface of the executor hub as a fresh buyer workspace owner. Fake network only; practice never touches it."""
import pytest
from fastapi.testclient import TestClient
from operator_ai import tenancy, exec_hub as hub
from tests.exec_fakes import net, OWNER  # noqa: F401
from tests.test_exec_google_ads import CONN, LAUNCH

PW = "buyer-test-password-1"
P = "/api/mbang/exec"

@pytest.fixture(scope="module")
def app():
    from pathlib import Path
    from operator_ai import db
    prev = db.DEMO_DB
    db.DEMO_DB = Path(db.DB).with_name("demo_exec_api.db")
    from operator_ai.app import app
    boot = TestClient(app); boot.__enter__()
    yield app
    db.DEMO_DB = prev   # restore so later test modules in the same process use the shared demo DB again

_n = [0]
def owner(app):
    from operator_ai import buyer; buyer._RL.clear(); _n[0] += 1
    c = TestClient(app); c.__enter__()
    r = c.post("/api/signup", json={"invite": buyer.new_invite("test", 7, "test"), "business": f"Exec Co {_n[0]}", "display": "Boss", "username": f"ex-boss-{_n[0]}", "password": PW, "accept_terms": True})
    assert r.status_code == 200, r.text
    return c, r.json()["tenant"]["id"]

def test_auth_and_setup_card(app, net):
    assert TestClient(app).get(P + "/areas").status_code == 401
    c, _ = owner(app)
    areas = {a["id"]: a for a in c.get(P + "/areas").json()["areas"]}
    assert "google_ads" not in areas   # L-08 corrected: a member lists only connected / available cards, never one that can't connect
    g = c.get(P + "/areas/google_ads").json()   # the area itself still answers with its honest setup state
    assert g["mode"] == "setup" and not g["connected"] and g["spend"] and "launch" in g["gated_ops"]   # real workspace: nothing simulated by default
    assert "NOT CONNECTED" in g["mode_label"] and not g["practice_on"]
    assert {f["id"] for f in g["fields"]} >= {"developer_token", "refresh_token", "customer_id"} and not any(f["set"] for f in g["fields"])
    assert c.post(P + "/areas/google_ads/live", json={"on": True}).status_code in (400, 409)   # can't go live unconnected
    p = c.post(P + "/areas/google_ads/practice", json={"on": True}).json()                       # explicit, labelled opt-in
    assert p["mode"] == "practice" and p["practice_on"] and "PRACTICE" in p["mode_label"]

def test_connect_checks_never_echoes_secrets_and_blank_keeps(app, net):
    net.on("POST", "oauth2.googleapis.com/token", {"access_token": "ya29.x"})
    net.on("GET", "customers:listAccessibleCustomers", {"resourceNames": ["customers/1234567890"]})
    net.on("POST", "googleAds:searchStream", [{"results": [{"customer": {"id": "1234567890", "manager": False, "testAccount": True, "descriptiveName": "Client"}}]}])   # sandbox run S10: the client-account check
    c, _ = owner(app)
    r = c.post(P + "/areas/google_ads/connect", json={"values": CONN})
    assert r.status_code == 200 and r.json()["connected"] and r.json()["test"]["ok"], r.text
    for s in ("devtok", "csec", "rtok", "ya29.x"): assert s not in r.text
    r = c.post(P + "/areas/google_ads/connect", json={"values": {"refresh_token": "", "customer_id": "123-456-7890"}})
    assert r.json()["connected"]                                    # blank refresh_token kept the saved one
    assert c.post(P + "/areas/google_ads/live", json={"on": True}).json()["live_on"]
    assert c.post(P + "/areas/google_ads/standing", json={"on": True, "daily_cap": 30}).status_code in (400, 403, 409)  # locked to approval
    s = c.get(P + "/areas").json()
    g = next(a for a in (s.get("areas") if isinstance(s, dict) else s) if a["id"] == "google_ads")
    assert g["standing"]["on"] is False and g["standing"]["locked"] is True

def test_one_tap_approval_over_http(app, net):
    c, tid = owner(app)
    assert c.post(P + "/areas/google_ads/practice", json={"on": True}).status_code == 200
    with tenancy.use(tid):
        a = hub.propose("google_ads", "launch", LAUNCH, OWNER)
    assert c.get(P + f"/actions/{a['id']}").json()["status"] == "awaiting"
    assert c.post(P + f"/actions/{a['id']}/decide", json={"decision": "maybe"}).status_code == 400
    d = c.post(P + f"/actions/{a['id']}/decide", json={"decision": "approved"}).json()
    assert d["status"] in ("running", "done") and d["mode"] == "practice"
    assert net.calls == []
