"""Creator briefs, research, deferred rendering and the generated-video boundary, offline."""
import shutil
import subprocess

import pytest

from operator_ai import agent, brand_kit, client_build, client_memory as cm, creative_jobs as jobs
from operator_ai import deck_design as decks, design_system, llm, member_context as mc, tenancy, webinar_system, workers
from tests.exec_fakes import OWNER, tenant


@pytest.fixture
def workspace(monkeypatch):
    with tenancy.use(tenant()):
        workers.init()
        workers.put_profile("boss", {"offer": "Operator service", "avatar": "Agencies"}, "test", demo=True)
        monkeypatch.setattr(cm, "SYNC", True)
        monkeypatch.setattr(cm, "SEARCH", lambda q: [])
        monkeypatch.setattr(cm, "FETCH", lambda url: None)
        with mc.for_saved_client(OWNER, None):
            yield


def create(name, **fields):
    c, _ = cm.add(OWNER, name, research=False)
    if fields: cm.set_fields(OWNER, c["id"], fields)
    return c["id"]


def test_public_lookup_preserves_a_concurrent_edit_and_records_sources(workspace, monkeypatch):
    searched = []
    def search(query):
        if not searched:
            cm.set_fields(OWNER, "Bramble Studio", {"offer": "Kiln workshop", "tone": "Relaxed",
                                                   "mechanism": "Twin firing", "ads": "Film the glaze"})
        searched.append(query)
        return [{"title": "Bramble Studio", "url": "https://bramblestudio.example/workshop", "snippet": "Older class"}]
    monkeypatch.setattr(cm, "SEARCH", search)
    monkeypatch.setattr(cm, "FETCH", lambda url: {"url": url, "text": "Pottery classes for local artists. Book a call."})
    c, _ = cm.add(OWNER, "Bramble Studio")
    assert len(searched) >= 4 and c["sources"] and c["research_status"] == "done"
    with mc.for_saved_client(OWNER, c["id"]):
        ctx = mc.get(OWNER, "ad")
        assert ctx["profile"]["offer"] == "Kiln workshop" and ctx["voice"]["tone"] == "Relaxed"
        assert ctx["profile"]["messaging"] == "Film the glaze"
        assert "audience" not in ctx["profile"] and "avatar" in ctx["client"]["unverified"]
        assert "Operator service" not in ctx["block"] and "Twin firing" in ctx["block"]
    assert mc.profile(OWNER)["offer"] == "Operator service"
    c, _ = cm.add(OWNER, "Bramble Studio", website="https://real.example", research=False)
    assert not c["sources"] and not c["profile"]["offer"].get("web")
    assert c["profile"]["offer"]["user"] == "Kiln workshop"
    with pytest.raises(ValueError):
        cm.add(OWNER, "Bramble Studio", website="https://other.example")


def test_shared_profile_domain_does_not_identify_the_creator(workspace, monkeypatch):
    monkeypatch.setattr(cm, "SEARCH", lambda q: [{"title": "Someone unrelated", "url": "https://instagram.com/other"}])
    c, _ = cm.add(OWNER, "Threadcraft", "https://instagram.com/threadcraft")
    assert "other" not in str(c["sources"])
    assert not mc._client("boss", c["id"])["facts"].get("offer")
    assert create("藍色") != create("光明")
    assert brand_kit.subject_key("藍色") != "me"


