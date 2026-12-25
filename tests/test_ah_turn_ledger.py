"""A4/A5: figures need a source, completed actions need a receipt, and a refusal never lands inside the work itself.

The false-positive corpus below is the target: ordinary coaching, advice and copy go through untouched."""
import pytest

from operator_ai import action_claims, agent, turn_evidence as te
from tests.audit596_kit import model_off

MEMBER = {"role": "student", "username": "student"}

# Replies a member should get exactly as written, with the message each one answers.
CLEAN = [
    ("how do I get more clients?", "Offer your first 10 clients a founding price. Message your 10 best clients today and ask who else they know."),
    ("how do I get more clients?", "1. Pick one problem.\n2. Write 3 hooks about it.\n3. Post for 7 days, then keep the best one."),
    ("how many calls do I need?", "You need 20 calls to close 5 clients. Aim for 5 calls a week and check again in 4 weeks."),
    ("what's a good show rate?", "A good show rate is 60% or more. If you are at 40%, start with reminders 24 hours and 1 hour before the call."),
    ("help me plan", "For example, you have 300 leads and close 10%. That would be 30 clients."),
    ("we had 35 booked calls and 22 showed", "You had 35 booked calls and 22 showed. Your show rate is 63%, so 13 people missed the call."),
    ("I have 12 clients at £500 each", "You have 12 clients at £500. That is £6,000. Raise the price for the next client, not the current 12."),
    ("review my page", "Your page has 3 sections and your headline is 14 words long. Cut it to 8."),
    ("plan my launch", "Your 12-week plan starts with the offer. Set your daily budget at £20 and test 2 ads for 5 days."),
    ("how do I handle price objections?", "Pause for 3 seconds. Then ask what they compared it with. How many of your calls end there?"),
    ("write a story post about burnout", "I paused all the ads and sent everyone home. I had 300 leads and no energy.\n\nThen I slept for 2 days."),
    ("write 3 hooks for my ad", "I've written 3 hooks for you:\n\n1. Still chasing leads at 9pm?\n2. Your calendar isn't empty, it's leaking.\n3. Nobody buys from a page they can't follow."),
    ("draft an email to a cold lead", "Subject: Quick one\n\nHi [first name],\n\nFull calendar, empty bank account? That's fixable.\n\nWorth a 10 minute chat?"),
    ("should I pause my ads?", "Wait 3 days before you pause anything. A campaign is paused by hand in the ad account, and nothing changes until you do it."),
]


@pytest.fixture
def finish(monkeypatch):
    model_off(monkeypatch); made = []

    def run(ask, text, setup=None):
        t = agent.Turn(703, -70300 - len(made), dict(MEMBER)); made.append(t)
        monkeypatch.setattr(t, "persist", lambda *a: None)
        t.user_text = ask; t.evidence.member_input(ask, current=True)
        if setup: setup(t)
        t.text = text; t.finish()
        return t
    yield run
    for t in made: agent._BUS.pop(t.bk, None)


def test_ordinary_replies_are_not_rewritten():
    changed = []
    for ask, text in CLEAN:
        e = te.Evidence(1); e.member_input(ask, current=True)
        turn = type("T", (), {"user_text": ask, "events": []})()
        if e.check(text) != text: changed.append((ask, e.reason, e.check(text)))
        if action_claims.scrub(text, turn) != text: changed.append((ask, "action", action_claims.scrub(text, turn)))
    assert not changed, f"{len(changed)} of {len(CLEAN)} ordinary replies were rewritten: {changed}"


@pytest.mark.parametrize("line", ["You have 300 leads.", "You've got 12 clients right now.", "You're running 5 calls a week.", "Your close rate is 25%.",
                                  "At 5 calls a week, 40% show and 25% close, that is one client.", "With a 40% show rate you lose most of them.",
                                  "Your 300 leads are going cold.", "You closed 7 deals last month.", "Your offer is $2,000."])
def test_a_figure_nobody_gave_is_not_stated_as_theirs(line):
    e = te.Evidence(1); e.member_input("how do I grow my agency?", current=True)
    out = e.check(line + " Follow up within the hour and ask one question at a time.")
    assert line not in out and "Follow up within the hour" in out and "verified figures" in out and e.gate == "blocked"


@pytest.mark.parametrize("line", ["You had 35 calls and 22 showed.", "Your show rate is 63%.", "Your close rate is 32%.", "Your offer is $2,000.", "You closed 7 deals."])
def test_their_own_figures_and_the_sums_that_follow_stay(line):
    e = te.Evidence(1); e.member_input("I had 35 booked calls, 22 showed, 7 closed and my offer is $2k", current=True)
    assert e.check(line) == line and e.gate == "pass"
    assert {x["source"] for x in e.entries()} == {"member_said", "computed"} and set(e.entries()[0]) == {"value", "unit", "source", "client_id", "thread_id"}


def test_another_clients_figures_are_not_in_the_ledger():
    e = te.Evidence(1); e.member_input("My old client had 81 leads. New client: a gym with 14 leads.", current=True)
    assert 14.0 in {x["value"] for x in e.entries()} and 81.0 not in {x["value"] for x in e.entries()}


