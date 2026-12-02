"""Bot fix on 0811935b: the Connections page (Junior: "make it so I can see the connectors and they work too").
K-2 one honest badge per card, K-3/N-6 plain test messages, K-4 a test always answers, K-5/N-7 the GHL save says what is missing,
K-6 the live/practice state is on the card, K-7 platform-only cards stay out of a client workspace, N-5 Square's test asks Square.
No network: every non-loopback socket is refused in this file (as if the server had no internet), Square's HTTP is faked."""
import re
import socket
import time

import pytest

from operator_ai import connections, db, exec_hub as hub, test_accounts as TA
from tests import sbx_kit as K
from tests.sbx_kit import SANDBOX_LOC, ALDERSTONE, TOKEN

BARE = re.compile(r"^\s*[A-Za-z_][\w.]*(?:Error|Exception|Refused|Timeout)\s*$")


@pytest.fixture
def owner(monkeypatch):
    real_cc, real_gai = socket.create_connection, socket.getaddrinfo
    def local(h): return str(h or "").strip("[]").lower() in ("localhost", "127.0.0.1", "::1", "testserver", "")
    def cc(addr, *a, **k):
        if not local(addr[0]): raise ConnectionRefusedError(111, "Connection refused (no internet in this test)")
        return real_cc(addr, *a, **k)
    def gai(host, *a, **k):
        if not local(host): raise socket.gaierror(-2, "Name or service not known (no internet in this test)")
        return real_gai(host, *a, **k)
    monkeypatch.setattr(socket, "create_connection", cc); monkeypatch.setattr(socket, "getaddrinfo", gai)
    K.sandbox_env(monkeypatch)
    c = K.real_owner()
    with db.use(db.DB):
        hub.load_areas()
        for cid in list(connections.CONN): connections.clear(cid, "test")
    return c


def _cards(c): return {x["id"]: x for x in c.get("/api/owner/connections").json()["connections"]}


def test_k2_badge_changes_after_every_test(owner):
    st = _cards(owner)["slack"]
    assert st["badge"]["state"] == "not_connected" and st["badge"]["text"].startswith("Not connected: needs Slack workspace admin login"), st["badge"]
    assert owner.post("/api/owner/connections/slack", json={"values": {"bot_token": "xoxb-MBANG-TEST-not-a-token", "signing_secret": "MBANG-TEST-signing"}}).status_code == 200
    assert _cards(owner)["slack"]["badge"] == {"state": "untested", "tone": "neutral", "text": "Saved, not tested yet"}
    r = owner.post("/api/owner/connections/slack/test", json={}).json()
    assert r["ran"] and not r["ok"]
    b = _cards(owner)["slack"]["badge"]
    assert b["state"] == "error" and b["tone"] == "warn" and b["text"].startswith("Error: Couldn't reach Slack"), b
    assert "not tested" not in b["text"].lower() and r["badge"] == b


def _value(cid, f):
    fid = f["id"]
    if fid == "location_id": return SANDBOX_LOC
    if "url" in fid: return "https://example.invalid"
    if "port" in fid: return "993"
    if "phone" in fid: return "+447700900123"
    if "host" in fid: return "imap.example.invalid"
    if fid in ("provider",): return "elevenlabs"
    if "email" in fid or fid in ("username", "from_address", "sender"): return "mbang-test@example.invalid"
    return f"MBANG-TEST-{cid}-{fid}-9f3a7c21e5"


def test_k3_every_card_test_says_a_plain_sentence(owner, monkeypatch):
    from operator_ai.live import net
    monkeypatch.setattr(hub, "SLEEP", lambda s: None); monkeypatch.setattr(net, "_SLEEP", lambda s: None)   # no retry back-off waits
    monkeypatch.setattr(connections, "TEST_DEADLINE_S", 4.0)
    tested, skipped = [], []
    for cid, card in list(connections.CONN.items()):
        vals = {f["id"]: _value(cid, f) for f in card["fields"] if f.get("required", True)}
        r = owner.post(f"/api/owner/connections/{cid}", json={"values": vals})
        if r.status_code != 200: skipped.append((cid, r.status_code, r.text[:120])); continue
        t = owner.post(f"/api/owner/connections/{cid}/test", json={}).json()
        if not t.get("ran"): skipped.append((cid, "not run", t.get("message"))); continue
        msg = t["message"]
        assert not BARE.match(msg), (cid, msg)                                      # was "ConnectionError" / "LiveError" / "ExError" on 31 cards
        assert len(msg.split()) >= 4, (cid, msg)
        for v in vals.values():
            if v.startswith("MBANG-TEST-"): assert v not in msg, (cid, "stored value echoed")
        tested.append(cid)
    assert len(tested) >= 50, (len(tested), skipped)


