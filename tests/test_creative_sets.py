"""Upgrade round, phase C: creative sets (creative_sets.py): several ad designs in three sizes, mockups, carousel, thumbnail.

Offline, no AI. Every business here is made up (DEMO ...)."""
import contextlib, io, itertools, json, re, zipfile, zlib
import pytest
from fastapi import HTTPException

from exec_fakes import tenant, OWNER
from operator_ai import creative_sets as CS, deck_design as DD, inhouse_ad as I

BIZ = [("DEMO Zorblax Pilates Reset", "new mums who want their core strength back"), ("DEMO Quibbleton Bookkeeping Club", "plumbers and electricians behind on their books"),
       ("DEMO Vantablue Growth Sprint", "dental practice owners"), ("DEMO Marlowe & Finch Landlord School", "first-time landlords"), ("DEMO Snorkelwick Dating Plan", "divorced men over 40")]
LONG = {"eyebrow": "For independent veterinary practice owners and managers", "headline": "Stop losing your best clients to the big corporate chains down the road every single quarter",
        "highlight": "clients", "sub": "A twelve week programme that rebuilds how your practice finds, keeps and looks after the pet owners who value you the most of all.",
        "bullets": ["A clear plan for every week of the quarter ahead", "Scripts your front desk team can use", "Support when something goes sideways"], "cta": "Watch the free training today",
        "offer": "DEMO Independent Veterinary Practice Growth Accelerator Programme", "hook_lines": ["Tired of losing clients to chains?", "There is a calmer way to grow.", "Keep the clients who value you.", "Step by step.", "Watch now"],
        "pain": "Losing your best clients to the corporate chains?", "old_way": ["Discounting to compete with chains", "Hoping word of mouth is enough", "Working every weekend yourself"],
        "steps": [{"t": "Find who values you most", "d": "A simple list of the clients worth keeping close"}, {"t": "Give them a reason to stay", "d": "One small thing each month they notice"}, {"t": "Ask for introductions", "d": "A script that never feels pushy"}]}
UNI = dict(I.default_copy("DEMO Café Ünïcödé Club", "café owners & bakers"), headline="Café owners: a naïve plan won’t do — here’s a “smart” one", pain="Still doing it all yourself, every day?")


def pptx_doc(data):
    from pptx import Presentation
    prs = Presentation(io.BytesIO(data))
    return [[sh.text_frame.text for sh in sl.shapes if sh.has_text_frame and sh.text_frame.text.strip()] for sl in prs.slides], prs

def pdf_pages(data):
    pages = []
    for m in re.finditer(rb"/Filter /FlateDecode >>\nstream\n(.*?)\nendstream", data, re.S):
        raw = zlib.decompress(m.group(1))
        pages.append(" ".join(x.decode("cp1252").replace("\\(", "(").replace("\\)", ")").replace("\\\\", "\\") for x in re.findall(rb"\(((?:[^()\\]|\\.)*)\) Tj", raw)))
    return pages

squash = lambda s: re.sub(r"\s+", " ", s).strip()
def all_scenes(st): return [a["scenes"][s] for a in st["ads"] for s in CS.SIZES] + [m["scene"] for m in st["mockups"]] + list(st["carousel"]) + ([st["thumbnail"]] if st["thumbnail"] else [])


@pytest.fixture
def ws():
    from operator_ai import schema, tenancy, threads
    t = tenant(practice=False)
    with tenancy.use(t):
        schema.init_bound(); threads.init()
        yield t


# ------------------------------------------------------------------ what one ask gives
def test_one_ask_gives_three_ad_designs_in_three_sizes_and_two_mockups():
    for offer, niche in BIZ:
        st = CS.build(None, I.default_copy(offer, niche), title=offer, request="make me ad creatives", topic=niche)
        assert len(st["ads"]) == 3 and all(set(a["scenes"]) == set(CS.SIZES) for a in st["ads"])
        assert len(st["mockups"]) == 2 and not st["carousel"] and st["thumbnail"] is None
        assert DD.check(all_scenes(st)) == []                                                    # every picture passed the design check
        hooks = [squash(a["hook"]).lower() for a in st["ads"]]
        assert len(set(hooks)) == 3 and all(hooks)                                               # three different hooks
        assert len({a["angle"] for a in st["ads"]}) == 3                                         # three different visual ideas
        geo = [DD.geometry({"scenes": [a["scenes"]["feed"]]})[0] for a in st["ads"]]
        assert len(set(geo)) == 3                                                                # laid out differently, not one template recoloured
        for a in st["ads"]:
            for s, (w, h, _, _) in CS.SIZES.items(): assert (a["scenes"][s]["w"], a["scenes"][s]["h"]) == (w, h)


