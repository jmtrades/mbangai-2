"""Fictional briefs. Exercise the render handoff without opening a provider connection."""
import pytest
from operator_ai import ad_direction as art, creative_jobs as jobs


def test_video_copy_does_not_override_the_render_format():
    brief = jobs._brief_from_copy({
        "offer": "Kiln day", "headline": "*Headline:* Test a glaze", "hook": "TEST A GLAZE",
        "primary_text": "Compare **two coats** in daylight. [PROOF: add testimonial]",
        "audience": "First-time ceramicists", "mechanism": "Test tiles",
        "notes": "Private sales notes",
    }, "video")
    prompt = jobs._provider_prompt(dict(brief=brief, kind="video", aspect="16:9", direction={}))
    assert "16:9" in prompt
    assert prompt.casefold().count("test a glaze") == 1
    assert all(x in prompt for x in ("Kiln day", "Compare two coats", "First-time ceramicists", "Test tiles"))
    assert all(x not in prompt.casefold() for x in ("vertical", "five-second", "premium and clean", "private sales", "[proof", "*"))


@pytest.mark.parametrize("cp", [None, {"headline": "[Your Name]", "audience": "buyers"},
                                {"primary": "[PROOF: add a result]"}, {"offer": {"private": "draft"}}])
def test_no_work_is_created_from_placeholder_copy(cp):
    with pytest.raises(jobs.NeedBrief):
        jobs.start("image", None, "", user="demo", copy=cp)


@pytest.mark.parametrize("request_text", [
    "no text", "without on-screen text", "text-free", "sans texte", "sin texto",
    "ohne Text", "sem texto", "senza testo",
])
def test_no_type_wins_over_a_saved_headline_and_button(request_text):
    prompt = jobs._provider_prompt(dict(
        brief=f"Overhead photograph of the kiln, {request_text}", kind="image", aspect="4:5",
        direction={"hook": "Test your glaze"}, copy={"cta": "Book your day"}))
    assert "4:5" in prompt and "free of lettering" in prompt
    assert "Test your glaze" not in prompt and "Book your day" not in prompt and "exact copy" not in prompt


@pytest.mark.parametrize(("brief", "medium"), [
    ("Watercolour illustration of two bowls", "illustration"),
    ("Exploded view of the kiln in 3D", "render"),
    ("Side-by-side collage of glazes", "composition"),
    ("Overhead photograph of the wheel", "photograph"),
])
def test_staging_respects_requested_medium_and_camera(brief, medium):
    prompt = art.direct("image", "1:1", brief, {"hook": "**Kiln day**", "cta": "_Bring a tile_"})
    assert f"direct response {medium}" in prompt and brief in prompt
    assert 'Headline: "Kiln day"' in prompt and 'Small final action: "Bring a tile"' in prompt
    assert ("editorial photograph" in prompt) == (medium == "photograph")
    assert "three-quarter" not in prompt and "eye level" not in prompt


def test_exact_action_is_never_cut_mid_offer_or_invented():
    prompt = art.direct("image", "1:1", "Blue stoneware", {"cta": "Reserve a bowl " * 6})
    assert "Reserve" not in prompt and "only if the brief supplies exact wording" in prompt
    assert "free of lettering" in art.direct("image", "1:1", "Blue stoneware", {"text": False, "hook": "Bowls"})
    assert art.copy_line("Two coats of speckled glaze", 17) == "Two coats of"
    assert art.copy_line("陶芸" * 65, 90)
    cp = {s: "ceramic " * 100 + s for s in ("headline", "offer", "primary", "audience", "mechanism", "hook")}
    assert len(jobs._brief_from_copy(cp, "image")) <= 900


def test_sparse_brief_asks_concrete_questions_without_promising_free_training():
    from operator_ai import creative_sets as sets, inhouse_ad as ads
    a = ads.default_copy("DEMO Kiln Pilates Reset", "new members")
    b = ads.default_copy("DEMO Peak Ledger Bookkeeping", "trades")
    assert a["headline"] == "Kiln Pilates Reset" and b["headline"] == "Peak Ledger Bookkeeping"
    assert "equipment" in str(a) and "records" in str(b)
    assert not set(a["bullets"]) & set(b["bullets"])
    for draft in (a, b):
        assert all(x not in str(draft).lower() for x in ("watch the free", "working hard", "one clear plan", "demo"))
        assert all(x.endswith("?") for x in draft["bullets"])
        assert "What you get" not in sets.hooks(draft)["checklist"]
        assert not draft["old_way"] and draft["cta"] == "See details"


def test_confirmed_method_takes_priority_over_sparse_questions():
    from operator_ai import inhouse_ad as ads
    c = ads.brief_copy({"offer": "DEMO Glaze Lab", "avatar": "ceramicists",
                        "mechanism": "Mark the tile; Dip one edge; Compare each coat", "funnel": "Reserve a wheel"},
                       ads.default_copy("DEMO Glaze Lab", "ceramicists"))
    assert c["cta"] == "Reserve a wheel" and c["offer"] == "Glaze Lab"
    assert c["bullets"] == ["Mark the tile", "Dip one edge", "Compare each coat"]
    assert "How much time" not in str(c)
