"""design-variety (3 Dec 2026): every member's funnels, webinar funnels, landing pages and ads get their OWN design system
(font pairing, palette, layout archetype, ad style), persisted so their assets match, different from every other member's,
and every text colour passes WCAG AA. Synthetic members only; nothing here is a real business."""
import itertools, random, re
import pytest
from operator_ai import config, design_system as DS, funnel_design as FD, sites, ad_design as D

MEMBERS = [  # 20 synthetic members across different niches; 5 named a brand colour, 3 uploaded a logo, the rest get niche palettes
    ("m01", {"business_name": "Peak Form Coaching", "niche": "online fitness coaching", "avatar": "busy dads", "offer": "12-week strength plan", "tone": "blunt"}, None, None),
    ("m02", {"business_name": "Calm Spine Physio", "niche": "physiotherapy clinic", "avatar": "office workers with back pain", "offer": "rehab programme", "tone": "warm"}, None, None),
    ("m03", {"business_name": "Ledgerly", "niche": "bookkeeping for trades", "avatar": "plumbers and electricians", "offer": "monthly books", "tone": "professional"}, None, None),
    ("m04", {"business_name": "StackShield", "niche": "B2B cyber security consulting", "avatar": "SaaS CTOs", "offer": "SOC2 readiness", "tone": "expert"}, "#0ea5e9", None),
    ("m05", {"business_name": "Loud Lion Media", "niche": "Facebook ads agency", "avatar": "local gyms", "offer": "lead gen", "tone": "punchy"}, None, None),
    ("m06", {"business_name": "Keyhole Property", "niche": "property investing", "avatar": "first-time landlords", "offer": "deal sourcing", "tone": "calm"}, None, None),
    ("m07", {"business_name": "Second Spark", "niche": "dating coaching", "avatar": "divorced women over 40", "offer": "confidence course", "tone": "warm"}, None, "logo:#e11d48"),
    ("m08", {"business_name": "Career Ladder", "niche": "career coaching", "avatar": "graduates", "offer": "interview bootcamp", "tone": "friendly"}, None, None),
    ("m09", {"business_name": "Bright Smile Dental", "niche": "dental clinic", "avatar": "nervous patients", "offer": "Invisalign consult", "tone": "gentle"}, "teal", None),
    ("m10", {"business_name": "Flow Studio Yoga", "niche": "yoga and wellness", "avatar": "new mums", "offer": "online classes", "tone": "calm"}, None, None),
    ("m11", {"business_name": "Harbour Homes", "niche": "real estate agent", "avatar": "downsizers", "offer": "free valuation", "tone": "premium"}, None, "logo:#1e3a8a"),
    ("m12", {"business_name": "TaxTidy", "niche": "tax advice for freelancers", "avatar": "freelance designers", "offer": "self-assessment service", "tone": ""}, None, None),
    ("m13", {"business_name": "Shutter & Grain", "niche": "wedding photography", "avatar": "engaged couples", "offer": "full-day package", "tone": "playful"}, "#b45309", None),
    ("m14", {"business_name": "RankRiver", "niche": "SEO content agency", "avatar": "ecommerce brands", "offer": "content retainer", "tone": "direct"}, None, None),
    ("m15", {"business_name": "Fuel Kitchen", "niche": "nutrition coaching", "avatar": "endurance runners", "offer": "race fuelling plan", "tone": "fun"}, None, None),
    ("m16", {"business_name": "Hearth Mortgages", "niche": "mortgage broker", "avatar": "first-time buyers", "offer": "mortgage review", "tone": "kind"}, None, None),
    ("m17", {"business_name": "Grade Lift Tutors", "niche": "maths tutoring", "avatar": "GCSE students' parents", "offer": "weekly tutoring", "tone": "friendly"}, "purple", None),
    ("m18", {"business_name": "Northstar Ops", "niche": "operations consulting for SaaS", "avatar": "founders at 20 staff", "offer": "ops audit", "tone": "no-nonsense"}, None, None),
    ("m19", {"business_name": "Rooted Mind Therapy", "niche": "therapy practice", "avatar": "anxious professionals", "offer": "8-session course", "tone": "empathetic"}, None, "logo:#15803d"),
    ("m20", {"business_name": "Iron Valley Gym", "niche": "strength gym", "avatar": "beginners over 50", "offer": "starter membership", "tone": "bold"}, "orange", None),
]

@pytest.fixture()
def ds_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    return tmp_path

def _logo_png(path, colour):
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (240, 120), (255, 255, 255, 0)); dr = ImageDraw.Draw(im)
    dr.ellipse((10, 10, 110, 110), fill=colour); dr.rectangle((130, 40, 230, 80), fill=(17, 24, 39, 255))
    im.save(path); return path

def _allocate(tmp_path):
    out = {}
    for un, prof, colour, logo in MEMBERS:
        lc = None
        if logo:
            lc = DS.logo_colour(_logo_png(tmp_path / f"{un}.png", logo.split(":", 1)[1]))
        out[un] = DS.for_member(un, {**prof, **({"brand_colour": colour} if colour else {})}, brand=prof["business_name"], logo=lc)
    return out

