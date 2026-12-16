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
