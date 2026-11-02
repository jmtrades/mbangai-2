"""t211(c): the coach commits to a specific, grounded answer instead of a hedged 'rule of thumb'."""
from operator_ai.agents import coach

def test_prompts_ask_for_specific_not_hedged():
    for p in (coach.BP_PROMPT, coach.CLIENT_BP_PROMPT):
        assert "a common rule of thumb is" not in p and "never write 'rule of thumb'" in p or "specific recommendation" in p

def test_dehedge_keeps_substance():
    a = coach._dehedge("A common rule of thumb is to aim for 3 to 5 calls a week.\\nGenerally speaking, price at £97.")
    assert "rule of thumb" not in a.lower() and "3 to 5 calls" in a and "price at £97" in a.lower()

def test_hedged_draft_is_retried_for_a_specific_answer(monkeypatch):
    from operator_ai import llm, tenancy
    calls = []
    def chat(system, prompt, **k):
        calls.append(system)
        if len(calls) == 1: return {"answer": "A common rule of thumb is 20% of revenue on ads, but it depends.\\n\\nYour move today: check."}, 1
        return {"answer": "For your £400 calm check-up, put £600 a month into ads: that is 3 new patients at a £200 cost each.\\n\\nYour move today: set the budget."}, 1
    monkeypatch.setattr(llm, "available", lambda: True); monkeypatch.setattr(llm, "chat", chat)
    monkeypatch.setattr(tenancy, "is_client", lambda: True)
    from operator_ai import member_method
    monkeypatch.setattr(member_method, "notes", lambda q, **k: [])
    out = coach._best_practice("how much should I spend on ads?")
    text = out if isinstance(out, str) else str(out)
    assert len(calls) == 2 and "HEDGED" in calls[1] and "rule of thumb" not in text.lower() and "£600" in text