def test_k4_a_slow_provider_answers_within_the_deadline(owner, monkeypatch):
    monkeypatch.setattr(connections, "TEST_DEADLINE_S", 1.0)
    monkeypatch.setitem(connections.CONN["slack"], "test", lambda c: (time.sleep(4), (True, "bot token valid"))[1])
    owner.post("/api/owner/connections/slack", json={"values": {"bot_token": "xoxb-MBANG-TEST", "signing_secret": "MBANG-TEST-s"}})
    t0 = time.time(); r = owner.post("/api/owner/connections/slack/test", json={}).json()
    assert time.time() - t0 < 3.5, "the test waited for the slow provider"
    assert not r["ok"] and r["message"].startswith("No answer from Slack app in 1 s"), r
    assert _cards(owner)["slack"]["badge"]["state"] == "error"


def test_k5_ghl_save_says_what_is_missing(owner, monkeypatch):
    monkeypatch.delenv(TA.GHL_LOCATION, raising=False)
    r = owner.post("/api/owner/connections/ghl", json={"values": {"private_token": TOKEN, "location_id": SANDBOX_LOC}})
    assert r.status_code == 400 and "isn't configured on this server (OPERATOR_TEST_GHL_LOCATION_ID)" in r.text, r.text
    assert "may only connect" not in r.text
    monkeypatch.setenv(TA.GHL_LOCATION, SANDBOX_LOC)
    assert owner.post("/api/owner/connections/ghl", json={"values": {"private_token": TOKEN, "location_id": SANDBOX_LOC}}).status_code == 200
    r = owner.post("/api/owner/connections/ghl", json={"values": {"private_token": TOKEN, "location_id": ALDERSTONE}})
    assert r.status_code == 400 and TA.SANDBOX_ONLY_MSG in r.text                  # S1 still holds
    labels = {f["id"]: f["display_label"] for f in _cards(owner)["ghl"]["fields"]}
    assert labels["calendar_id"] == "Booking calendar id (optional)" and labels["pipeline_id"] == "Sales pipeline id (optional)", labels
    assert all(l.lower().count("optional") <= 1 for c in _cards(owner).values() for l in (f["display_label"] for f in c["fields"]))


def test_k6_each_card_carries_its_live_or_practice_state(owner):
    ghl = _cards(owner)["ghl"]
    assert [a["id"] for a in ghl["areas"]] == ["ghl_full"] and ghl["areas"][0]["mode"] in ("setup", "practice"), ghl["areas"]
    with db.use(db.DB): K.connect_ghl(live=True)
    assert _cards(owner)["ghl"]["areas"][0]["mode"] == "live"
    assert owner.post("/api/mbang/exec/areas/ghl_full/live", json={"on": False}).status_code == 200
    a = _cards(owner)["ghl"]["areas"][0]
    assert a["mode"] != "live" and a["live_on"] is False, a


def test_k7_client_workspace_has_no_platform_cards_and_look_alikes_are_told_apart(owner, monkeypatch):
    own = _cards(owner)
    assert own["stripe"]["title"] != own["stripe_pay"]["title"] and all(own[k]["title"].startswith("Stripe:") for k in ("stripe", "stripe_pay"))
    assert len({own[k]["title"] for k in ("notify", "slack", "telegram", "whatsapp")}) == 4
    assert all(c["group"] in connections.GROUP_ORDER for c in own.values()) and own["ghl"]["group"] == "CRM"
    from operator_ai import tenancy
    monkeypatch.setattr(tenancy, "current", lambda: {"id": "mbtest-clinic", "kind": "client"})
    with db.use(db.DB): member = {c["id"] for c in connections.status(for_member=None)}
    assert not member & set(connections.PLATFORM_ONLY), member & set(connections.PLATFORM_ONLY)
    assert {"ghl", "stripe_pay", "google_calendar", "meta_ads", "twilio"} <= member


class _Sq:
    def __init__(self, code, body=None): self.code, self.body, self.calls = code, body or {}, []
    def __call__(self, method, url, headers=None, data=None, auth=None, timeout=15):
        self.calls.append((method, url)); return self.code, self.body


def test_n5_square_test_asks_square_and_live_waits_for_a_pass(owner, monkeypatch):
    with db.use(db.DB): hub.load_areas()
    bad = _Sq(401); monkeypatch.setattr(connections, "_http", bad)
    owner.post("/api/owner/connections/square_pay", json={"values": {"token": "MBANG-TEST-junk-token", "merchant_id": "MBANGTEST01"}})
    t = owner.post("/api/owner/connections/square_pay/test", json={}).json()
    assert bad.calls and bad.calls[0][1].endswith("/v2/locations"), bad.calls        # an outbound call to Square, every time
    assert not t["ok"] and t["message"].startswith("Square rejected this token (401)"), t
    with db.use(db.DB): assert hub.live_on("square_pay") is False and hub.mode("square_pay") != "live"
    r = owner.post("/api/mbang/exec/areas/square_pay/live", json={"on": True})
    assert r.status_code == 409 and "Test the Square connection first" in r.text, r.text
    good = _Sq(200, {"locations": [{"id": "LMBANGTEST1", "status": "ACTIVE"}]}); monkeypatch.setattr(connections, "_http", good)
    t = owner.post("/api/owner/connections/square_pay/test", json={}).json()
    assert t["ok"] and "1 active location" in t["message"], t
    assert owner.post("/api/mbang/exec/areas/square_pay/live", json={"on": True}).status_code == 200