def test_distinct_decks_and_saved_scope(workspace, monkeypatch):
    a = create("Arc Clay", brand_style="minimal #126254", offer="Throw a bowl", audience="Potters")
    b = create("Lark Motion", brand_style="playful #B12350", offer="Dance studio", audience="Dancers")
    monkeypatch.setattr(brand_kit, "for_design", lambda u, subject="me": {"logo": "operator.png"} if subject == "me" else {})
    with mc.for_saved_client(OWNER, a):
        ta = decks.theme("Your next move", username="boss")
        assert not ta["logo"]
        assert design_system.for_member("boss")["accent_in"].lower() == "#126254"
        p = webinar_system.plan("Webinar on surface texture", OWNER, prof={"offer": "Wrong offer"})
        assert p["offer"] == "Throw a bowl" and p["audience"] == "Potters"
    with mc.for_saved_client(OWNER, b):
        tb = decks.theme("Your next move", username="boss")
        assert ta["style"] != tb["style"] and ta["P"]["accent"] != tb["P"]["accent"]
        st = {"username": "boss", "for_client": a, "source_title": "Your next move",
              "slides": [{"headline": "Your next move", "body": ["Shape a bowl"]}]}
        d = decks._rebuild(st, ta["style"], 0)
        assert d["theme"]["P"]["accent"] == ta["P"]["accent"]
        assert mc.FOR_CLIENT.get() == b
        cm.remove(OWNER, a)
        with pytest.raises(LookupError): decks._rebuild(st, ta["style"], 0)
        assert mc.FOR_CLIENT.get() == b


def test_client_build_and_deferred_job_restore_scope(workspace, monkeypatch):
    a = create("Mica Ceramics", offer="Kiln workshop")
    b = create("Tango Lab", offer="Dance studio")
    seen = []
    def builder(req, user, skill):
        seen.append(mc.profile(user)["offer"])
        return {}
    with mc.for_saved_client(OWNER, b):
        client_build.build(OWNER, "Mica Ceramics", builder=builder)
        assert seen and set(seen) == {"Kiln workshop"} and mc.FOR_CLIENT.get() == b
        monkeypatch.setattr(jobs, "_video_on", lambda: True)
        with mc.for_saved_client(OWNER, a):
            j = jobs.start("video", "9:16", "A clay vessel", user="boss", ai=True, preview=True, defer=True)
        assert j["source"] == "inhouse"
        monkeypatch.setattr(jobs, "_run_inhouse", lambda *args: mc.profile("boss")["offer"])
        assert jobs.run_inhouse(j["id"]) == "Kiln workshop" and mc.FOR_CLIENT.get() == b


def test_video_brief_includes_method_and_refuses_placeholder(workspace, monkeypatch):
    cid = create("Ora Design", mechanism="Fold the paper into a fan", tone="Concise", brand_style="teal and copper")
    monkeypatch.setattr(llm, "available", lambda: True)
    seen = []
    def chat(sys, req, **kwargs):
        seen.append((sys, req))
        return {"prompt": "Open on folded paper and pull back as the fan spreads."}, 0
    monkeypatch.setattr(llm, "chat", chat)
    with mc.for_saved_client(OWNER, cid):
        assert agent._creative_brief("video", "horizontal video", OWNER)[1]
        assert "16:9" in seen[0][0] and "Fold the paper" in seen[0][1] and "teal and copper" in seen[0][1]
        monkeypatch.setattr(llm, "chat", lambda *args, **kw: ({"prompt": "oops"}, 0))
        assert agent._creative_brief("video", "film an ad", OWNER)[0]["unavailable"]


@pytest.mark.skipif(not (shutil.which("ffprobe") and shutil.which("ffmpeg")), reason="video tools unavailable")
def test_clip_must_match_the_order(tmp_path):
    clip = tmp_path / "sample.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=blue:s=320x180:d=2", str(clip)], check=True)
    jobs._check_clip(clip, "16:9", 2)
    with pytest.raises(ValueError): jobs._check_clip(clip, "9:16", 2)
    with pytest.raises(ValueError): jobs._check_clip(clip, "16:9", 5)


def test_studio_order_cannot_turn_into_a_preview(workspace, monkeypatch, tmp_path):
    from operator_ai import media_video
    monkeypatch.setattr(jobs.M, "configured", lambda: False)
    monkeypatch.setattr(jobs, "_video_on", lambda: True)
    monkeypatch.setattr(jobs, "run_inhouse", lambda *a: pytest.fail("Unexpected preview"))
    def invalid(*args, **kwargs):
        path = tmp_path / "bad.mp4"
        path.write_bytes(b"broken")
        return {"path": str(path), "seconds": 5}
    from operator_ai import usage
    from contextlib import contextmanager
    settled = []
    @contextmanager
    def hold(*args, **kw):
        settled.append("reserved")
        try: yield
        except Exception:
            settled.append("returned")
            raise
        settled.append("spent")
    monkeypatch.setattr(usage, "hold", hold)
    monkeypatch.setattr(media_video, "on", lambda: True)
    monkeypatch.setattr(media_video, "_generate", invalid)
    result = jobs.start("video", "9:16", "Film the ceramic piece", user="boss", ai=True, sync=True)
    assert result["status"] == "failed" and not result.get("url")
    assert settled == ["reserved", "returned"]
    assert result["source"] == "xai_video" and not result["preview"]


