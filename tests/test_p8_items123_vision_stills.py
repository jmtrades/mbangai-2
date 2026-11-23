"""P8 #1-3: vision/stills only when the question is visual AND a programme visual note really matches it (eval n02: a Google
Performance Max question got Meta-library stills); a still that reached the model is shown on the member's answer card (coach
output `stills`, the member run view, the chat sources card); and with no still attached the text never says 'the stills show',
'screenshot' or 'what you can see'."""
import inspect
from operator_ai import attribution, visual_knowledge as vk
from operator_ai.agents import coach
import pytest


@pytest.fixture(autouse=True)
def _member_stills_on(monkeypatch):
    """MASTER_ALL NEW-14: these tests cover the licensed path (NJ-13 switch on, each still approved by hand); the default (off) is
    tests/test_new14_no_source_stills.py. The automatic brand / third-party checks still run."""
    from operator_ai import visual_knowledge as _VK
    monkeypatch.setattr(_VK, "member_stills_on", lambda: True)
    monkeypatch.setattr(_VK, "still_approved", lambda frame: True)


TOK = "/api/coach/still/" + "A" * 80
META = {"_visual": "w1", "title": "Programme library: High-ticket ads playbook (ad creative)",
        "text": "Facebook ad creative: a split-screen first frame, a bold caption pill and the offer in the opening line. Ads Manager view."}


# ---------------------------------------------------------------- 1. vision gate
def test_google_performance_max_question_does_not_match_a_meta_note_that_says_google():
    note = {**META, "text": META["text"] + " Track it in a Google Sheet."}
    q = "Show me the exact screen for setting up Google Performance Max asset groups."
    assert vk.platform_mismatch(q, note["text"])                   # 'google' alone is not enough: 'performance max' must be there too
    assert not coach.visual_match(q, note)


def test_tiktok_shop_question_is_not_covered_by_a_meta_note():
    assert not coach.visual_match("What should my TikTok Shop product page look like?", META)


def test_real_visual_match_still_passes():
    assert coach.visual_match("What should my Facebook ad image look like for a coaching offer?", META)
    assert coach.visual_match("Show me a split-screen first frame layout for an ad", META)


def test_not_covered_question_makes_no_vision_call(monkeypatch):
    monkeypatch.setattr(coach, "vision_on", lambda: True)
    called = []
    monkeypatch.setattr(vk, "pick_frames", lambda q, nm, *a, **k: called.append(q) or [{"ref": "S1"}])
    assert coach._vision_frames("Show me the exact screen for setting up Google Performance Max asset groups.", [META]) == []
    assert called == []
    assert coach._vision_frames("What should my Facebook ad image look like?", [META]) == [{"ref": "S1"}]


def test_text_question_never_gets_stills(monkeypatch):
    monkeypatch.setattr(coach, "vision_on", lambda: True)
    monkeypatch.setattr(vk, "pick_frames", lambda *a, **k: [{"ref": "S1"}])
    assert coach._vision_frames("How do I price my coaching offer?", [META]) == []


# ---------------------------------------------------------------- 2. stills reach the member
def test_still_urls_are_sealed_only():
    assert coach.still_urls([{"still": TOK}, {"still": "/data/kb/frame.jpg"}, {"still": TOK}, {}]) == [TOK]


def test_member_run_view_keeps_sealed_stills_only():
    from operator_ai import app as A
    r = {"agent": "coach", "output": {"answer": "x", "stills": [TOK, "https://evil.example/x.png"], "citations": [{"still": TOK}]}}
    out = A.member_run_view(r)["output"]
    assert out["stills"] == [TOK] and "citations" not in out


def test_member_cite_keeps_a_sealed_still_through_the_chat_mapping():
    c = attribution.member_cite({"ref": "S1", "title": "Ad creative", "kind": "reference", "_origin": "library", "still": TOK}, "")
    assert c.get("still") == TOK
    c2 = attribution.member_cite({"ref": "S1", "title": "Ad creative", "kind": "reference", "_origin": "library", "still": "../x.jpg"}, "")
    assert "still" not in c2


def test_coach_output_and_chat_card_carry_the_still():
    assert '"stills": stills' in inspect.getsource(coach._run)
    from operator_ai import agent
    assert 'c["still"] = e["still"]' in inspect.getsource(agent)


def test_uncited_vision_note_is_cited_with_its_still(monkeypatch):
    from types import SimpleNamespace as NS
    from operator_ai import member_method
    monkeypatch.setattr(vk, "frames_for", lambda wid, *a: [{"sha256": "h1", "show_ok": True}])
    monkeypatch.setattr(vk, "brand_ok", lambda f: True)
    monkeypatch.setattr(vk, "read_frame", lambda f, *a: b"img")
    monkeypatch.setattr(vk, "still_url", lambda wid, sha: TOK)
    monkeypatch.setattr(member_method, "public_cites", lambda nm, used, a: [{"ref": used[0], "label": "Programme library: ads", "group": "Programme library"}])
    r = NS(method_cites=[{"ref": "S2", "label": "Programme, Offers, 1:00"}], vision_frames=[{"ref": "S1", "wid": "w1", "sha256": "h1"}])
    coach._attach_still(r, [META, {"title": "Offers", "text": "t"}])
    assert any(c.get("still") == TOK and c["ref"] == "S1" for c in r.method_cites)


# ---------------------------------------------------------------- 3. no false 'the stills show' text
def test_still_claims_removed_when_nothing_is_attached():
    a = ("The stills show exactly this: a bold headline above the fold.\n"
         "- Put the call to action under the video. As you can see, it sits high.\n"
         "- In still 2 the caption pill is yellow.\n"
         "Keep one offer per page.")
    out = coach.no_still_claims(a)
    low = out.lower()
    for bad in ("stills show", "as you can see", "still 2"):
        assert bad not in low, bad
    assert "Put the call to action under the video." in out and "Keep one offer per page." in out


def test_ordinary_visual_advice_is_untouched():
    a = "Open on a strong first frame. Use a still image of you at your desk, with a clear headline. Show the result in the first 3 seconds."
    assert coach.no_still_claims(a) == a


def test_guard_runs_when_no_still_is_attached_and_model_is_told():
    src = inspect.getsource(coach._run)
    assert "if real and not stills:" in src and "no_still_claims(answer)" in src
    assert "never write 'the stills'" in coach.VISION_RULES
