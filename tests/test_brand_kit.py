"""Upgrade round, phase A: the brand kit (brand_kit.py), its uploads, its public-page research and its chat tool.

Everything here is offline: public pages are stand-ins handed to the reader, never fetched. Names are made up (DEMO ...)."""
import asyncio, contextlib, io, json
import pytest
from fastapi import HTTPException
from PIL import Image

from exec_fakes import tenant, OWNER


def png(w=640, h=480, colour=(200, 40, 90), alpha=False, exif=False):
    im = Image.new("RGBA" if alpha else "RGB", (w, h), colour + ((255,) if alpha else ()))
    b = io.BytesIO()
    if exif:
        ex = Image.Exif(); ex[0x010F] = "DEMO Phone Maker"; ex[0x8825] = {1: "N", 2: (51.0, 30.0, 0.0)}
        im.convert("RGB").save(b, "JPEG", exif=ex)
    else: im.save(b, "PNG")
    return b.getvalue()


@pytest.fixture
def ws():
    from operator_ai import schema, tenancy, threads
    t = tenant(practice=False)
    with tenancy.use(t):
        schema.init_bound(); threads.init()
        yield t


SITE = """<html><head><title>DEMO Zorblax Fictional Yoga | Classes online</title>
<meta name="description" content="Online yoga classes for desk workers with stiff backs. Twenty minute sessions you can do at home.">
<meta name="theme-color" content="#0f766e"><meta property="og:image" content="/img/share.jpg">
<link rel="apple-touch-icon" href="/img/touch.png"><link rel="stylesheet" href="/site.css">
<link href="https://fonts.googleapis.com/css2?family=Playfair+Display:wght@700&family=Inter:wght@400&display=swap" rel="stylesheet">
</head><body><img class="site-logo" src="/img/logo.png" alt="DEMO Zorblax logo"><h1>Move without pain</h1></body></html>"""
CSS = "h1{font-family:'Playfair Display',serif;color:#0f766e} body{font-family:Inter,sans-serif;color:#101218} a{color:#e4572e} .b{background:#e4572e}"
INSTA = """<html><head><title>DEMO Zorblax (@demo_zorblax_fictional) on Instagram</title>
<meta property="og:title" content="DEMO Zorblax Fictional Yoga (@demo_zorblax_fictional) on Instagram">
<meta property="og:description" content="1,204 Followers, 310 Following, 88 Posts - Yoga for desk workers. Classes at demo-zorblax-fictional.com">
<meta property="og:image" content="https://cdn.demo-zorblax-fictional.com/p/profile.jpg"></head><body></body></html>"""


def fake_fetch(pages):
    calls = []
    def fetch(url, raw=False, max_bytes=0):
        calls.append(url)
        for k, v in pages.items():
            if url.rstrip("/") == k.rstrip("/"):
                if isinstance(v, bytes): return {"url": url, "final_url": url, "status": 200, "text": "", "raw": v, "headers": {}}
                return {"url": url, "final_url": url, "status": 200, "text": v, "headers": {}}
        from operator_ai import browser_service as bs
        raise bs.BrowseError("That page didn't answer.", "network")
    fetch.calls = calls
    return fetch


PAGES = {"https://www.instagram.com/demo_zorblax_fictional/": INSTA, "https://demo-zorblax-fictional.com": SITE,
         "https://demo-zorblax-fictional.com/site.css": CSS, "https://demo-zorblax-fictional.com/img/logo.png": png(300, 120, (15, 118, 110)),
         "https://demo-zorblax-fictional.com/img/touch.png": png(180, 180), "https://demo-zorblax-fictional.com/img/share.jpg": png(1200, 630),
         "https://cdn.demo-zorblax-fictional.com/p/profile.jpg": png(320, 320, (30, 30, 30))}


