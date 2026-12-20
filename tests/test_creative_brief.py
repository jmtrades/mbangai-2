import json
from operator_ai import outline_angles as brief, creative_jobs
from tests.test_enterprise_operator import AD_SET


def test_render_inputs_keep_brand_across_normalisation():
    package = brief.package(
        AD_SET, {"business_name": "DEMO Unrelated Fitness", "offer": "Other programme"}
    )
    assert len({item["angle"] for item in package}) == 3
    assert len({item["headline"] for item in package}) == 3
    for item in package:
        copy = creative_jobs._copy_for({"copy": item["outline"]})
        assert copy["offer"] == "Peak Ledger Coaching"
        assert copy["eyebrow"] == copy["offer"]
        assert len(copy["bullets"]) == 3
        assert copy["headline"] == item["headline"]
        assert copy["hook_lines"][-1] == copy["cta"] == "Learn more"
        text = json.dumps(copy).lower()
        for fragment in (
            "other programme",
            "unrelated",
            "training",
            "demo",
            "one clear plan",
            "business owners",
            "support when you get stuck",
            "guessing what",
        ):
            assert fragment not in text
    assert "invoice" in package[0]["outline"]["sub"]


def test_outline_uses_workspace_method_or_product_context():
    other = brief.package(
        "Write ads",
        dict(
            business_name="DEMO Chorus Studio",
            offer="Learn harmony",
            mechanism="Hum the root;Sing a third;Record the chord",
        ),
    )
    assert other[1]["outline"]["bullets"] == [
        "Hum the root",
        "Sing a third",
        "Record the chord",
    ]
    sets = [
        brief.package("Create ads for DEMO " + title + ".", {})
        for title in ("Stride Fitness", "Briar Skincare", "Cedar Ceramics")
    ]
    assert len({i[0]["headline"] for i in sets}) == 3
    assert brief.package("Create ads for DEMO OpenAI Coaching.", {}) == []
    assert brief.package("Create ads", {}) == []


def test_chat_and_delayed_confirmation_use_same_named_campaign(monkeypatch):
    from operator_ai import agent

    profile = {
        "business_name": "DEMO Unrelated Fitness",
        "mechanism": "an old offer detail",
        "avatar": "Unrelated Persona",
    }
    monkeypatch.setattr(agent.member_context, "profile", lambda u: profile)
    monkeypatch.setattr(
        agent.mbang, "deliverable", lambda did: {"request": AD_SET, "meta": {}}
    )
    monkeypatch.setattr(agent, "_hf_route", lambda u: (False, False, "needs_key"))
    monkeypatch.setattr(agent, "_render_credits", lambda: 0)
    captured = []

    def capture(user, kind, aspect, prompt, cp, ask):
        captured.append((kind, cp, prompt))
        return {"kind": kind, "source": "inhouse", "status": "done"}

    monkeypatch.setattr(agent, "_start_ad_creative", capture)
    for source in ("", AD_SET):
        turn = agent._Headless()
        turn.user_text = source
        assert (
            agent._render_ad_set(
                turn, "s1", "DEMO", {"username": "demo"}, confirmed=True
            )
            == 4
        )
        assert (
            "3 images" in turn.render_summary and "1 motion ad" in turn.render_summary
        )
    assert captured[:4] == captured[4:]
    assert "Unrelated" not in str(captured) and "an old offer detail" not in str(
        captured
    )
    assert all("Peak Ledger Coaching" in prompt for _, _, prompt in captured)


def test_outline_never_renders_an_empty_comparison_or_foreign_brand(
    monkeypatch, tmp_path
):
    from operator_ai import ad_design as design, inhouse_ad

    source = brief.package(AD_SET, {})[0]["outline"]
    copy = inhouse_ad.norm_copy(source)
    other = dict(
        design.DEFAULT,
        name="Old client",
        images={
            "logo": "DEMO-foreign-image",
            "photo": "DEMO-foreign-image",
            "headshot": "DEMO-foreign-image",
        },
    )
    kit = brief.artwork(copy, other)
    assert (
        kit["name"] == "Peak Ledger Coaching"
        and not kit["images"]
        and "DEMO-foreign-image" not in str(kit)
        and "Old client" not in str(kit)
    )
    assert (
        brief.artwork(copy, dict(other, name=kit["name"]))["images"] == other["images"]
    )
    previous = []
    chosen = []
    for _ in range(3):
        chosen.append(
            design.lead_layout(copy, kit, list(design.LAYOUTS), previous=previous)
        )
        previous.append(dict(copy=copy))
    assert chosen == ["feature", "steps", "founder"]
    rendered = []

    def render(c, jobs, **kw):
        rendered.extend(j[0] for j in jobs)
        assert kw["kit"]["images"] == {}
        return [tmp_path / j[2] for j in jobs]

    monkeypatch.setattr(inhouse_ad, "render_images", render)
    monkeypatch.setattr(inhouse_ad, "chrome_ok", lambda: True)
    inhouse_ad._make("image", "1:1", copy, "demo-outline", layout="callout", kit=other)
    assert set(rendered) == set(chosen)
    assert other["images"]["photo"] == "DEMO-foreign-image"


def test_motion_ads_keep_words_whole_at_every_aspect():
    from operator_ai import inhouse_ad as ih, ad_design
    from playwright.sync_api import sync_playwright

    copy = brief.package(AD_SET, {})[0]["outline"]
    assert "Price the next exception" in copy["hook_lines"]
    kit = brief.artwork(copy, dict(ad_design.DEFAULT, images={}))
    with sync_playwright() as p:
        browser = ih._browser(p)
        try:
            for w, h in ih.VIDEO_SIZES.values():
                doc, _ = ih._video_html(copy, w, h, kit=kit)
                page = browser.new_page(viewport={"width": w, "height": h})
                page.set_content(doc)
                ih._fit_motion_text(page)
                words = page.locator(".ln .w")
                assert words.count() >= 12
                bad = words.evaluate_all("""items => items.filter(x => {
                    const s=getComputedStyle(x);
                    return x.offsetHeight > 1.2 * parseFloat(s.lineHeight) ||
                        x.scrollWidth > x.parentElement.clientWidth+1;
                }).map(x=>x.innerText)""")
                assert bad == [], (w, h, bad)
                assert page.evaluate(
                    "Array.from(document.querySelectorAll('.ln,.hl')).every(x=>x.scrollWidth<=x.clientWidth+1 && x.offsetHeight<=x.parentElement.clientHeight)"
                )
                page.close()
        finally:
            browser.close()
