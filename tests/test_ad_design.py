"""In-house ad builder v2: direct-response layouts, brand colours from the site, the person's own images, research-ranked layouts.
Nothing invented: no proof, numbers, testimonials or stock people."""
import os, re, tempfile
import pytest
from operator_ai import ad_design as D, inhouse_ad as ia

LONG = {"eyebrow": "For busy online fitness coaches", "headline": "Your calendar is empty because every one of your ads is far too vague",
        "highlight": "vague", "sub": "A step by step programme that builds one offer, one ad and one booking flow with you, start to finish",
        "bullets": ["One offer people actually say yes to", "Ads that pre-qualify every single call", "A booking flow you can repeat weekly"],
        "cta": "Watch the free training", "offer": "The 12-Week Client Engine Programme", "pain": "Posting every single day and still no calls?",
        "old_way": ["Posting daily and hoping", "A vague offer and vague ads", "Chasing cold leads in DMs"],
        "steps": [{"t": "Sharpen the offer now", "d": "One clear promise for one kind of client"}, {"t": "Run one clear ad", "d": "It speaks to the problem they already feel"},
                  {"t": "Book the right calls", "d": "A simple booking flow you can repeat"}]}

def test_brand_from_html_prefers_theme_colour_and_skips_greys():
    k = D.brand_from_html("<meta name='theme-color' content='#0f766e'><style>.a{color:#333}.b{color:#eeeeee}.c{color:#f59e0b}</style>")
    assert k["accent"] == "#0f766e" and k["accent2"] == "#f59e0b"
    assert D.brand_from_html("<style>.a{color:#333;background:#fafafa}</style>") is None

def test_site_colours_never_fetches_in_tests_and_uses_injected_fetch(monkeypatch, tmp_path):
    monkeypatch.setattr(D, "_kit_dir", lambda: tmp_path)
    assert D.site_colours("example.com") is None                     # no network under pytest
    k = D.site_colours("example.com", fetch=lambda u: ("<style>:root{--brand:#7c3aed}</style>", ""))
    assert k["accent"] == "#7c3aed" and k["source"] == "website"
    assert D.site_colours("example.com", fetch=lambda u: 1 / 0)["accent"] == "#7c3aed"   # cached a week

def test_layouts_are_ranked_on_winning_ad_structure():
    pain = {"winners": [{"structure": {"hook_type": "question", "angle": "pain / problem", "visual_style": ""}}] * 3}
    mech = {"winners": [{"structure": {"hook_type": "how-to", "angle": "mechanism / method", "visual_style": ""}}] * 3}
    assert D.research_order(pain)[0][0] == "callout" and "3 live winning ads" in D.research_order(pain)[1]
    assert D.research_order(mech)[0][0] == "steps"
    assert D.research_order({"winners": []}) == (list(D.LAYOUTS), "")

def test_contrast_picks_readable_text():
    assert D.on("#ffc94d") != "#ffffff" and D.on("#101218") == "#ffffff"

def test_templates_invent_nothing_and_use_own_images_only():
    c = ia.norm_copy(LONG); k = dict(D.DEFAULT, images={}, name="DEMO Co")
    for l in D.LAYOUTS:
        for a, (w, h) in ia.SIZES.items():
            html = D.tpl(l, c, k, w, h)
            assert "<img" not in html                                       # no stock photos, no people when none uploaded
            text = re.sub(r"<[^>]+>", " ", re.sub(r"<style>.*?</style>|<svg.*?</svg>", " ", html, flags=re.S))
            assert not re.search(r"[£$€]\s?\d|\b\d+%|testimonial|guarantee|\d+ (?:clients|students|members)", text, re.I)
    assert "Illustrative mockup" in D.tpl("mockup", c, k, 1080, 1350)
    own = dict(k, images={"headshot": "data:image/png;base64,AAAA", "logo": "data:image/png;base64,BBBB", "logo_tone": "light"})
    f = D.tpl("founder", c, own, 1080, 1350)
    assert "AAAA" in f and "BBBB" in f and "A note from DEMO Co" in f and "testimonial" not in f.lower()
    assert "padding:12px 18px" in D.tpl("steps", c, own, 1080, 1350)      # light logo on a light layout gets a dark chip

def test_norm_copy_fills_v2_fields_and_scrubs_claims():
    c = ia.norm_copy({"headline": "Get clients fast", "pain": "Made £10k/month? No.", "steps": [{"t": "Guaranteed results", "d": "x"}, {"t": "Step two", "d": "y"}]})
    assert len(c["steps"]) == 3 and len(c["old_way"]) == 3 and c["pain"]
    assert "£" not in c["pain"] and "uarantee" not in c["steps"][0]["t"]

@pytest.mark.skipif(not os.path.exists(ia.CHROME), reason="needs chrome")
def test_every_layout_and_size_fits_long_copy():
    """12 renders of worst-case copy: nothing spills outside the safe zone (9:16 keeps clear of the Reels UI)."""
    from playwright.sync_api import sync_playwright
    c = ia.norm_copy(LONG); k = dict(D.DEFAULT, images={}, name="DEMO Co")
    fails = []
    with sync_playwright() as pw:
        b = ia._browser(pw)
        try:
            for l in D.LAYOUTS:
                for a, (w, h) in ia.SIZES.items():
                    pg = b.new_page(viewport={"width": w, "height": h}); pg.set_content(D.tpl(l, c, k, w, h)); pg.evaluate(ia.FIT_JS)
                    bad = pg.evaluate("""() => { const s = document.querySelector('.safe').getBoundingClientRect(); const out = [];
                        for (const el of document.querySelectorAll('.safe > *, .cta, .btn, h1, .q, .hook')) { const r = el.getBoundingClientRect();
                          const bleed = el.classList.contains('hook'); if (r.bottom > s.bottom + 2 || (!bleed && r.right > s.right + 2)) out.push(el.className || el.tagName); }
                        for (const el of document.querySelectorAll('.fit')) { const i = el.querySelector('.in'); if (i.scrollHeight > el.clientHeight + 12) out.push('fit:' + el.className); }
                        return out; }""")
                    pg.close()
                    if bad: fails.append((l, a, bad))
        finally: b.close()
    assert not fails, fails


def test_placeholder_names_never_show_on_the_ad():
    from operator_ai import ad_design as D
    k = dict(D.DEFAULT, images={}, name="")
    assert D.brand_name(k, {"offer": "the programme"}) == ""
    assert D.brand_name(k, {"offer": "Run Club Pro"}) == "Run Club Pro"
    assert D.brand_name(dict(k, name="Acme Coaching"), {"offer": "the programme"}) == "Acme Coaching"