# ------------------------------------------------------------------ public pages -> kit
def test_a_public_handle_gives_colours_fonts_logo_photo_and_niche(ws):
    from operator_ai import brand_kit as BK
    r = BK.from_public("boss", "build my brand kit from @demo_zorblax_fictional", fetch=fake_fetch(PAGES), search=lambda q, n=6: [], chat=False)
    k = r["kit"]
    assert not r["nothing"]
    assert k["colours"]["accent"] == "#0f766e", k["colours"]          # the site's own theme colour, not a default
    assert k["fonts"]["heading"] == "Playfair Display" and k["fonts"]["body"] == "Inter" and k["fonts"]["feel"] == "serif"
    assert k["handle"] == "demo_zorblax_fictional" and k["website"].startswith("https://demo-zorblax-fictional.com")
    assert "DEMO Zorblax" in k["name"]
    assert "yoga" in k["niche"].lower()                                # the page's own words
    logo, photo = BK.asset(ws and "boss", k["logo"]), BK.asset("boss", k["photo"])
    assert logo["role"] == "logo" and logo["source"] == "public" and photo["source"] == "public"
    assert photo["source_url"].startswith("https://www.instagram.com/")   # the profile photo, kept with the page it came from
    assert {"colours", "fonts", "logo", "photo", "niche"} <= set(r["found"])
    assert any("instagram.com" in s["url"] for s in k["sources"]) and any("demo-zorblax-fictional.com" in s["url"] for s in k["sources"])
    assert k["origin"]["colours.accent"] == "public"


def test_nothing_is_invented_when_the_page_says_little(ws):
    from operator_ai import brand_kit as BK
    bare = {"https://demo-quibblefax-fictional.com": "<html><head><title>DEMO Quibblefax</title><style>a{color:#7c3aed}b{color:#7c3aed}</style></head><body></body></html>"}
    r = BK.from_public("boss", "brand kit from demo-quibblefax-fictional.com", fetch=fake_fetch(bare), chat=False)
    k = r["kit"]
    assert k["colours"]["accent"] == "#7c3aed"
    assert k["tone"] == "" and k["offer"] == "" and k["audience"] == "" and k["themes"] == [] and k["niche"] == ""
    assert k["logo"] is None and k["photo"] is None
    assert "logo" in r["missing"] and "niche" in r["missing"]


def test_the_ai_reader_only_fills_stated_fields(ws):
    from operator_ai import brand_kit as BK
    seen = {}
    def chat(system, user):
        seen["system"], seen["user"] = system, user
        return json.dumps({"niche": "online yoga for desk workers", "offer": "", "audience": "desk workers with stiff backs", "tone": "None", "themes": ["back pain", "desk stretches"]})
    r = BK.from_public("boss", "@demo_zorblax_fictional", fetch=fake_fetch(PAGES), search=lambda q, n=6: [], chat=chat)
    k = r["kit"]
    assert "ONLY" in seen["system"] and "desk workers" in seen["user"]
    assert k["niche"] == "online yoga for desk workers" and k["audience"].startswith("desk workers")
    assert k["offer"] == "" and k["tone"] == ""                     # an empty or "None" answer is never stored
    assert k["themes"] == ["back pain", "desk stretches"]


def test_no_readable_page_asks_two_quick_questions_instead_of_a_default(ws):
    from operator_ai import brand_kit as BK
    r = BK.from_public("boss", "brand kit from @demo_nopage_fictional", fetch=fake_fetch({}), search=lambda q, n=6: [], chat=False)
    assert r["nothing"] and not BK.exists("boss") and BK.pending("boss")
    assert BK.get("boss")["colours"] == {}                           # no plain default was written
    assert "colours" in BK.ASK and "feel" in BK.ASK
    a = BK.answer("boss", "navy and gold, luxury feel")
    k = a["saved"]
    assert k["colours"]["accent"] == "#1e3a8a" and k["colours"]["accent2"] == "#a16207" and k["vibe"] == "luxury"
    assert k["origin"]["colours.accent"] == "member" and not BK.pending("boss")
    assert BK.answer("boss", "match @demo_other_fictional") == {"target": "match @demo_other_fictional"}
    assert BK.answer("boss", "not sure yet") is None


