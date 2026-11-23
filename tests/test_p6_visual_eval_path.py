"""P6 item 10: the visual eval run visual-20261117-235933-e843f1 made 0 vision calls on 24/24 visual rows. Each test here fails on the
code before the fix:
  * transcripts filled both library slots, so no visual note reached the vision step (member_method.notes_meta);
  * a visual note whose stills are all brand-flagged blocked a usable one (visual_knowledge.best_visual_hit);
  * a Windows '\\' chunk path never matched a '/'-terminated licence root;
  * 'How should the booking page look above the fold?' was not a visual question;
  * a Google / TikTok question got a Meta-ads still;
  * the runner printed "leaks: true" for a PASS, never printed a pass count, score or spend, and spent money on a store that could
    not attach a single still.
Fixtures only: no store, no index, no network, no spend."""
import json, os
from types import SimpleNamespace as NS
import pytest
from operator_ai import member_method, visual_knowledge as vk, library_licences as L, guardrails

QS = json.load(open(os.path.join(os.path.dirname(__file__), "..", "evals", "visual", "questions.json"), encoding="utf-8"))["questions"]
ROOT = "/ks/views/current/kb/ads_library/"

def hit(path, score, text="split-screen hook layout with caption pills over a trusted face, problem footage on top, test three angles"):
    return {"chunk": NS(id=path, path=path, doc_id=path, text=text, quality="ok", title="Lesson", line_start=1, line_end=2), "score": score}

@pytest.fixture
def ix(monkeypatch):
    tr = [hit(ROOT + f"m1/video_t{i}.txt", 10 - i) for i in range(4)]            # transcripts outrank the visual notes
    flagged = hit(ROOT + "m1/visual_flagged1.txt", 6.5)                          # every still brand-flagged
    good = hit(ROOT + "m1/visual_good1.txt", 6.0)
    hits = tr + [flagged, good]
    class Ix:
        def search(self, q, k=8, **kw): return [dict(h) for h in hits]
    monkeypatch.setattr("operator_ai.index.course_index", lambda: Ix())
    monkeypatch.setattr("operator_ai.mbang_method.source_docs", lambda q: None, raising=False)
    monkeypatch.setattr(member_method, "_roots", lambda: (ROOT,))
    monkeypatch.setattr(guardrails, "screen_results", lambda hs: (hs, []))
    frames = {"flagged1": [{"sha256": "a" * 64, "show_ok": False, "brand_flags": ["logo"]}],
              "good1": [{"sha256": "b" * 64, "show_ok": True, "brand_flags": [], "note": "split-screen layout"}]}
    monkeypatch.setattr(vk, "frames_for", lambda wid, root=None: frames.get(wid, []))
    return hits

def test_visual_question_leads_with_a_visual_note_that_has_a_showable_still(ix):
    ns = member_method.notes_meta("What does a strong split-screen hook look like in the first frame?")
    assert [n.get("_visual") for n in ns if n.get("_visual")] == ["good1"]   # not the all-flagged note, and not crowded out
    assert sum(1 for n in ns if n.get("_origin") != "programme") <= member_method.LIBRARY_MAX

def test_text_question_is_unchanged(ix):
    ns = member_method.notes_meta("What should I say when a lead asks for a discount on the call?")
    assert not any(n.get("_visual") for n in ns)

def test_windows_separators_still_match_the_licence_roots(ix, monkeypatch):
    for h in ix: h["chunk"].path = h["chunk"].path.replace("/", "\\")
    assert member_method.notes_meta("What does a strong split-screen hook look like in the first frame?")

def test_every_visual_eval_question_is_visual_and_text_questions_are_not():
    assert all(vk.is_visual_question(q["q"]) for q in QS if q["expect"] == "vision"), [q["id"] for q in QS if q["expect"] == "vision" and not vk.is_visual_question(q["q"])]
    assert not any(vk.is_visual_question(q["q"]) for q in QS if q["expect"] == "text")

def test_platform_the_library_does_not_cover_gets_no_still():
    q = "Show me the exact screen for setting up Google Performance Max asset groups."
    assert vk.platform_mismatch(q, "Ads Manager ad-set view with stacked lookalike audiences")
    assert not vk.platform_mismatch(q, "Google Performance Max asset groups screen")
    assert not vk.platform_mismatch("What does the Ads Manager view look like?", "Meta Ads Manager ad-set view")
    assert vk.best_visual_hit([hit(ROOT + "m1/visual_good1.txt", 5)], 5, question=q) is None

# ---------------------------------------------------------------- runner
import importlib.util, sys


@pytest.fixture(autouse=True)
def _member_stills_on(monkeypatch):
    """MASTER_ALL NEW-14: these tests cover the licensed path (NJ-13 switch on, each still approved by hand); the default (off) is
    tests/test_new14_no_source_stills.py. The automatic brand / third-party checks still run."""
    from operator_ai import visual_knowledge as _VK
    monkeypatch.setattr(_VK, "member_stills_on", lambda: True)
    monkeypatch.setattr(_VK, "still_approved", lambda frame: True)

def _runner():
    p = os.path.join(os.path.dirname(__file__), "..", "evals", "visual", "run_visual_eval.py")
    spec = importlib.util.spec_from_file_location("rve_p6", p); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m

def test_bar_names_say_what_pass_means_and_the_summary_prints_count_score_and_spend():
    ev = _runner()
    res = {"run_id": "r1", "spend_usd": 0.4123, "rows": [{"expect": "vision", "vision_calls": 1}] * 21 + [{"expect": "vision", "vision_calls": 0}] * 3,
           "bars": {"no_name_leaks": True, "no_branded_stills": True, "vision_on_visual_subset": True, "vision_off_elsewhere": False, "one_call_per_turn": True}}
    s = ev.summary(res)
    assert s["bars_passed"] == "4/5" and s["score"] == 80 and s["spend_usd"] == 0.4123 and s["verdict"] == "FAIL"
    assert s["vision_rows_with_one_call"].startswith("21/24")
    src = open(os.path.join(os.path.dirname(__file__), "..", "evals", "visual", "run_visual_eval.py"), encoding="utf-8").read()
    assert '"leaks":' not in src and '"branded_still_sent_or_shown":' not in src and "RESULT " in src and "actual spend" in src

def test_a_store_that_cannot_attach_stills_is_refused_before_any_spend(monkeypatch, tmp_path):
    ev = _runner()
    monkeypatch.setattr(ev, "preflight", lambda run_id: None)
    monkeypatch.setattr(ev, "stills_ready", lambda qs=None: {"ready": 0, "needed": 20, "rows": [], "why": "stills not hydrated (LFS pointer or missing blob): 24"})
    called = []
    monkeypatch.setattr(ev, "_run", lambda *a, **k: called.append(1) or {})
    res = ev.run("Junior", str(tmp_path / "out.json"), run_id="r-test")
    assert not called and "nothing spent" in res["refused"] and "LFS pointer" in res["refused"]

def test_spent_sums_only_this_runs_reservations(monkeypatch):
    ev = _runner()
    from operator_ai import ai_ledger
    monkeypatch.setattr(ai_ledger, "_state", lambda: {"a": {"run": "r1", "state": "committed", "actual_usd": 0.1, "est_usd": 0.2},
                                                     "b": {"run": "r1", "state": "released", "actual_usd": 0.0, "est_usd": 0.2},
                                                     "c": {"run": "r2", "state": "committed", "actual_usd": 9.0, "est_usd": 9.0}})
    assert ev.spent("r1") == 0.1