def test_selected_client_survives_worker_restart_and_explicit_clear(workspace):
    a = create("Kite Instruments", offer="Tune a cello")
    agent.set_for(235, OWNER, a)
    agent._FOR.pop(agent._bk(235))
    assert agent.for_client(235, OWNER) == a
    agent.set_for(235, OWNER, None)
    agent._FOR[agent._bk(235)] = a
    assert agent.for_client(235, OWNER) is None


def test_webinar_and_funnel_do_not_use_the_agencys_story_or_brand(workspace, monkeypatch):
    from operator_ai import member_memory, sites, vslfunnel, webinarrun
    from operator_ai.areas import clients
    monkeypatch.setattr(sites, "_signup_name", lambda: "Operator brand", raising=False)
    member_memory.save("boss", "fact", "I started a wedding photography studio", "remembered")
    a = create("Portside Sailing", deliverables="Deck practice, navigation guide", tone="playful", offer="Dinghy clinic")
    assert clients.parse("Add a creator named Portside Sailing", OWNER)[1]["name"] == "Portside Sailing"
    assert clients.parse("Portside Sailing's brand style is navy", OWNER)[1]["field"] == "brand_style"
    with mc.for_saved_client(OWNER, a):
        pub, priv = webinarrun.persona(OWNER)
        assert pub["deliverables"].startswith("Deck practice") and pub["voice"] == "playful"
        assert not priv.get("story") and not priv["memory_rows"]
        assert vslfunnel._brand(OWNER, {}) == "Portside Sailing" and not vslfunnel._rep_name(OWNER)
        assert mc.profile(OWNER, settings_fallback=False)["offer"] == "Dinghy clinic"


def test_research_favours_page_description_and_real_actions(workspace, monkeypatch):
    html = """<meta name="description" content="Wheel throwing lessons for beginners">
      <nav>Sign in or contact us</nav><main>Our instructors have made $2 million in sales.
      Join a practical pottery class for busy parents and learn how to throw your first bowl.
      <a href="/enrol">Join · $49/mo</a></main>
      <footer><a href="https://instagram.com/demo_pottery">Photos</a></footer>"""
    monkeypatch.setattr(cm, "FETCH", lambda u: cm._read_client_page(html, u, 6000))
    c, _ = cm.add(OWNER, "Demo Pottery", website="https://pottery.example")
    offer = c["profile"]["offer"]["web"]
    assert offer["summary"] == "Wheel throwing lessons for beginners"
    assert offer["prices_seen"] == ["$49/mo"]
    assert c["profile"]["funnel"]["web"]["ctas"] == ["shop / checkout"]
    assert any("demo_pottery" in s.get("url", "") for s in c["sources"])


def test_presenter_uses_members_line_and_stops_before_polling_without_consent(workspace, monkeypatch):
    from types import SimpleNamespace
    seen, messages = [], []
    monkeypatch.setattr(agent, "_render_credits", lambda: 0)
    monkeypatch.setattr(jobs, "_video_on", lambda: True)
    monkeypatch.setattr(agent, "_creative_brief", lambda *args: pytest.fail("never use camera directions as dialogue"))
    monkeypatch.setattr(jobs, "get", lambda *args: pytest.fail("no job to poll"))
    def start(line, **kw):
        seen.append(line)
        return {"status": "needs_consent", "message": "Confirm the terms."}
    monkeypatch.setattr(jobs, "start_presenter", start)
    turn = SimpleNamespace(mid=1, user_text="Create a presenter video", say=messages.append, step=lambda *a, **kw: None)
    opts = {"kind": "video", "prompt": 'Camera moves in on a presenter saying "Wrong line"'}
    assert agent.t_creative(turn, "s", opts, OWNER)["status"] == "needs_script"
    assert not seen
    turn.user_text += ' saying “Shape your first bowl with us.”'
    result = agent.t_creative(turn, "s", opts, OWNER)
    assert result["status"] == "needs_consent" and result["credits"] == 0
    assert seen == ["Shape your first bowl with us."] and "Your ads" in messages[-1]


