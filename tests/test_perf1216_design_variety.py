"""Perfection round (16 Dec 2026), section 5: the measured variety score and the page backdrops.

What is held here:
  * design_variety.similarity is one 0..1 score (picture, palette, type, layout, copy); every pair of the five DEMO businesses
    must stay under design_variety.MAX (0.5) for the same page, with and without screenshots;
  * a part that could not be measured never makes the score better, and nothing measurable is never a pass;
  * the eight backdrops: each one puts its own class and rules on the page, the two coloured ones re-point the colour variables
    inside the hero, tokens saved before backdrops existed keep the look they had;
  * the spacing token really varies (it was read from a bit the 48-bit seed does not have, so it was always the same);
  * in dark mode the white boxes on the VSL pages take the card colours (their text was light on white);
  * rendered in a real browser, no backdrop leaves low-contrast text or sideways scroll at phone or laptop width.
Browser tests use the machine's Chrome and skip when there is none. All data is fictional and marked DEMO."""
import itertools
from pathlib import Path

import pytest

from operator_ai import config
from operator_ai import design_system as DS
from operator_ai import design_variety as DV
from operator_ai import funnel_design as FD
from operator_ai import sites


@pytest.fixture()
def ds_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    return tmp_path


def _has_browser():
    try:
        import playwright.sync_api  # noqa: F401
        from operator_ai.chrome_bin import path
        p = path()
        return bool(p) and Path(p).exists()
    except Exception:
        return False


browser = pytest.mark.skipif(not _has_browser(), reason="no Chrome on this machine")


# ------------------------------------------------------------------ the scorer
def test_demo_profiles_are_five_fictional_businesses_marked_demo():
    assert len(DV.DEMO_PROFILES) >= 5
    assert all("DEMO" in p["business_name"] and p["username"].startswith("demo-") for p in DV.DEMO_PROFILES)
    assert len({p["niche"] for p in DV.DEMO_PROFILES}) == len(DV.DEMO_PROFILES)


def test_the_same_asset_scores_one_and_unrelated_assets_score_low():
    t = DS.generate(DV.DEMO_PROFILES[0], "DEMO A")
    a = DV.asset(t, DV.token_layout(t), "Three steps to a calmer week for new mums who never get a minute")
    assert DV.similarity(a, a) == 1.0
    u = DS.generate(DV.DEMO_PROFILES[1], "DEMO B", lock={"mode": "dark", "hero": "poster", "cta": "sharp", "surface": "cards", "archetype": "lean"})
    b = DV.asset(u, DV.token_layout(u), "Monthly books done for plumbers and electricians without the paperwork pile")
    c = DV.compare(a, b)
    assert c["score"] < 0.5 and c["parts"]["copy"] == 0.0 and c["parts"]["picture"] is None


def test_a_part_that_was_not_measured_carries_no_weight_and_nothing_measured_is_never_a_pass():
    t = DS.generate(DV.DEMO_PROFILES[0], "DEMO A")
    full = DV.compare(DV.asset(t, ("x",), "one two three four five"), DV.asset(t, ("x",), "one two three four five"))
    assert full["score"] == 1.0 and full["parts"]["picture"] is None
    assert DV.compare(DV.asset(), DV.asset())["score"] == 1.0          # nothing to compare: treated as the same, never as different
    assert DV.matrix({})["ok"] is False                                # no pairs is not a pass either


def test_weights_add_up_and_the_bar_is_half():
    assert abs(sum(DV.WEIGHTS.values()) - 1.0) < 1e-9 and DV.MAX == 0.5


def test_layout_counts_the_backdrop():
    t = DS.generate(DV.DEMO_PROFILES[0], "DEMO A", lock={"hero": "split", "backdrop": "grid"})
    u = {**t, "backdrop": "accent"}
    assert DV.token_layout(t) != DV.token_layout(u) and DV.layout_sim(DV.token_layout(t), DV.token_layout(u)) < 1.0


# ------------------------------------------------------------------ every pair of DEMO businesses, same page
@pytest.mark.parametrize("page", ["register", "confirm", "replay", "apply"])
def test_every_pair_of_demo_businesses_is_under_the_bar_without_pictures(page):
    m = DV.demo_matrix("webinar", page)
    assert m["pictures"] is False and len(m["pairs"]) == 10
    assert m["ok"], (page, m["worst"])
    for t in m["tokens"].values():
        assert DS.aa_ok(t), [(f, b, r) for f, b, r in DS.contrast_checks(t) if r < 4.5]