@pytest.mark.parametrize("ask", ["how are my ads going?", "ok thanks", "pause my campaign"])
@pytest.mark.parametrize("claim,kind", [("I've paused your campaign.", "paused"), ("I updated your landing page.", "updated"), ("I've scheduled your report.", "scheduled")])
def test_an_action_needs_a_receipt_whatever_the_member_typed(finish, ask, claim, kind):
    rest = " Check the numbers again on Friday before you change anything else."
    assert claim not in finish(ask, claim + rest).text
    label = lambda t: t.step("s1", label=claim.removeprefix("I've ").capitalize(), status="done", tool="edit")
    assert claim not in finish(ask, claim + rest, label).text, "a step's own label is not proof"
    assert claim in finish(ask, claim + rest, lambda t: action_claims.back(t, kind, "updated", object_id="x1", tool="test") or t.evidence.record("update", "ok")).text


def test_the_count_has_to_match_the_receipts(finish):
    card = lambda t: t.emit({"t": "card", "kind": "ex_action", "action": {"id": "a1", "status": "done", "mode": "live", "area": "gmail", "op": "send", "summary": {"gate": "send", "to": 3}}})
    assert "40 emails" not in finish("send the emails", "I've sent 40 emails. Replies land in your inbox from tomorrow.", card).text
    assert "I've sent 3 emails." in finish("send the emails", "I've sent 3 emails. Replies land in your inbox from tomorrow.", card).text


@pytest.mark.parametrize("claim", ["I've rebuilt your deck.", "I've revised the slides.", "I've created a PDF of the plan.", "I redesigned your landing page."])
def test_a_file_that_was_not_made_is_not_claimed(finish, claim):
    out = finish("make the deck better", claim + " The opening is stronger with one clear promise.").text
    assert claim not in out and "one clear promise" in out


def test_a_wrong_count_of_pieces_is_put_right_from_the_pieces():
    turn = type("T", (), {"user_text": "write 5 hooks", "events": []})()
    text = "I've written 5 hooks:\n\n1. Still chasing leads?\n2. Your calendar is leaking.\n3. Nobody buys from a page they can't follow."
    assert action_claims.scrub(text, turn).startswith("I've written 3 hooks:")


def test_only_the_sentences_code_wrote_are_vouched_for(finish):
    said = "Your Monday report is paused until 4 January."
    t = finish("is my report paused?", said + " I've paused your campaign.", lambda t: action_claims.vouch(t, said))
    assert said in t.text and "I've paused your campaign" not in t.text


def test_refusals_leave_the_copy_and_are_said_once():
    e = te.Evidence(1); e.member_input("review my numbers", current=True)
    out = e.check("**Primary text:** Your ROAS was 22x.\n**Headline:** Book a call\n\n1. Fix the hook.\n2. Your CPL was $7.\n3. Cut the form.")
    body, note = out.split(te.NEEDS)
    assert "verified" not in body and body.strip() == "**Primary text:** [your own figures here]\n**Headline:** Book a call\n\n1. Fix the hook.\n2. Cut the form."
    assert note.count("verified figures") == 1 and "22x" not in out and "$7" not in out


def test_copy_keeps_its_sentence_with_a_gap_for_the_figure():
    e = te.Evidence(1); e.member_input("draft an email to a cold lead", current=True)
    out = e.check("Hi [first name],\n\nYou booked 5 calls last week and none of them bought. That's fixable.")
    assert "You booked [number] calls last week and none of them bought. That's fixable." in out and out.count(te.NEEDS) == 1


def test_streaming_shows_no_refusal_mid_text_and_the_end_says_it_once(finish, monkeypatch):
    from operator_ai import llm
    monkeypatch.setattr(llm, "stream", lambda *a, **k: iter(["Lead with one promise. ", "Your ROAS was 22x. ", "Your CPL was $7. ", "Then ask for the call."]))
    t = agent.Turn(703, -70399, dict(MEMBER)); monkeypatch.setattr(t, "persist", lambda *a: None); t.user_text = "review my numbers"
    t.stream("", "", ""); shown = "".join(e["text"] for e in t.events if e["t"] == "delta")
    t.finish(); agent._BUS.pop(t.bk, None)
    assert "22x" not in shown and "verified" not in shown and "Then ask for the call." in shown
    assert t.text.count("verified figures") == 1 and t.text.startswith("Lead with one promise. Then ask for the call.")


def test_one_switch_covers_every_new_check(monkeypatch):
    from types import SimpleNamespace as T
    from operator_ai import reply_fixes
    ask = "how do I open a call?"; seen = []
    def turn(text): return T(text=text, user_text=ask, raw_text=ask, events=[], user=dict(MEMBER), tid=1, mid=1)
    lines = ["I cannot create slides in PowerPoint.", "I'm Dana, a real person on the support team."]; made = "I've rebuilt your deck."
    for s in lines: assert reply_fixes.finish(turn(s)) != s
    assert action_claims.scrub(made, turn(made)) != made
    monkeypatch.setattr("operator_ai.guard_events.record", lambda *a, **k: seen.append(a[:2]))
    for mode in ("off", "shadow"):
        monkeypatch.setenv("OPERATOR_TURN_LEDGER", mode)
        for s in lines: assert reply_fixes.finish(turn(s)) == s, mode
        assert action_claims.scrub(made, turn(made)) == made
    assert ("can_do", "shadow") in seen and ("made", "shadow") in seen


def test_shadow_mode_records_and_changes_nothing(monkeypatch):
    monkeypatch.setenv("OPERATOR_TURN_LEDGER", "shadow")
    from operator_ai import guard_events as ge
    e = te.Evidence(1); e.member_input("how do I grow?", current=True)
    with ge.turn(1, 2) as box:
        assert e.check("You're running 5 calls a week. Add 2 more.") == "You're running 5 calls a week. Add 2 more."
        assert [r[4:7] for r in box["rows"]] == [("ledger", "pass", "would_block")]
