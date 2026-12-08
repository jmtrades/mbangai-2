import re
"""Package 20 x 03: generation paths (coach answers, agent runs, MBang generation, ad generation) get the CURRENT member's own memory:
facts, preferences and their standing opt-outs / limits, bounded, with provenance ids, never another member's or another workspace's,
and those opt-outs are protected clauses the output must honour. Offline: llm.chat / llm.stream are labelled FAKES."""
import secrets
from operator_ai import agent, agent_memory, db, llm, mbang, meaning_guard as MG, member_memory as MM
from operator_ai.agents import coach
from tests.test_parity_v3 import client
from tests.test_agent import turn as chat_turn
from tests.test_meaning_stream import FakeTurn, _fake_stream

Q = "How should I follow up with leads after a sales call?"

def _members():
    a, b = "mem-a-" + secrets.token_hex(3), "mem-b-" + secrets.token_hex(3)
    MM.save(a, "fact", "My offer is a 2000 pound roofing lead programme for follow up calls", "remembered")
    ra = MM.save(a, "preference", "Never send SMS to my leads", "remembered")
    MM.save(b, "fact", "My offer is a dog grooming course with follow up calls", "remembered")
    rb = MM.save(b, "preference", "Never use cold email for my leads", "remembered")
    return a, b, ra, rb

def test_context_is_scoped_to_the_member_with_rules_first_and_provenance():
    with db.use(db.DB):
        a, b, ra, rb = _members()
        ca, cb = agent_memory.context_for(a, Q), agent_memory.context_for(b, Q)
        assert "MEMBER RULES" in ca["block"] and "Never send SMS to my leads" in ca["block"] and "roofing" in ca["block"]
        assert "dog grooming" not in ca["block"] and "cold email" not in ca["block"]
        assert "dog grooming" in cb["block"] and "Never send SMS" not in cb["block"]
        assert ca["constraints"] == ["Never send SMS to my leads"] and cb["constraints"] == ["Never use cold email for my leads"]
        assert ra in ca["ids"] and rb not in ca["ids"]
        assert all(MM.get(a, p["id"]) and MM.get(b, p["id"]) is None for p in ca["provenance"])   # every id used is A's own row
        assert all(p.get("source") and p.get("timestamp") for p in ca["provenance"])
        assert ca["block"].index("MEMBER RULES") < ca["block"].index("MEMBER MEMORY")   # rules come first, whatever the question

def test_rules_have_a_size_budget():
    with db.use(db.DB):
        u = "mem-cap-" + secrets.token_hex(3)
        for i in range(30): MM.save(u, "preference", f"Never use channel number {i} for outreach to anyone at all, it is off limits", "remembered")
        cx = MM.context_for(u, "anything", limit=1600)
        rules = cx["block"].split("\n\n")[0]
        assert rules.startswith("MEMBER RULES") and len(rules) - len(rules.split("\n")[0]) <= MM.RULES_LIMIT + 10
        assert len(cx["block"]) <= 1600 + 600   # body lines within the limit; headers on top
        assert len(MM.constraints(u)) == 8   # newest 8 rules are candidates; the budget trims further

def test_deleted_or_corrected_rule_is_no_longer_used():
    with db.use(db.DB):
        u = "mem-del-" + secrets.token_hex(3)
        rid = MM.save(u, "preference", "Never send SMS to my leads", "remembered")
        assert MM.constraints(u)[0]["text"] == "Never send SMS to my leads"
        MM.edit(u, rid, "Never phone my leads after 6pm")
        assert [c["text"] for c in MM.constraints(u)] == ["Never phone my leads after 6pm"]
        MM.delete(u, MM.constraints(u)[0]["id"])
        assert MM.constraints(u) == [] and "MEMBER RULES" not in agent_memory.context_for(u, Q)["block"]

def test_other_workspace_memory_is_never_used(tmp_path):
    u = "mem-ws-" + secrets.token_hex(3)
    with db.use(str(tmp_path / "tenant_other.db")):
        MM.save(u, "preference", "Never mention my prices in ads", "remembered")
        assert MM.constraints(u)
    with db.use(db.DB):
        assert MM.constraints(u) == [] and "prices" not in agent_memory.context_for(u, "write my ads")["block"]

def test_coach_prompt_payload_carries_member_a_memory_never_b(monkeypatch):
    client("owner")   # app schema (runs table) in the test database
    seen = []
    def fake_chat(system, user, **k):   # FAKE model: only the grounded answer is "generated"; every other call is refused
        if "You are the Student Coach" in system:
            seen.append(user)
            return {"covered": "yes", "answer": "Call them within 5 minutes of the sales call. Send them an SMS reminder the day before the next call. Recap their goal in one line."}, 0.1
        raise llm.LLMError("FAKE: offline")
    monkeypatch.setattr(coach.llm, "available", lambda: True)
    monkeypatch.setattr(coach.llm, "chat", fake_chat)
    with db.use(db.DB):
        a, b, ra, rb = _members()
        out_a = coach.run(Q, None, a)
        assert seen, "the grounded answer was never generated"
        pa = seen[-1]
        assert "MEMBER CONTEXT" in pa and "Never send SMS to my leads" in pa and "roofing" in pa
        assert "dog grooming" not in pa and "cold email" not in pa
        assert "SMS reminder" not in out_a["answer"] and 'your saved rule "Never send SMS to my leads"' in out_a["answer"]   # opt-out honoured
        assert ra in out_a["memory"]["ids"] and rb not in out_a["memory"]["ids"] and out_a["memory"]["honoured"] == 1
        out_b = coach.run(Q, None, b)
        pb = seen[-1]
        assert "dog grooming" in pb and "roofing" not in pb and "Never send SMS" not in pb
        assert "SMS reminder the day before" in out_b["answer"]   # B never said no to SMS: B's answer is not filtered by A's rule
        out_none = coach.run(Q, None, None)   # no member (public mini / channel): no memory at all
        assert "MEMBER CONTEXT" not in seen[-1] and "memory" not in out_none

