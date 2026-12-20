"""DEMO voice setter. No external services, contacts or messages."""
import json

import pytest

from operator_ai import db, voice_agent as voice
from operator_ai.adapters import ghl
from tests.test_parity_v3 import client, _no_ai

USER = {"role": "setter", "username": "DEMO setter"}


def options():
    return [
        {"label": "Monday 1 June at 10 am", "demo": True},
        {"label": "Monday 1 June at 11 am", "demo": True},
    ]


def offered():
    return {"slots": options(), "stage": len(voice.STEPS) + 1}


@pytest.mark.parametrize("line", [
    "Maybe later", "yes", "ok", "Neither one works", "not the second one",
    "one or two?", "Monday", "1 June", "wait a second", "can you do two weeks later?",
    "another one", "one won't work", "what was the first one?", "not sure",
])
def test_unclear_or_negative_is_never_a_booking(monkeypatch, line):
    monkeypatch.setattr(voice, "_booking_draft", lambda *_: pytest.fail("unauthorised request"))
    out = voice.setter_brain(offered(), line, "en", USER)
    assert "booking" not in out and not out["_state"].get("booked")
    assert "nothing is booked" in out["answer"].lower()


@pytest.mark.parametrize("line,n", [("The first one works",0), ("Option 2",1), ("second",1), ("I'll take the earlier one, please.",0)])
def test_positive_slot_choice_is_precise(line, n):
    slots = options()
    assert voice._choice(line, slots) == slots[n]


def test_cannot_offer_expired_times_or_promise_unconfirmed_success(monkeypatch):
    monkeypatch.setattr(voice, "_slots", lambda: [])
    monkeypatch.setattr(voice, "_booking_draft", lambda *_: pytest.fail("stale time"))
    state = offered()
    out = voice.setter_brain(state, "The first one works", "en", USER)
    assert "booking" not in out and out["_state"]["slots"] == [] and "Nothing is booked" in out["answer"]
    monkeypatch.setattr(voice, "_slots", lambda: options()[:1])
    out = voice.setter_brain(out["_state"], "try again", "en", USER)
    assert out["label"] == "offering one free slot"
    monkeypatch.setattr(voice, "_still_free", lambda _: True)
    monkeypatch.setattr(voice, "_booking_draft", lambda *_: {"queue_id": None})
    out = voice.setter_brain(out["_state"], "yes", "en", USER)
    assert "booking" not in out and out["label"] == "request not saved" and not out["_state"].get("done")


@pytest.mark.parametrize("words", ["no me llames", "Do not contact me", "Don’t call again", "stop", "Opt out", "Please remove my number"])
def test_phone_optouts_persist_over_handoff_and_booking(words):
    out = voice.setter_brain(offered(), f"{words}. I need a human.", "en", USER)
    assert out["label"] == "opt-out respected"
    assert not out["_state"]["slots"]
    after = voice.setter_brain(out["_state"], "second", "en", USER)
    assert "booking" not in after and "touch" not in after["answer"]


def test_human_handoff_is_a_single_internal_review(monkeypatch):
    calls = _no_ai(monkeypatch)
    owner = client("owner")
    st = {**offered(), "review_source": "Voice session 123"}
    out = voice.setter_brain(st, "Could I speak to a person?", "en", USER)
    assert "transfer" in out["answer"] and out["_state"]["done"]
    qid = out["_state"]["pending_id"]
    row = db.q("SELECT * FROM queue WHERE id=?", (qid,), one=True)
    assert row["agent"] == "setter_review" and row["status"] == "pending"
    assert json.loads(row["meta"])["review_only"] and "Voice session 123" in row["body"]
    again = voice.setter_brain(out["_state"], "human please", "en", USER)
    assert again["_state"]["pending_id"] == qid
    path = f"/api/queue/{qid}/decide"
    assert client("setter").post(path, json={"decision": "approved"}).status_code == 403
    result = owner.post(path, json={"decision": "approved"}).json()
    assert "No contact was made" in result["delivery"] and calls == []


def test_withdraw_draft_only_for_this_conversation(monkeypatch):
    _no_ai(monkeypatch)
    monkeypatch.setattr(voice, "_still_free", lambda slot: True)
    states = []
    for _ in range(2):
        st = offered()
        st["slots"][0]["demo"] = False
        out = voice.setter_brain(st, "the first one", "en", USER)
        assert out["booking"]["review_only"] and "isn't confirmed" in out["answer"]
        states.append(out["_state"])
    cancelled = voice.setter_brain(states[0], "Please stop calling", "en", USER)
    assert "pending_id" not in cancelled["_state"]
    assert [db.q("SELECT status FROM queue WHERE id=?", (s["pending_id"],), one=True)["status"]
            for s in states] == ["rejected", "pending"]


