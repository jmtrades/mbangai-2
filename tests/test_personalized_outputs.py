"""Check the actual creator output paths with the network and paid models off."""
import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from operator_ai import ad_design, client_memory, creative_jobs, deck_design, full_build, llm
from operator_ai import member_context, member_method, tenancy, vslfunnel, workers
from tests.exec_fakes import OWNER, tenant


@pytest.fixture
def workspace():
    with tenancy.use(tenant()):
        workers.init()
        token = deck_design.MEMBER.set(OWNER["username"])
        try:
            yield
        finally:
            deck_design.MEMBER.reset(token)


def test_two_clients_in_one_market_change_the_lesson_and_the_creative(workspace):
    briefs = [
        ("Ochre Studio", "Editorial forest green #126254", "Tile workshop", "Why does the glaze pool?",
         "Compare two glazed tiles", "Two fired samples", "Reserve a bench", "Field study"),
        ("Plain Clay", "Minimal blue #344abe", "Slab class", "Cracks at the seam",
         "Roll a slab; Cut two sides; Join the edges", "A clay box", "Try a class", "Live workshop"),
    ]
    decks, ads = [], []
    for name, style, offer, pain, method, result, cta, mode in briefs:
        client, _ = client_memory.add(OWNER, name, research=False)
        client_memory.set_fields(OWNER, client["id"], dict(offer=offer, audience="potters", niche="Ceramics",
            pain=pain, result=result, mechanism=method, funnel=cta, brand_style=style))
        with member_context.for_saved_client(OWNER, client["id"]):
            title, slides = full_build.rules_webinar_slides(request="Write my webinar")
            assert full_build.DECK_MIN <= len(slides) <= full_build.DECK_MAX
            assert slides[-1]["headline"] == cta and slides[0]["beat"] == mode
            deck = deck_design.build(slides, title, OWNER["username"])
            assert not deck["issues"]
            decks.append([s["kind"] for s in deck["scenes"]])
            copy = creative_jobs._copy_for({"user": OWNER["username"], "kind": "image", "ask": "Make an ad"})
            assert copy["cta"] == cta and method.split(";")[0] in copy["sub"]
            assert "free training" not in json.dumps(copy)
            kit = ad_design.kit(OWNER)
            assert kit["accent"] == style.split()[-1]
            assert ad_design.lead_layout(copy, kit, ad_design.LAYOUTS) == "feature"
            assert ad_design.lead_layout(copy, kit, ad_design.LAYOUTS, previous=[{"copy": copy}]) != "feature"
            ads.append(ad_design.feature(copy, kit, 1080, 1350))
            a = vslfunnel.prefill(OWNER)
            m = vslfunnel.build(OWNER, {**a, "price": "£90"})
            assert method.split(";")[0] in m["copy"]["sub"]
            assert "using the " not in m["copy"]["headline"]
    assert decks[0] != decks[1]
    assert "Ochre Studio" not in ads[1] and "Plain Clay" not in ads[0]
    assert "<circle" in ads[0] and "<path" in ads[1]


def test_course_material_stays_inside_the_writer(workspace, monkeypatch):
    reference = "A sample reference with enough words to trip the exact wording check."
    monkeypatch.setattr(member_method, "notes", lambda *a, **k: [reference])
    guidance = member_method.writer_notes("webinar", "Pottery class")
    assert guidance == (reference,)
    received = []
    def chat(system, user, **options):
        received.append(user)
        return {"slides": [{"notes": reference.replace("enough words", "enough\nwords")}]}, {}
    monkeypatch.setattr(llm, "chat", chat)
    runner = full_build._ctx_runner(guidance)
    with ThreadPoolExecutor(1) as pool:
        with pytest.raises(llm.LLMError, match="private guidance"):
            pool.submit(runner, full_build._call, "Write a lesson", "Studio", 20).result()
    assert reference in received[-1]
    full_build._call("Other business", "Other brief", 20)
    assert reference not in received[-1]
    with pytest.raises(llm.LLMError):
        member_method.writer_chat(guidance, "Structured input", {"offer": "Tile class"})
    assert json.loads(received[-1])["offer"] == "Tile class"
    monkeypatch.setenv("OPERATOR_MEMBER_METHOD", "0")
    assert not member_method.writer_notes("webinar", "Pottery class")


def test_short_and_long_webinars_keep_the_real_next_step():
    end = dict(beat="Close", headline="Choose a bench")
    for length in (3, 19, 28):
        raw = [dict(headline=f"Studio practice {i}") for i in range(length)] + [end]
        slides, _ = full_build.fit_webinar_slides(raw, title="Glaze lab")
        assert full_build.DECK_MIN <= len(slides) <= full_build.DECK_MAX
        assert slides[-1] == end and slides.count(end) == 1


@pytest.mark.parametrize("template", ["classic", "warm", "cold"])
def test_event_keeps_timing_and_uses_the_saved_method(workspace, template):
    from operator_ai import webinar_system as event
    client, _ = client_memory.add(OWNER, "Kite Studio", research=False)
    client_memory.set_fields(OWNER, client["id"], dict(offer="Glaze workshop", audience="potters",
        pain="Patchy colour", result="a marked sample", mechanism="Brush one tile; Brush another; Compare the finish",
        deliverables="Firing notes; Glaze samples", funnel="Book a bench"))
    with member_context.for_saved_client(OWNER, client["id"]):
        plan = event.plan("Plan my webinar", OWNER, template=template, duration_min=60)
        assert plan["cta"] == "Book a bench" and plan["total_min"] == 60
        teaching = [s for s in plan["slides"] if s["segment"] == "content"]
        assert "Brush one tile" in json.dumps(teaching)
        assert sorted(n for s in plan["run_of_show"] for n in s["slides"]) == list(range(1, len(plan["slides"]) + 1))


def test_client_artwork_keeps_words_in_safe_area():
    from pathlib import Path
    from operator_ai import inhouse_ad
    if not Path(inhouse_ad.CHROME).is_file():
        pytest.skip("Chrome needed for ad rendering")
    pw = pytest.importorskip("playwright.sync_api")
    copy = inhouse_ad.brief_copy(dict(
        offer="The two-tile glaze lab", avatar="First year studio ceramics students",
        objections="Can I match this finish on a second tile?",
        mechanism="Compare one coat with two on a matched pair of test tiles under the same light",
        funnel="Choose a studio session"), inhouse_ad.default_copy())
    with pw.sync_playwright() as driver:
        browser = inhouse_ad._browser(driver)
        try:
            page = browser.new_page()
            for style in ("editorial", "bold-type", "minimal-frame"):
                kit = dict(ad_design.DEFAULT, client=True, name="North Coast Studio and Ceramics Lab", style=style)
                for w, h in inhouse_ad.SIZES.values():
                    page.set_viewport_size(dict(width=w, height=h))
                    page.set_content(ad_design.feature(copy, kit, w, h))
                    page.evaluate(inhouse_ad.FIT_JS)
                    bad = page.evaluate("""() => {
                        const safe = document.querySelector('.safe').getBoundingClientRect()
                        return [...document.querySelectorAll('.top,.aud,.in,.btn,.sub')].filter(el => {
                            const r = el.getBoundingClientRect()
                            return r.left < safe.left - 1 || r.right > safe.right + 1 ||
                              r.top < safe.top - 1 || r.bottom > safe.bottom + 1 ||
                              el.scrollWidth > el.clientWidth + 2 ||
                              (el.matches('.in') && r.height > el.parentElement.clientHeight + 2)
                        }).map(el => el.className)
                    }""")
                    assert not bad, (style, w, h, bad)
        finally:
            browser.close()