def test_motion_previews_respect_creative_direction_and_contrast(workspace):
    from operator_ai import ad_design as design, inhouse_ad as studio
    docs = []
    for name, look, style, font in (("Northern Books", "Editorial #126254", "editorial", "fraunces"),
                                    ("Sound Loft", "High-energy #e35034", "bold-type", "archivo")):
        with mc.for_saved_client(OWNER, create(name, brand_style=look)):
            kit = studio._motion_kit(design.kit("boss"))
            assert kit["style"] == style and kit["head_font"] == font
            assert design.contrast(kit["ink"], kit["accent"]) >= 4.5
            doc, captions = studio._video_html(studio.default_copy(), kit=kit)
            assert name in doc and kit["accent"] in doc and captions[-1][1] == 12
            docs.append(doc)
    assert "Northern Books" not in docs[1] and "Sound Loft" not in docs[0]
    assert studio._motion_kit({"accent": "pink; color:red"})["accent"].startswith("#")


def test_direction_uses_client_specific_market_and_confirmed_reasons(workspace, monkeypatch):
    import time
    from operator_ai import ad_research as ar, ad_direction as art
    first = create("Glaze Lab", niche="Pottery", mechanism="Compare coat thickness", pain="Glaze crawls")
    second = create("Wheel Lab", niche="Pottery", deliverables="Two wheels")
    with mc.for_saved_client(OWNER, first):
        ar.cache_put({"niche": "Pottery", "at": time.time(), "country": "GB", "winners": [
            {"advertiser": "Pottery class", "url": "https://example.org/lesson", "body": "Never send this",
             "structure": {"hook_type": "question", "angle": "cost", "format": "photo"}}]})
        a = art.plan(OWNER)
        assert {r["reason"] for r in a["angles"]} == {"Compare coat thickness", "Glaze crawls"}
        assert "question" in a["references"][0]["pattern"] and "Never send" not in str(a)
    with mc.for_saved_client(OWNER, second):
        assert not ar.latest()
        b = art.plan(OWNER)
        assert b["angles"][0]["reason"] == "Two wheels" and not b["references"]
        def research(market, **kw):
            assert market == "Ceramics" and kw["country"] == "US" and kw["buyer"] and "Wheel Lab" not in str(kw)
            return {"sources": [{"source": "Meta", "status": "off"}]}
        monkeypatch.setattr(ar, "research", research)
        assert art.plan(OWNER, "Ceramics", "US")["sources"][0]["status"] == "off"


def test_render_direction_survives_to_vendor_and_failure_never_substitutes_graphic(workspace, monkeypatch):
    from operator_ai import api_mbang, credits, media_providers
    monkeypatch.setattr(credits, "require", lambda *a: None)
    monkeypatch.setattr(api_mbang, "_pro_on", lambda: False)
    monkeypatch.setattr(media_providers, "configured", lambda: False)
    monkeypatch.setattr(media_providers, "xai_image_on", lambda: True)
    monkeypatch.setattr(jobs, "run_inhouse", lambda *a: pytest.fail("No graphic substitution"))
    cid = create("Clay Class", mechanism="Test two coats")
    d = {"angle": "mechanism", "hook": "Same glaze?", "reason": "Test two coats", "scene": "Glazed tiles in sunlight", "cta": "Book a seat"}
    seen = []
    def fail(prompt, *args, **kw):
        seen.append(prompt)
        raise RuntimeError("simulated rejection")
    monkeypatch.setattr(media_providers, "xai_image", fail)
    start = jobs.start
    monkeypatch.setattr(jobs, "start", lambda *args, **kw: start(*args, sync=True, **kw))
    result = api_mbang.creatives_generate({"kind": "image", "direction": d, "prompt": "A hands-on ceramic class", "for_client": cid}, OWNER)
    assert result["status"] == "failed" and not result.get("url") and result["for_client"] == cid
    assert len(seen) == 1 and all(s in seen[0] for s in ("Same glaze?", "in sunlight", "Test two coats", "Book a seat"))
    from fastapi import HTTPException
    with pytest.raises(HTTPException):
        api_mbang.creatives_generate({"direction": d, "kind": "image", "prompt": "class", "for_client": "invalid"}, OWNER)
    assert len(seen) == 1


