"""CORRECTIONS C-11 (NEW-50): the member's own numbers in this message win over the saved profile; a pricing question ends with a
number or range; no line starts or ends with a lone "_". 50 seeded "I charge X" questions through the chat turn with a fake model that
echoes the profile's stale price and drops the number (the live failure). CONTROLLED: no network, fake model."""
import random

import pytest

from operator_ai import agent, llm, member_context, turn_facts as TF

PROFILE_PRICE = "3000"
STEMS = ["I sell 1:1 coaching at {s}{n} a month. How should I price a group offer to scale?",
         "I charge {s}{n} per month for my programme. What should I charge for a group version?",
         "My 1:1 is {s}{n} a month. How much should I charge for a cohort?",
         "We charge {s}{n} a month for coaching. How should we price a new offer?",
         "I'm charging {s}{n} per session. What should I charge going forward?"]


def seeded(n=50, seed=11):
    rnd = random.Random(seed); out = []
    for _ in range(n):
        s = rnd.choice(["£", "$", "€"]); v = rnd.choice([150, 199, 250, 300, 450, 600, 750, 1200, 2500])
        out.append((rnd.choice(STEMS).format(s=s, n=f"{v:,}"), s, v))
    return out


class T:
    def __init__(self, text): self.text = ""; self.user_text = text; self.said = []
    def emit(self, ev, save=True):
        if ev.get("t") == "delta": self.text += ev["text"]
    def persist(self): pass
    def constraints(self): return []


@pytest.mark.parametrize("q,s,v", seeded())
def test_C11_typed_price_wins_and_answer_ends_with_a_price(q, s, v, monkeypatch):
    assert TF.own_price(q)["amount"] == v
    assert f"{s}{v:,}" in TF.prompt_line(q)
    stale = f"That slots neatly between your 1:1 at {s}{PROFILE_PRICE} and a course. Keep the group small and check them against yours._\n_\n"
    monkeypatch.setattr(llm, "stream", lambda *a, **k: iter([stale[i:i + 7] for i in range(0, len(stale), 7)]))
    monkeypatch.setattr(member_context, "profile", lambda *a, **k: {"price": PROFILE_PRICE})
    monkeypatch.setattr(agent.time, "sleep", lambda *_: None)
    t = T(q)
    agent.Turn.stream(t, "sys", q, "fallback")
    out = t.text
    assert PROFILE_PRICE not in out.replace(",", ""), out
    assert any(c.isdigit() for c in out) and s in out, out
    for line in out.splitlines():
        assert not line.strip().startswith("_") and not line.strip().endswith("_"), repr(line)


def test_C11_no_tail_when_answer_has_a_price_or_question_is_not_pricing():
    assert TF.price_tail("I charge £300 a month. How should I price a group offer?", "Try £120 per person.") == ""
    assert TF.price_tail("I charge £300 a month. Write me an ad.", "Here is an ad.") == ""
