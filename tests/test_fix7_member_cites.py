"""fix7: a programme member (joined with MBang's community code) asking "which part of the training is that from?" got
"general guidance ... no lesson to cite". Programme members are his students, so answers built on his lessons/SOPs are verified
against the notes ([S#] refs a note really supports) and carry a sources card naming the lesson/SOP only (no passage text, path or
timestamp). Package 03 policy: the refs are provenance in the PAYLOAD (r.method_cites); the member-facing TEXT is source-free unless
the member asks where it comes from or OPERATOR_MEMBER_CITES=1 forces visible refs. Buyer / white-label workspaces keep the private,
uncited method layer."""
from types import SimpleNamespace as NS
from operator_ai import llm, tenancy, member_method
from operator_ai import attribution as at
from operator_ai.agents import coach

NOTES = [{"text": "price on the value of the outcome, not on your hours; anchor the price against the cost of the problem staying unsolved and raise it as proof grows", "title": "How To Raise The Value Of The Price", "kind": "lesson", "_origin": "programme"},
         {"text": "on the sales call restate the cost of the problem before you name the price, then stop talking and let them answer", "title": "Sales Call SOP", "kind": "SOP", "_origin": "programme"}]

def _member(monkeypatch, answer, programme=True, seen=None):
    monkeypatch.setattr(tenancy, "is_client", lambda: True)
    monkeypatch.setattr(tenancy, "is_programme", lambda: programme)
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(member_method, "notes_meta", lambda q, *a, **k: (seen.append(q) if seen is not None else None) or [dict(n) for n in NOTES])
    monkeypatch.setattr(member_method, "notes", lambda q, *a, **k: [n["text"] for n in NOTES])
    monkeypatch.setattr(coach, "_client_business", lambda *a: "")
    calls = []
    def chat(sys, user, **k):
        calls.append(user); return {"answer": answer}, 0.01
    monkeypatch.setattr(llm, "chat", chat)
    return calls

ANS = ("Price your piano programme on the outcome, not on your hours: anchor it against the cost of the problem staying unsolved [S1]. "
       "On the call, restate that cost before you name the price, then stop talking [S2]. Your move today: rewrite your price line [S7].")

def test_programme_member_answer_is_source_free_with_verified_citations_in_the_payload(monkeypatch):
    """Package 03 (replaces the old 'refs appear in the text' gate): the answer's substance is kept, the verified refs live in
    r.method_cites for the owner/provenance view, and the member text carries no [S#] pointer unless asked."""
    calls = _member(monkeypatch, ANS)
    r = NS(note=lambda *a, **k: None, tool=lambda name, args, fn, **k: fn(), llm_used=[])
    out = coach._best_practice("How should I price my offer?", r)
    assert out and "[S" not in out   # live-fixes-4: a member never gets inline lesson markers (verified refs stay in the payload for the owner)
    monkeypatch.setattr(coach, "inline_refs", lambda q: False)
    out = coach._best_practice("How should I price my offer?", r)
    assert out and "[S" not in out and "From your playbook" not in out   # source-free text, citations still in the payload
    assert "anchor it against the cost of the problem staying unsolved" in out and "restate that cost before you name the price, then stop talking" in out
    assert "rewrite your price line" in out   # the sentence whose only ref (S7) was unknown keeps its content
    assert "PROGRAMME NOTES" in calls[0] and "[S1] (lesson: How To Raise The Value Of The Price)" in calls[0]
    assert [c["ref"] for c in r.method_cites] == ["S1", "S2"]   # S7 (unknown) verified away; S1/S2 kept as provenance
    for c, n in zip(r.method_cites, NOTES):
        assert c["title"] and c["kind"] and not c.get("_path") and at.quote_in_source(str(c.get("quote") or "").rstrip("…"), n["text"])   # fix 13 Nov: the quote is a verbatim excerpt of the lesson, never the answer
    assert r.method_cites[1]["kind"] == "SOP"

def test_member_never_sees_refs_even_when_asking_for_the_source_or_when_forced(monkeypatch):
    """live-fixes-4 (Junior, 3 Dec: "They shouldn't be told what lesson advice comes from"): replaces the fix7 behaviour where asking
    "which part of the training is that from?" (or OPERATOR_MEMBER_CITES=1) showed [S#] refs. The answer is the same; no pointer."""
    _member(monkeypatch, ANS)
    r = NS(note=lambda *a, **k: None, tool=lambda name, args, fn, **k: fn(), llm_used=[])
    out = coach._best_practice("Which part of the training does that come from?", r, [{"role": "student", "text": "How should I price my offer?"}])
    assert out and "[S" not in out and "anchor it against the cost of the problem" in out
    monkeypatch.setenv("OPERATOR_MEMBER_CITES", "1")
    out = coach._best_practice("How should I price my offer?", r)
    assert out and "[S" not in out
    assert not coach.visible_refs("Which part of the training does that come from?") and not coach.inline_refs("x")

def test_non_programme_member_is_grounded_the_same_way_with_source_free_text(monkeypatch):
    """live-fixes-4: the training is not behind the programme switch any more: a single-invite member gets the same numbered, verified
    notes (provenance in the payload for the owner) and the same source-free text."""
    calls = _member(monkeypatch, ANS, programme=False)
    r = NS(note=lambda *a, **k: None, tool=lambda name, args, fn, **k: fn(), llm_used=[])
    out = coach._best_practice("How should I price my offer?", r)
    assert out and "[S" not in out and "anchor it against the cost of the problem" in out
    assert [c["ref"] for c in r.method_cites] == ["S1", "S2"]
    assert "PROGRAMME NOTES" in calls[0]

def test_non_programme_answer_with_refs_is_accepted_and_source_free(monkeypatch):
    _member(monkeypatch, ANS, programme=False)
    out = coach._best_practice("How should I price my offer?")
    assert out and "[S" not in out   # was refused when a buyer workspace had no cite mode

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
    assert len(pc) == 1 and pc[0]["ref"] == "S2" and pc[0]["kind"] == "SOP" and "Sales Call SOP" in pc[0]["label"]   # S9 is not a note
    q = str(pc[0].get("quote") or "").rstrip("…")
    assert q and at.quote_in_source(q, NOTES[1]["text"]) and not pc[0].get("_path")   # fix 13 Nov: verbatim from the SOP itself, never a path
    assert len(q.split()) <= 25

def test_cite_mode_system_prompt_asks_for_refs(monkeypatch):
    """Real-AI run: the neutral member prompt said 'no [S#] refs', so the model never cited. Cite mode must flip that rule."""
    sys_seen = []
    _member(monkeypatch, ANS)
    monkeypatch.setattr(llm, "chat", lambda sys, user, **k: (sys_seen.append(sys) or ({"answer": ANS}, 0.01)))
    r = NS(note=lambda *a, **k: None, tool=lambda name, args, fn, **k: fn(), llm_used=[])
    coach._best_practice("How should I price my offer?", r)
    assert "no [S#] refs" not in sys_seen[0] and "CITE INTERNALLY (required)" in sys_seen[0]   # Package 03: refs are internal provenance, stripped from the member text
    sys_seen.clear(); _member(monkeypatch, ANS, programme=False)
    monkeypatch.setattr(llm, "chat", lambda sys, user, **k: (sys_seen.append(sys) or ({"answer": ANS}, 0.01)))
    coach._best_practice("How should I price my offer?", r)
    assert "no [S#] refs" not in sys_seen[0] and "CITE INTERNALLY (required)" in sys_seen[0]   # live-fixes-4: a non-programme member is grounded the same way