def test_demo_businesses_do_not_share_a_hero_backdrop_font_pair_or_close_colour():
    ts = DV.demo_tokens()
    assert len({(t["hero"], DS.backdrop_of(t)) for t in ts.values()}) == len(ts)
    assert len({t["pair"] for t in ts.values()}) == len(ts)
    for (a, ta), (b, tb) in itertools.combinations(ts.items(), 2):
        assert DS.delta(ta["accent"], tb["accent"]) >= 15, (a, b, ta["accent"], tb["accent"])


def test_demo_pages_use_each_business_own_words_and_carry_no_other_business_name():
    pages = DV.demo_pages("webinar", "register")
    for p in DV.DEMO_PROFILES:
        h = pages[p["username"]]
        assert p["business_name"].removeprefix("DEMO ") in h and p["niche"] in h
        assert "DEMO " not in h
        assert not any(o["business_name"].removeprefix("DEMO ") in h for o in DV.DEMO_PROFILES if o is not p)


@browser
@pytest.mark.parametrize("page", ["register", "confirm"])
def test_every_pair_of_demo_businesses_is_under_the_bar_on_the_rendered_page(page, tmp_path):
    m = DV.demo_matrix("webinar", page, out_dir=tmp_path)
    assert m["pictures"] is True, "the browser is there but nothing was rendered"
    assert all(p["parts"]["picture"] is not None for p in m["pairs"])
    assert m["ok"], (page, m["worst"], [(p["a"], p["b"], p["score"]) for p in m["pairs"]])


# ------------------------------------------------------------------ backdrops
def test_there_are_at_least_eight_backdrops_eight_page_orders_and_seven_heroes():
    assert len(DS.BACKDROPS) >= 8 and len(DS.ARCHETYPES) >= 8 and len(DS.HEROES) >= 7


def test_generate_reaches_every_backdrop_and_a_lock_pins_it():
    seen = {DS.generate({"niche": "coaching", "offer": f"DEMO offer {i}"}, f"DEMO brand {i}")["backdrop"] for i in range(200)}
    assert seen == set(DS.BACKDROPS)
    for b in DS.BACKDROPS:
        assert DS.generate(DV.DEMO_PROFILES[0], "DEMO A", lock={"hero": "split", "backdrop": b})["backdrop"] == b


def test_band_and_offset_heroes_keep_their_own_backdrop():
    assert DS.generate(DV.DEMO_PROFILES[0], "DEMO A", lock={"hero": "band"})["backdrop"] == "band"
    assert DS.generate(DV.DEMO_PROFILES[0], "DEMO A", lock={"hero": "offset"})["backdrop"] == "tint"


def test_tokens_saved_before_backdrops_keep_the_look_they_had():
    t = DS.generate(DV.DEMO_PROFILES[0], "DEMO A", lock={"hero": "band"})
    old = {k: v for k, v in t.items() if k != "backdrop"}
    assert DS.backdrop_of(old) == "band" and "b-band" in FD.body_class(old)
    assert f"background:{t['band']}" in FD.css(old)
    plain = {k: v for k, v in DS.generate(DV.DEMO_PROFILES[0], "DEMO A", lock={"hero": "split"}).items() if k != "backdrop"}
    assert DS.backdrop_of(plain) == "none" and "b-none" in FD.body_class(plain)
    assert DS.backdrop_of({**plain, "hero": "offset"}) == "tint"


@pytest.mark.parametrize("b", sorted(DS.BACKDROPS))
def test_each_backdrop_puts_its_class_and_rules_on_the_page(b):
    t = DS.generate(DV.DEMO_PROFILES[2], "DEMO C", lock={"hero": "split", "backdrop": b})
    c = {**sites._rules_copy("webinar", "", DV.DEMO_PROFILES[2], None, ""), "accent": t["accent"]}
    h = FD.apply(sites.render("webinar", "register", c, lambda x: f"/{x}"), t)
    assert f" b-{b} " in h.split("<body", 1)[1].split(">", 1)[0].replace('"', " ")
    css = FD.css(t)
    if b == "none": assert "body.b-none" not in css
    else: assert f"body.b-{b} .hero" in css and f"body.b-{b} .hero2" in css


