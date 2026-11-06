"""funnelpro CRM adapters: mocks only, demo-tagged, no outbound."""
from operator_ai.adapters import mock

def test_clickfunnels_mock_contact_and_funnel():
    cf = mock("clickfunnels")
    funnels = cf.list_funnels()
    assert funnels and funnels[0]["id"].startswith("cf_fun")
    c = cf.upsert_contact("ava@example.com", name="Ava Brooks", tags=["webinar"])
    assert c["id"].startswith("cf_DEMO_") and c["demo"] == 1
    o = cf.record_order(c["id"], "DEMO Strategy call", 0)
    assert o["status"] == "pending" and o["id"].startswith("cf_ord_DEMO_")

def test_hubspot_mock_deal_pipeline():
    hs = mock("hubspot")
    c = hs.upsert_contact("leo@example.com", firstname="Leo", lastname="Marsh")
    assert c["id"].startswith("hs_DEMO_")
    d = hs.create_deal(c["id"], "DEMO 12-week", 3000)
    assert d["stage"] == "appointmentscheduled"
    d2 = hs.move_deal(d["id"], "closedwon")
    assert d2["stage"] == "closedwon"

def test_activecampaign_mock_list():
    ac = mock("activecampaign")
    c = ac.upsert_contact("maya@example.com", first_name="Maya", last_name="Okafor", tags=["DEMO"])
    ac.add_to_list(c["id"])
    members = ac.list_contacts()
    assert any(m["email"] == "maya@example.com" for m in members)
