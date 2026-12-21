"""Upgrade round, phase B: the deck design engine (deck_design.py), "Customise design", and the quality self-check.

Offline, no AI. Every business here is made up (DEMO ...)."""
import contextlib, io, itertools, json, re, zlib
import pytest
from fastapi import HTTPException

from exec_fakes import tenant, OWNER
from operator_ai import deck_design as DD

BIZ = [("DEMO Zorblax Pilates", "pilates for new mums", "new mums who want their core strength back"),
       ("DEMO Quibbleton Bookkeeping", "bookkeeping for tradespeople", "plumbers and electricians behind on their books"),
       ("DEMO Vantablue Agency", "lead generation agency for dentists", "dental practice owners"),
       ("DEMO Marlowe & Finch Property", "buy-to-let property coaching", "first-time landlords"),
       ("DEMO Snorkelwick Dating", "dating coaching for divorced men", "divorced men over 40")]
LONG = "This is a deliberately long point that keeps going so that it has to wrap over several lines on any slide, and then it carries on a little more to be sure"
SAMPLE = [
    {"beat": "Title", "headline": "DEMO Zorblax: get your first ten clients without paid ads", "body": ["For new coaches", "Stay to the end for the plan"], "notes": "Open warmly."},
    {"beat": "Who it's for", "headline": "This is for new coaches", "body": ["You want a clear next step", "You are ready to do the work"]},
    {"beat": "Big idea", "headline": "One offer, one audience, one channel", "body": []},
    {"beat": "Shift", "headline": "The belief that keeps you stuck", "body": ["Old belief: more content means more clients", "New belief: one clear offer means more clients", "Example: a fictional coach who posted daily for a year"]},
    {"beat": "Method", "headline": "How it works", "body": ["Step 1: pick one audience", "Step 2: write one offer", "Step 3: start ten conversations a day"]},
    {"beat": "Points", "headline": "Three things to remember", "body": ["Foundation", "Order", "Repeatable"]},
    {"beat": "Checklist", "headline": "What you need before you start", "body": ["A clear audience", "One offer", "A way to take payment", "A booking link", "Thirty minutes a day", "A simple tracker"]},
    {"beat": "Detail", "headline": "A slide with a great deal to say, written the way a member might really write it when they have a lot on their mind", "body": [LONG, LONG, "A short one"]},
    {"beat": "Quote", "headline": "Café owners, naïve plans & “smart” quotes — £500 → €600", "body": ["Ünïcödé is kept as it is"]},
    {"beat": "Close", "headline": "Your next step", "body": ["Book a call", "Bring one question"], "notes": "One call to action."},
]


def rules_deck(name, niche, who):
    from operator_ai import full_build
    return full_build.rules_webinar_slides(request=f"build a webinar for {name}, {niche}", ctx=f"{name}: {niche}", who=who, offer=f"{name} 12 week programme", result="", pain="")


def pptx_texts(data):
    from pptx import Presentation
    prs = Presentation(io.BytesIO(data))
    return [[sh.text_frame.text for sh in sl.shapes if sh.has_text_frame and sh.text_frame.text.strip()] for sl in prs.slides], prs

def pdf_pages(data):
    """Text drawn on each page of the PDF, in order."""
    pages = []
    for m in re.finditer(rb"/Filter /FlateDecode >>\nstream\n(.*?)\nendstream", data, re.S):
        raw = zlib.decompress(m.group(1))
        pages.append(" ".join(x.decode("cp1252").replace("\\(", "(").replace("\\)", ")").replace("\\\\", "\\") for x in re.findall(rb"\(((?:[^()\\]|\\.)*)\) Tj", raw)))
    return pages

squash = lambda s: re.sub(r"\s+", " ", s).strip()


