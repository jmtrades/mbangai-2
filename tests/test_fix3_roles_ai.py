"""t211: growth-ops role answers are AI-written for the member's business (grounded in the method); the template is only a labelled fallback."""
import json
from operator_ai.roles import core, extras as EX, designer as DS, ideation as ID

U = {"username": "x", "role": "member"}

def _biz(monkeypatch, member=True):
    monkeypatch.setattr(core, "profile", lambda u: {})
    from operator_ai import settings
    monkeypatch.setattr(settings, "get", lambda k, d=None: {"name": "DEMO Calm Smile Dental", "icp": "nervous patients in Leeds", "offer": "calm check-up"} if k == "business" else d)
    monkeypatch.setattr(core, "member", lambda: member)
    monkeypatch.setattr(core, "ground", lambda *a, **k: [])
    from operator_ai import member_method as MM
    monkeypatch.setattr(MM, "notes", lambda q, **k: ["Lead with the fear the patient has, then show the calm first step they can take this week before any treatment."])

def test_calendar_is_ai_written_for_the_business(monkeypatch):
    _biz(monkeypatch); seen = {}
    def fake(system, prompt, max_tokens=0):
        seen["p"] = prompt
        return {"markdown": "# Content calendar\n\n| Day | Pillar | Format | Hook | CTA |\n|---|---|---|---|---|\n| W1 Mon | Calm visits | Reel | Scared of the chair? Here's what the first 15 minutes look like | Book the calm chat |\n" * 3}
    monkeypatch.setattr(core, "ai_json", fake)
    title, md, ev, ai = EX.run("calendar", "make me a content calendar", U)
    assert ai and "Hook from bank" not in md and "Template fallback" not in md
    assert "DEMO Calm Smile Dental" in seen["p"] and "nervous patients" in seen["p"] and "METHOD NOTES" in seen["p"]

def test_every_task_falls_back_labelled_when_ai_down(monkeypatch):
    _biz(monkeypatch)
    monkeypatch.setattr(core, "ai_json", lambda *a, **k: None)
    from operator_ai import ad_research as AR
    monkeypatch.setattr(AR, "research", lambda *a, **k: {"sources": [], "winners": []})
    for k in EX.TASKS:
        if k == "teardown": continue
        title, md, ev, ai = EX.run(k, f"{k} please", U)
        assert not ai and md.startswith("> **Template fallback"), k

def test_member_artifact_with_names_or_copied_method_is_rejected(monkeypatch):
    _biz(monkeypatch)
    monkeypatch.setattr(core, "ai_json", lambda *a, **k: {"markdown": "As MBang teaches, " + "x " * 200})
    assert core.ai_artifact("Content calendar", "", core.facts("x"), "calendar") is None
    monkeypatch.setattr(core, "ai_json", lambda *a, **k: {"markdown": "Lead with the fear the patient has, then show the calm first step they can take this week. " + "y " * 150})
    assert core.ai_artifact("Content calendar", "", core.facts("x"), "calendar") is None

def test_designer_variations_ai_and_fallback(monkeypatch):
    _biz(monkeypatch)
    monkeypatch.setattr(core, "ai_json", lambda *a, **k: {"variations": [{"angle": "Pain", "hook": "Dread the dentist?", "headline": "A calm first visit in Leeds", "sub": "15-minute chat first", "cta": "Book the chat"}] * 2})
    vs = DS.variations(U, 2, "ads for my calm check-up")
    assert vs[0]["ai"] and vs[0]["copy"]["hook"] == "Dread the dentist?"
    monkeypatch.setattr(core, "ai_json", lambda *a, **k: None)
    assert DS.variations(U, 2)[0]["ai"] is False
    md, copy = DS.storyboard(U)
    assert md.startswith("> **Template fallback")

def test_ideation_uses_only_ai_ideas_when_available(monkeypatch):
    _biz(monkeypatch)
    ideas = [{"type": "Campaign", "idea": f"Calm idea {i} for nervous patients", "impact": 4, "confidence": 4, "ease": 4, "why": "fits"} for i in range(8)]
    monkeypatch.setattr(core, "ai_json", lambda *a, **k: {"ideas": ideas})
    md, ev, rows = ID.ideas("campaign ideas", U)
    assert all("Calm idea" in r[2] for r in rows) and "Template fallback" not in md