def test_video_brief_preserves_the_specific_shot_and_one_action(workspace):
    from operator_ai import media_providers
    job = {"kind": "video", "aspect": "9:16", "brief": "A first tango class", "direction": {
        "angle": "pain", "scene": "Black shoes beside the red tape", "cta": "Join the class", "hook": "Lost the beat?"}}
    prompt = jobs._provider_prompt(job)
    path, body = media_providers.body_for("video", {"duration": 5, "aspect_ratio": "9:16", "mode": "std"}, prompt)
    assert "kling" in path and body["duration"] == 5
    assert "Black shoes" in body["prompt"] and "Join the class" in body["prompt"] and "continuous" in body["prompt"]


def test_ad_package_delivers_real_opening_shot_and_matching_action(workspace, tmp_path, monkeypatch):
    from operator_ai import full_build
    monkeypatch.setattr(full_build, "FILES", tmp_path)
    meta = {"key": "testclip", "failed_parts": []}
    full_build._a_assemble({"angles": [{"name": "Try it"}]}, {"angle0": {
        "ads": [{"name": "Tile", "headline": "Two tiles", "hook": "One coat or two?", "cta": "Book Now",
                 "primary_text": "Bring two tiles to our workshop."}],
        "video": {"caption": "Join the glazing workshop.", "shots": [
            {"shot": "Green glaze drips from the brush.", "on_screen": "One coat or two?", "vo": "Watch the brush."},
            {"shot": "The kiln door opens."}]}}}, meta)
    rows = full_build.ad_package("testclip")
    video = next(x for x in rows if x.get("kind") == "video")
    assert video["cta"] == rows[0]["cta"] and "two tiles" in rows[0]["primary_text"]
    profile = {"offer": "Glazing workshop", "avatar": "Potters"}
    copy = agent._ad_copy(video, profile)
    prompt = agent._ad_set_prompt(video, copy, profile, "video")
    assert "Green glaze drips" in prompt and "kiln door" not in prompt and video["cta"] in prompt


def test_background_ad_package_and_revisions_keep_the_original_client(workspace, monkeypatch):
    from operator_ai import api_mbang, runtime, mbang
    a = create("Kiln lab", offer="Kiln workshop", audience="Potters")
    b = create("Dance floor", offer="Tango introduction", audience="Dancers")
    seen = []
    def launch(fn, *args):
        seen.append((fn, mc.FOR_CLIENT.get(), mc.profile("boss")["offer"]))
        return 123
    monkeypatch.setattr(runtime, "launch", launch)
    from operator_ai import credits
    monkeypatch.setattr(credits, "require", lambda *args, **kwargs: None)
    with mc.for_saved_client(OWNER, a):
        did = mbang.save("boss", "ads", "Kiln", "Workshop launch", "Kiln glazes and cone tests", [], {}, None, False)
    with mc.for_saved_client(OWNER, b):
        other = mbang.save("boss", "ads", "Tango", "Dance launch", "Partner dance by ear", [], {}, None, False)
        api_mbang.ask(dict(text="Create a campaign about tile glazes", skills=["ads"], for_client=a), OWNER)
        api_mbang.revise(did, dict(instruction="Explain the first tile", for_client=b), OWNER)
        assert mc.FOR_CLIENT.get() == b
    assert seen == [(mbang.run, a, "Kiln workshop"), (mbang.run_revise, a, "Kiln workshop")]
    assert mbang.deliverables("boss", "ads", 1, for_client=a)[0]["id"] == did
    assert mbang.deliverables("boss", "ads", 1, for_client=b)[0]["id"] == other
    assert not mbang.deliverables("boss", "ads", for_client="")