# ------------------------------------------------------------------ variety
def test_five_demo_businesses_get_five_clearly_different_decks():
    """Acceptance B: no two of the five look alike. SIMILAR_MAX (0.6) is the bar: two decks may share a typeface, a mode and a layout mix
    (0.35) but not the deck style together with the colour (0.65)."""
    decks, avoid = [], []
    for name, niche, who in BIZ:
        title, slides = rules_deck(name, niche, who)
        d = DD.build(slides, title, None, avoid=avoid, topic=niche)
        assert d["issues"] == [] and len(d["scenes"]) >= 20
        decks.append(d); avoid.append(d["theme"]["style"])
    sigs = [DD.signature(d) for d in decks]
    assert len({s["style"] for s in sigs}) == 5                      # five different deck styles
    assert len({s["hue"] // 20 for s in sigs}) >= 4                  # and the colours follow the business, not one house colour
    for a, b in itertools.combinations(range(5), 2):
        assert DD.similarity(sigs[a], sigs[b]) < DD.SIMILAR_MAX, (a, b, sigs[a], sigs[b])
        assert DD.layout_change(DD.geometry(decks[a]), DD.geometry(decks[b])) >= 0.9   # nearly every slide is laid out differently
    assert DD.similarity(sigs[0], sigs[0]) == 1.0


def test_the_same_deck_twice_is_the_same_design():
    title, slides = rules_deck(*BIZ[0])
    a, b = DD.build(slides, title, None, topic="pilates"), DD.build(slides, title, None, topic="pilates")
    assert DD.signature(a) == DD.signature(b) and DD.geometry(a) == DD.geometry(b)


def test_a_deck_uses_several_layouts_not_one():
    d = DD.build(SAMPLE, "DEMO sample", None, style="rail")
    kinds = [s["kind"] for s in d["scenes"]]
    assert kinds[0] == "cover" and kinds[-1] == "close"
    assert {"statement", "compare", "steps", "cards", "columns", "list"} <= set(kinds), kinds


# ------------------------------------------------------------------ every style draws every kind of slide cleanly, in all three files
@pytest.mark.parametrize("style", list(DD.STYLES))
def test_every_style_passes_its_own_check_and_the_three_files_match(style):
    d = DD.build(SAMPLE, "DEMO sample deck", None, style=style)
    assert d["issues"] == [], d["issues"]
    assert d["theme"]["style"] == style
    n = len(d["scenes"])
    texts, prs = pptx_texts(DD.to_pptx(d, "Edit in your own words"))
    pdf = DD.to_pdf(d); pages = pdf_pages(pdf); html = DD.to_html(d, "Edit in your own words")
    assert len(prs.slides) == n == len(pages) == pdf.count(b"/Type /Page ") == html.count('<section class="s"')      # same number of slides everywhere
    assert prs.slide_width == 12192000 and prs.slide_height == 6858000                                             # 16:9
    for i, (sc, s) in enumerate(zip(d["scenes"], d["slides"])):
        for words in [s["head"]] + s["body"]:
            if sc["kind"] in ("steps",): words = re.sub(r"^step\s*\d+\s*:\s*", "", words, flags=re.I)
            if sc["kind"] == "compare": words = re.sub(r"^[^:]{2,24}:\s*", "", words)
            key = squash(words)
            if sc["kind"] in ("cover",) and words in s["body"][3:]: continue
            assert any(key in squash(t) for t in texts[i]), (style, i, key, texts[i])                               # in the PowerPoint
            first = key.split(" ")[0].encode("cp1252", "replace").decode("cp1252")
            assert first in pages[i], (style, i, first)                                                            # and on the same PDF page
        assert DD._e(s["head"]) in html                                                                            # and readable in the browser deck
    assert prs.slides[0].notes_slide.notes_text_frame.text.startswith("Open warmly.")
    assert pdf.startswith(b"%PDF-1.4") and pdf.rstrip().endswith(b"%%EOF")
    assert "<script" not in html and "http://" not in html.replace("http://www.w3.org/2000/svg", "") and "https://" not in html   # self-contained, nothing loaded from outside


def test_text_colours_pass_contrast_in_every_style_and_mode():
    from operator_ai import ad_design as D
    for (name, niche, who), style in itertools.product(BIZ, DD.STYLES):
        d = DD.build(SAMPLE, name, None, style=style, topic=niche)
        for sc in d["scenes"]:
            for p in sc["p"]:
                if p["k"] != "text": continue
                bg = DD.under(sc, p)
                assert bg and D.contrast(p["colour"], bg) >= (3.0 if p["size"] >= 24 or (p["bold"] and p["size"] >= 18.5) else 4.5), (style, name, p["t"][:30], p["colour"], bg)


def test_member_words_are_never_dropped_or_changed():
    slides = [{"headline": "DEMO deck", "body": []}] + [{"headline": f"Slide {i}", "body": [f"{LONG} ({i}.{j})" for j in range(9)]} for i in range(3)] + [{"headline": "End", "body": ["Bye"]}]
    d = DD.build(slides, "DEMO overloaded", None, style="split")
    assert d["issues"] == [] and d["fixed"] and len(d["scenes"]) > len(slides)        # an overloaded slide becomes two, it is not shrunk to nothing
    drawn = " ".join(p["t"] for sc in d["scenes"] for p in sc["p"] if p["k"] == "text")
    for i in range(3):
        for j in range(9): assert f"({i}.{j})" in drawn
    assert all(p["size"] >= 12 for sc in d["scenes"] for p in sc["p"] if p["k"] == "text" and p["role"] == "bullet")


# ------------------------------------------------------------------ the self-check catches a deliberately broken slide
def _good():
    d = DD.build(SAMPLE, "DEMO sample deck", None, style="frame")
    assert d["issues"] == []
    return d

def _codes(d, slide): return {x["code"] for x in DD.check(d["scenes"]) if x["slide"] == slide}

def test_self_check_catches_text_that_overflows_its_box():
    d = _good(); t = next(p for p in d["scenes"][1]["p"] if p["k"] == "text" and p["role"] == "title")
    t["hmax"] = 20.0; t["lines"] = DD.wrap(LONG * 3, t["size"], t["w"], True, t["font"]); t["h"] = len(t["lines"]) * t["size"] * DD.LH
    assert "overflow" in _codes(d, 2)

@pytest.mark.parametrize("junk", ["**Bold claim**", "Lorem ipsum dolor sit amet", "None", "Hello {{first_name}}", "[your offer here]", "[object Object]", "undefined"])
def test_self_check_catches_leftover_filler_text(junk):
    d = _good(); t = next(p for p in d["scenes"][1]["p"] if p["k"] == "text" and p["role"] == "bullet")
    t["t"] = junk
    assert "junk" in _codes(d, 2)

def test_filler_text_is_removed_before_the_deck_is_drawn_and_real_words_are_kept():
    slides = [{"headline": "**DEMO Zorblax Reset**", "body": ["A calmer plan"]},
              {"headline": "None", "body": ["**Three** steps that fit a week", "lorem ipsum dolor sit amet.", "[insert proof here]", "None", "Costs 5 * 2 hours, not 20"]},
              {"headline": "undefined", "body": ["None", "{{cta}}"]},
              {"headline": "Start today", "body": ["Book a call"]}]
    d = DD.build(slides, "DEMO", topic="pilates")
    assert DD.norm(DD.norm(slides)) == DD.norm(slides)                         # safe to run twice
    words = [p["t"] for sc in d["scenes"] for p in sc["p"] if p["k"] == "text"]
    assert not any(DD.JUNK.search(w) for w in words) and not d["issues"]
    assert "DEMO Zorblax Reset" in words and "Three steps that fit a week" in words and "Costs 5 * 2 hours, not 20" in words   # real words, single stars and all, untouched
    assert len(d["scenes"]) == 3                                               # the slide that was only filler is gone, not shown blank
    assert DD.tidy("A normal line.") == "A normal line." and DD.tidy("None of this is hard") == "None of this is hard" and DD.tidy("N/A") == ""

def test_self_check_catches_a_line_wider_than_its_box():
    d = _good(); t = next(p for p in d["scenes"][1]["p"] if p["k"] == "text" and p["role"] == "bullet")
    t["lines"] = [LONG]
    assert "overflow" in _codes(d, 2)

def test_self_check_catches_unreadable_contrast_even_when_the_layout_claims_a_safe_background():
    d = _good(); sc = d["scenes"][1]; t = next(p for p in sc["p"] if p["k"] == "text" and p["role"] == "title")
    t["colour"] = sc["bg"]                                         # the same colour as the slide
    assert "contrast" in _codes(d, 2)
    d = _good(); sc = d["scenes"][1]; t = next(p for p in sc["p"] if p["k"] == "text" and p["role"] == "title")
    i = sc["p"].index(t); sc["p"].insert(i, {"k": "rect", "x": 0, "y": 0, "w": DD.W, "h": DD.H, "fill": t["colour"], "role": "shape"})   # a panel slipped in behind the words
    assert "contrast" in _codes(d, 2)

def test_self_check_catches_text_off_the_slide_overlap_tiny_type_and_a_missing_headline():
    d = _good(); t = next(p for p in d["scenes"][2]["p"] if p["k"] == "text" and p["role"] == "title"); t["x"] = DD.W - 40
    assert "off_slide" in _codes(d, 3)
    d = _good(); bl = [p for p in d["scenes"][1]["p"] if p["k"] == "text" and p["role"] == "bullet"]; bl[1]["y"] = bl[0]["y"] + 2
    assert "overlap" in _codes(d, 2)
    d = _good(); t = next(p for p in d["scenes"][1]["p"] if p["k"] == "text" and p["role"] == "bullet"); t["size"] = 7
    assert "tiny" in _codes(d, 2)
    d = _good(); t = next(p for p in d["scenes"][1]["p"] if p["k"] == "text" and p["role"] == "title"); t["t"] = ""
    assert "empty" in _codes(d, 2)

def test_self_check_catches_a_missing_picture_and_words_on_top_of_a_photo(tmp_path):
    d = _good(); sc = d["scenes"][1]
    sc["p"].append({"k": "image", "x": 600, "y": 200, "w": 200, "h": 200, "path": str(tmp_path / "gone.jpg"), "bg": "#ffffff", "contain": False, "role": "image"})
    assert "image" in _codes(d, 2)
    d = _good(); sc = d["scenes"][1]; t = next(p for p in sc["p"] if p["k"] == "text" and p["role"] == "title")
    sc["p"].insert(sc["p"].index(t), {"k": "image", "x": 0, "y": 0, "w": DD.W, "h": DD.H, "path": __file__, "bg": "#ffffff", "contain": False, "role": "image"})
    assert "contrast" in _codes(d, 2)

def test_a_clean_deck_reports_nothing_and_issues_name_the_slide_in_plain_words():
    d = _good(); t = next(p for p in d["scenes"][4]["p"] if p["k"] == "text" and p["role"] == "title"); t["colour"] = d["scenes"][4]["bg"]
    issues = DD.check(d["scenes"])
    assert [x["slide"] for x in issues] == [5] and "hard to read" in issues[0]["msg"] and not re.search(r"hmax|prim|scene", issues[0]["msg"])


def test_a_deck_that_fails_its_check_is_not_saved_and_the_plain_deck_ships_instead(ws, monkeypatch):
    from operator_ai import full_build
    real = DD.build
    def broken(*a, **k):
        d = real(*a, **k); t = next(p for p in d["scenes"][1]["p"] if p["k"] == "text" and p["role"] == "title"); t["colour"] = d["scenes"][1]["bg"]
        d["issues"] = DD.check(d["scenes"]); return d
    monkeypatch.setattr(DD, "build", broken)
    title, slides = rules_deck(*BIZ[0])
    out = full_build.deck_files(slides, title, "demo-broken-deck", footer="Edit in your own words")
    assert out.get("pptx") == "deck.pptx" and out.get("pdf") == "deck.pdf" and not out.get("design")       # the old renderer's files, nothing lost
    with pytest.raises(KeyError): full_build.file_path("demo-broken-deck", "design.json")


# ------------------------------------------------------------------ pictures from the brand kit
def _png(w, h, colour, alpha=False):
    from PIL import Image
    b = io.BytesIO(); Image.new("RGBA" if alpha else "RGB", (w, h), colour + ((120,) if alpha else ())).save(b, "PNG"); return b.getvalue()

@pytest.fixture
def ws():
    from operator_ai import schema, tenancy, threads
    t = tenant(practice=False)
    with tenancy.use(t):
        schema.init_bound(); threads.init()
        yield t

def test_the_members_brand_kit_colour_logo_and_photo_are_used(ws):
    from operator_ai import brand_kit as BK
    BK.set_fields("boss", {"colours": {"accent": "#be185d"}, "vibe": "luxury", "niche": "DEMO pilates for new mums"})
    BK.add_asset("boss", "DEMO logo.png", _png(600, 240, (190, 24, 93), alpha=True), "logo")
    BK.add_asset("boss", "DEMO headshot.png", _png(800, 800, (40, 60, 90)), "headshot")
    d = DD.build(SAMPLE, "DEMO branded deck", "boss")
    assert d["issues"] == []
    th = d["theme"]
    assert th["P"]["accent"].lower() == "#be185d" and th["mode"] == "dark" and th["style"] in ("poster", "editorial", "frame")   # the kit's colour and feel
    imgs = [p for sc in d["scenes"] for p in sc["p"] if p["k"] == "image"]
    assert any(p["contain"] for p in imgs)                                                     # the logo, never cropped
    texts, prs = pptx_texts(DD.to_pptx(d))
    assert sum(1 for sh in prs.slides[0].shapes if sh.shape_type == 13) >= 1                   # a real picture on the cover
    pdf = DD.to_pdf(d)
    assert b"/Subtype /Image" in pdf and b"/DCTDecode" in pdf and "data:image/jpeg;base64," in DD.to_html(d)
    BK.delete_asset("boss", BK.get("boss")["logo"])                                            # a removed file never breaks the next deck
    assert DD.build(SAMPLE, "DEMO branded deck", "boss")["issues"] == []


# ------------------------------------------------------------------ files, customise, versions
def test_deck_files_are_the_designed_deck_and_a_members_next_decks_look_different(ws):
    from operator_ai import full_build
    styles = []
    tok = DD.MEMBER.set("boss")
    try:
        for i, (name, niche, who) in enumerate(BIZ):
            title, slides = rules_deck(name, niche, who)
            out = full_build.deck_files(slides, title, f"demo-five-{i}", footer="Edit in your own words")
            assert out["design"] and out["checked"] and out["pptx"] == "deck.pptx" and out["pdf"] == "deck.pdf" and out["html"] == "deck.html" and out["dir"] == f"demo-five-{i}"
            texts, prs = pptx_texts(full_build.file_path(out["dir"], "deck.pptx").read_bytes())
            assert len(prs.slides) == out["slides"] == len(pdf_pages(full_build.file_path(out["dir"], "deck.pdf").read_bytes())) >= 20
            html = full_build.file_path(out["dir"], "deck.html").read_text(encoding="utf-8")
            assert "Edit in your own words" in html and slides[0]["headline"] in html
            styles.append(out["style"])
    finally: DD.MEMBER.reset(tok)
    assert len(set(styles)) == 5, styles
    sigs = [x["sig"] for x in DD.recent("boss")]
    assert all(DD.similarity(a, b) < DD.SIMILAR_MAX for a, b in itertools.combinations(sigs, 2))


def test_customise_gives_three_different_designs_a_new_version_and_a_way_back(ws):
    from operator_ai import full_build
    title, slides = rules_deck(*BIZ[1])
    out = full_build.deck_files(slides, title, "demo-custom", footer="Edit in your own words")
    folder = full_build.file_path("demo-custom", "design.json").parent
    v1 = {n: (folder / n).read_bytes() for n in ("deck.pptx", "deck.pdf", "deck.html")}
    o = DD.options(folder)
    assert o["current"]["style"] == out["style"] and len(o["options"]) == 3
    assert len({x["style"] for x in o["options"]} | {out["style"]}) == 4                        # three designs, none of them the current one
    for x in o["options"]:
        assert x["cover"].startswith("<svg") and x["inside"].startswith("<svg") and "<script" not in x["cover"] and x["name"] and x["about"]
    assert len({x["cover"] for x in o["options"]}) == 3
    pick = o["options"][1]["style"]
    r = DD.restyle(folder, pick)
    assert r["version"] == 2 and r["style"] == pick and r["layout_change"] >= 0.9               # a visibly different layout on nearly every slide
    v2 = {n: (folder / n).read_bytes() for n in v1}
    assert all(v2[n] != v1[n] for n in v1)
    t1, _ = pptx_texts(v1["deck.pptx"]); t2, _ = pptx_texts(v2["deck.pptx"])
    words = lambda t: sorted(squash(x) for sl in t for x in sl if not re.fullmatch(r"\d+( / \d+)?", x.strip()))
    assert words(t1) == words(t2)                                                               # the same words, only the look changed
    r3 = DD.restyle(folder)                                                                     # "surprise me": a style not used yet
    assert r3["version"] == 3 and r3["style"] not in (out["style"], pick)
    back = DD.restore(folder, 1)
    assert back["style"] == out["style"] and all((folder / n).read_bytes() == v1[n] for n in v1)
    o = DD.options(folder)
    assert [v["n"] for v in o["versions"]] == [1, 2, 3] and [v["current"] for v in o["versions"]] == [True, False, False]
    with pytest.raises(KeyError): DD.restore(folder, 9)


def _deliverable(user, key, title="DEMO webinar deck"):
    """A saved deck deliverable owned by `user`, built by the real deck writer."""
    from operator_ai import db, full_build, mbang
    mbang.init()
    t, slides = rules_deck(*BIZ[2])
    tok = DD.MEMBER.set(user)
    try: deck = full_build.deck_files(slides, t, key, footer="Edit in your own words")
    finally: DD.MEMBER.reset(tok)
    deck["slides"] = len(slides)
    cols = {r["name"] for r in db.q("PRAGMA table_info(deliverables)")}
    row = {"owner": user, "skill": "webinar", "title": title, "request": "build my webinar", "markdown": "# " + title, "created": __import__("time").time(), "meta": json.dumps({"deck": deck, "key": key}), "demo": 0, "run_id": 0}
    row = {k: v for k, v in row.items() if k in cols}
    db.x(f"INSERT INTO deliverables({','.join(row)}) VALUES({','.join('?' * len(row))})", tuple(row.values()))
    return db.q("SELECT id FROM deliverables ORDER BY id DESC LIMIT 1", one=True)["id"]


def test_the_customise_routes_work_for_the_owner_of_the_deck_only(ws, monkeypatch):
    from operator_ai import api_mbang as API, member_features as MF, tenancy
    did = _deliverable("first_member", "demo-routes")
    mine, other = {"username": "first_member", "role": "student"}, {"username": "second_member", "role": "student"}
    monkeypatch.setattr(tenancy, "is_client", lambda: True)
    o = API.deck_design_options(did, u=mine)
    assert len(o["options"]) == 3
    r = API.deck_design_pick(did, {"style": o["options"][0]["style"]}, u=mine)
    assert r["version"] == 2 and r["current"]["style"] == o["options"][0]["style"] and len(r["versions"]) == 2
    assert API.deck_design_restore(did, {"version": 1}, u=mine)["current"]["version"] == 1
    for call in (lambda: API.deck_design_options(did, u=other), lambda: API.deck_design_pick(did, {}, u=other), lambda: API.deck_design_restore(did, {"version": 1}, u=other)):
        with pytest.raises(HTTPException) as e: call()
        assert e.value.status_code == 404                                                       # another member: not found
    with pytest.raises(HTTPException) as e: API.deck_design_pick(did, {"style": "../../x"}, u=mine)
    assert e.value.status_code == 400
    with pytest.raises(HTTPException) as e: API.deck_design_restore(did, {"version": 44}, u=mine)
    assert e.value.status_code == 404
    monkeypatch.setitem(MF.FEATURES, "design.decks", {"visible": False, "why": "test"})
    with pytest.raises(HTTPException) as e: API.deck_design_options(did, u=mine)
    assert e.value.status_code == 404


def test_flag_off_means_the_old_plain_deck_exactly_as_before(ws, monkeypatch):
    from operator_ai import agent_design, full_build, member_features as MF
    monkeypatch.setitem(MF.FEATURES, "design.decks", {"visible": False, "why": "test"})
    title, slides = rules_deck(*BIZ[3])
    out = full_build.deck_files(slides, title, "demo-flag-off", footer="Edit in your own words")
    assert out["pptx"] == "deck.pptx" and "design" not in out
    assert "class=s" in full_build.file_path("demo-flag-off", "deck.html").read_text(encoding="utf-8")       # the old browser deck
    assert agent_design.fast("customise this", 1, dict(OWNER)) is None


# ------------------------------------------------------------------ chat routing
ROUTED = ["customise this", "Customise this.", "customize it", "customise the deck", "restyle my slides please", "give me a different design", "can I get another look for the slides",
          "try a different style for the deck", "make the deck look different", "change the layout of my slides", "I want a new design for the presentation",
          "use the Poster design", "switch to the editorial style", "show me design options", "what styles can I pick for the deck", "go back to version 1", "undo the design change"]
NOT_ROUTED = ["customise this: make the offer more direct", "rewrite slide 3", "make the headline shorter", "give me a different design for my landing page", "change the look of my website",
              "what is a good slide design?", "build my webinar", "design an ad for my offer", "customise my brand kit", "how do I customise a deck in PowerPoint and change the wording",
              "new logo design", "can you change the price on the offer slide"]

@pytest.mark.parametrize("t", ROUTED)
def test_design_asks_reach_the_tool_when_the_member_has_a_deck(ws, monkeypatch, t):
    from operator_ai import agent_design
    monkeypatch.setattr(agent_design, "_latest", lambda user: (1, "DEMO deck", None))
    got = agent_design.fast(t, 1, dict(OWNER))
    assert got and got[0]["calls"][0]["tool"] == "deck_design", t

@pytest.mark.parametrize("t", NOT_ROUTED)
def test_wording_asks_and_other_things_are_left_to_the_old_paths(ws, monkeypatch, t):
    from operator_ai import agent_design
    monkeypatch.setattr(agent_design, "_latest", lambda user: (1, "DEMO deck", None))
    assert agent_design.fast(t, 1, dict(OWNER)) is None, t

@pytest.mark.parametrize("t", ROUTED[:6])
def test_with_no_designed_deck_nothing_is_caught(ws, t):
    from operator_ai import agent_design
    r = agent_design.fast(t, 1, dict(OWNER))
    # Evening round 15 Dec, item 6 (Junior: "'Customise the deck' with no deck gets an unrelated question. It should offer to make a
    # deck or pick one."): an ask that NAMES a deck is now answered with the no-deck offer instead of being left to the general
    # planner. What this test protects is unchanged: with no designed deck the design tool is never called.
    if re.search(rf"\b{agent_design.THING}\b", t, re.I):
        assert r == ({"action": "clarify", "question": agent_design.NO_DECK, "options": list(agent_design.NO_DECK_OPTIONS), "exact": True}, "fast"), t
    else:
        assert r is None, t
    assert not (r and r[0].get("calls")), t


# ------------------------------------------------------------------ replay through the real chat path
BANNED = re.compile(r"(?<![A-Za-z])(claude|gpt(?:-?\d\w*)?|chatgpt|grok|anthropic|openai|xai|lessons?|modules?|cited|citations?|sops?|gohighlevel|highlevel|ghl|haynes)(?![A-Za-z])", re.I)
JUNK = re.compile(r"\[object Object\]|\bundefined\b|(?<![\w'])None(?![\w'])|\*{3,}|Traceback")

@pytest.fixture
def chat(ws, monkeypatch):
    from operator_ai import agent, db, threads, usage
    monkeypatch.setattr(usage, "billed", lambda *a, **k: contextlib.nullcontext())
    U = dict(OWNER)
    def say(tid, text):
        threads.add_message(tid, "user", text)
        mid = threads.add_message(tid, "assistant", "", meta={"agent": 1, "status": "running"})
        agent.run_turn(tid, mid, U, text)
        r = db.q("SELECT text, meta FROM messages WHERE id=?", (mid,), one=True)
        meta = json.loads(r["meta"] or "{}")
        ev = [e for e in (meta.get("events") or meta.get("blocks") or []) if isinstance(e, dict)]
        return {"text": r["text"] or "", "events": ev, "cards": [e for e in ev if e.get("t") == "card"], "deliverables": [e for e in ev if e.get("t") == "deliverable"]}
    say.new = lambda title="chat": threads.create(U, title)
    yield say
    for k in [k for k, t in agent._BUS.items() if t.done]: agent._BUS.pop(k, None)


def test_replay_customise_this_redraws_the_deck_in_a_different_design(chat):
    from operator_ai import full_build
    did = _deliverable(OWNER["username"], "demo-replay")
    folder = full_build.file_path("demo-replay", "design.json").parent
    before = (folder / "deck.pptx").read_bytes(); style0 = DD._state(folder)["versions"][0]["style"]
    tid = chat.new()
    r = chat(tid, "Customise this")
    st = DD._state(folder)
    assert st["current"] == 2 and st["versions"][1]["style"] != style0 and (folder / "deck.pptx").read_bytes() != before
    assert DD.layout_change(st["versions"][0]["geo"], st["versions"][1]["geo"]) >= 0.9
    assert DD.STYLES[st["versions"][1]["style"]][0] in r["text"] and "words are unchanged" in r["text"] and "go back to version 1" in r["text"]
    assert any(d.get("id") == did and d.get("deck_design") for d in r["deliverables"])            # the card with the updated downloads
    assert any(c.get("kind") == "deck_design" and c.get("id") == did for c in r["cards"])
    assert not BANNED.search(r["text"]) and not JUNK.search(r["text"])
    r = chat(tid, "go back to version 1")
    assert DD._state(folder)["current"] == 1 and (folder / "deck.pptx").read_bytes() == before and "version 1" in r["text"]
    r = chat(tid, "show me design options")
    assert DD._state(folder)["current"] == 1 and any(c.get("kind") == "deck_design" for c in r["cards"]) and "three other designs" in r["text"]
    r = chat(tid, "use the Poster design")
    assert DD._state(folder)["versions"][-1]["style"] == "poster" or style0 == "poster"


def test_replay_customise_this_with_no_deck_is_not_swallowed(chat):
    r = chat(chat.new(), "give me a different design")
    assert not any(c.get("kind") == "deck_design" for c in r["cards"]) and "Redrawing" not in json.dumps(r["events"])


def test_web_exports_use_only_bundled_brand_faces(monkeypatch):
    from operator_ai import brand_kit
    kit = {"fonts": {"heading": "Playfair Display", "body": "Manrope"}}
    monkeypatch.setattr(brand_kit, "active_design", lambda *args: kit)
    theme = DD.theme("Atelier", username="boss")
    page = DD._Slide(theme, "#ffffff")
    page.text(30, 20, 420, "Atelier", 42, "#111111", "#ffffff", head=True)
    page.text(30, 120, 420, "Bring a sketch", 24, "#111111", "#ffffff")
    scene = {"p": page.p, "w": page.w, "h": page.h}
    css, mapping = DD._web_fonts([scene])
    assert set(mapping) == {"playfair", "manrope"}
    assert css.count("data:font/woff2") == 2
    svg = DD.slide_svg(scene, fonts=mapping)
    assert 'font-family="mbplayfair,' in svg and 'font-family="mbmanrope,' in svg
    html = DD.to_html({"title": "Atelier", "scenes": [scene]})
    assert css in html and svg in html
    kit["fonts"]["heading"] = "Unknown face"
    assert DD.theme("Atelier", username="boss")["display_face"] != "Unknown face"


@pytest.mark.parametrize("heading,body", [("Inter Tight", "DM Sans"), ("Playfair Display", "Inter")])
def test_brand_typefaces_embed_in_print_and_remain_editable(ws, heading, body):
    from fontTools.ttLib import TTFont
    from operator_ai import brand_kit as kit

    kit.set_fields("boss", {"fonts": {"heading": heading, "body": body}, "colours": {"accent": "#185684"}})
    deck = DD.build(SAMPLE, "DEMO Workshop", "boss", style="rail")
    document = DD.to_pdf(deck)
    streams = re.findall(rb"/Length1 (\d+) /Filter /FlateDecode>>\nstream\n(.*?)\nendstream", document, re.S)
    assert len(streams) == document.count(b"/FontFile2 ") >= 2
    names = set()
    for length, compressed in streams:
        raw = zlib.decompress(compressed)
        assert len(raw) == int(length)
        with TTFont(io.BytesIO(raw)) as font:
            assert "glyf" in font and "fvar" not in font and font["OS/2"].fsType == 0
            name = font["name"].getDebugName(6)
            assert b"/BaseFont /" + name.encode() in document
            names.add(name)
    assert all(any(face.replace(" ", "") in name for name in names) for face in [heading, body])
    texts, slides = pptx_texts(DD.to_pptx(deck))
    faces = {run.font.name for slide in slides.slides for shape in slide.shapes if shape.has_text_frame
             for para in shape.text_frame.paragraphs for run in para.runs}
    assert faces == {heading, body}
    assert len(texts) == len(pdf_pages(document)) == len(deck["scenes"])
    assert any("Café" in t for page in texts for t in page)
    assert any("Café" in t for t in pdf_pages(document))


def test_font_choice_is_bundled_only_and_fallback_keeps_text(monkeypatch):
    from operator_ai import brand_fonts

    assert brand_fonts.face("../../DEMO", False) is None
    assert brand_fonts.face("https://fonts.invalid/example", True) is None
    monkeypatch.setattr(brand_fonts, "face", lambda *args: None)
    deck = DD.build(SAMPLE, "DEMO Offline", None)
    document = DD.to_pdf(deck)
    assert b"/FontFile2" not in document and b"/Helvetica" in document
    assert len(pdf_pages(document)) == len(deck["scenes"])
    assert any("Café" in t for t in pdf_pages(document))
    texts, _ = pptx_texts(DD.to_pptx(deck))
    assert any("Café" in t for page in texts for t in page)


def test_print_fonts_are_static_and_cover_all_bundled_families():
    from operator_ai import brand_fonts, design_system

    for key, family in design_system.FONTS.items():
        regular = brand_fonts.face(key, False)
        bold = brand_fonts.face(key, True)
        assert regular and bold and regular.family == bold.family == family
        for face in (regular, bold):
            assert face.width("Café 2026", 18) > face.width("Café", 18) > 0
            assert face.width("Café 2026", 36) == 2 * face.width("Café 2026", 18)
            assert face.width("🧭", 18) == 0
        if key != "dmserif":  # DM Serif Display only ships a regular file.
            assert regular.name != bold.name and regular.data != bold.data


def test_editable_ad_reserves_width_for_substitute_fonts():
    """The fallback reader used to wrap the first line again and cover the offer name."""
    from operator_ai import brand_fonts
    theme = dict(head_font="Arial", display_face="intertight", body_font="Arial", body_face="inter")
    slide = DD._Slide(theme, "#ffffff", 540, 675)
    text = "Pair a squat and a push for the days you only have a short break"
    end = slide.text(40, 214, 460, text, 53, "#000000", "#ffffff", head=True, bold=True, role="title")
    slide.text(40, end + 17, 460, "Off Duty Strength", 22, "#000000", "#ffffff")
    _, deck = pptx_texts(DD.to_pptx({"scenes": [dict(p=slide.p, w=540, h=675, bg=slide.bg)]}))
    title = deck.slides[0].shapes.title
    assert title.text_frame.word_wrap is False
    assert title.text.splitlines() == slide.p[1]["lines"]
    assert " ".join(title.text.splitlines()) == text
    para = title.text_frame.paragraphs[0]
    assert para.line_spacing.pt * len(para.runs) <= title.height.pt + .1
    for run in para.runs:
        assert run.font.name == "Inter Tight"
        assert 45 < run.font.size.pt < 53
        assert brand_fonts.face("sora", True).width(run.text, run.font.size.pt) < title.width.pt
    assert title.top + title.height < deck.slides[0].shapes[-1].top


@pytest.mark.parametrize("word", ["Architecture" * 9, "日本語で説明してください"])
def test_pptx_keeps_native_wrapping_for_unmeasurable_or_split_words(word):
    slide = DD._Slide(dict(body_font="Arial", body_face="inter"), "#ffffff")
    slide.text(25, 25, 140, word, 18, "#000000", "#ffffff")
    _, deck = pptx_texts(DD.to_pptx({"scenes": [dict(p=slide.p, bg=slide.bg)]}))
    label = deck.slides[0].shapes[0]
    assert label.text == word
    assert label.text_frame.word_wrap is True


def test_webinar_outline_remains_searchable_after_fitting_to_wider_faces():
    deck = DD.build(SAMPLE, "DEMO Full outline", None, style="split")
    _, slides = pptx_texts(DD.to_pptx(deck))
    assert len(slides.slides) == len(deck["scenes"])
    wrapped = 0
    for slide, scene in zip(slides.slides, deck["scenes"]):
        labels = [s.text for s in slide.shapes if s.has_text_frame and s.text]
        for part in scene["p"]:
            if part["k"] != "text" or not part["t"]:
                continue
            assert part["t"] in labels
            wrapped += len(part["lines"]) > 1
    assert wrapped > 0