def test_what_the_member_typed_is_never_overwritten_by_a_public_page(ws):
    from operator_ai import brand_kit as BK
    BK.set_fields("boss", {"colours": {"accent": "#be185d"}, "niche": "DEMO pilates for new mums", "fonts": {"heading": "Fraunces"}})
    r = BK.from_public("boss", "@demo_zorblax_fictional", fetch=fake_fetch(PAGES), search=lambda q, n=6: [], chat=False)
    k = r["kit"]
    assert k["colours"]["accent"] == "#be185d" and k["niche"] == "DEMO pilates for new mums" and k["fonts"]["heading"] == "Fraunces"
    assert k["fonts"]["body"] == "Inter"                             # fields the member left empty are filled


def test_a_client_gets_its_own_kit(ws):
    from operator_ai import brand_kit as BK
    s = BK.subject_key("DEMO Zorblax Fictional Yoga")
    BK.from_public("boss", "@demo_zorblax_fictional", s, fetch=fake_fetch(PAGES), search=lambda q, n=6: [], chat=False)
    assert BK.exists("boss", s) and not BK.exists("boss", "me")
    assert BK.list_assets("boss", "me") == [] and len(BK.list_assets("boss", s)) == 2


def test_public_images_must_be_real_images_and_small(ws):
    from operator_ai import brand_kit as BK
    assert BK.public_image("https://x.example/a.png", fake_fetch({"https://x.example/a.png": b"<html>not an image</html>"})) is None
    assert BK.public_image("https://x.example/b.png", fake_fetch({"https://x.example/b.png": b"\x89PNG" + b"0" * (BK.PUBLIC_IMG_BYTES + 5)})) is None
    assert BK.public_image("https://x.example/c.png", fake_fetch({})) is None
    cand = BK.image_candidates('<img class="logo" src="data:image/png;base64,AAA"><img alt="Logo" src="/l.svg"><img id="brand-logo" src="/l.png">', "https://x.example/")
    assert cand["logo"] == ["https://x.example/l.png"]              # inline data and SVG are never fetched


@pytest.mark.parametrize("raw,want", [
    ("1,204 Followers, 310 Following, 88 Posts - Yoga for desk workers. Classes online.", "Yoga for desk workers. Classes online."),
    ("12.5K Followers, 300 Following, 1,020 Posts - See Instagram photos and videos from DEMO Zorblax (@demo_zorblax_fictional)", ""),
    ("Yoga for desk workers", "Yoga for desk workers"),
    ("3M followers \u00b7 88 posts \u00b7 Calm strength for busy people", "Calm strength for busy people"),
])
def test_profile_counts_are_not_the_bio(raw, want):
    from operator_ai import brand_kit as BK
    assert BK._bio(raw) == want


def test_fonts_ignore_system_and_icon_fonts():
    from operator_ai import brand_kit as BK
    assert BK.fonts_from("<style>body{font-family:Arial,sans-serif} i{font-family:'Font Awesome 6 Free'}</style>") == {}
    f = BK.fonts_from("<style>h1{font-family:Montserrat,sans-serif} p{font-family:'Open Sans'} p{font-family:'Open Sans'}</style>")
    assert f == {"heading": "Montserrat", "body": "Open Sans", "feel": "sans"}