def test_voice_practice_booking_cannot_switch_to_a_live_crm(monkeypatch):
    _no_ai(monkeypatch)
    client("owner")
    monkeypatch.setattr(ghl, "adapter", lambda: pytest.fail("no real account allowed"))
    slot = voice._slots()[0]
    assert slot["demo"]
    out = voice.setter_brain({"stage":len(voice.STEPS)+1, "slots":[slot]}, "first", "en", USER)
    assert "practice request" in out["answer"]
    qid = out["booking"]["queue_id"]
    decision = client("owner").post(f"/api/queue/{qid}/decide", json={"decision":"approved"})
    assert decision.status_code == 200 and "MOCK" in decision.json()["delivery"]


def test_spoken_greeting_keeps_disclosure_without_attribution():
    greeting = voice.greeting("coach")
    assert "an AI" in greeting and "transcript" in greeting
    assert all(term not in greeting.lower() for term in ("course", "programme", "lessons"))


def test_declining_consent_is_terminal_and_repeat_delivery_cannot_reopen(monkeypatch):
    from operator_ai.live import twilio
    _no_ai(monkeypatch)
    client("owner")
    form = {"CallSid": "DEMO-declined"}
    twilio.inbound_call(form, "")
    monkeypatch.setattr(voice, "start", lambda *_a, **_k: pytest.fail("did not consent"))
    for line in ("no", "yes"):
        r = twilio.call_turn({**form, "SpeechResult": line}, "")
        assert "<Hangup/>" in r and "<Gather" not in r


def test_phone_provider_fault_ends_once_without_reading_exception_to_caller(monkeypatch):
    from operator_ai.live import twilio
    _no_ai(monkeypatch)
    client("owner")
    form = {"CallSid": "DEMO-fault"}
    twilio.inbound_call(form, "")
    assert "<Gather" in twilio.call_turn({**form, "Digits": "1"}, "")
    seen = []
    def fail(*args, **kw):
        seen.append(True)
        raise ValueError("DEMO private diagnostics")
    monkeypatch.setattr(voice, "turn", fail)
    for _ in range(2):
        msg = twilio.call_turn({**form, "SpeechResult":"Hello"}, "")
        assert "<Hangup/>" in msg and "private" not in msg and "<Gather" not in msg
    assert len(seen) == 1


def test_phone_digit_two_selects_the_second_option_only_when_offered(monkeypatch):
    from operator_ai.live import twilio
    _no_ai(monkeypatch)
    client("owner")
    form = {"CallSid":"DEMO-keypad"}
    twilio.inbound_call(form, "")
    twilio.call_turn({**form, "Digits":"1"}, "")
    q = db.q("SELECT voice_sid FROM twilio_calls WHERE call_sid=?", (form["CallSid"],), one=True)
    st = {**offered(), "slots":voice._slots()}
    db.x("UPDATE voice_agent SET state=? WHERE sid=?", (json.dumps(st),q["voice_sid"]))
    result = twilio.call_turn({**form, "Digits":"2"}, "")
    assert st["slots"][1]["label"] in result and "practice" in result and "<Hangup/>" in result
    again = twilio.call_turn({**form, "Digits":"2"}, "")
    assert "practice" not in again and "<Gather" not in again


def test_member_launch_switch_covers_other_call_start_paths(monkeypatch):
    from fastapi import HTTPException
    from operator_ai import api_audio, api_calls, voice_provider
    monkeypatch.setattr(voice_provider, "member_blocked", lambda: True)
    for action in (lambda: api_calls.create({}, USER), lambda: api_audio.consent({}, USER),
                   lambda: api_audio.create({}, USER), lambda: api_calls.answer("DEMO", USER),
                   lambda: api_calls.reconnect("DEMO", USER), lambda: api_calls.resume("DEMO", USER),
                   lambda: api_calls.act("DEMO", {}, USER)):
        with pytest.raises(HTTPException) as exc:
            action()
        assert exc.value.status_code == 403


def test_member_voice_responses_do_not_expose_provider_or_source_internals(monkeypatch):
    from operator_ai import api_v5
    monkeypatch.setattr(api_v5, "_voice_gate", lambda: None)
    monkeypatch.setattr(api_v5, "_member_workspace", lambda: True)
    u = {"role":"owner", "username":"DEMO member"}
    monkeypatch.setattr(voice, "start", lambda *a: {"stt": {}, "tts": {}, "session_id": 1})
    monkeypatch.setattr(voice, "turn", lambda *a, **k: {"tts": {}, "citations": [{"title":"private"}], "answer":"Hello"})
    assert api_v5.va_start({"consent":True}, u) == {"session_id":1}
    assert api_v5.va_turn(1, {"text":"Hello"}, u) == {"citations":[], "answer":"Hello"}
