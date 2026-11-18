"""P8 #4: a programme member's ad / VSL / funnel review carries programme references (lesson + time). The member's own workspace has
no course KB, so the review checks each point against the programme's method notes and lists them as 'From your programme:
Programme, <lesson>, <time>'. Owner, buyer and white-label workspaces get no programme evidence from this path."""
import inspect
from operator_ai import tenancy, member_method, attribution, llm
from operator_ai.agents import reviewer, coach
from operator_ai import agent

NOTES = [{"title": "Ad hooks that stop the scroll, 12:04", "kind": "lesson", "text": "Open with the problem in the viewer's words. One call to action.",
          "_origin": "programme", "_path": "course/transcripts/ads_hooks.txt", "at": "12:04"},
         {"title": "VSL structure", "kind": "lesson", "text": "Say who it's for in the first ten seconds.", "_origin": "programme",
          "_path": "course/transcripts/vsl.txt", "at": "3:10"}]


def _member(monkeypatch, programme=True):
    monkeypatch.setattr(tenancy, "is_client", lambda: True)
    monkeypatch.setattr(tenancy, "is_programme", lambda: programme)
    monkeypatch.setattr(member_method, "cites_on", lambda: True)
    monkeypatch.setattr(member_method, "notes_meta", lambda q: [dict(n) for n in NOTES])
    monkeypatch.setattr(attribution, "_owner_view", lambda: False, raising=False)


def test_programme_member_gets_programme_evidence_with_lesson_and_time(monkeypatch):
    _member(monkeypatch)
    ev = reviewer.programme_evidence("hook ad", 1, set())
    assert [e["ref"] for e in ev] == ["E1", "E2"] and ev[0]["_origin"] == "programme"
    labs = [attribution.member_cite(e) for e in ev]
    m = coach.grounded_marker(labs)
    assert m.startswith("_From your programme:") and "Programme, " in m and "12:04" in m and "3:10" in m
    assert "haynes" not in m.lower() and "transcripts" not in m


def test_no_duplicate_notes_across_criteria(monkeypatch):
    _member(monkeypatch)
    seen = set()
    a = reviewer.programme_evidence("hook", 1, seen); b = reviewer.programme_evidence("cta", 3, seen)
    assert len(a) == 2 and b == []


def test_non_programme_and_owner_get_nothing(monkeypatch):
    _member(monkeypatch, programme=False)
    assert reviewer.programme_evidence("hook", 1, set()) == []
    monkeypatch.setattr(tenancy, "is_client", lambda: False)
    assert reviewer.programme_evidence("hook", 1, set()) == []


def test_full_review_answer_carries_the_marker_for_a_programme_member(monkeypatch):
    """Rules-only run (AI off) of an ad review in a programme member workspace: the answer and output carry the programme refs."""
    _member(monkeypatch)
    from operator_ai import tools
    monkeypatch.setattr(tools, "search", lambda *a, **k: [])
    monkeypatch.setattr(llm, "chat", lambda *a, **k: (_ for _ in ()).throw(llm.LLMError("off")))
    from operator_ai import deep_review
    monkeypatch.setattr(deep_review, "work", lambda *a, **k: None)
    from operator_ai import db
    with db.use(db.DB):
        db.init()
        out = reviewer.run("Busy dads: lose the belly without giving up your evenings. Book a free 15-minute call to see if it's right for you.", "ad")
    assert "From your programme" in out["answer"] and "12:04" in out["answer"], out["answer"][-300:]
    assert out.get("programme_refs", "").startswith("_From your programme")


def test_chat_review_tells_the_reply_to_end_with_the_refs():
    src = inspect.getsource(agent.t_review_work)
    assert 'out.get("programme_refs")' in src and "End your reply with this line exactly" in src


def test_review_output_never_carries_the_programme_note_text(monkeypatch):
    _member(monkeypatch)
    ev = reviewer.programme_evidence("hook ad", 1, set())
    safe = [reviewer._safe_ev(e) for e in ev]
    assert all(s["quote"] == "" and "_path" not in s and s["title"].startswith("Programme") for s in safe)
