"""DEMO reporting periods must never stand in for missing outcomes."""
import json

import pytest

from operator_ai import agent, llm, tenancy, threads, workers
from operator_ai.turn_evidence import Evidence
from tests.audit596_kit import model_off
from tests.exec_fakes import tenant


@pytest.mark.parametrize("request_text,key,period", [
    ("Check our sales over the past 7 days.", "sales", 7),
    ("Fetch my CRM contacts from the last 14 days.", "contacts", 14),
    ("Report my leads for the last 30 days.", "leads", 30),
    ("Review 7 days of sales.", "sales", 7),
    ("Get sales for December 2026.", "sales", 2026),
    ("Check our bookings in 2026.", "bookings", 2026),
    ("Give me a 28-day breakdown of leads.", "leads", 28),
    ("Show my CRM contacts over 48 hours.", "contacts", 48),
    ("Summarize our sales from the last 3 months.", "sales", 3),
    ("Look up my leads for the last 2 weeks.", "leads", 2),
    ("Report sales on 2026-12-17.", "sales", 17),
    ("Get our sales for Q4 2026.", "sales", 2026),
    ("Check my sales for Dec 17, 2026.", "sales", 17),
    ("Check my leads for December 17.", "leads", 17),
    ("Get my last 30d sales.", "sales", 30),
    ("Check my leads for 17 Dec 2026.", "leads", 17),
    ("Check sales from 1 to 7 days ago.", "sales", 1),
    ("Get sales in the last 24 hrs.", "sales", 24),
])
@pytest.mark.parametrize("status", ["timeout", "empty"])
def test_period_does_not_prove_a_total(request_text, key, period, status):
    e = Evidence(1)
    e.member_input(request_text, current=True)
    e.result("crm_contacts", {"status": status})
    claim = f"Your {key} were {period}."
    assert e.check(claim) != claim
    assert json.loads(e.check(json.dumps({key: period}))) == {key: None}


def test_followup_does_not_turn_request_into_evidence():
    e = Evidence(2)
    e.member_input("What was the total?", current=True)
    e.history(["Report CRM contacts for the last 14 days."])
    assert e.checked_report({"contacts": 14}) == {"contacts": None}


def test_period_cannot_generate_a_derived_rate():
    e = Evidence(3)
    e.member_input("We spent $70. Check leads 7 days.", current=True)
    assert e.checked_report({"adSpend": 70, "leads": 7, "cpl": 10}) == {
        "adSpend": 70, "leads": None, "cpl": None,
    }


@pytest.mark.parametrize("count", [0, 7, 19, 2026])
def test_verified_total_is_preserved_alongside_window(count):
    e = Evidence(4)
    e.member_input("Check my CRM contacts for the last 7 days.", current=True)
    e.result("crm_contacts", {"ok": True, "count": count})
    claim = f"You had {count} contacts in the last 7 days."
    assert e.check(claim) == claim
    assert e.checked_report({"contacts": count}) == {"contacts": count}
    if count != 7:
        assert e.checked_report({"contacts": 7}) == {"contacts": None}


@pytest.mark.parametrize("message,expected", [
    ("We had 2026 leads.", {"leads": 2026}),
    ("We spent $4052 for 2026 leads.", {"adSpend": 4052, "leads": 2026, "cpl": 2}),
    ("We spent $2026 on 2 leads.", {"adSpend": 2026, "leads": 2, "cpl": 1013}),
    ("We had 0 sales over the past 7 days.", {"sales": 0}),
    ("Over the last 7 days we had 7 leads.", {"leads": 7}),
    ("We had 12 sales in 2026.", {"sales": 12}),
    ("In December 2026 we had 17 sales.", {"sales": 17}),
    ("We spent $140 on 20 leads over 7 days.", {"leads": 20, "adSpend": 140, "cpl": 7}),
])
def test_stated_results_remain_valid(message, expected):
    e = Evidence(5)
    e.member_input(message, current=True)
    assert e.checked_report(expected) == expected


@pytest.mark.parametrize("width", [1, 128])
def test_stream_and_saved_reply_after_timeout(monkeypatch, width):
    model_off(monkeypatch)
    user = {"role": "student", "username": "DEMO-report"}
    question = "Check my CRM contacts from the last 14 days."
    draft = "Your contacts were 14."
    monkeypatch.setattr(llm, "stream", lambda *a, **k: iter(
        draft[i:i + width] for i in range(0, len(draft), width)))
    with tenancy.use(tenant()):
        workers.init()
        tid = agent.new_thread(user, "DEMO contact count")
        threads.add_message(tid, "user", question)
        mid = threads.add_message(tid, "assistant", "", meta={"status": "running"})
        event = agent.Turn(tid, mid, user)
        try:
            event.user_text = question
            event.evidence.member_input(question, current=True)
            event.evidence.result("crm_contacts", {"status": "timeout"})
            event.stream("", "", "")
            event.finish()
            saved = next(row for row in agent.thread_messages(tid) if row["id"] == mid)
            emitted = "".join(x["text"] for x in event.events if x["t"] == "delta")
            assert saved["meta"]["status"] == "done"
            assert emitted.strip() and emitted == saved["text"] == event.text
            assert "14" not in emitted and "verified figures" in emitted
        finally:
            agent._BUS.pop(event.bk, None)
