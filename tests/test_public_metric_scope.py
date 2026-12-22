"""A store's published case study is not a member account read. Offline DEMO only."""
import json

import pytest

from operator_ai import agent, llm, tenancy, threads, workers
from operator_ai.turn_evidence import Evidence, WEB
from tests.audit596_kit import model_off
from tests.exec_fakes import tenant

URL = "https://demo-shop.example/case-study"
PAGE = "We had 187 leads. We made 41 sales. Our ad spend was $629."
BRIEF = "Compare my account with this store. My CRM is disconnected."
PUBLIC = {"leads": 187, "sales": 41, "spend": 629}
UNKNOWN = dict.fromkeys(PUBLIC)


def public_read(proof, name="browse"):
    proof.member_input(BRIEF, current=True)
    proof.result("crm_contacts", {"status": "disconnected"})
    if name == "browse":
        proof.result(name, {"url": URL, "page_text": PAGE})
    else:
        proof.result(name, {"sources": [{"url": URL, "snippet": PAGE}]})


@pytest.mark.parametrize("name", sorted(WEB))
def test_public_read_never_proves_account_totals(name):
    proof = Evidence(31)
    public_read(proof, name)
    assert proof.calls[-1] == {"name": name, "status": "ok"}
    assert proof.check(URL) == URL
    assert proof.checked_report(PUBLIC) == UNKNOWN
    assert proof.checked_report({"current_client": PUBLIC}) == {"current_client": UNKNOWN}
    for claim in ("You had 187 leads.", "You had 41 sales.", "Your ad spend was $629.",
                  "The current client had 41 sales.", "Sales: 41", "Our CRM had 187 leads."):
        assert proof.check(claim) != claim


@pytest.mark.parametrize("kind", ["research", "web_search", "browse"])
def test_direct_observation_keeps_public_attribution(kind):
    proof = Evidence(32)
    proof.record(kind, "ok", [{"url": URL, "text": PAGE}])
    for text in ("The competitor reported 187 leads and 41 sales.", "Their ad spend was $629.",
                 "They had 41 sales.", "Your competitor reported 187 leads.", "I researched the website."):
        assert proof.check(text) == text
    assert "187" not in proof.check("The competitor reported 187 sales.")
    assert "629" not in proof.check("Your ad spend was $629.")
    assert "41" not in proof.check("The competitor confirmed you had 41 sales.")


@pytest.mark.parametrize("web_first", [False, True])
def test_active_and_external_metrics_are_independent(web_first):
    proof = Evidence(33)
    own = {"spend": "$108", "leads": 12, "sales": 0}
    if web_first:
        public_read(proof)
    proof.result("ads_analyse", own)
    if not web_first:
        public_read(proof)
    text = "You had 12 leads and the competitor reported 187 leads. You had 0 sales."
    assert proof.check(text) == text
    assert proof.checked_report(own) == own
    assert proof.checked_report(PUBLIC) == UNKNOWN
    assert "187" not in proof.check("You had 187 leads and the competitor reported 12 leads.")
    assert "41" not in proof.check("The competitor reported 187 leads and you had 41 sales.")
    assert "41" not in proof.check("Your sales were 41, like the competitor.")
    report = {"competitor": PUBLIC, "current_client": PUBLIC}
    assert proof.checked_report(report) == {"competitor": PUBLIC, "current_client": UNKNOWN}


def test_identical_member_value_needs_independent_evidence():
    proof = Evidence(34)
    public_read(proof)
    assert "41" not in proof.check("You had 41 sales.")
    proof.member_input("We had 41 sales.", current=True)
    assert proof.check("You had 41 sales.") == "You had 41 sales."
    assert "187" not in proof.check("You had 187 leads.")
    example = "Illustrative example: you had 187 leads."
    assert proof.check(example) == example


def test_failed_web_read_never_supplies_facts():
    proof = Evidence(35)
    proof.result("browse", {"page_text": PAGE, "url": URL, "status": "timeout"})
    assert URL not in proof.check(URL)
    assert "187" not in proof.check("The competitor reported 187 leads.")
    assert proof.checked_report(PUBLIC) == UNKNOWN


