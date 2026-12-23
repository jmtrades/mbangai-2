"""PR 61: filters that only run in a real member's workspace. They kept finished drafts and worked-out sums from members while the owner's
chat, which the v5 and v6 tests use, looked right. What they are there to stop is still stopped. Offline."""
import pytest
from operator_ai import agent, agent_lead, claim_check, ctx_scope, fallback, tenancy, turn_evidence

DRAFT = "Hi [first name], we go live at [time]. Here's your link again: [webinar link]\n\nBring one question."


@pytest.fixture(autouse=True)
def in_a_member_workspace(monkeypatch):
    monkeypatch.setattr(tenancy, "is_client", lambda *a, **k: True)
    monkeypatch.setattr(agent.Turn, "persist", lambda self, *a, **k: None)
    with ctx_scope.scoped(claim_check.WORKED, fallback.KEEP_SLOTS):
        claim_check.WORKED.set(""); fallback.KEEP_SLOTS.set(False); yield


def _turn(keep):
    t = agent.Turn(None, None, {"username": "nobody@example.com", "role": "owner"}); t.user_text = "write the reminder email for my webinar"
    if keep: t.keep_slots = True
    return t


def test_a_finished_draft_keeps_the_gaps_it_marks():
    t = _turn(True); t.say(DRAFT, pace=False); t.finish()
    for gap in ("[first name]", "[time]", "[webinar link]"): assert gap in t.text, t.text


def test_an_ordinary_reply_still_shows_no_placeholder():
    _turn(True).say(DRAFT, pace=False)            # an earlier draft in the same worker
    t = _turn(False); t.say("Lead with the problem. Then share [a client result]. Close with the offer.", pace=False)
    assert "[" not in t.text and "Close with the offer." in t.text, t.text


def test_model_noise_is_dropped_from_a_draft_too():
    fallback.KEEP_SLOTS.set(True)
    assert fallback.fill_placeholders("Hi [first name]. [placeholder]", {}).strip() == "Hi [first name]."


def test_a_worked_out_line_passes_and_an_invented_one_does_not():
    line = "Your campaigns made 7 sales from 99 leads."
    proof = turn_evidence.Evidence(None, member=True); proof.member_input("Which ad set do I kill?", current=True)
    assert "7 sales" not in proof.check(line)
    claim_check.worked_out("**Ad sets**\n" + line)
    out = proof.check(line + " Your campaigns made 41 sales last month.")
    assert "7 sales" in out and "41 sales" not in out, out


@pytest.mark.parametrize("ask", ["Write a cold DM for a UK dental implant clinic charging \u00a34,500 per implant", "write a cold email to dentists offering a free audit", "write a cold DM for gym owners"])
def test_a_kind_of_business_is_not_one_lead(ask): assert agent_lead.outreach_target(ask) is None


@pytest.mark.parametrize("ask, name", [("Draft outreach to Priya Shah at priya@lead.invalid about her studio", "Priya Shah"), ("write a cold email for Northside Studio", "Northside Studio"),
                                       ("draft outreach to sarah jones", "sarah jones"), ("draft an email to Summit Coaches", "Summit Coaches"), ("write a cold email to a dentist called Sam Lee", "a dentist called Sam Lee")])
def test_a_named_lead_still_gets_their_own_draft(ask, name): assert agent_lead.outreach_target(ask)["name"] == name