def test_photo_set_keeps_complete_instructions_and_separate_client_history(workspace, monkeypatch):
    from operator_ai import creative_sets as cs
    from PIL import Image
    import io
    method = "Brush one coat on the first tile and two on the second"
    a = create("Juniper Clay", offer="Two-tile lab", audience="Studio potters", pain="Why is the second tile darker?",
               mechanism=method, deliverables="Two test tiles; A firing log", funnel="Book a bench")
    b = create("Tango lab", offer="Tango by ear")
    with mc.for_saved_client(OWNER, a):
        subject, _ = brand_kit.active_subject("boss")
        for i, (size, role) in enumerate([((800, 800), "product"), ((900, 900), "photo"), ((1100, 700), "photo")]):
            f = io.BytesIO()
            Image.new("RGB", size, (25, 100 + i * 25, 110)).save(f, "PNG")
            brand_kit.add_asset("boss", f"scene-{i}.png", f.getvalue(), role, subject)
        cp = jobs._copy_for({"kind": "image", "user": "boss", "ask": "Make the ads"})
        assert method in cp["sub"] and method == cp["bullets"][0]
        st = cs.build("boss", cp, title="Juniper Clay", request="Three creative designs")
        assert [ad["angle"] for ad in st["ads"]] == ["question", "demonstration", "invitation"]
        assert method == st["ads"][1]["hook"]
        assert not st["mockups"] and not st["review"]
        for placement in cs.SIZES:
            pics = {part["path"] for ad in st["ads"] for part in ad["scenes"][placement]["p"] if part["k"] == "image"}
            assert len(pics) == 3
        # Use the real rasterizer without spinning up a browser on each pass.
        drawer = decks.to_pngs
        monkeypatch.setattr(decks, "to_pngs", lambda scenes, scale: drawer(scenes, scale, browser=False))
        rec = cs.save("boss", st)
        assert rec["for_client"] == a
        assert cs.recent("boss", for_client=a)[0]["id"] == rec["id"]
        assert not cs.recent("boss", for_client=b)
        assert not cs.recent("boss", for_client="")
        alt = cs.make("boss", cp, title="Juniper Clay", request="Three creative designs")
        assert alt["sig"]["concept"] != rec["sig"]["concept"]
        assert set(alt["sig"]["hooks"]) != set(rec["sig"]["hooks"])
        assert alt["sig"]["angles"] == ["pair", "detail", "field"]
        third = cs.make("boss", cp, title="Juniper Clay", request="Three creative designs")
        assert len({r["sig"]["concept"] for r in (rec, alt, third)}) == 3
        again = cs.make("boss", cp, title="Juniper Clay", request="Three creative designs")
        assert again["reused"] and again["id"] == rec["id"]
        assert len(cs.recent("boss", for_client=a)) == 3
        cs.file_path("boss", rec["id"], rec["items"][0]["file"]).unlink()
        repaired = cs.make("boss", cp, title="Juniper Clay", request="Three creative designs")
        assert repaired["id"] != rec["id"] and cs._intact("boss", repaired)
        assert not cs.recent("boss", for_client=b)


def test_ad_job_never_saves_default_copy_if_client_research_is_unconfirmed(workspace, monkeypatch):
    from operator_ai import agent_creatives, creative_sets
    from types import SimpleNamespace
    cid = create("Unconfirmed Clay")
    alerts = []
    turn = SimpleNamespace(step=lambda *a, **kw: None, say=alerts.append)
    monkeypatch.setattr(llm, "available", lambda: False)
    monkeypatch.setattr(llm, "_proxied", lambda: False)
    monkeypatch.setattr(creative_sets, "make", lambda *a, **kw: pytest.fail("generic set must not be saved"))
    with mc.for_saved_client(OWNER, cid):
        result = agent_creatives.t_creative_set(turn, 1, {"prompt": "Create a set"}, OWNER)
    assert result["status"] == "failed" and "My clients" in alerts[0]


