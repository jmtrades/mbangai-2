"""fix5q: 'give me 5 hooks' returns 5: every hook format is read, and a short pack is topped up through the claim filters."""
from operator_ai import agent, llm

def test_hook_formats():
    md = "## Ad copy\n\nHook 1: Stop losing 30% on every delivery order.\n\n**Hook 2:** Your restaurant is funding the apps.\n\n**Hook:** Tired of waiting on developers?\n\n## Hooks\n\n1. Still paying app fees on every order?\n- Your menu, your site, your margin.\n"
    assert sorted(agent.hooks_from(md)) == sorted(["Stop losing 30% on every delivery order.", "Your restaurant is funding the apps.", "Tired of waiting on developers?",
                                    "Still paying app fees on every order?", "Your menu, your site, your margin."])

def test_top_up(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "chat", lambda *a, **k: ("1. Lose 2 stone fast with this plan\n2. Still doing your books at 11pm?\n3. Your accountant should know what a van costs.\n4. Still doing your books at 11pm?", 0.1))
    have = ["Tired of sorting receipts?", "Dreading the VAT return?", "Paperwork eating your evenings?", "Does your accountant get trades?"]
    got = agent.more_hooks("pack", have, 5)
    assert got == ["Still doing your books at 11pm?"]
    assert agent.more_hooks("pack", have, 6) == ["Still doing your books at 11pm?", "Your accountant should know what a van costs."]
    assert agent.more_hooks("pack", have, 4) == []