# ------------------------------------------------------------------ uploads: checked, cleaned, private
def test_an_upload_is_saved_shown_in_the_kit_and_used_first(ws):
    from operator_ai import brand_kit as BK
    BK.from_public("boss", "@demo_zorblax_fictional", fetch=fake_fetch(PAGES), search=lambda q, n=6: [], chat=False)
    public_photo = BK.get("boss")["photo"]
    a = BK.add_asset("boss", "me at desk.png", png(900, 700), "headshot")
    lg = BK.add_asset("boss", "my logo.png", png(400, 400, alpha=True), "logo")
    v = BK.public_view("boss")
    ids = [x["id"] for x in v["assets"]]
    assert a["id"] in ids and lg["id"] in ids
    assert v["kit"]["photo"] == a["id"] != public_photo and v["kit"]["logo"] == lg["id"]     # the member's own files replace public ones
    assert all(x["url"] == f"/api/assistant/brand/assets/{x['id']}" for x in v["assets"])
    d = BK.for_design("boss")
    assert d["images"][0]["own"] and d["logo"].endswith(lg["id"] + ".png") and d["colours"]["accent"] == "#0f766e"
    assert lg["ext"] == "png" and a["ext"] == "jpg"                 # transparency kept for a logo; photos stored as JPG


def test_phone_location_data_is_dropped_and_size_is_capped(ws):
    from operator_ai import brand_kit as BK
    a = BK.add_asset("boss", "IMG_0001.jpg", png(5000, 3000, exif=True), "photo")
    stored = BK.asset_path("boss", a["id"]).read_bytes()
    im = Image.open(io.BytesIO(stored))
    assert max(im.size) == BK.MAX_SIDE and a["w"] == BK.MAX_SIDE
    assert not dict(im.getexif()) and b"DEMO Phone Maker" not in stored


