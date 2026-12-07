"""OAB-57 P3 (t932u): outbound AI setter call skeleton. Gates fail closed; nothing dials."""
import datetime as dt
from zoneinfo import ZoneInfo

import pytest

from operator_ai import voice_outbound as V

NOON = dt.datetime(2026, 12, 4, 12, 0, tzinfo=ZoneInfo("Europe/London")).timestamp()
LATE = dt.datetime(2026, 12, 4, 22, 30, tzinfo=ZoneInfo("Europe/London")).timestamp()
OK_REQ = {"to": "+447700900123", "tz": "Europe/London", "consent": True, "standing_approval": True}   # t991u: standing Auto-dial, no per-call tap


def test_phone_switch_off_blocks_even_with_approval_and_consent():
    r = V.request_call(OK_REQ, now=NOON)
    assert r["status"] == "blocked" and any(x.startswith("phone:") for x in r["reasons"]) and r["dialled"] is False


@pytest.fixture
def phone_on(monkeypatch):
    monkeypatch.setattr(V, "_phone_gate", lambda: {"ok": True, "reasons": []})


def test_all_gates_pass_is_ready_but_not_dialled(phone_on):
    r = V.request_call(OK_REQ, now=NOON)
    assert r["status"] == "ready_not_dialled" and r["reasons"] == [] and r["dialled"] is False
    with pytest.raises(NotImplementedError): V.dial(OK_REQ, now=NOON)


def test_each_gate_blocks(phone_on):
    cases = {
        "Auto-dial is off (no standing approval)": {**OK_REQ, "standing_approval": False, "approved": True},   # a per-call tap no longer counts
        "no prior consent to be called": {**OK_REQ, "consent": False},
        "the person opted out": {**OK_REQ, "opted_out": True},
        "the number is on the do-not-call list": {**OK_REQ, "dnc": True},
        "no valid phone number": {**OK_REQ, "to": "07700900123"},
    }
    for why, req in cases.items():
        r = V.request_call(req, now=NOON)
        assert r["status"] == "blocked" and why in r["reasons"], (why, r)
        with pytest.raises(PermissionError): V.dial(req, now=NOON)


def test_calling_hours(phone_on):
    r = V.request_call(OK_REQ, now=LATE)
    assert r["status"] == "blocked" and any("outside calling hours" in x for x in r["reasons"]) and r["next_allowed"] > LATE


def test_stream_twiml_barge_in_and_disclosure():
    x = V.stream_twiml("wss://example.test/voice/stream", "ref1")
    assert "<Connect><Stream url=\"wss://example.test/voice/stream\">" in x and 'name="call_ref"' in x
    with pytest.raises(ValueError): V.stream_twiml("https://example.test/x", "r")
    assert V.clear_message("MZ1") == {"event": "clear", "streamSid": "MZ1"}
    assert V.disclosure_reply("Acme", "are you a real person?") == "I'm an AI assistant calling on behalf of Acme."
    assert V.disclosure_reply("Acme", "what time is it?") is None
