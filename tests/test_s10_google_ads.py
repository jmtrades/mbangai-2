"""S10 [HIGH] (sandbox wiring run, 1 Dec 2026): Google Ads uses a test CLIENT account under the manager, creates everything PAUSED,
and the ads goal can run on Google Ads.

At 596beae5 (against the stand-in, which mirrors Google's rules): the connection test passed with the MANAGER id as the customer and
the approved launch then died at the first mutate; run_launch always ended with campaigns:mutate status ENABLED; the ads_launch goal
only knew Meta and ended "partial" with Google Ads connected."""
import json, time
import pytest
from operator_ai import db, tenancy, goals, exec_hub as hub, goal_engine as GE, goal_adapters as GA
from tests import sbx_kit as K
from tests.standins import MANAGER, CLIENT

CARD = {"client_id": "cid-TEST.apps.googleusercontent.com", "client_secret": "fake-client-secret-not-a-real-one", "refresh_token": "fake-refresh-token-not-a-real-one"}
LAUNCH = {"name": "MBANG-TEST search", "daily_budget": 5, "days": 3, "final_url": "https://example.com/mbang-test", "countries": ["GB"], "keywords": ["mbang test physio"],
          "headlines": ["MBANG-TEST one", "MBANG-TEST two", "MBANG-TEST three"], "descriptions": ["MBANG-TEST description one.", "MBANG-TEST description two."]}


def _connect(customer):
    from operator_ai import connections, settings
    hub.load_areas()
    connections.save("google_ads", {**CARD, "customer_id": customer}, "test"); settings.put("ex_live_google_ads", True, "test")


@pytest.fixture
def env(monkeypatch, standins):
    K.sandbox_env(monkeypatch); K.real_owner()
    monkeypatch.setattr(hub, "SYNC", True)
    yield standins


def test_gads_refuses_manager_customer(env):
    ads = env.gads; o = K.real_owner()
    with db.use(db.DB): _connect("444-555-6667")                       # the test MANAGER id typed as the customer id
    t = o.post("/api/owner/connections/google_ads/test").json()
    assert t["ok"] is False and "manager account" in t["message"] and "Pick or create a client account under it" in t["message"], t
    assert "MBANG-TEST client (111-222-3334)" in t["message"]          # its client accounts are listed (customer_client)
    with db.use(db.DB):
        a = hub.propose("google_ads", "launch", LAUNCH, K.OWNER); assert a["status"] == "awaiting"
        d = hub.decide(a["id"], "approved", K.OWNER)
        assert d["status"] == "failed" and "manager account" in d["error"]["message"], d
    assert ads.mutates == [] and not [r for r in ads.requests if r["path"].endswith(":mutate")]     # refused BEFORE the first mutate
    with db.use(db.DB): _connect("111-222-3334")                       # a test client under the manager
    t = o.post("/api/owner/connections/google_ads/test").json(); assert t["ok"] is True, t
    assert all(r["login_customer_id"] == MANAGER for r in ads.requests if r["host"] == "googleads.googleapis.com")   # login-customer-id is the manager
    # the owner / test workspace only ever uses a TEST account
    ads.customers[CLIENT]["testAccount"] = False
    t = o.post("/api/owner/connections/google_ads/test").json()
    assert t["ok"] is False and "TEST" in t["message"], t
    assert env.violations == []


