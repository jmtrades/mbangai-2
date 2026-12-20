"""Exercise real queue decisions and state changes, with outbound transport recorded locally."""

import json
import time
from types import SimpleNamespace

import pytest

from operator_ai import (
    auto_dial as dial,
    call_approval,
    call_bridge,
    db,
    settings,
    spend_guard,
)
from tests.test_api_exec import app  # noqa: F401
from tests.test_voice_video_autodial_t990u import NOON, P1, ad, ready, _on  # noqa: F401
from tests.test_autodial_crm_bridge import _Adapter

pytestmark = pytest.mark.real_guard

OWNER = {"username": "boss", "role": "owner"}


def _tap(qid, decision="approved", user=OWNER):
    with spend_guard.human_tap(user, "queue", f"queue:{qid}"):
        return db.decide(qid, decision, user["username"])


@pytest.fixture()
def pending(ready, monkeypatch):
    # Real queue + tap contract with a recording-only provider, no CRM network.
    ready.simulated = False
    _on()
    dial.record_optin(P1, "form", name="DEMO Test", tz="Europe/London")
    clock = SimpleNamespace(time=lambda: NOON)
    monkeypatch.setattr(call_approval, "time", clock)
    monkeypatch.setattr(
        db, "time", SimpleNamespace(time=lambda: NOON, monotonic=time.monotonic)
    )
    a = dial.attempt(P1, NOON)
    assert a["outcome"] == "awaiting" and not a["dialled"] and not ready.enrolled
    assert not dial.attempt(P1, NOON).get("queue_id")
    qid = a["queue_id"]
    assert (
        db.q("SELECT status FROM queue WHERE id=?", (qid,), one=True)["status"]
        == "pending"
    )
    yield ready, qid, clock
    db.x("DELETE FROM queue WHERE id=?", (qid,))


def test_single_owner_tap_for_one_crm_call(pending):
    crm, qid, _ = pending
    with pytest.raises(PermissionError):
        db.decide(qid, "approved")
    with pytest.raises(PermissionError):
        _tap(qid, user={"username": "other", "role": "student"})
    with pytest.raises(PermissionError):
        db.decide(qid, "approved", body="Edited instructions")
    assert not call_bridge.place({"phone": P1}, "form", p=crm)["placed"]
    assert not crm.enrolled
    item = _tap(qid)
    assert json.loads(item["meta"])["call_result"]["ok"]
    assert _tap(qid)["already_decided"]
    assert crm.enrolled == [("c_0123", "wf_test123")]


@pytest.mark.parametrize(
    "reason",
    ["dnc", "time", "changed", "pause", "kill", "crm_dnd", "reject", "late_stop"],
)
def test_hold_calls_after_changed_eligibility(pending, reason, monkeypatch):
    crm, qid, clock = pending
    if reason == "dnc":
        dial.add_dnc(P1, "asked")
    elif reason == "time":
        clock.time = lambda: NOON + 3601
    elif reason == "changed":
        settings.put(call_bridge.WORKFLOW_KEY, "another")
    elif reason == "pause":
        dial.set_standing(OWNER, False)
        _on()
    elif reason == "kill":
        dial.set_kill_switch(OWNER, True)
    elif reason == "crm_dnd":
        crm.dnd = True
    elif reason == "late_stop":

        def late(*a):
            dial.add_dnc(P1, "asked while checking")
            return {"id": "c_0123"}

        monkeypatch.setattr(crm, "find_or_create_contact", late)
    try:
        item = _tap(qid, "rejected" if reason == "reject" else "approved")
        assert not crm.enrolled
        if reason != "reject":
            assert item["status"] == "approved", list(json.loads(item["meta"]))
            assert not json.loads(item["meta"])["call_result"]["ok"]
    finally:
        if reason == "kill":
            dial.set_kill_switch(OWNER, False)


@pytest.mark.parametrize(
    "change",
    [
        {"contactId": "another"},
        {"locationId": "another"},
        {"direction": "inbound"},
        {"status": "ringing"},
        {"id": None},
    ],
)
def test_unrelated_call_never_counts_as_a_conversion(change):
    row = dict(
        {"id": "r1", "contactId": "c1", "createdAt": "2026-12-04T12:05:00Z"}, **change
    )
    provider = call_bridge.HighLevelProvider(
        _Adapter({"/voice-ai/dashboard/call-logs": {"callLogs": [row]}})
    )
    assert provider.call_result("c1", NOON - 60) is None


@pytest.mark.parametrize(
    "message",
    ["This is an airport", "I am not an AI assistant", "I'm not a virtual assistant"],
)
def test_disclosure_must_be_affirmative(message):
    p = call_bridge.HighLevelProvider(
        _Adapter({"/voice-ai/agents/a": {"welcomeMessage": message}})
    )
    assert not p.agent_discloses("a")


def test_failed_booking_is_not_booked():
    row = {
        "id": "r1",
        "contactId": "c1",
        "createdAt": "2026-12-04T12:05:00Z",
        "executedCallActions": [
            {"actionType": "APPOINTMENT_BOOKING", "success": False}
        ],
    }
    provider = call_bridge.HighLevelProvider(
        _Adapter({"/voice-ai/dashboard/call-logs": {"callLogs": [row]}})
    )
    assert provider.call_result("c1", NOON - 60)["outcome"] == "connected"
