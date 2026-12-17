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


def test_old_client_isnt_lost_to_other_clients_newer_jobs(workspace, monkeypatch):
    from operator_ai import api_mbang
    older, _ = client_memory.add(OWNER, "Old studio", research=False)
    newer, _ = client_memory.add(OWNER, "New studio", research=False)
    tid = creative_jobs._tenant_id()
    def job(i, client):
        return dict(id=f"ad-{i}", status="done", created=i, file=f"studio-{i}.png",
                    tenant=tid, kind="image", for_client=client)
    rows = {i: job(i, newer["id"]) for i in range(2, 70)}
    rows[0] = job(0, older["id"])
    rows[1] = job(1, None)
    monkeypatch.setattr(creative_jobs, "_view", lambda: rows)
    assert len(creative_jobs.mine()) == 60
    assert [j["id"] for j in creative_jobs.mine(for_client="")] == ["ad-1"]
    assert [j["id"] for j in api_mbang.creatives_list(OWNER, for_client=older["id"])["done"]] == ["ad-0"]
    assert len(api_mbang.creatives_list(OWNER, for_client=newer["id"])["done"]) == 60


def test_offline_client_never_inherits_the_standard_offer(workspace, monkeypatch):
    from operator_ai import inhouse_ad as ads
    client, _ = client_memory.add(OWNER, "Atelier", research=False)
    monkeypatch.setattr(llm, "available", lambda: False)
    monkeypatch.setattr(llm, "_proxied", lambda: False)
    with member_context.for_saved_client(OWNER, client["id"]):
        job = dict(user=OWNER["username"], kind="carousel", ask="Make an ad")
        with pytest.raises(ads.RenderFailed, match="needs_brief"):
            creative_jobs._copy_for(job)
        client_memory.set_fields(OWNER, client["id"], dict(offer="Tile lab", mechanism="Dip a sample tile"))
        copy = ads.norm_copy(creative_jobs._copy_for(job))
        assert copy["headline"] == "Tile lab" and copy["bullets"] == ["Dip a sample tile"]
        assert not copy["old_way"] and len(copy["steps"]) == 1
        assert copy["hook_lines"] == ["Tile lab", "Dip a sample tile", "Learn more"]
        assert "week" not in json.dumps(copy).lower() and "free training" not in json.dumps(copy).lower()
        slides = ads.carousel_slides(copy)
        assert len(slides) == 3 and slides[-1]["cta"] == "Learn more"
        assert all(not slide["cta"] for slide in slides[:-1])
        assert ad_design.client_layouts(["mockup", "callout", "steps"], "product example") == ["feature", "steps", "founder"]
        assert ad_design.client_layouts(["steps", "mockup"], "method example")[0] == "steps"


def test_client_brief_overrides_are_per_order_and_invalid_model_fields_do_not_become_letters(workspace, monkeypatch):
    from operator_ai import inhouse_ad as ads
    client, _ = client_memory.add(OWNER, "Atelier", research=False)
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(member_method, "writer_notes", lambda *a: ())
    monkeypatch.setattr(member_method, "writer_chat", lambda *a, **kw: ({"headline": "Test glazes", "bullets": "ABC"}, {}))
    with member_context.for_saved_client(OWNER, client["id"]):
        copy, _ = ads.write_copy("image", "Offer: Tile lab\nShow this method: Dip a tile\nCall to action: Pick a bench",
                                 "Internal", "Unverified programme", "Unverified audience")
        assert copy["offer"] == "Tile lab" and copy["bullets"] == ["Dip a tile"]
        assert copy["cta"] == "Pick a bench" and "Unverified" not in json.dumps(copy)
        assert not member_context.profile(OWNER).get("offer")


@pytest.mark.parametrize("count", [3, 4, 5])
def test_practice_preserves_the_creators_sequence_and_predicts_before_the_final_step(count):
    from operator_ai.workshop_slides import workshop
    steps = ["Roll a slab", "Cut two sides", "Join the edges", "Smooth the seam", "Check the corners"][:count]
    facts = dict(avatar="Potters", offer="Slab class", pain="Cracks at the seam",
                 result="A clay box", mechanism=";".join(steps))
    _, slides = workshop(facts)
    practice = [s for s in slides if s["beat"].startswith("Practice ")]
    assert [s["headline"] for s in practice] == steps
    assert len({tuple(s["body"]) for s in practice}) == count
    assert facts["pain"] in next(s["body"] for s in slides if s["beat"] == "Checkpoint")
    prediction = slides[slides.index(practice[-1]) - 1]
    assert prediction["beat"] == "Prediction" and facts["result"] in prediction["body"]
    assert full_build.DECK_MIN <= len(slides) <= full_build.DECK_MAX
