"""FINAL A2: programme members see 'Programme, <lesson>, <time>' sources (no teacher, brand or provider names), grounded answers carry a
neutral 'From your programme' marker, ad-review points carry references, and the owner can mark a TEST workspace as a programme member
(scripts/tenant_programme.py <id> on) to verify citations on live."""
import inspect, pathlib
from operator_ai.agents import coach, reviewer
from operator_ai import attribution
ROOT = pathlib.Path(__file__).resolve().parents[1]

def test_marker_lists_member_safe_labels():
    m = coach.grounded_marker([{"label": "Programme, Booking calls, 12:04"}, {"label": "Programme library: High-ticket ads playbook (hooks)"},
                               {"label": "Programme, Booking calls, 12:04"}])
    assert m == "_From your programme: Programme, Booking calls, 12:04; Programme library: High-ticket ads playbook (hooks)_"

def test_marker_strips_names_even_if_a_label_carried_one():
    m = coach.grounded_marker([{"label": "Jeremy Haynes ads lesson"}, {"label": "MBang programme, Offers, 3:10"}, {"label": "Kajabi module 4"}])
    low = m.lower()
    assert "haynes" not in low and "kajabi" not in low and "mbang programme" not in low and m.startswith("_From your programme")

def test_member_label_shape_is_programme_lesson_time(monkeypatch):
    monkeypatch.setattr(attribution, "_owner_view", lambda: False)
    c = attribution.member_cite({"ref": "S1", "title": "Booking calls, 12:04", "kind": "lesson", "_origin": "programme"}, "")
    assert c["label"].startswith("Programme, ") and "12:04" in c["label"] and "mbang" not in c["label"].lower()

def test_coach_adds_no_marker_on_grounded_member_answers(monkeypatch):
    """live-fixes-4: members are never told which lesson advice comes from, so a member answer carries no 'From your programme' marker."""
    assert "grounded_marker(cites)" not in inspect.getsource(coach._run)
    monkeypatch.setattr(coach, "tenancy_client", lambda: True)
    assert coach.grounded_marker([{"label": "Programme, Booking calls, 12:04"}]) == ""

def test_ad_review_answer_carries_references():
    src = inspect.getsource(reviewer.run)
    assert "grounded_marker(labs)" in src and "member_cite(e)" in src

def test_owner_can_mark_a_test_workspace_as_programme_member():
    src = (ROOT / "scripts" / "tenant_programme.py").read_text(encoding="utf-8")
    assert "on|off|clear" in src and "--list" in src