def test_photo_preview_timing_and_media_selection(workspace, tmp_path):
    from operator_ai import inhouse_ad as studio, ad_design
    images = []
    for name, role, width, own in [("public", "photo", 2200, False), ("tiny", "photo", 300, True),
                                   ("studio", "photo", 1400, True), ("process", "photo", 900, True),
                                   ("product", "product", 850, True)]:
        p = tmp_path / (name + ".png")
        p.write_bytes(name.encode())
        images.append(dict(path=str(p), role=role, w=width, h=800, own=own))
    photos, story = ad_design.photo_story({"images": images})
    assert len(photos) == 3
    from pathlib import Path
    assert {k: Path(v).stem for k, v in story.items()} == {
        "question": "product", "demonstration": "process", "invitation": "studio"}
    # Respect the creator's direction even if the widest shot is the close-up.
    images[2]["role"], images[3]["role"] = "process", "setting"
    duplicate = tmp_path / "copy.png"
    duplicate.write_bytes(b"studio")
    photos, story = ad_design.photo_story({"images": [dict(images[2], path=str(duplicate), role="photo"), *images]})
    assert len(photos) == 3 and str(duplicate) not in photos
    extra = tmp_path / "second-product.png"
    extra.write_bytes(b"another product shot")
    more = [*images, dict(images[-1], path=str(extra))]
    _, rotated = ad_design.photo_story({"images": more}, used={"product.png"})
    assert rotated == {**story, "question": str(extra)}
    assert story == {"question": images[4]["path"], "demonstration": images[2]["path"],
                     "invitation": images[3]["path"]}
    method = "Brush one coat on the first tile and two on the second"
    c = studio.brief_copy(dict(offer="Two-tile lab", mechanism=method, pain="Why is this glaze darker?",
                               funnel="Find a bench"), studio.default_copy())
    kit = dict(ad_design.DEFAULT, name="Sample <Studio>", frames=["photo1", "photo2", "photo3"])
    for w, h in studio.VIDEO_SIZES.values():
        doc, caps = studio._video_html(c, w, h, 12, kit)
        assert "Sample &lt;Studio&gt;" in doc and all(doc.count(f"src='photo{n}'") == 1 for n in (1, 2, 3))
        assert caps[0][0] == 0 and caps[-1][1] == 12
        assert caps[1][2] == method and caps[2][2].endswith("Find a bench")
        assert all(prev[1] == nxt[0] for prev, nxt in zip(caps, caps[1:]))
        assert caps[1][1] - caps[1][0] > caps[0][1]


def test_square_invitation_keeps_the_full_portrait_and_separates_the_copy(tmp_path):
    from PIL import Image
    from operator_ai import creative_sets as cs
    th = cs._theme(decks.theme("Studio", "Studio", None, None, 0))
    product = tmp_path / "product.jpg"
    Image.new("RGB", (720, 1280), "#913811").save(product)
    w, h, *_ = cs.SIZES["square"]
    scene = cs._photographic(th, {"cta": "Explore the set"}, w, h, "Studio", str(product),
                             "invitation", "Discovery set", "Three blends and a journal", ratio=9 / 16)
    photo = next(p for p in scene["p"] if p["k"] == "image")
    title = next(p for p in scene["p"] if p["role"] == "title")
    assert photo["contain"] and photo["x"] + photo["w"] < title["x"]
    assert not cs._repair([scene])
    assert not decks.check([scene])