def test_gads_launch_paused_only(env):
    ads = env.gads
    with db.use(db.DB):
        _connect("111-222-3334")
        a = hub.propose("google_ads", "launch", LAUNCH, K.OWNER); assert a["status"] == "awaiting", a
        q = db.q("SELECT body FROM queue WHERE id=(SELECT qid FROM ex_actions WHERE id=?)", (a["id"],), one=True)
        assert "Created PAUSED. Nothing spends until you switch it on." in q["body"]
        assert "£5.00/day" in q["body"] and "£15.00" in q["body"]                                   # amounts carry the currency symbol
        assert ads.mutates == []                                                                      # nothing before the tap
        d = hub.decide(a["id"], "approved", K.OWNER); assert d["status"] == "done", d
        assert d["result"]["status"] == "PAUSED"
        st = ads.statuses()
        assert {s for _, _, s in st} == {"PAUSED"} and {svc for svc, _, _ in st} == {"campaigns", "adGroups", "adGroupAds"}, st
        assert "ENABLED" not in json.dumps(ads.mutates)                                               # no ENABLED status in any mutate
        assert ads.campaign_status[d["result"]["campaign"]] == "PAUSED"
        n = len(ads.mutates)
        # switching on is a separate op with its own held spend card
        b = hub.propose("google_ads", "switch_on", d["result"]["switch_on"], K.OWNER)
        assert b["status"] == "awaiting" and b["id"] != a["id"] and len(ads.mutates) == n
        q2 = db.q("SELECT body FROM queue WHERE id=(SELECT qid FROM ex_actions WHERE id=?)", (b["id"],), one=True)
        assert "Switch ON" in q2["body"] and "£5.00/day" in q2["body"] and "never runs without your tap" in q2["body"]
        assert hub.decide(b["id"], "rejected", K.OWNER)["status"] == "rejected" and len(ads.mutates) == n and ads.campaign_status[d["result"]["campaign"]] == "PAUSED"
    assert env.violations == []


def test_ads_goal_uses_google_when_connected(env):
    from operator_ai import goal_jobs as GJ
    from tests.exec_fakes import tenant, OWNER
    from tests.test_goal_scenarios import physio
    ads = env.gads; goals._INFLIGHT.clear()
    with tenancy.use(tenant()):
        _connect("111-222-3334")
        assert GJ.ads_platform() == "google"                                                          # Google Ads is connected, Meta is not
        GA.register("physio-G10", GA.ControlledAdapter("physio-G10", physio()))
        try:
            v = GE.intake(OWNER, {"outcome": "Launch a £5/day ads test for 3 days to https://example.com/physio-test to get more booked calls", "adapter": "physio-G10"}); gid = v["id"]
            for q in v.get("questions") or []: v = GE.answer(OWNER, gid, q["id"], text="£5/day for 3 days")
            b = v["plan"]["binding"]
            assert b["channels"] == ["google_ads"] and b["platform"] == "google" and any("PAUSED" in x for x in b["external"]), b
            labels = " | ".join(s["label"] if "label" in s else str(s) for s in v["plan"]["steps"])
            assert "Google" in labels and "Meta" not in labels, labels
            GE.drive(gid); GE.approve_plan(OWNER, gid, v["version"]); GE.drive(gid); v = GE.view(OWNER, gid)
            st = {s["kind"]: s["status"] for s in v["plan"]["steps"]}
            assert st["ads_account"] == "done" and st["ads_spec"] == "done" and st["ads_card"] == "done", st
            act = db.q("SELECT * FROM ex_actions WHERE area='google_ads' AND op='launch'", one=True)
            assert act and act["status"] == "awaiting" and ads.mutates == []                          # one spend card, the ad account untouched
            assert not db.q("SELECT name FROM sqlite_master WHERE name='meta_actions'") or db.q("SELECT COUNT(*) n FROM meta_actions", one=True)["n"] == 0
            d = hub.decide(act["id"], "approved", OWNER); assert d["status"] == "done", d
            GE.drive(gid, at=time.time() + 120); v = GE.view(OWNER, gid)
            assert {s for _, _, s in ads.statuses()} == {"PAUSED"}
            follow = next(s for s in v["plan"]["steps"] if s["kind"] == "ads_follow")
            assert follow["status"] == "done" and v["status"] == "completed", (follow["status"], v["status"], v.get("evaluation"))
            assert v["evaluation"]["counts"]["campaigns_read_back"] == 1
        finally: GA.unregister("physio-G10")
    assert env.violations == []