@pytest.mark.parametrize("name,data,words", [
    ("empty.png", b"", "empty"),
    ("notes.exe", b"MZ" + b"0" * 50, "PNG, JPG or WebP"),
    ("fake.png", b"this is not an image at all", "damaged"),
    ("tiny.png", png(60, 60), "too small"),
    ("holiday.heic", b"\x00\x00\x00\x18ftypheic" + b"0" * 40, "HEIC"),
    ("page.svg", b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>", "PNG, JPG or WebP"),
    ("guide.pdf", b"not really a pdf", "PDF looks damaged"),
])
def test_bad_files_are_refused_in_plain_words(ws, name, data, words):
    from operator_ai import brand_kit as BK
    with pytest.raises(BK.BrandError) as e: BK.add_asset("boss", name, data, "photo")
    assert words in str(e.value)
    assert BK.list_assets("boss") == []


def test_oversize_and_signature_files_are_refused(ws, monkeypatch):
    from operator_ai import brand_kit as BK, upload_guard
    monkeypatch.setattr(BK, "MAX_IMG", 1000)
    with pytest.raises(BK.BrandError, match="over 15 MB"): BK.add_asset("boss", "big.png", png(800, 800), "photo")
    with pytest.raises(BK.BrandError, match="malware test signature"): BK.add_asset("boss", "x.png", b"junk" + upload_guard._EICAR, "photo")
    monkeypatch.setattr(BK, "MAX_ASSETS", 1); monkeypatch.setattr(BK, "MAX_IMG", 15 * 1024 * 1024)
    BK.add_asset("boss", "one.png", png(), "photo")
    with pytest.raises(BK.BrandError, match="full"): BK.add_asset("boss", "two.png", png(), "photo")


def test_a_pdf_brand_guide_is_kept_as_a_brand_file(ws):
    from operator_ai import brand_kit as BK
    a = BK.add_asset("boss", "DEMO brand guide.pdf", b"%PDF-1.4\n%demo\n", "photo")
    assert a["role"] == "brand_file" and a["ext"] == "pdf"
    assert BK.for_design("boss")["images"] == []                     # never placed as a picture
    assert BK.set_role("boss", a["id"], "logo") is None


def test_another_member_cannot_open_list_or_delete_my_files(ws):
    """Same workspace, two members: an id only resolves inside its owner's folder."""
    from operator_ai import api_brand as API, brand_kit as BK
    a = BK.add_asset("boss", "private headshot.png", png(), "headshot")
    mine, other = {"username": "boss", "role": "owner"}, {"username": "second_member", "role": "coach"}
    assert str(API.asset(a["id"], u=mine).path).endswith(a["id"] + ".jpg")
    for call in (lambda: API.asset(a["id"], u=other), lambda: API.asset_delete(a["id"], u=other), lambda: API.asset_role(a["id"], {"role": "logo"}, u=other)):
        with pytest.raises(HTTPException) as e: call()
        assert e.value.status_code == 404
    assert API.kit(u=other)["assets"] == [] and API.kit(u=other)["kit"]["photo"] is None
    assert BK.asset_path("boss", a["id"]) is not None               # still there after the other member's delete attempt
    hdr = API.asset(a["id"], u=mine).headers
    assert hdr["x-content-type-options"] == "nosniff" and hdr["content-security-policy"] == "sandbox" and "private" in hdr["cache-control"]


def test_another_workspace_cannot_open_my_files_even_with_the_same_username(ws):
    from operator_ai import api_brand as API, brand_kit as BK, schema, tenancy
    a = BK.add_asset("boss", "logo.png", png(), "logo")
    t2 = tenant(practice=False)
    with tenancy.use(t2):
        schema.init_bound()
        with pytest.raises(HTTPException) as e: API.asset(a["id"], u={"username": "boss", "role": "owner"})
        assert e.value.status_code == 404
        assert BK.list_assets("boss") == [] and not BK.exists("boss")


@pytest.mark.parametrize("bad", ["../../tenant.db", "..%2F..%2Fsecrets", "20261214" + "g" * 16, "", "20261214abcdef0123456789/../x", "a" * 24])
def test_asset_ids_cannot_walk_out_of_the_folder(ws, bad):
    from operator_ai import brand_kit as BK
    assert BK.asset("boss", bad) is None and BK.asset_path("boss", bad) is None and BK.delete_asset("boss", bad) is False


def test_a_client_kit_only_exists_for_a_saved_client(ws):
    from operator_ai import api_brand as API
    with pytest.raises(HTTPException) as e: API.kit(client="demo-not-a-client", u=dict(OWNER))
    assert e.value.status_code == 404


def test_the_upload_route_answers_400_with_the_reason(ws):
    from operator_ai import api_brand as API
    class Req:
        def __init__(self, b): self.b = b
        async def stream(self):
            yield self.b
    r = asyncio.run(API.upload(Req(png(700, 500)), name="shot.png", role="product", client="", u=dict(OWNER)))
    assert r["asset"]["role"] == "product" and r["asset"]["url"].startswith("/api/assistant/brand/assets/")
    with pytest.raises(HTTPException) as e: asyncio.run(API.upload(Req(b"nope"), name="x.png", role="photo", client="", u=dict(OWNER)))
    assert e.value.status_code == 400 and "damaged" in e.value.detail


def test_flag_off_means_every_route_is_404_and_chat_ignores_it(ws, monkeypatch):
    from operator_ai import agent_brand, api_brand as API, brand_kit as BK, member_features as MF
    monkeypatch.setitem(MF.FEATURES, "brand.kit", {"visible": False, "why": "test"})
    for call in (lambda: API.kit(u=dict(OWNER)), lambda: API.save({}, u=dict(OWNER)), lambda: API.asset("20261214" + "a" * 16, u=dict(OWNER))):
        with pytest.raises(HTTPException) as e: call()
        assert e.value.status_code == 404
    assert agent_brand.fast("build my brand kit from @demo_zorblax_fictional", 1, dict(OWNER)) is None
    assert BK.for_design("boss") == {}


# ------------------------------------------------------------------ the design system follows the kit
def test_the_kit_colour_reaches_the_members_design_system(ws):
    from operator_ai import brand_kit as BK, design_system as DS
    before = DS.for_member("boss", {"niche": "DEMO yoga", "business_name": "DEMO Zorblax"})
    BK.set_fields("boss", {"colours": {"accent": "#be185d"}})
    after = DS.load("boss")["tokens"]
    assert after["accent_in"] == "#be185d" and after["source"] == "named"
    assert DS.delta(after["accent"], "#be185d") < 25 and after["accent"] != before["accent"]
    assert (after["pair"], after["archetype"]) == (before["pair"], before["archetype"])     # only the colour moved


def test_kit_uploads_come_before_guessed_chat_uploads_in_ads(ws):
    from operator_ai import ad_design as D, brand_kit as BK
    lg = BK.add_asset("boss", "mark.png", png(300, 300, (10, 120, 200), alpha=True), "logo")
    got = D.assets("boss")
    assert got["logo"].startswith("data:image/png;base64,") and "logo_tone" in got
    assert BK.asset_path("boss", lg["id"]).read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


# ------------------------------------------------------------------ the chat path
ROUTED = ["build my brand kit from @demo_zorblax_fictional", "set up my brand kit, my site is demo-zorblax-fictional.com", "make me a brand kit",
          "pull my brand colours from demo-zorblax-fictional.com", "Create a brand kit for @demo_zorblax_fictional please", "update my brand kit"]
NOT_ROUTED = ["what is a brand kit", "do I need brand colours?", "how do I pick brand fonts", "should I have a brand kit?", "write me 5 hooks about branding",
              "research @demo_zorblax_fictional before my call", "build me a webinar deck", "what colours work for a yoga brand", "navy and gold", "bold"]

@pytest.mark.parametrize("t", ROUTED)
def test_brand_kit_asks_reach_the_tool(ws, t):
    from operator_ai import agent_brand
    r = agent_brand.fast(t, 1, dict(OWNER))
    assert r and r[0]["calls"][0]["tool"] == "brand_kit"

@pytest.mark.parametrize("t", NOT_ROUTED)
def test_questions_and_other_asks_are_left_alone(ws, t):
    from operator_ai import agent_brand
    assert agent_brand.fast(t, 1, dict(OWNER)) is None


@pytest.fixture
def chat(ws, monkeypatch):
    """Types one message into a real chat thread and returns the reply row (the same harness as the real-user replay tests)."""
    from operator_ai import agent, brand_kit as BK, browser_service as bs, db, threads, usage
    monkeypatch.setattr(usage, "billed", lambda *a, **k: contextlib.nullcontext())
    fetch = fake_fetch(PAGES)
    monkeypatch.setattr(BK, "_default_fetch", fetch)
    monkeypatch.setattr(bs, "search", lambda q, n=6, retries=1: [])
    U = dict(OWNER)
    def say(tid, text, attachments=None):
        threads.add_message(tid, "user", text, meta={"attachments": attachments} if attachments else None)
        mid = threads.add_message(tid, "assistant", "", meta={"agent": 1, "status": "running"})
        agent.run_turn(tid, mid, U, text + ("".join(f"\n\n[Attached image: {a['name']}]\nTEXT ON IMAGE none" for a in attachments or [])))
        r = db.q("SELECT text, meta FROM messages WHERE id=?", (mid,), one=True)
        meta = json.loads(r["meta"] or "{}")
        ev = [e for e in (meta.get("events") or meta.get("blocks") or []) if isinstance(e, dict)]
        return {"text": r["text"] or "", "events": ev, "cards": [e for e in ev if e.get("t") == "card"], "raw": str(r["meta"]),
                "tools": {e.get("tool") for e in ev if e.get("tool")}, "question": next((e for e in ev if e.get("t") == "question"), None)}
    say.new = lambda title="chat": threads.create(U, title)
    say.fetch = fetch
    yield say
    for k in [k for k, t in agent._BUS.items() if t.done]: agent._BUS.pop(k, None)


BANNED = __import__("re").compile(r"(?<![A-Za-z])(claude|gpt(?:-?\d\w*)?|chatgpt|grok|anthropic|openai|xai|lessons?|modules?|cited|citations?|sops?|gohighlevel|highlevel|ghl|haynes)(?![A-Za-z])", __import__("re").I)
JUNK = __import__("re").compile(r"\[object Object\]|\bundefined\b|(?<![\w'])None(?![\w'])|\*{2,}|Traceback")


def test_replay_a_handle_in_chat_builds_the_kit_and_says_where_it_came_from(chat):
    from operator_ai import brand_kit as BK
    r = chat(chat.new(), "build my brand kit from @demo_zorblax_fictional")
    k = BK.get("boss")
    assert k["colours"]["accent"] == "#0f766e" and k["logo"] and k["photo"] and "yoga" in k["niche"].lower()
    card = next(c for c in r["cards"] if c.get("kind") == "brand_kit")
    assert card["kit"]["colours"]["accent"] == "#0f766e" and len(card["assets"]) == 2
    assert "#0f766e" in r["text"] and "Playfair Display" in r["text"] and "Public pages I read:" in r["text"] and "demo-zorblax-fictional.com" in r["text"]
    assert "public pages" in r["text"] and "Brand kit page" in r["text"]
    assert "Followers" not in k["niche"] and "Followers" not in r["text"] and ".." not in r["text"]      # the profile's own words, not its counts
    assert not BANNED.search(r["text"]) and not JUNK.search(r["text"])
    assert all("instagram.com/accounts/login" not in u for u in chat.fetch.calls)       # the public page only, no sign-in page


def test_replay_no_page_asks_then_the_answer_saves_the_kit(chat):
    from operator_ai import brand_kit as BK
    tid = chat.new()
    r = chat(tid, "make my brand kit from @demo_nopage_fictional")
    assert r["question"] and "colours" in r["question"].get("text", r["text"]) and not BK.exists("boss")
    r2 = chat(tid, "navy and gold, luxury")
    k = BK.get("boss")
    assert k["colours"]["accent"] == "#1e3a8a" and k["vibe"] == "luxury"
    assert "luxury" in r2["text"] and any(c.get("kind") == "brand_kit" for c in r2["cards"])
    assert not BANNED.search(r2["text"]) and not JUNK.search(r2["text"])


def test_replay_brand_kit_with_no_target_asks_for_one(chat):
    r = chat(chat.new(), "make me a brand kit")
    assert r["question"] and "Instagram handle or a website" in (r["question"].get("text") or r["text"])


def test_replay_a_logo_attached_in_chat_goes_into_the_kit(chat):
    from operator_ai import brand_kit as BK, uploads
    m = uploads.save("boss", "DEMO mark.png", png(500, 500, alpha=True))
    r = chat(chat.new(), "this is my logo, add it to my brand kit", attachments=[{"id": m["id"], "name": m["name"], "kind": "image", "owner": "boss"}])
    k = BK.get("boss")
    assert k["logo"] and BK.asset("boss", k["logo"])["role"] == "logo" and BK.asset("boss", k["logo"])["source"] == "upload"
    assert "Brand kit page" in r["text"] and "logo" in r["text"].lower()


def test_replay_an_attachment_from_another_member_is_never_copied(chat):
    from operator_ai import brand_kit as BK, uploads
    m = uploads.save("second_member", "their headshot.png", png(500, 500))
    chat(chat.new(), "use this photo for my brand kit", attachments=[{"id": m["id"], "name": m["name"], "kind": "image", "owner": "second_member"}])
    assert BK.list_assets("boss") == []


@pytest.mark.parametrize("q", ["what is a brand kit", "do I need brand colours?"])
def test_replay_a_question_about_brand_kits_builds_nothing(chat, q):
    from operator_ai import brand_kit as BK
    r = chat(chat.new(), q)
    assert "brand_kit" not in r["tools"] and not any(c.get("kind") == "brand_kit" for c in r["cards"])
    assert not BK.exists("boss") and chat.fetch.calls == []
