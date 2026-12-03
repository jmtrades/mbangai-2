"""LB-10 (scorecard F-11; MASTER_LAUNCH_PROMPT_20261202 B-07): VSL, webinar and scaling answers reached through the chat turn
(agent._run_gated -> agent.run_turn, the path the member's chat uses) end with ONE neutral lesson line, never a course, file, platform
or creator name. Offline: the course index and the model are the fixtures of test_fixall_core_topics_cited (the real store is never read)."""
import re
import pytest
from operator_ai import agent, threads
from tests.test_fixall_core_topics_cited import TOPICS, BANNED, _wire, ws   # noqa: F401  (ws: a programme member workspace)

SCALING = ("How do I scale my coaching business? Revenue $30k last month, price $3000, goal $60k, 20 calls a month, 70% show up, "
           "20% close.",   # with the numbers the 90-day planner answers (without them it asks for them first: no answer yet)
           [("Jeremy Haynes Scaling Masterclass (Kajabi module 9)", "Scale by hiring a setter first so calls stay booked, then a closer; keep the "
             "offer and the ad account steady while the team grows, and review cash collected weekly."),
            ("Scaling Ops SOP", "Write the delivery process down before adding clients, so new hires follow one playbook and quality holds.")],
           "Hire a setter first so calls stay booked, then a closer [S1]. Keep the offer steady while the team grows [S1]. "
           "Write delivery down before adding clients so quality holds [S2].")
CASES = {"vsl": TOPICS["vsl"], "webinar": TOPICS["webinar"], "scaling": SCALING}
LINE = re.compile(r"(?m)^_(?:Related lessons|From your (?:playbook|programme))\b[^\n]*")


@pytest.mark.parametrize("topic", list(CASES))
def test_lb10_related_lessons_neutral(ws, monkeypatch, topic):
    q, notes, ans = CASES[topic]
    _wire(monkeypatch, notes, ans, True)
    threads.init()
    from operator_ai import chain                                                 # the scaling planner's lesson lookup reads the same fixture notes
    monkeypatch.setattr(chain, "kb_search", lambda query, k=3, **kw: [{"title": ti, "lines": "L1-L4", "snippet": tx[:200], "method": ""} for ti, tx in notes][:k])
    from operator_ai import llm
    monkeypatch.setattr(llm, "stream", lambda system, user, **k: iter(re.findall(r"\S+\s*", ans)))   # quick_answer streams the same fixture answer
    user = {"username": "priya", "role": "owner"}
    th = threads.create(user, "Coach"); tid = th["id"] if isinstance(th, dict) else th
    threads.add_message(tid, "user", q)
    mid = threads.add_message(tid, "assistant", "")                               # the reply slot the chat route opens for the turn
    agent._run_gated(tid, mid, user, q)
    msgs = [m for m in threads.messages(tid) if m["role"] == "assistant" and (m.get("text") or "").strip()]
    assert msgs, "no reply"
    a = msgs[-1]["text"]
    lines = LINE.findall(a)
    assert len(lines) == 1, a                                                     # one lesson footer, not two
    assert not BANNED.search(lines[0]) and not re.search(r"\bmbang\b|\.txt\b|module \d|library material|course platform|video player", lines[0], re.I), lines[0]