def test_five_demo_businesses_get_different_looking_sets():
    sigs = [CS.signature(CS.build(None, I.default_copy(o, n), title=o, request="ad creatives", topic=n)) for o, n in BIZ]
    assert len({s["hue"] // 20 for s in sigs}) >= 4
    assert CS.similarity(sigs[0], sigs[0]) == 1.0
    # the built-in copy gives every business the same three hooks, so the look has to carry the difference: colour, typeface
    assert sum(1 for a, b in itertools.combinations(sigs, 2) if CS.similarity(a, b) < 0.9) >= 8


@pytest.mark.parametrize("copy", [LONG, UNI, I.default_copy(), I.default_copy("DEMO X", "a")], ids=["long", "unicode", "default", "short"])
def test_everything_asked_for_is_drawn_and_passes_the_check_with_hard_words(copy):
    c = I.norm_copy(copy, I.default_copy(copy.get("offer") or "the programme", "DEMO owners"))
    st = CS.build(None, c, title="DEMO", request="make 5 ad creatives, a carousel, a thumbnail, a workbook cover, a webinar registration page mockup, a tablet mockup and a product bundle", topic="DEMO")
    assert len(st["ads"]) >= 3
    assert {m["kind"] for m in st["mockups"]} >= {"book", "page"} and len(st["mockups"]) >= 2
    scs = all_scenes(st)
    assert DD.check(scs) == []
    for sc in scs:
        for p in sc["p"]:
            if p["k"] != "text": continue
            assert 0 <= p["x"] and p["x"] + p["w"] <= sc["w"] + 0.5 and 0 <= p["y"] and p["y"] + p["h"] <= sc["h"] + 0.5, (sc["kind"], p["t"][:30])
            bg = DD.under(sc, p)
            assert bg and DD._lum_ok(p["colour"], bg, p["size"], p["bold"]), (sc["kind"], p["t"][:30], p["colour"], bg)
    if st["carousel"]: assert len(st["carousel"]) == 5
    assert st["thumbnail"] is None or (st["thumbnail"]["w"], st["thumbnail"]["h"]) == CS.THUMB


def test_no_income_claims_guarantees_or_fake_proof_reach_a_picture():
    dirty = dict(LONG, headline="Make $10k a month guaranteed in 30 days", sub="Only 3 spots left. Testimonial: 'best ever'. Results in 14 days.", pain="Want £5,000/month?", bullets=["Guaranteed results", "$500 a day", "A plan"])
    c = I.norm_copy(dirty, I.default_copy("DEMO Offer", "DEMO owners"))
    st = CS.build(None, c, title="DEMO", request="ad creatives with a carousel and a thumbnail", topic="DEMO")
    words = " ".join(p["t"] for sc in all_scenes(st) for p in sc["p"] if p["k"] == "text")
    assert not re.search(r"[$£€]\s?\d|guarantee|testimonial|spots left|results in \d", words, re.I), words[:400]


def test_plan_reads_what_the_ask_wants():
    p = CS.plan("make me 5 ad creatives and a workbook cover, plus a carousel")
    assert p["n"] == 5 and p["mockups"][0] == "book" and p["carousel"] and not p["thumbnail"] and p["word"] == "WORKBOOK" and len(p["mockups"]) >= 2
    p = CS.plan("ad creatives please")
    assert p["n"] == 3 and p["mockups"] == ["phone", "laptop"] and not p["carousel"]
    assert CS.plan("12 ad variations")["n"] == 3 and CS.plan("four ad variations")["n"] == 4      # never more than five, never fewer than three
    assert CS.plan("a mockup of my webinar registration page and a youtube thumbnail")["mockups"][0] == "page"
    assert CS.plan("put my offer on an ipad and a laptop")["mockups"][:2] == ["tablet", "laptop"]


# ------------------------------------------------------------------ the quality check on a creative
def test_the_check_catches_a_broken_creative_and_the_set_drops_it(monkeypatch):
    c = I.default_copy("DEMO Offer", "DEMO owners")
    st = CS.build(None, c, title="DEMO", request="ad creatives", topic="DEMO")
    sc = st["ads"][0]["scenes"]["square"]; t = next(p for p in sc["p"] if p["k"] == "text" and p["role"] == "title")
    t["colour"] = DD.under(sc, t)
    assert any(x["code"] == "contrast" for x in DD.check([sc]))
    assert CS._repair([sc]) == [] and t["colour"] != DD.under(sc, t)                              # repaired: readable again
    sc = st["mockups"][0]["scene"]; t = next(p for p in sc["p"] if p["k"] == "text" and p["role"] == "title"); t["lines"] = ["x" * 400]
    assert any(x["code"] == "overflow" for x in DD.check([sc]))
    real = CS._promise
    def cut_off(th, c, w, h, brand):
        sc = real(th, c, w, h, brand); t = next(p for p in sc["p"] if p["k"] == "text" and p["role"] == "title"); t["hmax"] = 5.0; return sc
    monkeypatch.setitem(CS.DRAW, "promise", cut_off)
    st = CS.build(None, c, title="DEMO", request="ad creatives", topic="DEMO")
    assert "promise" not in [a["angle"] for a in st["ads"]] and len(st["ads"]) == 3               # the broken one is never shown, another takes its place
    assert any(d["what"] == CS.ANGLES["promise"] for d in st["dropped"])
    for a in ("callout", "steps", "checklist"): monkeypatch.setitem(CS.DRAW, a, cut_off)
    with pytest.raises(CS.CreativeError): CS.build(None, c, title="DEMO", request="ad creatives", topic="DEMO")


# ------------------------------------------------------------------ files: every download opens, PowerPoint and PDF match
def test_every_download_opens_and_the_powerpoint_and_pdf_match(ws):
    from PIL import Image
    c = I.default_copy("DEMO Zorblax Pilates Reset", "new mums")
    rec = CS.make("boss", c, title="Ad creatives: DEMO Zorblax", request="make 4 ad creatives with a carousel, a thumbnail and a workbook cover", topic="pilates")
    n = rec["counts"]
    assert n == {"ads": 4, "sizes": 3, "previews": 2, "carousel": 5, "thumbnail": 1}
    assert len(rec["items"]) == 4 * 3 + 2 + 5 + 1
    for it in rec["items"]:
        p = CS.file_path("boss", rec["id"], it["file"]); im = Image.open(p); im.load()
        assert im.format == "PNG" and im.size == (it["w"], it["h"])                               # a real picture at the stated size
        assert len(im.convert("RGB").getcolors(1 << 20) or [0] * 99) > 3                            # with something drawn on it
    sizes = {it["size"]: (it["w"], it["h"]) for it in rec["items"] if it["kind"] == "ad"}
    assert sizes == {"feed": (1080, 1350), "story": (1080, 1920), "square": (1080, 1080)}
    assert {(it["w"], it["h"]) for it in rec["items"] if it["kind"] == "mockup"} == {(1600, 1200)}
    assert [d["base"] for d in rec["docs"]] == ["ads-feed", "ads-story", "ads-square", "mockups", "carousel", "thumbnail"]
    for d in rec["docs"]:
        texts, prs = pptx_doc(CS.file_path("boss", rec["id"], d["pptx"]).read_bytes())
        pdf = CS.file_path("boss", rec["id"], d["pdf"]).read_bytes(); pages = pdf_pages(pdf)
        assert len(prs.slides) == len(pages) == pdf.count(b"/Type /Page ") == d["pages"]            # the same number of pages
        box = re.findall(rb"/MediaBox \[0 0 ([\d.]+) ([\d.]+)\]", pdf)
        assert {(round(float(a)), round(float(b))) for a, b in box} == {(round(prs.slide_width / 12700), round(prs.slide_height / 12700))}   # the same page size
        for tx, pg in zip(texts, pages):
            for t in tx:
                for word in squash(t).split(" "):
                    assert word.encode("cp1252", "replace").decode("cp1252") in pg, (d["base"], word)   # the same words on the same page
    z = zipfile.ZipFile(CS.file_path("boss", rec["id"], rec["zip"]))
    assert z.testzip() is None
    assert set(z.namelist()) == {it["file"] for it in rec["items"]} | {x for d in rec["docs"] for x in (d["pptx"], d["pdf"])}


def test_the_png_drawer_without_a_browser_gives_the_same_layout():
    from PIL import Image
    st = CS.build(None, I.default_copy("DEMO Offer", "DEMO owners"), title="DEMO", request="ad creatives", topic="DEMO")
    sc = st["ads"][0]["scenes"]["feed"]
    pngs, how = DD.to_pngs([sc], 2.0, browser=False)
    im = Image.open(io.BytesIO(pngs[0])).convert("RGB")
    assert how == "plain" and im.size == (1080, 1350)
    t = next(p for p in sc["p"] if p["k"] == "text" and p["role"] == "title")
    box = im.crop((int(t["x"] * 2), int(t["y"] * 2), int((t["x"] + t["w"]) * 2), int((t["y"] + t["h"]) * 2)))
    assert len(box.getcolors(1 << 20)) > 1                                                        # the headline is drawn where the layout put it
    right = im.crop((int((t["x"] + t["w"]) * 2) + 2, int(t["y"] * 2), 1080, int((t["y"] + t["h"]) * 2)))
    bg = tuple(round(v * 255) for v in CS.D._rgb(DD.under(sc, t)))
    assert all(sum(abs(a - b) for a, b in zip(col, bg)) < 40 for _, col in right.getcolors(1 << 20))   # and never runs past its box


def test_a_set_is_only_ever_the_members_own(ws):
    c = I.default_copy("DEMO Offer", "DEMO owners")
    rec = CS.make("first_member", c, title="DEMO", request="ad creatives", topic="DEMO")
    sid, name = rec["id"], rec["items"][0]["file"]
    assert CS.get("first_member", sid) and CS.file_path("first_member", sid, name)
    assert CS.get("second_member", sid) is None and CS.file_path("second_member", sid, name) is None
    assert CS.recent("second_member") == [] and not CS.delete("second_member", sid)
    for bad in ("../set.json", "set.json", "..\\x.png", "/etc/passwd", "ad-1-promise-feed.png/../set.json", "", "nope.png", "everything.zip.png"):
        assert CS.file_path("first_member", sid, bad) is None, bad
    for bad in ("../" + sid, sid + "/..", "", "zz", sid.upper()): assert CS.get("first_member", bad) is None
    assert [s["id"] for s in CS.recent("first_member")] == [sid]
    assert CS.delete("first_member", sid) and CS.get("first_member", sid) is None and CS.recent("first_member") == []


def test_the_routes_serve_the_owner_and_nobody_else(ws, monkeypatch):
    from operator_ai import api_brand as API, member_features as MF
    rec = CS.make("first_member", I.default_copy("DEMO Offer", "DEMO owners"), title="DEMO", request="ad creatives", topic="DEMO")
    mine, other = {"username": "first_member", "role": "student"}, {"username": "second_member", "role": "student"}
    v = API.creative_set(rec["id"], u=mine)
    assert v["counts"]["ads"] == 3 and "sig" not in v and "request" not in v
    r = API.creative_file(rec["id"], v["items"][0]["file"], u=mine)
    assert r.media_type == "image/png" and r.headers["x-content-type-options"] == "nosniff" and r.headers["content-security-policy"] == "sandbox"
    assert API.creative_file(rec["id"], v["zip"], u=mine).media_type == "application/zip"
    assert [s["id"] for s in API.creative_sets(u=mine)["sets"]] == [rec["id"]] and API.creative_sets(u=other)["sets"] == []
    for call in (lambda: API.creative_set(rec["id"], u=other), lambda: API.creative_file(rec["id"], v["items"][0]["file"], u=other), lambda: API.creative_delete(rec["id"], u=other),
                 lambda: API.creative_file(rec["id"], "set.json", u=mine), lambda: API.creative_file(rec["id"], "../set.json", u=mine)):
        with pytest.raises(HTTPException) as e: call()
        assert e.value.status_code == 404
    monkeypatch.setitem(MF.FEATURES, "design.creatives", {"visible": False, "why": "test"})
    for call in (lambda: API.creative_set(rec["id"], u=mine), lambda: API.creative_sets(u=mine)):
        with pytest.raises(HTTPException) as e: call()
        assert e.value.status_code == 404
    monkeypatch.setitem(MF.FEATURES, "design.creatives", {"visible": True})
    assert API.creative_delete(rec["id"], u=mine) == {"deleted": rec["id"]}


def test_a_members_sets_are_erased_with_their_account():
    from operator_ai import erasure
    assert "creative_sets" in erasure.OWNER_SCOPES


def test_two_asks_in_a_row_do_not_give_the_same_pictures(ws):
    c = I.default_copy("DEMO Offer", "DEMO owners")
    a = CS.make("boss", c, title="DEMO", request="ad creatives", topic="DEMO"); b = CS.make("boss", c, title="DEMO", request="ad creatives", topic="DEMO")
    assert a["sig"]["angles"] != b["sig"]["angles"]


# ------------------------------------------------------------------ chat routing
ROUTED = ["make me ad creatives", "Make me 3 ad creatives for my offer", "create a creative set for my programme", "I need 5 ad variations", "design some static creatives for my launch",
          "can you make ad creatives for my webinar", "give me my ad in all sizes", "make a mockup of my offer", "create a mock-up of my course on a laptop and phone", "design a workbook cover",
          "make me an ebook cover for my lead magnet", "make a youtube thumbnail for my training", "create a webinar registration page mockup", "i want three different ad designs", "ad creatives please",
          "make variations of my ad"]
NOT_ROUTED = ["make me an image ad", "make an ad for my offer", "make a video ad", "write ad copy for my offer", "write me 3 ad scripts", "what makes good ad creatives?", "how many ad creatives should I test",
              "review my ad creatives", "give me ad creative ideas", "make a carousel post about my offer", "build my webinar", "create a landing page", "write a creative brief for my ads",
              "design a logo mockup", "make a website mockup", "check my ad creatives against the rules", "should I make more ad creatives", "make me a reel", "plan my ad creatives for next month",
              "make ad creatives like https://example.com/ad", "customise this", "build my brand kit from @demohandle"]

@pytest.mark.parametrize("t", ROUTED)
def test_creative_set_asks_reach_the_tool(ws, t):
    from operator_ai import agent_creatives as AC
    got = AC.fast(t, 1, dict(OWNER))
    assert got and got[0]["calls"][0]["tool"] == "creative_set", t

@pytest.mark.parametrize("t", NOT_ROUTED)
def test_single_ads_questions_and_other_things_keep_their_old_paths(ws, t):
    from operator_ai import agent_creatives as AC
    assert AC.fast(t, 1, dict(OWNER)) is None, t

def test_flag_off_nothing_is_caught(ws, monkeypatch):
    from operator_ai import agent_creatives as AC, member_features as MF
    monkeypatch.setitem(MF.FEATURES, "design.creatives", {"visible": False, "why": "test"})
    assert all(AC.fast(t, 1, dict(OWNER)) is None for t in ROUTED)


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
        return {"text": r["text"] or "", "events": ev, "cards": [e for e in ev if e.get("t") == "card"]}
    say.new = lambda title="chat": threads.create(U, title)
    yield say
    for k in [k for k, t in agent._BUS.items() if t.done]: agent._BUS.pop(k, None)


def test_replay_one_ask_gives_the_set_on_a_card(chat):
    r = chat(chat.new(), "Make me 3 ad creatives for my offer and a workbook cover")
    card = next((c for c in r["cards"] if c.get("kind") == "creative_set"), None)
    assert card, r["text"][:300]
    rec = CS.get(OWNER["username"], card["id"])
    assert rec and rec["counts"]["ads"] == 3 and rec["counts"]["sizes"] == 3 and rec["counts"]["previews"] >= 2
    assert any(it.get("device") == "book" for it in rec["items"])
    assert all(CS.file_path(OWNER["username"], rec["id"], it["file"]) for it in rec["items"])
    assert "3 ad designs" in r["text"] and "three sizes" in r["text"] and "mockups" in r["text"] and "Nothing has been posted" in r["text"]
    assert not BANNED.search(r["text"]) and not JUNK.search(r["text"])
    words = " ".join(str(it.get("hook") or "") + " " + it["name"] for it in rec["items"])
    assert not BANNED.search(words) and not JUNK.search(words)


def test_replay_when_the_new_path_breaks_the_old_single_ad_still_answers(chat, monkeypatch):
    from operator_ai import agent
    def boom(*a, **k): raise RuntimeError("drawing failed")
    monkeypatch.setattr(CS, "make", boom)
    seen = []
    monkeypatch.setitem(agent.TOOLS, "creative", lambda turn, sid, c, user: (seen.append(c), turn.say("Made one ad in-house."), {"tool": "creative", "final": True})[-1])
    r = chat(chat.new(), "make me ad creatives")
    assert seen and seen[0]["kind"] == "image" and not any(c.get("kind") == "creative_set" for c in r["cards"])
    assert "Traceback" not in r["text"] and "RuntimeError" not in r["text"]


def test_invalid_renders_do_not_leave_a_partial_gallery(ws, monkeypatch, tmp_path):
    from PIL import Image
    import io
    st = CS.build("boss", I.default_copy("DEMO Offer", "DEMO owners"))
    monkeypatch.setattr(CS, "_home", lambda username: tmp_path)
    tiny = io.BytesIO()
    Image.new("RGB", (32, 32)).save(tiny, "PNG")
    for data in (None, b"broken", tiny.getvalue()):
        def broken(scenes, scale, payload=data):
            return ([payload] * len(scenes) if payload else []), "fixture"
        monkeypatch.setattr(CS.DD, "to_pngs", broken)
        with pytest.raises(CS.CreativeError):
            CS.save("boss", st)
        assert not list(tmp_path.iterdir())


def _poster_brief(profile):
    info = dict(profile, mechanism="\n".join(profile["outline"]), deliverables=profile["mechanism"], pain=profile["headline"])
    return I.brief_copy(info, I.default_copy(profile["offer"], profile["audience"]))


def test_six_grounded_ad_sets_preserve_the_brief_and_change_structure():
    from operator_ai import brief_posters, design_variety as variety, gallery_briefs

    results = []
    covers = set()
    scenes = []
    for profile in gallery_briefs.PROFILES:
        copy = _poster_brief(profile)
        st = CS.build(profile["username"], copy, title=profile["offer"], request="Create three static ad drafts for this offer.")
        assert len(st["ads"]) == 3 and not st["dropped"]
        assert len({a["hook"] for a in st["ads"]}) == 3
        assert all(a["angle"] in brief_posters.NAMES for a in st["ads"])
        covers.add(st["ads"][0]["scenes"]["feed"]["illustration"])
        words = []
        for ad in st["ads"]:
            assert set(ad["scenes"]) == set(CS.SIZES)
            for size, scene in ad["scenes"].items():
                assert (scene["w"], scene["h"]) == CS.SIZES[size][:2]
                assert not DD.check([scene])
                text = [p for p in scene["p"] if p["k"] == "text"]
                assert [p["t"] for p in text if p["role"] == "title"] == [ad["hook"]]
                assert all(" ".join(p["lines"]) == p["t"] and "DEMO" not in p["t"] for p in text)
                assert len([p for p in text if p["role"] == "cta"]) == 1
                assert profile["offer"] in " ".join(p["t"] for p in text)
                if size == "feed":
                    scenes.append(scene)
                    words.extend(p["t"] for p in text)
        results.append((CS.signature(st), " ".join(words)))
    assert len(covers) == 6 and "" not in covers
    # Compare the actual rendered feed sets. A different font alone cannot pass.
    images, _ = DD.to_pngs(scenes, scale=1.5)
    assert len(images) == 18
    for i, j in itertools.combinations(range(len(results)), 2):
        left, right = results[i][0], results[j][0]
        assert CS.similarity(left, right) < .5
        assert variety.layout_sim(left["angles"], right["angles"]) < .5
        assert variety.copy_sim(results[i][1], results[j][1]) < .5
        assert variety.picture_sim(images[3*i:3*i+3], images[3*j:3*j+3]) < .5


def test_poster_revisions_keep_the_brand_and_the_explicit_action(monkeypatch, tmp_path):
    from operator_ai import brand_kit, brief_posters

    info = dict(offer="DEMO Indigo print workshop", avatar="Printmakers",
                mechanism="Choose a single leaf\nCheck the edges\nExpose the paper\nRinse the print",
                funnel="Choose your studio time")
    copy = I.brief_copy(info, I.default_copy())
    from PIL import Image
    path = tmp_path / "logo.png"
    Image.new("RGB", (360, 115), "#9d3230").save(path)
    kit = {"name": "DEMO Blue Line", "logo": str(path)}
    monkeypatch.setattr(brand_kit, "active_design", lambda *args, **kwargs: kit)
    first = CS.build("test", copy)
    second = CS.build("test", copy, nonce=1, previous_angles=CS.signature(first)["angles"])
    assert CS.signature(first)["concept"] != CS.signature(second)["concept"]
    for st in (first, second):
        for ad in st["ads"]:
            assert ad["angle"] in brief_posters.NAMES
            for sc in ad["scenes"].values():
                assert any(p["k"] == "image" and p["contain"] and str(p["path"]) == str(path) for p in sc["p"])
                assert [p["t"] for p in sc["p"] if p["k"] == "text" and p["role"] == "cta"] == [info["funnel"]]
                assert all("DEMO" not in p.get("t", "") for p in sc["p"])
    assert brief_posters.concepts({"grounded": True, "campaign": None, "bullets": "not a list"}, 1, 0) == {}
    assert not set(brief_posters.NAMES) & (CS.ART.keys() | CS.EDITIONS.keys() | CS.SPREADS.keys() | CS.DRAW.keys())