def test_photo_campaign_uses_real_items_questions_and_image_shape(workspace, monkeypatch, tmp_path):
    from PIL import Image
    from operator_ai import creative_sets as cs, inhouse_ad
    profile = dict(offer="Clay study", avatar="Potters", pain="Does your colour change?",
                   mechanism="Label two tiles;Brush on one layer;Compare the fired samples",
                   deliverables="Two tiles;A firing log", funnel="Book a bench",
                   objections="Will it transfer?;What changes after firing?")
    cp = inhouse_ad.brief_copy(profile, inhouse_ad.default_copy(profile["offer"]))
    cid = create("Studio Clay", offer=profile["offer"])
    orders = []
    with mc.for_saved_client(OWNER, cid):
        for h in (1280, 720):
            shots = []
            for j, role in enumerate(("product", "process", "setting")):
                path = tmp_path / f"frame{j}.png"
                Image.new("RGB", (720, h), (85, 77, 90 + j * 20)).save(path)
                shots.append(dict(own=True, role=role, w=720, h=h, path=str(path)))
            kit = dict(name="Studio Clay", images=shots)
            monkeypatch.setattr(brand_kit, "active_design", lambda u, *args, k=kit: k)
            sets = [cs.build("boss", cp, title="Glaze lab", request="Three ads", nonce=i) for i in range(5)]
            assert len({cs.signature(st)["concept"] for st in sets}) == 5, [cs.signature(st)["angles"] for st in sets]
            orders.append(cs.signature(sets[3])["angles"])
            ads = [ad for st in sets[3:] for ad in st["ads"]]
            assert {ad["angle"] for ad in ads} == set(cs.EDITIONS)
            for size in cs.SIZES:
                text = " ".join(p["t"] for ad in ads for p in ad["scenes"][size]["p"] if p["k"] == "text")
                for field in ("objections", "mechanism", "deliverables"):
                    assert all(line in text for line in profile[field].split(";"))
    assert orders[0] != orders[1]


def test_personalized_event_teaches_full_sequence_after_polish(workspace, monkeypatch):
    steps = ["Choose a matching pair of unglazed tiles", "Label the back of each sample",
             "Measure the thickness before the first coat", "Apply the same glaze to both pieces",
             "Record your observations after firing"]
    cid = create("Fired Earth", offer="Glaze lab", audience="Potters",
                 result="Compare your fired samples", pain="Uneven glaze", mechanism=";".join(steps))

    def polish(plan, request):
        for slide in plan["slides"]:
            if slide["segment"] == "content":
                slide.update(title="An unrelated example", bullets=["A different method"])
    monkeypatch.setattr(webinar_system, "_ai_polish", polish)
    with mc.for_saved_client(OWNER, cid):
        plan = webinar_system.plan("Webinar on glaze", OWNER)
    lessons = [s for s in plan["slides"] if s["segment"] == "content"]
    text = " ".join(" ".join([s["title"], *s["bullets"]]) for s in lessons)
    assert len(lessons) == 3 and "unrelated" not in text
    assert [text.index(x) for x in steps] == sorted(text.index(x) for x in steps)


def test_teaching_slide_layouts_and_offline_text(workspace):
    from operator_ai import workshop_slides
    facts = dict(offer="Glaze lab", avatar="Potters", result="Compare fired samples",
                 pain="Uneven glaze", mechanism="Prepare tiles", objections="How many coats?",
                 deliverables="Two tiles;A firing log")
    for method, expected in [("Prepare tiles", "poll"), ("Prepare tiles;Apply one layer;Fire both tiles", "worksheet")]:
        title, slides = workshop_slides.workshop(dict(facts, mechanism=method))
        if expected == "poll":
            assert len(slides[1]["body"]) == 2
        for style in decks.STYLES:
            deck = decks.build(slides, title, style=style)
            assert not deck["issues"]
            assert {expected, "summary"} <= {sc["kind"] for sc in deck["scenes"]}
            assert [sc["notes"] for sc in deck["scenes"]] == [s["notes"] for s in slides]
        assert "firing log" in decks.to_html(deck)


def test_narrow_title_keeps_words_and_demo_advances_the_method():
    from operator_ai import creative_sets as cs
    title = "Turntable setup workshop"
    _, lines = decks._fit(title, 181, 195, (54, 41, 30, 26, 20), True, "Arial")
    assert " ".join(lines) == title
    steps = ["Find your cartridge model", "Check the recommended range", "Measure the tracking force"]
    copy = dict(offer=title, sub=". ".join(steps), bullets=steps, campaign=dict(steps=steps, items=["Gauge", "Alignment card"]))
    hook, detail = cs._photo_options(copy)["demonstration"]
    assert hook == steps[0] and hook not in detail and steps[-1] in detail
    assert steps[0] not in cs._spread_options(copy)["pair"][1]
    assert "Gauge" in cs._photo_options(copy)["invitation"][1]
