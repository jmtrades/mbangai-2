import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from operator_ai import db, minis, voice, voice_agent as va, workers
from operator_ai.agents import coach


def offered():
    return {"stage": len(va.STEPS) + 1, "fields": {}, "slots": [{"label": "Wednesday at 2"}, {"label": "Thursday at 4"}]}


@pytest.fixture
def drafts(monkeypatch):
    created = []
    monkeypatch.setattr(va, "_booking_draft", lambda st, user: created.append(st["booked"]) or {"queue_id": len(created)})
    return created


@pytest.mark.parametrize("message", [
    "I'm not sure, neither of those works for me", "No, I can't do either one",
    "Yeah no, neither of those works", "Sorry, what was the second one again?",
    "ok can you do next Friday instead?", "how much does it cost? one thing first",
    "Not the first", "first or second?", "maybe later", "Yes", "No puedo el segundo",
])
def test_no_booking(message, drafts):
    out = va.setter_brain(offered(), message, "en", {})
    assert not drafts and not out["_state"].get("booked") and not out.get("_pending")


@pytest.mark.parametrize("message", ["Please take me off your list", "stop contacting me", "not for me, bye",
                                     "Ne m'appelez plus", "Non merci, ne m'appelez plus", "No me llames más"])
def test_stop(message, drafts):
    out = va.setter_brain(offered(), message, "en", {})
    assert out["_state"]["done"] and out["_state"]["outcome"] == "opted out"
    assert not drafts


@pytest.mark.parametrize("message,i", [("the first one", 0), ("Wednesday at 2", 0), ("the second please", 1), ("La segunda, por favor", 1)])
def test_pending(message, i, drafts):
    st = offered()
    out = va.setter_brain(st, message, "en", {})
    assert not drafts and not st.get("booked")
    va.complete_setter(out, {})
    va.complete_setter(out, {})
    assert drafts == [st["slots"][i]]


def test_interruption(monkeypatch, drafts):
    st = offered()
    record = {"status": "live", "mode": "setter", "transport": "local_audio", "consent_id": 1, "reserved_s": 60, "used_s": 0,
              "transcript": json.dumps([{"who": "state", "state": st}])}
    monkeypatch.setattr(voice, "_call", lambda *a: record)
    monkeypatch.setattr(db, "q", lambda *a, **k: {"revoked": False})
    writes = []
    monkeypatch.setattr(db, "x", lambda sql, args: writes.append(args))
    with pytest.raises(voice.Interrupted):
        voice.audio_turn(1, {}, "first", 1, abort=lambda: True)
    tr = json.loads(writes[-1][1])
    assert not drafts and voice._setter_state(tr) == st
    assert tr[-1]["who"] == "caller" and tr[-1]["interrupted"]


def test_rescue():
    leads = [{"name": "DEMO One", "status": "opted out"}, {"name": "DEMO Two", "notes": "asked us to stop messaging her"},
             {"name": "DEMO Three", "notes": "price too high, I think he will not buy"}]
    result = workers.sk_lead_rescue({"leads": leads}, {})
    assert [x["lead"] for x in result["leads"]] == ["DEMO Three"]
    assert len(result["skipped"]) == 2
    item = result["leads"][0]
    assert item["why"] == "money question" and "you asked" not in item["text"]


@pytest.fixture
def mini():
    db.init()
    minis.init()
    return minis.create("owner", "DEMO", topics=["sales"])["slug"]


@pytest.mark.parametrize("answer", ["Start with the offer [S13].", "I've flagged it for the team.", "_Built-in version (no AI used, no credits)._"])
def test_public(mini, monkeypatch, answer):
    monkeypatch.setattr(coach, "run", lambda *a, **k: {"answer": answer, "citations": [{"ref": "S13", "title": "DEMO"}]})
    out = minis.ask(mini, None, "How to improve sales?")
    assert out["answer"] and not ({"label", "citations"} & out.keys())
    assert all(s not in out["answer"] for s in ("S13", "flagged", "Built-in", "no AI"))
    assert "j.citations" not in minis.WIDGET_JS and "j.label" not in minis.WIDGET_JS


def test_repeat_submit(mini):
    def submit(i):
        return minis.capture(mini, "DEMO", "DEMO", "demo@example.invalid" if i else " DEMO@example.invalid ", True)
    with ThreadPoolExecutor(3) as pool:
        results = list(pool.map(submit, range(3)))
    assert results[0] == results[1] == results[2] == submit(4)
    assert results[0]["queue_id"]
    assert minis.capture(mini, "DEMO2", "DEMO", "demo@example.invalid", True)["lead_id"] != results[0]["lead_id"]
