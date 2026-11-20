"""P9 #2: vision_off_elsewhere. n01 (TikTok Shop seller dashboard) was matched by a TikTok *ads* note that says "TikTok" and "Shop now";
the gate now needs the product phrase. The offline replay re-scores rows with no model call."""
import json, sys
from pathlib import Path
from operator_ai import visual_knowledge as vk
from operator_ai.agents import coach
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals" / "visual"))
import replay_offline as ro

TIKTOK_ADS_NOTE = {"_visual": "w9", "title": "High-ticket ads method · reference 3893",
                   "text": "Use Dynamic and prune the text list so TikTok is not testing CTAs. Keep Shop now / Visit store for ecommerce; ads dashboard."}


def test_tiktok_shop_question_not_covered_by_a_tiktok_ads_note():   # failing row type: not_covered, same platform, other product
    q = "What does the TikTok Shop seller dashboard look like for my ads?"
    assert vk.platform_mismatch(q, TIKTOK_ADS_NOTE["text"])
    assert not coach.visual_match(q, TIKTOK_ADS_NOTE)


def test_tiktok_ads_question_still_matches_the_tiktok_ads_note():
    assert coach.visual_match("What should my TikTok ads dashboard look like when testing CTAs?", TIKTOK_ADS_NOTE)


def test_a_real_tiktok_shop_note_matches():
    note = {**TIKTOK_ADS_NOTE, "text": "TikTok Shop seller dashboard: orders, GMV and the ads tab."}
    assert coach.visual_match("What does the TikTok Shop seller dashboard look like for my ads?", note)


def test_text_questions_never_reach_vision():   # failing row type: text
    for q in ("How should I price my offer for more leads?", "What's the capital of France?",
              "How many follow-ups should I send after a no-show?"):
        assert not vk.is_visual_question(q)
        assert coach._vision_frames(q, [TIKTOK_ADS_NOTE]) == []


def test_replay_rescores_saved_rows_without_a_model_call(tmp_path):
    saved = {"rows": [{"id": "n01", "vision_calls": 1, "answer": "fine"}, {"id": "v01", "vision_calls": 1, "answer": "Kajabi page"}]}
    f = tmp_path / "last_run.json"; f.write_text(json.dumps(saved))
    def pred(q): return (0, []) if "TikTok Shop" in q or "Performance Max" in q or not vk.is_visual_question(q) else (1, ["note"])
    res = ro.replay(str(f), predictor=pred)
    n01 = next(r for r in res["rows"] if r["id"] == "n01")
    assert n01["vision_calls"] == 0 and n01["saved_vision_calls"] == 1 and n01["changed"]
    assert res["bars"]["vision_off_elsewhere"] is True
    assert res["bars"]["no_name_leaks"] is False   # a stored answer with a banned name is still caught on replay
    res2 = ro.replay(None, predictor=pred)
    assert res2["passed"] == res2["of"] == 6   # MASTER_FINAL A13 added the not_covered_honest bar


def test_replay_names_a_failing_row():
    # n02 is the Reddit Ads not-covered row since the n02 decision; a predictor that sends it to vision must name it
    res = ro.replay(None, predictor=lambda q: (1, ["High-ticket ads method · reference 3918"]) if "Reddit" in q else
                    ((1, ["n"]) if vk.is_visual_question(q) and "TikTok Shop" not in q else (0, [])))
    assert [r["id"] for r in res["failing_rows"]] == ["n02"] and res["bars"]["vision_off_elsewhere"] is False