def test_the_coloured_backdrops_repoint_the_colour_variables_and_boxes_get_the_page_colours_back():
    t = DS.generate(DV.DEMO_PROFILES[0], "DEMO A", lock={"hero": "split", "backdrop": "accent"})
    css = FD.css(t)
    assert f"body.b-accent .hero,body.b-accent .hero2{{--ink:{t['on_accent']};--muted:{t['on_accent']};--accent-t:{t['on_accent']};--acc:{t['on_accent']};--acc-ink:{t['accent']}" in css
    assert f"body.b-accent .hero .card,body.b-accent .hero2 .card" in css and f"--ink:{t['ink']};--muted:{t['muted']};--accent-t:{t['accent_text']};--acc:{t['accent']}" in css
    t = DS.generate(DV.DEMO_PROFILES[0], "DEMO A", lock={"hero": "split", "backdrop": "band"})
    assert f"--ink:{t['band_ink']};--muted:{t['band_muted']};--accent-t:{t['band_accent']}" in FD.css(t)


def test_every_text_colour_a_coloured_backdrop_uses_is_a_checked_pair():
    for pair in (("on_accent", "accent"), ("band_ink", "band"), ("band_muted", "band"), ("band_accent", "band"),
                 ("ink", "soft"), ("muted", "soft"), ("accent_text", "soft"), ("accent_text", "card")):
        assert pair in DS.CHECKS, pair


def test_a_font_tweak_keeps_the_backdrop_and_a_new_layout_may_change_it(ds_dir):
    p = DV.DEMO_PROFILES[3]
    t = DS.for_member("demo-keep", p, brand=p["business_name"])
    t2 = DS.regenerate("demo-keep", {"fonts": True}, profile=p, brand=p["business_name"])
    assert (t2["hero"], DS.backdrop_of(t2)) == (t["hero"], DS.backdrop_of(t))


def test_allocation_changes_the_top_of_the_page_before_it_leaves_the_best_fitting_fonts():
    p = DV.DEMO_PROFILES[0]
    first = DS.allocate(p, p["business_name"], [])
    twin = {**first, "pair": "__other__", "accent": "#000000"}       # another member with the same hero and backdrop only
    second = DS.allocate(p, p["business_name"], [twin])
    assert second["nonce"] == 0 and second["pair"] == first["pair"] and second["accent"] == first["accent"]
    assert (second["hero"], second["backdrop"]) != (first["hero"], first["backdrop"])


# ------------------------------------------------------------------ fixes found on the way
def test_the_spacing_token_varies_between_members():
    seen = {DS.generate({"niche": "coaching", "offer": f"DEMO offer {i}"}, f"DEMO brand {i}")["space"] for i in range(60)}
    assert seen == {7, 8, 9}


def test_dark_mode_gives_the_white_vsl_boxes_the_card_colours():
    t = DS.generate(DV.DEMO_PROFILES[0], "DEMO A", lock={"mode": "dark"})
    assert t["mode"] == "dark" and DS.aa_ok(t)
    assert ".chap div,.proof,.opts label,.bo,.checks div,.res a{background:var(--card);color:var(--ink);border-color:var(--line)}" in FD.css(t)
    from operator_ai import vslfunnel
    for cls in (".chap div{background:#fff", ".proof{background:#fff", ".bo{background:#fff", ".checks div{display:flex;gap:12px;background:#fff"):
        assert cls in vslfunnel.XCSS, cls       # the white boxes this rule is for are still drawn that way underneath


# ------------------------------------------------------------------ rendered: contrast and width for every backdrop
@browser
def test_no_backdrop_leaves_low_contrast_text_or_sideways_scroll(tmp_path):
    from operator_ai import funnel_qa
    p = DV.DEMO_PROFILES[1]; items = []
    for mode in ("light", "dark"):
        for b in DS.BACKDROPS:
            if mode == "dark" and b not in ("band", "accent", "tint", "panel"): continue
            t = DS.generate(p, p["business_name"], lock={"hero": "split", "backdrop": b, "mode": mode})
            c = {**sites._rules_copy("webinar", "", p, None, ""), "brand": p["business_name"], "accent": t["accent"]}
            for page in ("register", "confirm"):
                items.append((f"{mode}-{b}-{page}", FD.apply(sites.render("webinar", page, c, lambda x: f"/{x}"), t), page))
    res = funnel_qa.render_shots(items, tmp_path)
    assert len(res) == len(items)
    bad = {n: r["lowcontrast"] for n, r in res.items() if r["lowcontrast"]}
    assert not bad, bad
    wide = [n for n, r in res.items() if r["mobile"]["hscroll"] or r["desktop"]["hscroll"]]
    assert not wide, wide
