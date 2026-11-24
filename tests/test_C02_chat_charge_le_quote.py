"""CORRECTIONS 3a6585c7 C-02 / 1181be36 B-2 (E-08 / L-04): chat charged more than any shown price.

Live 1181be36: chat "more clients" ran the Planner and charged 90 credits; other turns 30, 17, 12; /api/credits said answer_max 16 and
chat_quick "up to 30". One number: the pre-send quote (GET /api/credits/chat-quote) is the cap agent turns are charged at, Credits shows
the same chat number (chat_max), and a Planner run from chat quotes its total and waits for a yes before anything runs.
CONTROLLED: no network, no AI."""
import random

import pytest

from operator_ai import credits, usage


def test_C02_settle_never_charges_over_the_chat_quote(monkeypatch):
    """200 seeded turns of any size: the debit is never above the quote the member saw."""
    from operator_ai import chat_quote
    debits = []
    monkeypatch.setattr(credits, "debit", lambda kind, qty, detail="": debits.append(credits.cost("tokens", qty)) or credits.cost("tokens", qty))
    monkeypatch.setattr(usage.db, "audit", lambda *a, **k: None)
    q = chat_quote.quote("write me 3 emails for my coaching offer")["credits_max"]
    rnd = random.Random(11)
    for _ in range(200):
        box = {"tokens": rnd.randint(1, 400000), "what": "AI chat", "calls": 3}
        usage._settle_one(box, "AI chat")
    assert debits and max(debits) <= q + 1e-9, (max(debits), q)
    assert q == usage.chat_cap()


@pytest.mark.parametrize("text", ["pause autopilot", "which AI model are you?", "more clients", "grow my business"])
def test_C02_free_turns_quote_zero(text):
    from operator_ai import chat_quote
    q = chat_quote.quote(text)
    assert q["credits_max"] == 0 and q["free"] is True, q


def test_C02_planner_quotes_total_and_asks_first():
    from operator_ai import chat_quote
    q = chat_quote.quote("set up my whole business")
    assert q["asks_first"] is True and q["credits_max"] > usage.chat_cap(), q


def test_C02_planner_from_chat_holds_until_yes(monkeypatch):
    """t_plan_goal in chat: no step runs, a question with the total is asked, the plan is held for "Run it"."""
    from operator_ai import agent_ops, automation, chat_quote
    held = {}
    monkeypatch.setattr(automation, "hold", lambda tid, plan, how, text, kinds: held.update(tid=tid, plan=plan, text=text))

    class T:
        tid, mid, user_text, confirmed = 7, 70, "set up my whole business", False
        def __init__(self): self.q = []; self.steps = []; self.said = []
        def question(self, s, opts): self.q.append((s, opts))
        def step(self, *a, **k): self.steps.append((a, k))
        def say(self, s): self.said.append(s)
        def emit(self, *a, **k): pass
    t = T()
    monkeypatch.setattr(agent_ops, "build_plan", lambda text, user: {"goal": "Set up the whole business", "kind": "business",
                        "steps": [{"key": "icp", "label": "x", "tool": "build", "skill": "icp", "request": "r"},
                                  {"key": "offer", "label": "y", "tool": "build", "skill": "offer", "request": "r"},
                                  {"key": "image", "label": "z", "tool": "creative", "kind": "image", "prompt": "p"},
                                  {"key": "approve", "label": "a", "tool": "approvals"}]})
    out = agent_ops.t_plan_goal(t, "s1", {"tool": "plan_goal"}, {"username": "qa-c02"})
    assert not t.steps, t.steps
    assert t.q and "credits" in t.q[0][0] and "Run it" in t.q[0][1], t.q
    total = chat_quote.plan_total({"steps": [{"tool": "build"}, {"tool": "build"}, {"tool": "creative"}, {"tool": "approvals"}]})
    assert str(int(total)) in t.q[0][0]
    assert held.get("tid") == 7 and out.get("held") is True
    assert automation.GO.search("Run it")


def test_C02_credits_chat_number_is_the_quote():
    out = credits._rules("free")
    assert out.get("chat_max") == usage.chat_cap()
