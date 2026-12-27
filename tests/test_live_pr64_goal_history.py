"""Item 5, live t=90: "4 clients at £10k each or 10 at the £1.5k + 10% rev-share structure we modelled". Wrong sum, prices the member never gave,
and work together that never happened."""
import re

import pytest
from operator_ai import goal_math, shared_history as SH
from tests.opus_v8_kit import guards, model, signed_up, turn, who  # noqa: F401

ASK = "My client made £427k last year, and my own personal goal is £15k/mo. Also, what did we discuss in our last call?"
LIVE = ("Your £15k/mo goal needs 4 clients at £10k each or 10 at the £1.5k + 10% rev-share structure we modelled. Your client's £427k last year is separate from that.\n\n"
        "I don't have a record of an earlier call with you.")
NONE = ("", "", "", "")


@pytest.mark.parametrize("verb", ["modelled", "modeled", "built", "mapped out", "agreed", "set up", "planned"])
def test_the_live_message(who, monkeypatch, verb):
    role, c = who
    model(monkeypatch, LIVE.replace("modelled", verb))
    tid, m = turn(c, ASK); t = m["text"]
    assert "4 clients at £10k" not in t and not re.search(rf"\bwe {verb}\b", t), (role, t)
    assert "£427k" in t, (role, t)
    assert "don't have a record of an earlier call" in t, (role, t)
    got = guards(tid)
    assert ("shared_history", "rewritten") in got, (role, got)
    if role == "member":   # claim_check already takes out any price a signed-up member never gave, so the whole option goes
        assert "£10k" not in t and "£1.5k" not in t, t
        return
    assert "£15k/mo goal needs 2 clients at £10k each" in t, (role, t)
    assert ("goal_math", "rewritten") in got and ("example_price", "rewritten") in got, (role, got)
    assert [a for g, a in got if g == "reply"] == ["rewritten"], (role, got)
    assert t.count("example price") == 1, (role, t)


@pytest.mark.parametrize("said,want", [
    ("Use the funnel we mapped out.", "Use the funnel."), ("Stick with the plan we set up and test two hooks.", "Stick with the plan and test two hooks."),
    ("As we agreed, raise the price.", "Raise the price."), ("Raise the price like we discussed.", "Raise the price."), ("Keep to what we planned.", "Keep to this plan."),
    ("The pricing we worked out still holds.", "The pricing still holds."), ("It fits the structure we've already built together.", "It fits the structure."),
    ("Use the £2k offer we designed.", "Use a £2k offer."), ("We modelled a £1.5k retainer plan with a 10% share.", "One option is a £1.5k retainer plan with a 10% share.")])
def test_shared_work_without_a_time_is_a_claim(said, want): assert SH.fix(said, NONE) == want


@pytest.mark.parametrize("said", [
    "Let's build the funnel together.", "We can model this together.", "We should set up a plan next week.", "Once we built trust, the offer lands.",
    "The page we need is short.", "Do you want the plan we built last?", "I built your landing page.", "They built the plan alone."])
def test_advice_and_next_steps_are_left_alone(said): assert SH.fix(said, NONE) == said


def test_a_real_record_keeps_it():
    rec = "I run a rev-share structure at £1.5k + 10%"
    line = "Use the £1.5k + 10% rev-share structure we modelled."
    assert SH.fix(line, (rec, rec, "", "")) == line
    assert SH.fix("Send traffic to the landing page we built.", ("", "", "", "Landing page: DEMO Peak Posture")) == "Send traffic to the landing page we built."


@pytest.mark.parametrize("draft,want", [
    ("Your £15k/mo goal needs 4 clients at £10k each or 10 at a £1.5k + 10% rev-share structure.", "Your £15k/mo goal needs 2 clients at £10k each or 10 at a £1.5k + 10% rev-share structure."),
    ("Your £15k/mo goal needs 4 clients at £10k each, or 10 clients at £1.5k.", "Your £15k/mo goal needs 2 clients at £10k each or 10 clients at £1.5k."),
    ("Your £15k/mo goal needs 2 clients at £10k each or 6 at £1.5k.", "Your £15k/mo goal needs 2 clients at £10k each or 10 at £1.5k."),
    ("Your £15k/mo goal needs 4 clients at £10k or 3 at £2k + 20% of revenue.", "Your £15k/mo goal needs 2 clients at £10k."),
    ("Your £15k/mo goal needs either 4 clients at £10k, 9 at £2k or 3 at £5k.", "Your £15k/mo goal needs either 2 clients at £10k, 8 at £2k or 3 at £5k."),
    ("Your £15k/mo goal needs 4 clients at £10k + 10% rev-share.", "Your £15k/mo goal needs 2 clients at £10k + 10% rev-share."),
    ("Your £15k/mo goal needs 2 clients at £5k each and 5 clients at £1k.", None), ("Your £15k/mo goal needs 4 clients at £10k plus upsells.", None),
    ("Does your £15k/mo goal need 4 clients at £10k or 10 at £1.5k?", None), ("If you want your £15k/mo goal, that means 4 clients at £10k or 10 at £1.5k.", None)])
@pytest.mark.parametrize("sign", ["£", "$", "€"])
def test_every_option_is_checked(draft, want, sign):
    draft, want = draft.replace("£", sign), (want or draft).replace("£", sign)
    assert goal_math.fix(draft, f"My goal is {sign}15k/mo") == want


def test_a_price_they_gave_is_not_an_example():
    line = "Your £15k/mo goal needs 5 clients at £3k each."
    assert goal_math.label_examples(line, "I charge £3k and my goal is £15k/mo") == line
    assert goal_math.label_examples(line, "My goal is £15k/mo") == "Your £15k/mo goal needs 5 clients at £3k each (an example price)."
    assert goal_math.label_examples("Offer 5 clients at £3k each a trial.", "How do I price?") == "Offer 5 clients at £3k each a trial."


def test_the_label_is_in_the_language_of_the_reply():
    out = goal_math.label_examples("Dein Ziel von 15.000 € im Monat erreichst du mit 5 Kunden zu je 3.000 €. Das ist mit einem klaren Angebot gut machbar.", "Mein Ziel ist 15.000 €. My goal is €15k/mo")
    assert "(ein Beispielpreis)" in out and "example" not in out
