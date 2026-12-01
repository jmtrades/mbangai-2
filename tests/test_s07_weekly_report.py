"""S7 [HIGH] (sandbox wiring run, 1 Dec 2026): the weekly report includes GoHighLevel and Google Ads.

At 596beae5, with GoHighLevel live (2 appointments, 2 opportunities this week), the report said "Calls booked on your calendar:
no record (your connected calendar)", had no pipeline by stage, no GoHighLevel source, and no Google Ads spend even when the
google_ads area was connected."""
import pytest
from operator_ai import db, weekly_report as WR
from tests import sbx_kit as K


def _by(nums): return {x["name"]: x for x in nums}


def _connect_ads():
    from operator_ai import connections, settings, exec_hub as hub
    hub.load_areas()
    connections.save("google_ads", {"client_id": "cid-TEST.apps.googleusercontent.com", "client_secret": "fake-client-secret-not-a-real-one",
                                    "refresh_token": "fake-refresh-token-not-a-real-one", "customer_id": "111-222-3334"}, "test")
    settings.put("ex_live_google_ads", True, "test")


@pytest.fixture
def env(monkeypatch, standins):
    K.sandbox_env(monkeypatch); K.real_owner(); K.connect_ghl()
    yield standins


def test_weekly_report_includes_crm_and_ads(env):
    g, ads = env.ghl, env.gads
    with db.use(db.DB):
        _connect_ads()
        rep = WR.build("sbx-owner"); n = _by(rep["numbers"])
    src = "GoHighLevel (MBang AI Sandbox)"
    # GoHighLevel: the figures are the stand-in's fixtures exactly, each with its source
    assert n["GoHighLevel appointments booked"]["value"] == 2 and n["GoHighLevel appointments booked"]["source"].startswith(src)
    assert "TEST Strategy Call 2" in n["GoHighLevel appointments booked"]["source"]
    assert n["GoHighLevel open deals: TEST Sales Pipeline / New Lead"]["value"] == 1
    assert n["GoHighLevel open deals: TEST Sales Pipeline / Booked"]["value"] == 1
    assert n["GoHighLevel open deals: TEST Sales Pipeline / Won"]["value"] == 0                 # a measured zero is a measurement
    assert n["GoHighLevel new contacts"]["value"] == 0 and n["GoHighLevel deals won"]["value"] == 0
    # Google Ads: impressions, clicks, cost and conversions from the perf read, labelled with the customer id
    asrc = "Google Ads (customer 1112223334)"
    assert n["Google Ads impressions"]["value"] == 1200 and n["Google Ads clicks"]["value"] == 48
    assert n["Google Ads spend"]["value"] == "31.50" and n["Google Ads conversions"]["value"] == 3.0
    assert all(n[k]["source"].startswith(asrc) for k in ("Google Ads impressions", "Google Ads clicks", "Google Ads spend", "Google Ads conversions"))
    assert src in rep["markdown"] and asrc in rep["markdown"] and "| GoHighLevel open deals: TEST Sales Pipeline / New Lead | 1 |" in rep["markdown"]
    # they were really read
    assert g.sent("GET", "/calendars/events") and g.sent("GET", "/opportunities/search") and ads.sent("googleAds:searchStream")
    # a won deal and a new contact show up next time
    g.add_opp(g.jane, K.SG.STG_WON, "MBANG-TEST won deal", 900, status="won"); g.add_contact("MBANG-TEST New", "Today", "test+77@example.invalid", added_days_ago=0)
    with db.use(db.DB): n = _by(WR.numbers("sbx-owner"))
    assert n["GoHighLevel deals won"]["value"] == 1 and n["GoHighLevel value won"]["value"] == "900.00" and n["GoHighLevel new contacts"]["value"] == 1
    assert env.violations == []


def test_a_disconnected_source_says_not_connected(env):
    from operator_ai import connections, settings
    with db.use(db.DB):
        connections.clear("google_ads", "test")
        n = _by(WR.numbers("sbx-owner"))
        assert n["Google Ads spend"]["value"] == WR.NO_RECORD and "not connected" in n["Google Ads spend"]["note"]
        assert n["GoHighLevel appointments booked"]["value"] == 2                                       # GoHighLevel still is
        settings.put("live_ghl_enabled", False, "box"); settings.put("ex_live_ghl_full", False, "test")
        n = _by(WR.numbers("sbx-owner")); md = WR.build("sbx-owner")["markdown"]
        assert n["GoHighLevel appointments booked"]["value"] == WR.NO_RECORD and "not connected" in n["GoHighLevel appointments booked"]["note"]
        assert "GoHighLevel is not connected" in md and "Google Ads is not connected" in md
        assert "Google Calendar is not connected" in n["Calls booked on your calendar"].get("note", "Google Calendar is not connected")


def test_the_emailed_copy_stays_a_pending_draft(env):
    with db.use(db.DB):
        r = WR.deliver({"username": "sbx-report@example.invalid"}, manual=True)
        assert r["deliverable_id"] and r["queue_id"]
        q = db.q("SELECT status, body FROM queue WHERE id=?", (r["queue_id"],), one=True)
        assert q["status"] == "pending" and "GoHighLevel appointments booked: 2" in q["body"]
