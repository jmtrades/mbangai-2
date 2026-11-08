"""One member journey through the real orchestration and the real adapter code, with fake providers at the network boundary (tests/fakes.Wire).
CONTROLLED, not live-account proof: Google and GoHighLevel here are local fakes, so this says nothing about real accounts, scopes or delivery.
The same journey was walked through the actual web UI on 2026-11-09 with nothing connected (docs/MEMBER_JOURNEY_2026-11-09.md)."""
import pytest
from operator_ai import tenancy, db, settings, goal_engine as GE, auth
from tests.exec_fakes import tenant
from tests.fakes import Wire
from tests.test_goal_adapters_live import CrmWire, connect_calendar, connect_crm

MSG = "Get me 12 booked discovery calls a month for my physio clinic by 31 March"
OWNER = {"username": "journey-owner", "role": "owner"}


@pytest.fixture
def wire():
    w = CrmWire().install(); yield w; Wire.uninstall()


def _start():
    if not db.q("SELECT 1 FROM users WHERE username=?", (OWNER["username"],), one=True):
        auth.create_user(OWNER["username"], "owner", "Journey owner", pw="journey-test-password-1", demo=False)
    body = GE.chat_intake_body(GE.parse_chat_goal(MSG))
    v = GE.intake(OWNER, body)
    assert v["status"] == "needs_input" and v["questions"][0]["id"] == "q_offer" and v["evaluation"] is None    # asks only what it can't know
    v = GE.answer(OWNER, v["id"], "q_offer", text="Initial physio assessment")
    assert v["plan"]["version"] == 1
    return GE.approve_plan(OWNER, v["id"], 1)


def _steps(v): return {s["id"]: s for s in v["plan"]["steps"]}


def test_nothing_connected_is_reported_as_missing_credentials_with_no_card(wire):
    with tenancy.use(tenant()):
        v = _start(); GE.drive(v["id"]); v = GE.view(OWNER, v["id"]); s = _steps(v)
        crm = next(x for x in s.values() if "CRM fields" in x["label"] and "Create" in x["label"])
        assert crm["status"] in ("blocked", "failed") and "no CRM connected" in (crm.get("error") or "")
        assert not [n for n in v["approvals_needed"] if n["kind"] == "item"]                               # no card for a write that can't happen
        assert not db.q("SELECT 1 FROM queue WHERE kind='goal-external-change'", one=True)
        cal = next(x for x in s.values() if "assessment times" in x["label"])
        assert cal["status"] == "blocked" and "no calendar" in (cal.get("error") or "").lower()
    assert wire.ghl.requests == [] and wire.google.requests == [] and wire.stray == []


def test_connected_accounts_read_real_adapters_and_write_once_after_the_owners_card(wire):
    with tenancy.use(tenant()):
        connect_calendar(wire); settings.put("live_calendar_enabled", True, "test"); connect_crm(True)
        v = _start(); assert v["adapter"]["controlled"] is False and v["adapter"]["name"] == "system"
        GE.drive(v["id"]); v = GE.view(OWNER, v["id"])
        assert wire.ghl.posts() == []                                                                        # read only until the card is approved
        assert [r for r in wire.ghl.requests if r["method"] == "GET"]                                        # the real GHL adapter read the account
        items = [n for n in v["approvals_needed"] if n["kind"] == "item"]; assert len(items) == 1
        qid = items[0]["queue_id"]; db.decide(qid, "approved", by=OWNER["username"])
        GE.drive(v["id"], at=GE.now() + 61); v = GE.view(OWNER, v["id"])
        posted = sorted(p["json"]["name"] for p in wire.ghl.posts()); assert posted and len(posted) == len(set(posted))
        crm = next(x for x in _steps(v).values() if "Create" in x["label"] and "CRM fields" in x["label"]); assert crm["status"] == "done", crm
        n = len(wire.ghl.posts()); GE.drive(v["id"], at=GE.now() + 122); assert len(wire.ghl.posts()) == n     # no replay
        assert wire.stray == []


def test_a_rejected_card_writes_nothing(wire):
    with tenancy.use(tenant()):
        connect_crm(True); v = _start(); GE.drive(v["id"]); v = GE.view(OWNER, v["id"])
        qid = next(n for n in v["approvals_needed"] if n["kind"] == "item")["queue_id"]
        db.decide(qid, "rejected", by=OWNER["username"]); GE.drive(v["id"], at=GE.now() + 61)
        assert wire.ghl.posts() == []