def test_twenty_members_get_twenty_distinct_design_systems(ds_dir):
    ts = _allocate(ds_dir)
    assert len(ts) == 20
    pairs = [t["pair"] for t in ts.values()]
    layouts = [DS.layout_sig(t) for t in ts.values()]
    palettes = [(t["accent"], t["paper"], t["ink"], t["mode"]) for t in ts.values()]
    assert len(set(pairs)) == 20, pairs                       # no two members share a font pairing
    assert len(set(layouts)) == 20, layouts                   # no two share a layout (archetype x hero x CTA x surface)
    assert len(set(palettes)) == 20                           # no two share a palette
    assert len({DS.signature(t) for t in ts.values()}) == 20
    for (a, ta), (b, tb) in itertools.combinations(ts.items(), 2):
        assert DS.delta(ta["accent"], tb["accent"]) >= 10 or ta["mode"] != tb["mode"] or ta["paper"] != tb["paper"], (a, b)
    # genuinely varied, not 20 tiny variations of one look
    assert len({t["archetype"] for t in ts.values()}) >= 6 and len({t["hero"] for t in ts.values()}) >= 5
    assert len({t["cta"] for t in ts.values()}) >= 5 and len({t["mode"] for t in ts.values()}) >= 2
    assert len({t["head_kind"] for t in ts.values()}) == 2

def test_every_member_palette_passes_wcag_aa(ds_dir):
    for un, t in _allocate(ds_dir).items():
        bad = [(f, b, r) for f, b, r in DS.contrast_checks(t) if r < 4.5]
        assert not bad, (un, bad)

def test_aa_holds_for_many_random_members_and_all_modes():
    rnd = random.Random(7)
    niches = [n for n, _ in DS.NICHE_MAP] + ["", "pet grooming", "crypto education"]
    for i in range(300):
        p = {"business_name": f"Biz {i}", "niche": rnd.choice(niches), "tone": rnd.choice(["", "warm", "blunt", "calm", "fun"])}
        colour = rnd.choice([None, None, "#ffff00", "#00ff00", "#ffffff", "#000000", "#7fdbff", f"#{rnd.randrange(0x1000000):06x}"])
        for mode in DS.MODES:
            t = DS.generate(p, p["business_name"], named_colour=colour, lock={"mode": mode})
            assert DS.aa_ok(t), (p, colour, mode, [c for c in DS.contrast_checks(t) if c[2] < 4.5])

def test_palette_follows_brand_colour_logo_or_niche(ds_dir):
    ts = _allocate(ds_dir)
    assert ts["m04"]["source"] == "named" and ts["m09"]["source"] == "named"
    for un, want in (("m07", "#e11d48"), ("m11", "#1e3a8a"), ("m19", "#15803d")):
        assert ts[un]["source"] == "logo"
        h1, h2 = DS._hls(ts[un]["accent"])[0], DS._hls(want)[0]
        assert min(abs(h1 - h2), 1 - abs(h1 - h2)) < 0.05, (un, ts[un]["accent"], want)   # same hue as their logo
    assert ts["m01"]["source"] == "niche" and ts["m01"]["family"] == "fitness"

def test_logo_colour_ignores_white_black_and_transparency(tmp_path):
    c = DS.logo_colour(_logo_png(tmp_path / "l.png", "#7c3aed"))
    assert c and DS.delta(c, "#7c3aed") < 8
    from PIL import Image
    Image.new("RGB", (50, 50), (255, 255, 255)).save(tmp_path / "w.png")
    assert DS.logo_colour(tmp_path / "w.png") is None

def test_system_is_persisted_and_consistent_across_assets(ds_dir):
    ts = _allocate(ds_dir)
    again = {un: DS.for_member(un, prof, brand=prof["business_name"]) for un, prof, _, _ in MEMBERS}
    assert all(DS.signature(again[u]) == DS.signature(ts[u]) for u in ts)
    k = D.kit({"username": "m05"}, profile=MEMBERS[4][1], fetch=lambda u: None)   # the ad kit uses the same system
    assert k["head_font"] == ts["m05"]["head_font"] and k["style"] == ts["m05"]["ad_style"] and k["accent"] == ts["m05"]["accent"]

def _render(t, page="register", kind="webinar"):
    c = {"brand": "Demo Co (sample)", "eyebrow": "Free training", "headline": "A sample headline for a demo page", "highlight": "", "sub": "Demo copy.",
         "cta": "Save my seat", "bullets": ["One", "Two", "Three"], "for_who": ["A", "B"], "how": ["x", "y", "z"], "faq": [{"q": "Q?", "a": "A."}],
         "steps": ["s1", "s2", "s3"], "questions": ["q1"], "apply_head": "Apply", "apply_sub": "Sub", "replay_head": "R", "replay_sub": "S", "accent": t["accent"]}
    return FD.apply(sites.render(kind, page, c, lambda p: f"/{p}"), t)

def _kinds(h): return [k for k in (FD.section_kind(m.group(0)) for m in FD._SEC.finditer(h)) if k]

