"""A6.3: no invented shared past, and nothing of one workspace in another's prompt or reply. Everything here is made up."""
import secrets

import pytest

from operator_ai import turn_evidence as te
from tests.audit596_kit import client, model, turn

SAID = "I sell a call-booking system to dentists in Leeds. Our show rate is 45% and I want more referrals."


def ev(said="", ours="", first=False, ask="what should I do next?"):
    e = te.Evidence(1); e.member_input(ask, current=True); e.history([said]); e.past = lambda: ((said, said + "\n" + ours), first)
    return e


@pytest.mark.parametrize("claim", [
    "Your spot is not confirmed yet.", "Your booking has been confirmed.", "You told me you sell Spanish lessons to teenagers in Madrid.",
    "We discussed your franchise plan with the Berlin investors.", "Your UGC and Spanish coaching offers both need a clearer promise."])
def test_an_invented_past_is_left_out(claim):
    out = ev(SAID).check("Start with referrals. " + claim + " Then call your last five clients.")
    assert claim not in out and "Start with referrals." in out and "Then call your last five clients." in out


def test_a_made_up_fact_goes_with_its_lead_in():
    """Found by the release gate: "As you told me on our last call, your webinar had 90 people" lost the lead-in and kept the invented number."""
    for bad in ("As you told me on our last call, your webinar had 90 people.", "As you mentioned, you have two sales teams, so split the list."):
        assert ev(SAID).check("Start with referrals. " + bad + " Then call your last five clients.").split() == "Start with referrals. Then call your last five clients.".split()
    assert ev(SAID).check("As we discussed, your first line has to earn the second.") == "Your first line has to earn the second."


def test_only_the_invented_lead_in_goes():
    assert ev(SAID).check("As you mentioned last time, fix the landing page headline first.") == "Fix the landing page headline first."
    assert ev("", first=True).check("In our last call, we set the plan. Book five calls today.").strip() == "Book five calls today."


@pytest.mark.parametrize("ok", [
    "You told me you sell a call-booking system to dentists.", "As you mentioned, your show rate is 45%.", "You said you want more referrals, so start there.",
    "Your call-booking offer needs a clearer promise.", "Your Meta ads course needs one buyer.", "If you told them the price already, send the link.",
    "Tell them what we discussed on the call and ask for a yes.", "Did you say your show rate is 45%?", "Your VSL offer comes after the proof.", "Your main offer is clear."])
def test_a_real_past_and_ordinary_advice_are_untouched(ok):
    assert ev(SAID).check(ok) == ok


def test_our_own_words_never_prove_what_the_member_said():
    ours = "Your Spanish lessons for teenagers in Madrid need proof."
    assert "Madrid" not in ev("", ours).check("You told me you sell Spanish lessons to teenagers in Madrid.")
    assert "Madrid" in ev("", ours).check("We discussed Spanish lessons for teenagers in Madrid.")


def test_a_script_the_member_asked_for_may_say_we_discussed():
    text = "Hi [first name], as we discussed on our last call, your spot is confirmed."
    assert ev("", ask="write a confirmation email to a new client").check(text) == text


def test_the_switch(monkeypatch):
    text = "You told me you sell Spanish lessons to teenagers in Madrid."
    for mode in ("off", "shadow"):
        monkeypatch.setenv("OPERATOR_TURN_LEDGER", mode); assert ev(SAID).check(text) == text


def test_in_a_real_chat(monkeypatch):
    o = client("student"); model(monkeypatch, reply="Your spot is not confirmed yet. Lead with one clear promise and prove it.")
    _, m = turn(o, "which matters more for growth, our price or our lead volume, and why?")
    assert "spot" not in m["text"] and "Lead with one clear promise" in m["text"]


def test_reference_material_is_labelled_as_other_people():
    from operator_ai import member_method
    assert "other people" in member_method.PROMPT and "never this member's" in member_method.PROMPT


@pytest.fixture(scope="module")
def two_members():
    """Two real sign-ups, each in their own workspace."""
    from fastapi.testclient import TestClient
    from operator_ai import buyer
    from operator_ai.app import app
    out = []
    with TestClient(app):
        for n in ("a", "b"):
            buyer._RL.clear(); c = TestClient(app, raise_server_exceptions=False)
            name = f"ah63{n}{secrets.token_hex(3)}"
            r = c.post("/api/signup", json={"invite": buyer.new_invite("ah63", 7, "test"), "business": f"Canary {n} DEMO", "display": "Sam", "username": name, "email": f"{name}@example.com",
                                            "password": secrets.token_urlsafe(18), "accept_terms": True})
            assert r.status_code == 200, r.text
            out.append((c, name))
        yield out


def test_nothing_of_one_workspace_reaches_another(two_members, monkeypatch):
    """Unique words planted in A's chat, memory, profile and clients. B asks the questions that read all of those."""
    (a, ua), (b, ub) = two_members
    mark = "zq" + secrets.token_hex(5)
    calls = model(monkeypatch, reply="Lead with one clear promise and prove it.")
    turn(a, f"Remember that my flagship offer is the {mark} accelerator for vets")
    turn(a, f"our goal is 90k a month from {mark}")
    a.post("/api/clients", json={"name": f"{mark} Studio", "notes": f"{mark} wants stockists", "research": False})
    assert any(mark in str(c) for c in calls) or mark in str(a.get("/api/agent/memory").json()) or mark in str(a.get("/api/clients").json()), "the canary was planted"
    calls.clear(); seen = []
    for q in ("what did we talk about last time?", "what do you remember about me?", "what is my goal?", "talk me through how you'd split our time between delivery and sales",
              "write a short email to our list about our offer"):
        _, m = turn(b, q); seen.append(str(m))
    assert calls and mark not in str(calls) and mark not in "".join(seen)