def test_disabled_llm_rules_only_answer_still_uses_member_memory():
    client("owner")
    assert not llm.available()   # conftest: OPERATOR_DISABLE_LLM=1
    with db.use(db.DB):
        a, b, ra, rb = _members()
        out = coach.run(Q, None, a)
        ans = out["answer"]
        assert "From what you told me before" in ans and "roofing" in ans and 'Never send SMS to my leads' in ans, ans
        assert "dog grooming" not in ans and "cold email" not in ans
        assert ra in out["memory"]["ids"]

def test_agent_stream_honours_the_members_opt_out_and_only_theirs(monkeypatch):
    with db.use(db.DB):
        a, b, ra, rb = _members()
        monkeypatch.setattr(agent.llm, "stream", _fake_stream(["Book the follow-up call. Send an SMS to your leads ", "the day before. Then recap the goal."]))
        ta = FakeTurn(a); out_a = agent.Turn.stream(ta, "SYS", "USER", "")
        assert "Send an SMS" not in out_a and 'your saved rule "Never send SMS to my leads"' in out_a and "Book the follow-up call." in out_a
        assert "Send an SMS" not in "".join(ta.deltas())   # never streamed, not only fixed afterwards
        tb = FakeTurn(b); out_b = agent.Turn.stream(tb, "SYS", "USER", "")
        assert "Send an SMS to your leads the day before." in out_b and "saved rule" not in out_b

def test_wrap_up_prompt_includes_member_rules(monkeypatch):
    seen = {}
    def fake_stream(system, user, **k):   # FAKE llm.stream that records the prompt
        seen["system"] = system; yield "Your plan is ready. Look at step 2 first."
    with db.use(db.DB):
        a, b, ra, rb = _members()
        monkeypatch.setattr(agent.llm, "stream", fake_stream)
        monkeypatch.setattr(agent.llm, "available", lambda: True)
        t = FakeTurn(a); t.user_text = Q
        agent._wrap(t, [{"tool": "build", "deliverables": [{"id": 1, "title": "Follow-up plan"}], "ai": True}])
        assert "Never send SMS to my leads" in seen["system"] and "cold email" not in seen["system"]
        assert ra in t.memory_ids and rb not in t.memory_ids

def test_mbang_generation_context_has_member_rules_only():
    with db.use(db.DB):
        a, b, ra, rb = _members()
        ca, cb = mbang._context(a), mbang._context(b)
        assert "Never send SMS to my leads" in ca and "cold email" not in ca
        assert "cold email" in cb and "Never send SMS" not in cb
        tok = mbang._RULES.set(mbang.member_rules(a))
        try: assert "saved rule" in mbang.honour("Send an SMS to your leads tonight.")
        finally: mbang._RULES.reset(tok)
        assert mbang.honour("Send an SMS to your leads tonight.") == "Send an SMS to your leads tonight."   # no member run: nothing applied

def test_chat_coach_turn_uses_memory_end_to_end():
    o = client("owner")
    assert o.post("/api/mbang/agent/memory", json={"fact": "Never send SMS to my leads"}).status_code == 200
    try: tid, m = chat_turn(o, Q)
    finally: o.delete("/api/mbang/agent/memory")   # leave the shared demo owner's memory as it was
    assert m["meta"]["status"] == "done"
    assert "Left out on purpose" not in m["text"] and not re.search(r"\bsms\b|\btext them\b", m["text"], re.I), m["text"]   # live 300: the ruled-out step is simply absent, no note
    assert (m["meta"].get("memory") or {}).get("rules"), m["meta"].get("memory")

def test_constraint_detection():
    assert MG.is_constraint("Never send SMS to my leads") and MG.is_constraint("I don't do cold calls") and MG.is_constraint("Max ad budget £50/day")
    assert not MG.is_constraint("My niche is roofers") and not MG.is_constraint("Can I use SMS?")
    t, hits = MG.honour("Set the budget to £80/day. Keep it at £40/day after that.", ["Max ad budget £50/day"])
    assert "£80/day" not in t and "£40/day" in t and len(hits) == 1

def test_offline_replay_never_shows_one_members_memory_shaped_answer_to_another():
    import json, time
    client("owner")
    with db.use(db.DB):
        a, b, ra, rb = _members()
        q = "Replay scope test: how do I price my roofing follow-up offer " + secrets.token_hex(2) + "?"
        rid = db.x("INSERT INTO runs(agent,title,status,input,trace,output,llm,started,finished) VALUES('coach','t','done',?,?,?,?,?,?)",
                   (json.dumps({"question": q, "student": a, "memory": True}), "{}", json.dumps({"answer": "For your 2000 pound roofing programme, text them first.", "covered": "yes", "citations": []}),
                    json.dumps(["answer"]), time.time(), time.time()))
        out_b = coach.run(q, None, b)   # AI off: B must not get A's memory-shaped answer replayed
        assert "roofing programme" not in out_b["answer"] and (out_b.get("replayed") or {}).get("run_id") != rid
        out_a = coach.run(q, None, a)   # A gets their own saved answer back, with today's rules applied
        assert out_a["replayed"]["run_id"] == rid and "roofing" in out_a["answer"] and "From what you told me before" in out_a["answer"]
        assert "saved rule" not in out_a["answer"]   # R9 (real-model review of b789e869): a rule is named only where a step was left out because of it
