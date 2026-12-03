"""P-4 (round on 0811935b, C-11 rest): the "no testimonial" template replaced the coach answer but kept its citations, so it carried
5 sources and no inline [S#]. Every coach answer that carries a citation must show at least one inline marker; a template no passage
supports carries no citations at all (never a marker it didn't earn)."""
import re
from operator_ai.agents import coach

Q = "Write me a client success story I can use in my ads"
SUPPORTING = [
    {"ref": "S1", "title": "Getting your first testimonial", "quote": "Run your offer for one or two people at a reduced rate in exchange for an honest review. "
                                                                       "Write down where they are now before you start."},
    {"ref": "S2", "title": "Ads without proof", "quote": "Until you have results, lead your ads with your method and who it's for, not a result."},
    {"ref": "S3", "title": "Compliance", "quote": "Never invent a testimonial. Invented stories break ad platform rules."},
    {"ref": "S4", "title": "Offer", "quote": "Price anchoring and payment plans."},
    {"ref": "S5", "title": "Hooks", "quote": "Open with the problem in the buyer's words."},
]
UNRELATED = [{"ref": "S1", "title": "Pricing", "quote": "Price anchoring with three tiers and a payment plan."},
             {"ref": "S2", "title": "Hooks", "quote": "Open the video with a question about sleep."}]

def _run(monkeypatch, cites):
    monkeypatch.setattr(coach, "_run_student", lambda *a, **k: {"answer": "AI answer that is replaced", "citations": [dict(c) for c in cites]})
    from operator_ai import story_guard
    monkeypatch.setattr(story_guard, "has_proof", lambda *a, **k: False)
    return coach.run(Q, student="stu1")

def test_p4_no_testimonial_template_has_inline_marker(monkeypatch):
    out = _run(monkeypatch, SUPPORTING)
    assert "You don't have a client result on file yet" in out["answer"]
    assert out["citations"] and re.search(r"\[S\d+\]", out["answer"]), out["answer"]
    refs = set(re.findall(r"\[(S\d+)\]", out["answer"]))
    assert refs <= {c["ref"] for c in out["citations"]}          # every marker points at a citation the answer carries

def test_p4_unsupported_template_carries_no_citations(monkeypatch):
    out = _run(monkeypatch, UNRELATED)
    assert "You don't have a client result on file yet" in out["answer"]
    assert out["citations"] == [] and not re.search(r"\[S\d+\]", out["answer"])


def test_p4_member_template_shows_no_inline_marker(monkeypatch):
    """live-fixes-4 (Junior, 3 Dec: "They shouldn't be told what lesson advice comes from"): the owner's answer keeps its inline [S#];
    a member's answer shows no marker (the template itself is the same)."""
    from operator_ai import tenancy
    monkeypatch.setattr(tenancy, "is_client", lambda: True)
    out = _run(monkeypatch, SUPPORTING)
    assert "You don't have a client result on file yet" in out["answer"]
    assert not re.search(r"\[S\d+\]", out["answer"]), out["answer"]
