"""fix7: a programme member (joined with MBang's community code) asking "which part of the training is that from?" got
"general guidance ... no lesson to cite". Programme members are his students, so answers built on his lessons/SOPs now carry
[S#] refs that a note really supports, plus a sources card naming the lesson/SOP only (no passage text, path or timestamp).
Buyer / white-label workspaces keep the private, uncited method layer."""
from types import SimpleNamespace as NS
import pytest
from operator_ai import llm, tenancy, member_method, tools
from operator_ai.agents import coach

NOTES = [{"text": "price on the value of the outcome, not on your hours; anchor the price against the cost of the problem staying unsolved and raise it as proof grows", "title": "How To Raise The Value Of The Price", "kind": "lesson"},
         {"text": "on the sales call restate the cost of the problem before you name the price, then stop talking and let them answer", "title": "Sales Call SOP", "kind": "SOP"}]

def _member(monkeypatch, answer, programme=True, seen=None):
    monkeypatch.setattr(tenancy, "is_client", lambda: True)
    monkeypatch.setattr(tenancy, "is_programme", lambda: programme)
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(member_method, "notes_meta", lambda q, *a, **k: (seen.append(q) if seen is not None else None) or [dict(n) for n in NOTES])
    monkeypatch.setattr(member_method, "notes", lambda q, *a, **k: [n["text"] for n in NOTES])
    monkeypatch.setattr(coach, "_client_business", lambda: "")
    calls = []
    def chat(sys, user, **k):
        calls.append(user); return {"answer": answer}, 0.01
    monkeypatch.setattr(llm, "chat", chat)
    return calls

ANS = ("Price your piano programme on the outcome, not on your hours: anchor it against the cost of the problem staying unsolved [S1]. "
       "On the call, restate that cost before you name the price, then stop talking [S2]. Your move today: rewrite your price line [S7].")

def test_programme_member_gets_verified_lesson_citations(monkeypatch):
    calls = _member(monkeypatch, ANS)
    r = NS(note=lambda *a, **k: None, tool=lambda name, args, fn, **k: fn(), llm_used=[])
    out = coach._best_practice("How should I price my offer?", r)
    assert out and "[S1]" in out and "[S2]" in out and "[S7]" not in out   # an unknown ref is stripped
    assert "PROGRAMME NOTES" in calls[0] and "[S1] (lesson: How To Raise The Value Of The Price)" in calls[0]
    assert [c["ref"] for c in r.method_cites] == ["S1", "S2"]
    for c in r.method_cites:
        assert set(c) == {"ref", "title", "kind", "method", "quote"} and c["quote"] == ""   # lesson name only, never the passage
    assert r.method_cites[1]["kind"] == "SOP"

def test_buyer_workspace_stays_uncited(monkeypatch):
    calls = _member(monkeypatch, ANS.replace(" [S1]", "").replace(" [S2]", "").replace(" [S7]", ""), programme=False)
    r = NS(note=lambda *a, **k: None, tool=lambda name, args, fn, **k: fn(), llm_used=[])
    out = coach._best_practice("How should I price my offer?", r)
    assert out and "[S" not in out and r.method_cites == []
    assert "METHOD NOTES" in calls[0] and "PROGRAMME NOTES" not in calls[0]

def test_buyer_answer_with_refs_is_refused(monkeypatch):
    _member(monkeypatch, ANS, programme=False)
    assert coach._best_practice("How should I price my offer?") is None   # [S#] in a buyer answer still breaks the rules

def test_switch_off(monkeypatch):
    monkeypatch.setenv("OPERATOR_MEMBER_CITES", "0")
    monkeypatch.setattr(tenancy, "is_client", lambda: True)
    monkeypatch.setattr(tenancy, "is_programme", lambda: True)
    assert not member_method.cites_on()

def test_source_question_looks_up_the_earlier_question(monkeypatch):
    seen = []
    _member(monkeypatch, ANS, seen=seen)
    hist = [{"role": "student", "text": "SAVED BUSINESS INFO (the user told you this earlier): piano"},
            {"role": "student", "text": "How should I price my 12-week piano programme?"}, {"role": "coach", "text": "Price on the outcome."}]
    coach._best_practice("Which part of the training does that come from?", None, hist)
    assert seen and seen[0].startswith("How should I price my 12-week piano programme?")

def test_named_person_still_refused_with_refs(monkeypatch):
    _member(monkeypatch, "Haynes says anchor the price [S1]. Your move today: act.")
    assert coach._best_practice("How should I price my offer?") is None

def test_public_cites_never_leak_text():
    pc = member_method.public_cites(NOTES, ["S2", "S9"])
    assert pc == [{"ref": "S2", "title": "Sales Call SOP", "kind": "SOP", "method": "MBang's programme", "quote": ""}]

def test_cite_mode_system_prompt_asks_for_refs(monkeypatch):
    """Real-AI run: the neutral member prompt said 'no [S#] refs', so the model never cited. Cite mode must flip that rule."""
    sys_seen = []
    _member(monkeypatch, ANS)
    monkeypatch.setattr(llm, "chat", lambda sys, user, **k: (sys_seen.append(sys) or ({"answer": ANS}, 0.01)))
    r = NS(note=lambda *a, **k: None, tool=lambda name, args, fn, **k: fn(), llm_used=[])
    coach._best_practice("How should I price my offer?", r)
    assert "no [S#] refs" not in sys_seen[0] and "CITING IS REQUIRED" in sys_seen[0]
    sys_seen.clear(); _member(monkeypatch, ANS, programme=False)
    monkeypatch.setattr(llm, "chat", lambda sys, user, **k: (sys_seen.append(sys) or ({"answer": ANS.replace(" [S1]", "").replace(" [S2]", "").replace(" [S7]", "")}, 0.01)))
    coach._best_practice("How should I price my offer?", r)
    assert "no [S#] refs" in sys_seen[0] and "CITING IS REQUIRED" not in sys_seen[0]
