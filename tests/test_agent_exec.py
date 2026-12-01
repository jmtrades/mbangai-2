"""Chat side of the executor hub: routing, setup card, approval card, results table, pause, roles. Practice simulator + fake network."""
import pytest
from operator_ai import tenancy, agent_plus as AP, agent_exec as AX, exec_hub as hub, llm
from tests.exec_fakes import net, tenant, OWNER, COACH  # noqa: F401
STUDENT = {"role": "student", "username": "stu"}

class T:
    def __init__(self, text, tid=1): self.user_text, self.tid, self.events, self.said = text, tid, [], []
    def step(self, sid, **kw): self.events.append({"t": "step", "id": sid, **kw})
    def emit(self, ev, save=True): self.events.append(ev); return ev
    def say(self, text, pace=True): self.said.append(text)
    def cards(self, kind): return [e for e in self.events if e.get("t") == "card" and e.get("kind") == kind]

@pytest.fixture(autouse=True)
def nollm(monkeypatch): monkeypatch.setattr(llm, "available", lambda: False)

def route(t, u=OWNER):
    r = AP.fast_plan(t, 1, u); return (r[0]["calls"][0]["tool"], r[0]["calls"][0].get("area")) if r else (None, None)

def test_routes():
    assert route("make me google ads and run them at £20/day")[0] == "gads_run"
    assert route("Launch a Google Ads campaign")[0] == "gads_run"
    assert route("how are my google ads doing?")[0] == "gads_perf"
    assert route("pause the google losers")[0] == "gads_pause"
    assert route("connect google ads") == ("ex_connect", "google_ads")
    assert route("standing permission for google ads") == ("ex_permission", "google_ads")
    assert route("make me ads and run them")[0] == "meta_make_run"        # Meta is still the default for plain "ads"
    assert route("how do I run google ads?")[0] is None
    assert route("make me google ads and run them", STUDENT)[0] is None

def test_run_shows_approval_and_never_claims(net):
    t = tenant()
    with tenancy.use(t):
        tt = T("make me google ads and run them at £30/day for 5 days in the US"); r = AX.t_gads_run(tt, 1, {}, OWNER)
        assert r["status"] == "awaiting"
        card = tt.cards("ex_action")[0]; a = card["action"]
        assert card["can_approve"] and a["payload"]["daily_budget"] == 30 and a["payload"]["days"] == 5 and a["payload"]["countries"] == ["US"]
        assert a["payload"]["name"].startswith("AI Launch · ") and "most it could spend once switched on: £150.00" in a["summary"]["text"]   # sandbox run S10: created PAUSED, amounts carry the currency
        assert all(len(h) <= 30 for h in a["payload"]["headlines"]) and len(a["payload"]["headlines"]) >= 3
        assert not any(AX.BAD_CLAIMS.search(x) for x in a["payload"]["headlines"] + a["payload"]["descriptions"])
        assert "Nothing has been sent or spent yet" in tt.said[-1] and "PRACTICE" in tt.said[-1]
        done = hub.decide(a["id"], "approved", OWNER); assert done["status"] == "done"
    assert net.calls == []

def test_perf_table_and_pause_losers(net):
    t = tenant()
    with tenancy.use(t):
        tt = T("how are my google ads doing"); AX.t_gads_perf(tt, 1, {}, OWNER)
        tb = tt.cards("ex_table")[0]; assert tb["mode"] == "practice" and len(tb["rows"]) == 2 and tb["cols"][0] == ["name", "Campaign"]
        tp = T("pause the google losers"); AX.t_gads_pause(tp, 1, {}, COACH)
        a = tp.cards("ex_action")[0]["action"]; assert a["op"] == "pause" and a["status"] == "awaiting" and len(a["payload"]["campaigns"]) == 1
        assert "Nothing has been sent or spent" in tp.said[-1]

def test_connect_card_lists_fields_without_values(net):
    t = tenant("google_ads", {"developer_token": "devtok-secret", "client_id": "x", "client_secret": "y", "refresh_token": "z", "customer_id": "1234567890"})
    with tenancy.use(t):
        tt = T("connect google ads"); AX.t_ex_connect(tt, 1, {"area": "google_ads"}, OWNER)
        st = tt.cards("ex_connect")[0]["area"]
        assert st["connected"] and not st["live_on"] and st["mode"] == "practice" and "devtok-secret" not in str(tt.events)
        assert {f["id"] for f in st["fields"]} >= {"developer_token", "refresh_token", "customer_id"} and all("value" not in f for f in st["fields"])

def test_student_blocked(net):
    t = tenant()
    with tenancy.use(t):
        tt = T("make me google ads"); r = AX.t_gads_run(tt, 1, {}, STUDENT); assert "status" not in r and tt.events[0]["status"] == "blocked"