def test_rendered_pages_differ_in_layout_fonts_and_colours(ds_dir):
    ts = _allocate(ds_dir)
    pages = {u: _render(t) for u, t in ts.items()}
    orders = {tuple(_kinds(h)) for h in pages.values()}
    assert len(orders) >= 5, orders                                    # real section order differs between members
    fonts = {tuple(re.findall(r"/fx/fonts/(\w+)\.woff2", h)) for h in pages.values()}
    assert len(fonts) == 20
    for u, h in pages.items():
        t = ts[u]
        assert f"--acc:{t['accent']}" in h and f"--bg:{t['paper']}" in h and f"v-{t['hero']}" in h and f"c-{t['cta']}" in h
        assert sorted(_kinds(h)) == sorted(_kinds(sites.render("webinar", "register", {**_c(), "accent": t["accent"]}, lambda p: p)))   # nothing dropped

def _c():
    return {"brand": "Demo Co (sample)", "eyebrow": "Free training", "headline": "A sample headline for a demo page", "highlight": "", "sub": "Demo copy.",
            "cta": "Save my seat", "bullets": ["One", "Two", "Three"], "for_who": ["A", "B"], "how": ["x", "y", "z"], "faq": [{"q": "Q?", "a": "A."}]}

def test_reorder_moves_only_known_sections_and_keeps_everything():
    h = ("<body><header class='hero'></header><section><div class=\"cols\">L</div></section><section>LETTER</section>"
         "<section><h2>Who this is for</h2></section><section><details>F</details></section><section><div class=\"band\">B</div></section><footer></footer>")
    out = FD.reorder(h, ["band", "faq", "who", "learn", "proof"])
    secs = [m.group(0) for m in FD._SEC.finditer(out)]
    assert secs[1] == "<section>LETTER</section>"                       # unknown section never moves
    assert [FD.section_kind(s) for s in secs] == ["band", None, "faq", "who", "learn"]
    assert sorted(secs) == sorted(m.group(0) for m in FD._SEC.finditer(h))

def test_member_can_tweak_and_regenerate(ds_dir):
    ts = _allocate(ds_dir)
    cur = ts["m03"]
    serif = DS.regenerate("m03", {"pair_kind": "serif"} if cur["head_kind"] == "sans" else {"pair_kind": "sans"}, profile=MEMBERS[2][1])
    assert serif["head_kind"] != cur["head_kind"]
    assert (serif["archetype"], serif["hero"], serif["cta"], serif["surface"]) == (cur["archetype"], cur["hero"], cur["cta"], cur["surface"])   # only fonts changed
    dark = DS.regenerate("m03", {"mode": "dark"}, profile=MEMBERS[2][1])
    assert dark["mode"] == "dark" and dark["pair"] == serif["pair"] and DS.aa_ok(dark)
    new = DS.regenerate("m03", {"regenerate": True}, profile=MEMBERS[2][1])
    assert DS.signature(new) != DS.signature(dark)
    others = [t for u, t in ts.items() if u != "m03"]
    assert DS.layout_sig(new) not in {DS.layout_sig(o) for o in others}
    assert DS.for_member("m03", MEMBERS[2][1])["pair"] == new["pair"]   # the new look is what their next asset uses
    assert DS.undo("m03")["mode"] == "dark"

def test_parse_tweak_from_chat():
    assert DS.parse_tweak("give my funnel a new look") == {"regenerate": True}
    assert DS.parse_tweak("use a serif font on the page") == {"pair_kind": "serif"}
    assert DS.parse_tweak("make the page darker")["mode"] == "dark"
    assert DS.parse_tweak("try a different layout") == {"layout": True}
    assert DS.parse_tweak("change the headline to Hello") is None
    assert "mode" not in (DS.parse_tweak("make the buttons dark blue colour") or {})

def test_ad_styles_vary_and_carry_member_fonts(ds_dir):
    ts = _allocate(ds_dir)
    assert len({t["ad_style"] for t in ts.values()}) >= 5
    kits = {u: FD.ad_kit(t, brand="Demo") for u, t in ts.items()}
    css = {u: D.style_css(k) for u, k in kits.items()}
    assert all("@font-face" in c and "data:font/woff2;base64," in c for c in css.values())
    html = D.tpl("callout", {"headline": "Sample demo headline", "highlight": "demo", "sub": "Demo.", "cta": "Watch", "eyebrow": "Demo", "offer": "Demo"},
                 kits["m01"], 1080, 1080)
    assert "mb-hf" in html and D.AD_STYLE_CSS[ts["m01"]["ad_style"]] in html

def test_fonts_are_curated_self_hosted_and_licensed():
    from pathlib import Path
    d = Path(DS.__file__).parent / "static" / "fonts"
    lic = (d / "FONTS_LICENCE.md").read_text()
    for p in DS.PAIRS:
        for f in (p[1], p[3]):
            assert (d / f"{f}.woff2").is_file(), f
            assert DS.FONTS[f] in lic
    assert len(DS.PAIRS) >= 20 and len({p[0] for p in DS.PAIRS}) == len(DS.PAIRS)
