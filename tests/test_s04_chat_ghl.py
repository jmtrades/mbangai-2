"""S4 [HIGH] (sandbox wiring run, 1 Dec 2026): GoHighLevel is a first-class data source for chat.

At 596beae5, with GoHighLevel connected and live (8 contacts, 2 deals, 2 appointments), these five turns made ZERO GoHighLevel
requests: a and e answered "no deals tracked here yet" from the in-app pipeline, b and c "Calendar booking isn't connected yet"
from the Google Calendar area, d "There are no open leads on record"."""
import re
import pytest
from operator_ai import db, exec_hub as hub
from tests import sbx_kit as K

A = "What's in my GoHighLevel pipeline right now? Show deals by stage."
B = "What free slots do I have on my GHL calendar this week?"
C = "Book MBANG-TEST Jane Full (test+2@example.invalid) for a strategy call in the next free slot on my GHL calendar. Prepare it for my approval."
D = "Draft follow-ups for GHL contacts who enquired but haven't booked. Don't send anything."
E = "Give me this week's pipeline report from GoHighLevel."


@pytest.fixture
def env(monkeypatch, standins):
    K.sandbox_env(monkeypatch); K.real_owner(); K.connect_ghl()
    monkeypatch.setattr(hub, "SYNC", True)
    yield standins


def _gets(g, contains): return [r for r in g.requests if r["method"] == "GET" and contains in r["path"]]


def test_chat_uses_connected_ghl(env):
    g = env.ghl; o = K.real_owner()
    # a) pipeline by stage, with the stand-in's real counts and the source named
    n0 = len(g.requests); _, m = K.turn(o, A)
    assert _gets(g, "/opportunities/pipelines") and _gets(g, "/opportunities/search"), m["text"]
    assert "From GoHighLevel (MBang AI Sandbox)" in m["text"] and "TEST Sales Pipeline" in m["text"]
    assert "New Lead 1" in m["text"] and "Booked 1" in m["text"] and "no deals tracked" not in m["text"]
    # b) free slots from GET /calendars/{id}/free-slots, in the workspace timezone, never invented
    _, m = K.turn(o, B)
    assert _gets(g, f"/calendars/{K.SG.CAL}/free-slots"), m["text"]
    assert _gets(g, "/free-slots")[-1]["params"].get("timezone") == "Europe/London"
    assert "TEST Strategy Call" in m["text"] and "isn't connected" not in m["text"]
    first = [s for day in g.free_slot_starts().values() for s in day][0]
    assert first[11:16] in m["text"], (first, m["text"])
    times = re.findall(r"\b\d{2}:\d{2}\b", m["text"])
    assert times and set(times) <= {s[11:16] for day in g.free_slot_starts().values() for s in day}      # only slots the API returned
    # c) exactly one booking card with the S3 wording; nothing is created
    appts = len(g.appts); _, m = K.turn(o, C)
    assert _gets(g, "/free-slots") and g.sent("POST", "/contacts/search")
    cards = [q for q in K.queue() if q["meta"].get("ex_action")]
    assert len(cards) == 1, (m["text"], cards)
    body = cards[0]["body"]
    assert "Nobody is notified" in body and "Calendar: TEST Strategy Call" in body and "MBANG-TEST Jane Full <test+2@example.invalid>" in body
    assert g.sent("POST", "/calendars/events/appointments") == [] and len(g.appts) == appts
    assert "approval" in m["text"].lower() and "Nobody is notified" in m["text"]
    with db.use(db.DB):
        a = db.q("SELECT payload FROM ex_actions WHERE id=?", (cards[0]["meta"]["ex_action"],), one=True)
    assert first[:16] in a["payload"]                                                                  # the next free slot the API returned
    # e) this week's report: stage counts, appointments and the source
    _, m = K.turn(o, E)
    assert _gets(g, "/calendars/events"), m["text"]
    assert "From GoHighLevel (MBang AI Sandbox)" in m["text"] and "New Lead 1" in m["text"] and "2 appointments booked" in m["text"]
    # every one of them really read GoHighLevel
    assert len(g.requests) > n0 and env.violations == []


def test_chat_follow_ups_read_ghl_contacts(env):
    """d) (shared with S5): the follow-up sweep reads GoHighLevel, drafts only, sends nothing."""
    g = env.ghl; o = K.real_owner()
    _, m = K.turn(o, D)
    assert g.sent("POST", "/contacts/search") or _gets(g, "/opportunities/search"), m["text"]
    assert "no open leads on record" not in m["text"] and "connect your CRM" not in m["text"]
    assert "GoHighLevel" in m["text"]
    assert g.sent("POST", "/conversations/messages") == [] and g.enrolments == []


def test_without_a_crm_the_in_app_routes_answer_and_ghl_named_says_not_connected(monkeypatch, standins):
    K.sandbox_env(monkeypatch); o = K.real_owner()
    from operator_ai import connections, settings
    with db.use(db.DB):
        for cid in ("ghl", "ghl_full"): connections.clear(cid, "test")
        settings.put("live_ghl_enabled", False, "box"); settings.put("ex_live_ghl_full", False, "test")
    _, m = K.turn(o, A)
    assert "GoHighLevel isn't connected" in m["text"] and standins.ghl.requests == []
