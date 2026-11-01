"""A question routed to the crm tool must never write a contact (live E2E: "How are my community members doing?" added a lead called "How")."""
from operator_ai import agent_ops as ao

def test_question_words_are_not_names():
    assert ao.parse_crm("How are my community members doing this week? Who needs a nudge?")["name"] == ""
    assert ao.parse_crm("Add Sarah Jones to the pipeline as booked")["name"] == "Sarah Jones"
    assert ao.parse_crm("What does Tom need?")["name"] == "Tom"

def test_read_intent_never_writes(monkeypatch):
    wrote = []; shown = []
    monkeypatch.setattr(ao, "crm_write", lambda *a, **k: wrote.append(a) or {})
    monkeypatch.setitem(ao.agent.TOOLS, "ghl_pipeline", lambda turn, sid, c, user: shown.append(1) or {"tool": "ghl_pipeline", "final": True})
    class T:
        user_text = "How are my community members doing this week? Who needs a nudge?"
        def step(self, *a, **k): pass
        def say(self, *a, **k): pass
        def emit(self, *a, **k): pass
        def question(self, *a, **k): pass
    for txt in ("How are my community members doing this week? Who needs a nudge?", "Who is in my pipeline?", "Show me Tom in the CRM"):
        T.user_text = txt; ao.t_crm(T(), "s1", {}, {"role": "owner", "username": "o"})
    assert wrote == [] and len(shown) == 3
