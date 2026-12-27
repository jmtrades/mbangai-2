from operator_ai import agent, webinar_chain, outreach_loop, llm


def test_script():
    data = dict.fromkeys("avatar result brand host_bio host mechanism offer not_for pain time date".split(), "DEMO")
    data.update(steps=["One", "Two", "Three"], timeframe_days=30, price=100, deliverables=["DEMO"])
    body, *_ = webinar_chain.slide_script(data)
    assert "Slide 1" in body
    assert "programme owner" not in body.lower() and "library SOP" not in body


def test_followup():
    draft = outreach_loop.draft_followup("", day=3)
    assert draft["body"] and "programme" not in (draft["brand"] + draft["body"]).lower()


def test_plan_tail(monkeypatch):
    questions = []
    def capture(system, question, **kw):
        questions.append(question)
        return {"action": "reply", "reply": "DEMO"}, None
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "chat", capture)
    monkeypatch.setattr(agent, "_prior_turns", lambda *_: [])
    monkeypatch.setattr(agent.mbang, "_context", lambda *_: "")
    agent.plan("DEMO " * 1700 + "Use only the final paragraph.", None, {"username": "owner", "role": "owner"})
    assert questions and "Use only the final paragraph." in questions[-1]
