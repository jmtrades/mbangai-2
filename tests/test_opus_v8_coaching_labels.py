"""Item 16: a coaching answer says nothing about where it came from, keeps the space between its sentences, and gives as many things as
the member asked for."""
import re

import pytest
from operator_ai import agent, asked_items, member_face, source_net
from operator_ai.agents import coach
from tests.opus_v8_kit import BANNED, model, signed_up, turn, who  # noqa: F401

LIVE = "I want to hit £20k/mo with a £2.5k/mo retainer. How many clients do I need, and what are the top 2 things I should focus on this week?"
OLD_BP = "_Not from the lessons — best practice._"
OLD_FIG = "_The figures here (5%) are general rules of thumb, not from your course materials or your own numbers. Check them against yours._"
DRAFT = ("_From the model: goal maths._\n\n£20k ÷ £2.5k = 8 clients.\n\n" + OLD_BP + "\n\nFix the offer first, always._From the lessons: Offer design._For this week, "
         "pick one channel and post on it daily.\n\n" + OLD_FIG + "\n\nYour move today: write the offer in one line.")


def test_the_live_question(who, monkeypatch):
    role, c = who
    model(monkeypatch, chat=lambda s, u, js: {"covered": "partial", "answer": DRAFT, "gap_examples": []} if js else DRAFT)
    _, m = turn(c, LIVE)
    t = m["text"]
    assert "8 clients" in t, (role, t)
    assert not re.search(r"\bmodel\b|playbook|best practice, |not from", t, re.I) and not BANNED.search(t), (role, t)
    assert "always.For" not in t and "always.For" not in t.replace("\n", ""), (role, t)
    two = re.findall(r"(?m)^(?:\d\.|[-*]) (.+)$", t)
    assert len(two) == 2 and len(set(two)) == 2, (role, t)
    assert "_The figures here (5%) are general rules of thumb. Check them against your own numbers._" in t, (role, t)   # a whole note, both marks


def test_a_single_question_keeps_its_answer(signed_up, monkeypatch):
    a = "Call every booking the day before and send one reminder an hour ahead.\n\nYour move today: call tomorrow's bookings."
    model(monkeypatch, chat=lambda s, u, js: {"covered": "yes", "answer": a, "gap_examples": []} if js else a)
    _, m = turn(signed_up, "How do I get more people to show up to my sales calls?")
    assert "Call every booking the day before" in m["text"] and "Your move today:" in m["text"] and not re.search(r"(?m)^1\. ", m["text"]), m["text"]


def test_a_removed_label_leaves_a_space_and_a_capital():
    glued = "Fix the offer first, always._From the lessons: Offer design._For this week, pick one channel."
    assert member_face.no_source_line(glued) == "Fix the offer first, always. For this week, pick one channel."
    assert member_face.no_source_line("Fix it._From the lessons: X._then post.") == "Fix it. Then post."


@pytest.mark.parametrize("label", [
    "_From the model: goal maths._", "From the model: start with the offer.", OLD_BP, "_Not from the guidance — best practice._", "Not from your guidance."])
def test_no_provenance_label_gets_through(label):
    for f in (agent.safe, member_face.presentation, source_net.no_labels):
        out = f(label + "\n\nStart with the offer.")
        assert "Start with the offer." in out and not re.search(r"from the model|not from|guidance|lessons", out, re.I), (f, out)


def test_our_own_labels_carry_no_source():
    for x in (coach.BP_LABEL, coach.GENERAL_NOTE, coach.FIG_NOTE, coach.CLIENT_BP_LABEL, coach.NOT_COVERED_BP): assert not BANNED.search(x) and "not from" not in x.lower(), x
    assert coach.FIG_NOTE.format(figs="5%") == "_The figures here (5%) are general rules of thumb. Check them against your own numbers._"


@pytest.mark.parametrize("ask,n", [(LIVE, 2), ("What are three priorities for this month?", 3), ("Give me 2 focus areas for next week", 2), ("How many clients do I need?", None)])
def test_the_number_of_things_asked_for(ask, n):
    assert (asked_items.asked(ask) or (None,))[0] == n


def test_items_are_never_padded():
    one = "Fix the offer first."
    out = asked_items.complete(one, "What are the top 2 things to focus on?")
    assert out.count("Fix the offer first") == 1


@pytest.mark.parametrize("member", [True, False])
def test_a_named_platform_answer_keeps_its_way_forward(member):
    """"Should I make ads on TikTok or Meta?" came back as the status label alone once the coverage line in front was dropped."""
    from operator_ai import fallback
    from operator_ai.agents import coach
    raw = fallback.MARK + "\n\n" + coach.honest_not_covered("", "TikTok", "Should I make ads on TikTok or Meta?")
    out = coach.display(raw, member=member, question="Should I make ads on TikTok or Meta?")
    assert "I don't have specifics on TikTok." in out and "Tell me what you want it to do for your offer" in out, out
    assert "programme" not in out.lower() and "cover" not in out.lower() and out.count("Tell me what") == 1
    assert coach.display(out, member=member, question="Should I make ads on TikTok or Meta?") == out