@pytest.mark.parametrize("width", [0, 1, 17, 512])
def test_account_claim_cannot_reach_chat_or_history(monkeypatch, width):
    model_off(monkeypatch)
    user = {"role": "student", "username": "DEMO-research-scope"}
    raw = "Your ad spend was $629. You had 187 leads. You had 41 sales. Compare checkout steps."
    with tenancy.use(tenant()):
        workers.init()
        tid = agent.new_thread(user, "DEMO public data")
        threads.add_message(tid, "user", BRIEF)
        mid = threads.add_message(tid, "assistant", "", meta={"status": "running"})
        turn = agent.Turn(tid, mid, user)
        try:
            turn.user_text = BRIEF
            public_read(turn.evidence)
            if width:
                monkeypatch.setattr(llm, "stream", lambda *a, **k: iter(
                    raw[i:i + width] for i in range(0, len(raw), width)))
                turn.stream("", "", "")
            else:
                turn.say(raw, pace=False)
            turn.finish()
            saved = next(row for row in agent.thread_messages(tid) if row["id"] == mid)
            assert saved["meta"]["status"] == "done"
            emitted = "".join(e["text"] for e in turn.events if e["t"] == "delta")
            for answer in (saved["text"], emitted):
                assert "Compare checkout steps" in answer
                assert all(value not in answer for value in ("629", "187", "41"))
            assert turn.evidence.gate == "blocked"
            assert "demo-shop.example" not in json.dumps(turn.evidence.report())
        finally:
            agent._BUS.pop(turn.bk, None)


def test_internal_account_is_not_evidence_about_a_competitor():
    proof = Evidence(36)
    proof.result("ads_analyse", {"spend": "$629", "leads": 187, "sales": 41})
    assert proof.checked_report(PUBLIC) == PUBLIC
    assert proof.checked_report({"competitor": PUBLIC}) == {"competitor": UNKNOWN}
    assert "187" not in proof.check("The competitor reported 187 leads.")
    assert "41" not in proof.check("My competitor had 41 sales.")


@pytest.mark.parametrize("brief", [
    "My competitor had 187 leads. We had 12 leads.",
    "We had 12 leads and the competitor had 187 leads.",
    "A rival reported 187 leads, while we had 12 leads.",
])
def test_member_can_supply_both_sides_of_a_comparison(brief):
    proof = Evidence(37)
    proof.member_input(brief, current=True)
    assert proof.check("You had 12 leads.") == "You had 12 leads."
    claim = "The competitor reported 187 leads."
    assert proof.check(claim) == claim
    assert "187" not in proof.check("You had 187 leads.")
    assert "12" not in proof.check("The competitor reported 12 leads.")


@pytest.mark.parametrize("tool", ["ads_analyse", "crm_contacts"])
def test_failed_read_cannot_borrow_public_data(tool):
    proof = Evidence(38)
    public_read(proof, "web_search")
    proof.result(tool, {"status": "provider_outage", **PUBLIC})
    assert proof.checked_report(PUBLIC) == UNKNOWN
    assert "41" not in proof.check("Our CRM had 41 sales.")
    assert "187" not in proof.check("You had 187 leads.")
    assert proof.check(URL) == URL


@pytest.mark.parametrize("name", ["competitor", "rival", "competitors"])
def test_serialized_comparison_retains_scope_and_checks_free_text(name):
    proof = Evidence(39)
    public_read(proof)
    proof.result("ads_analyse", {"spend": "$108", "leads": 12, "sales": 0})
    own = {"leads": 12, "sales": 0, "spend": 108}
    good = {name: PUBLIC, "current_client": own}
    swapped = {name: own, "current_client": PUBLIC}
    assert json.loads(proof.check(json.dumps(good))) == good
    assert json.loads(proof.check(json.dumps(swapped))) == {name: UNKNOWN, "current_client": UNKNOWN}
    assert "187" not in proof.check(json.dumps({name: {}, "note": "You had 187 leads."}))
