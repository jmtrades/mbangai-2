from operator_ai import agent, llm


def test_readonly_scope_survives_inline_gate(monkeypatch):
    monkeypatch.setattr(llm, "real_available", lambda: True)
    for ask, scope in [("Give me strategic advice, don't write a script", "constrained"),
                       ("Give me strategic advice, do not build a webinar", "constrained"),
                       ("Give me 3 short ad hooks", "hooks")]:
        plan, via = agent.plan(ask, None, {"role": "owner"})
        assert via == "scoped"
        assert plan["calls"] == [{"tool": "answer", "scope": scope}]
