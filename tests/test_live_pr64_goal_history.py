"""v7 item 5, live t=90: "needs 4 clients at £10k each or 10 at the £1.5k + 10% rev-share structure we modelled". The sum was wrong, the prices were
never given and nothing was ever modelled with this member."""
import pytest

from operator_ai import goal_math as GM, member_memory, shared_history as SH, turn_evidence as TE
from tests.audit596_kit import me, model, turn
from tests.opus_v7_kit import ROLES, guards, who

ASK = "My client made £427k last year, and my own personal goal is £15k/mo. Also, what did we discuss in our last call?"
LIVE = ("I don't have a record of an earlier call with you. If you paste notes from it, I'll pick up from there.\n\n"
        "Your £15k/mo goal needs 4 clients at £10k each or 10 at the £1.5k + 10% rev-share structure we {verb}. "
        "Your client made £427k last year, which is separate.")
NONE = ("", "", "", "")
VERBS = ("modelled", "modeled", "built", "mapped out", "agreed", "set up", "planned", "worked out", "designed", "discussed")


@pytest.mark.parametrize("role", ROLES)
def test_the_live_message(monkeypatch, role):
    c = who(role); model(monkeypatch, LIVE.format(verb="modelled"))
    tid, m = turn(c, ASK); text = m["text"]
    assert "4 clients at £10k" not in text and "modelled" not in text and "£427k" in text and SH.NO_RECORD in text, text
    if role == "member":   # the income-claim check already takes any "goal needs N clients at £X" sentence out of a signed-up member's reply
        assert "clients at £10k" not in text, text
        return
    assert "2 clients at £10k each" in text and "£15k/mo goal" in text, text
    assert "example price" in text and text.count("example price") == 1, text
    got = guards(tid)
    assert {("shared_history", "rewritten", "no_record"), ("example_price", "rewritten", "price_not_given")} <= set(got), got
    assert ("goal_math", "rewritten", "sum_does_not_work") in got and [a for g, a, _ in got if g == "reply"] == ["rewritten"], got


@pytest.mark.parametrize("verb", VERBS)
def test_every_verb_goes(monkeypatch, verb):
    c = who("student"); model(monkeypatch, LIVE.format(verb=verb))
    _, m = turn(c, ASK)
    assert f"we {verb}" not in m["text"] and "2 clients at £10k each" in m["text"], m["text"]


@pytest.mark.parametrize("claim,want", [
    ("Use the funnel we mapped out to fill the calls.", "Use a funnel to fill the calls, for example."), ("The plan we set up starts with outreach.", "One possible plan starts with outreach."),
    ("As we agreed, start with outreach.", "Start with outreach."), ("Start with outreach, like we discussed.", "Start with outreach."), ("Stick to what we planned.", ""),
    ("What we planned was three posts a week.", "One option is three posts a week."), ("The pricing we worked out covers this.", "Example pricing covers this."),
    ("We agreed a £10k price.", ""), ("We've built your offer around calls.", "")])
def test_shared_work_without_a_time_word(claim, want):
    assert SH.fix(claim, NONE, True) == want
    ev = TE.Evidence(1, member=False, honesty=True); ev.past = lambda: (NONE, True)
    assert ev.check(claim).strip() == want


@pytest.mark.parametrize("fine", ["Let's build the funnel this week.", "We can model this together.", "Once we've agreed the price, send the contract.", "First we set up the funnel.",
                                  "We'll map out your offer next.", "Use the offer you built.", "We should plan the launch.", "The price you set is fine."])
def test_what_comes_next_is_not_a_claim(fine): assert SH.fix(fine, NONE, True) == fine


def test_a_record_keeps_the_claim():
    told = "We mapped out a funnel with two webinars."
    assert SH.fix("Use the funnel we mapped out.", (told, told, ""), False) == "Use the funnel we mapped out."
    assert SH.fix("Use the £9k funnel we mapped out.", (told, told, ""), False) == "Use a £9k funnel, for example."   # their funnel, a made-up price
    call = "Let's go with a retainer at £2k"
    assert SH.fix("Use the £2k retainer we agreed.", ("", call, call), False) == "Use the £2k retainer we agreed."
    assert SH.fix("Send people to the funnel we built.", ("", "", "", "Webinar funnel for DEMO Oak Studio"), False) == "Send people to the funnel we built."


def test_saved_memory_backs_it():
    c = who("student"); u = me(c); u = u["username"] if isinstance(u, dict) else u
    member_memory.save(u, "fact", "We agreed a pricing structure of £900 a seat with my partner", "chat")
    rec = SH.records(u, None)
    assert SH.fix("Keep the pricing structure we agreed.", rec, False) == "Keep the pricing structure we agreed."


G = "My own personal goal is £15k/mo."


@pytest.mark.parametrize("ask,draft,want", [
    (G, "Your £15k/mo goal needs 4 clients at £10k each or 10 at the £1.5k + 10% rev-share structure.", "Your £15k/mo goal needs 2 clients at £10k each or 10 at the £1.5k + 10% rev-share structure."),
    (G, "Your £15k/mo goal needs 4 clients at £10k each, or 10 clients at £1.5k.", "Your £15k/mo goal needs 2 clients at £10k each, or 10 clients at £1.5k."),
    (G, "Your £15k/mo goal needs 2 clients at £10k each, or 6 at £1.5k.", "Your £15k/mo goal needs 2 clients at £10k each, or 10 at £1.5k."),
    (G, "Your £15k/mo goal needs 2 clients at £10k each or 4 at £1.5k + 10% rev-share.", "Your £15k/mo goal needs 2 clients at £10k each."),
    ("My goal is $20k a month", "Your $20k/mo goal needs 5 clients at $5k each or 1 at $10k.", "Your $20k/mo goal needs 4 clients at $5k each or 2 at $10k."),
    ("My goal is €9k a month", "Your €9k/mo goal needs 2 clients at €3k each.", "Your €9k/mo goal needs 3 clients at €3k each."),
    (G, "Your £15k/mo goal needs 4 clients at £10k each and 5 clients at £1k.", None), (G, "Your £15k/mo goal needs 4 clients at £10k plus upsells.", None),
    (G, "Your £15k/mo goal needs 4 clients at £10k + upsells.", None), (G, "Your £15k/mo goal needs 2 clients at £10k or 10 more at £3k.", None),
    (G, "Would your £15k/mo goal need 4 clients at £10k or 10 at £3k?", None), (G, "Your client needs 4 clients at £10k or 10 at £3k.", None)])
def test_each_option_adds_up(ask, draft, want): assert GM.fix(draft, ask) == (draft if want is None else want)


def test_a_price_they_gave_is_not_an_example():
    s = "Your £15k/mo goal needs 2 clients at £10k each."
    assert GM.label(s, G, G + " I charge £10k.") == s
    assert GM.label(s, G, G) == s + " (£10k is an example price, not one you've given me.)"
    assert GM.label("If you charge £10k, that's 2 clients at £10k.", G, G) == "If you charge £10k, that's 2 clients at £10k."
    assert GM.label("Start with 4 clients at £10k.", "How do I start?", "") == "Start with 4 clients at £10k."
