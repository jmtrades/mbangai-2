"""Video ads in chat: routing (attached video + 'cut this into ads'), the tool emitting the card with hooks + reasons, big/odd uploads,
and the A/B hook test on the PRACTICE Meta account: nothing uploaded before the tap, videos uploaded to the practice library after,
one ad set per hook, failed upload rolls back, students blocked. Self-made DEMO clips only; speech-to-text is faked."""
import json, os, shutil, subprocess, time, uuid, pytest, httpx
from types import SimpleNamespace
from operator_ai import tenancy, meta_ads, meta_graph, agent, agent_plus as AP, agent_video as AV, video_ads as VA, uploads
from operator_ai.meta_graph import PracticeGraph
from operator_ai.live import net
from tests.test_video_ads import _mk, words_for, needs_ffmpeg

OWNER = {"role": "owner", "username": "boss"}
STUDENT = {"role": "student", "username": "stu"}

class T:
    def __init__(self, text, tid=1, atts=None):
        self.user_text = self.raw_text = text; self.tid, self.events, self.said = tid, [], []; self.atts = atts or []
        self.att_kinds = [a["kind"] for a in self.atts]
    def step(self, sid, **kw): self.events.append({"t": "step", "id": sid, **kw})
    def emit(self, ev, save=True): self.events.append(ev); return {**ev, "at": 0}
    def say(self, text, pace=True): self.said.append(text)
    def cards(self, kind): return [e for e in self.events if e.get("t") == "card" and e.get("kind") == kind]

@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    net.set_sleep(lambda s: None); meta_ads.SYNC = True
    fake = PracticeGraph(); meta_graph._PRACTICE = fake
    net.set_transport(httpx.MockTransport(lambda r: httpx.Response(599)))
    monkeypatch.setattr(VA, "STT", lambda mp3: {"text": "", "words": words_for()})
    monkeypatch.setattr(VA, "start_render", lambda user, pid: None)
    yield {"fake": fake, "tmp": tmp_path}
    net.set_sleep(None); net.set_transport(None); meta_graph._PRACTICE = None; meta_ads.SYNC = False

def tenant():
    t = f"vc{uuid.uuid4().hex[:8]}"; tenancy.provision(t, "Video Co", "client", owner_username="boss", owner_password="correct-horse-battery-1"); return t

def _upload(env, secs=30, name="DEMO_test_clip.mp4"):
    src = _mk(env["tmp"] / "src.mp4", secs); tmp = env["tmp"] / "in.bin"; shutil.copy(src, tmp)
    return uploads.save_video("boss", name, tmp)

@needs_ffmpeg
def test_upload_streams_video_and_keeps_word_timings(env):
    with tenancy.use(tenant()):
        m = _upload(env)
        assert m["kind"] == "recording" and m["video"] and m["words"] > 50 and "Um" not in m["excerpt"].split()[:1]
        p = uploads.file_path("boss", m["id"]); assert p.with_suffix(".words.json").exists()
        bad = env["tmp"] / "bad.bin"; bad.write_bytes(b"x" * 5000)
        with pytest.raises(uploads.UploadError) as e: uploads.save_video("boss", "broken.mov", bad)
        assert "MP4" in str(e.value)

def test_routing():
    att = [{"id": "x", "name": "raw.mp4", "ext": "mp4", "kind": "recording"}]
    assert agent._attachment_plan(T("cut this into ads", atts=att))[0]["calls"][0]["tool"] == "video_ads"
    assert agent._attachment_plan(T("make 3 reels with captions from this", atts=att))[0]["calls"][0]["tool"] == "video_ads"
    assert agent._attachment_plan(T("Review this call.", atts=att))[0]["calls"][0]["tool"] == "review_call"     # a recorded call stays a call review
    aud = [{"id": "x", "name": "a.mp3", "ext": "mp3", "kind": "recording"}]
    assert agent._attachment_plan(T("cut this into ads", atts=aud)) is None   # an audio-only attachment never routes to video_ads

@needs_ffmpeg
def test_cut_tool_emits_card_with_hooks_then_hook_test_on_practice(env):
    with tenancy.use(tenant()):
        m = _upload(env)
        assert AP.fast_plan("Launch the A/B hook test", 1, OWNER) is None   # no cut yet: nothing to launch, so the fast planner stays out of it
        t = T("cut this into ads", atts=[m]); r = AV.t_video_ads(t, "s", {}, OWNER)
        assert r["status"] == "awaiting_confirm" and r["hooks"] >= 3            # Phase 1B: cost + options first, nothing renders before Go ahead
        card = t.cards("video_ads")[0]["pkg"]; assert card["status"] == "awaiting_confirm" and card["hooks"][0]["reason"] and card["quote"]["ads"] == r["variants"]
        said = " ".join(t.said); assert "nothing is uploaded anywhere until you approve" in said and "£10k" not in said
        assert AP.fast_plan("Launch the A/B hook test", 1, OWNER)[0]["calls"][0]["tool"] == "video_ads_launch"
        assert agent._executor_routed("Launch the A/B hook test", 1, OWNER)   # reaches the gated tool, not the blanket "I don't send" reply
        # not ready yet -> explained, nothing queued
        t2 = T("Launch the A/B hook test"); assert AV.t_video_ads_launch(t2, "s", {}, OWNER)["status"] == "not_ready"
        _fake_render(r["pkg"])
        t3 = T("Launch the A/B hook test at £30/day"); r3 = AV.t_video_ads_launch(t3, "s", {}, OWNER)
        assert r3["status"] == "awaiting_approval" and env["fake"].requests == []
        a = t3.cards("meta_preview")[0]["action"]
        assert a["spec"]["name"].startswith("Hook test") and all(c["kind"] == "video" for c in a["spec"]["creatives"])
        assert len(a["spec"]["creatives"]) == r3["summary"]["adsets"] >= 3 and "PRACTICE" in " ".join(t3.said)
        # Package 57: the payload really changes one factor (copy fixed to the control) and says what the set is: an observational comparison, not a randomised split
        crs = a["spec"]["creatives"]; assert len({(c["headline"], c["text"], c["cta"]) for c in crs}) == 1
        assert a["spec"]["comparison"] == "single_factor:hook" and "held fixed to the control" in a["spec"]["structure"] and "not a randomised split" in a["spec"]["structure"]
        xp = a["spec"]["experiment"]; assert xp["factor"] == "hook" and xp["comparison"] == "single_factor:hook" and xp["causal_label"] == "observational comparison"
        assert xp["arms"] == len(crs) and xp["approved"] is False                      # the tap is the approval; nothing is approved yet
        said3 = " ".join(t3.said); assert "opening line is the only change" in said3 and "comparison, not proof of cause" in said3
        done = meta_ads.decide(a["id"], "approved", OWNER)
        assert done["status"] == "done", done.get("error")
        posts = [x for x in env["fake"].requests if x["method"] == "POST"]
        assert sum(1 for x in posts if x["path"].endswith("/advideos")) == r3["summary"]["adsets"]
        assert sum(1 for x in posts if x["path"].endswith("/adsets")) == r3["summary"]["adsets"]

def _fake_render(pid):
    p = VA.get("boss", pid); d = VA._pdir("boss", pid)
    clip = _mk(d / "tmp.mp4", 4)
    for v in p["variants"]:
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(clip), "-c", "copy", "-metadata", f"title={v['key']}", str(d / v["file"])], check=True)   # distinct bytes per cut
        VA.thumbnail(clip, d / v["thumb"], 0.5); v["status"] = "done"
    p["status"] = "done"; VA._save(p)

@needs_ffmpeg
def test_failed_video_upload_rolls_back(env):
    with tenancy.use(tenant()):
        m = _upload(env); t = T("cut this into ads", atts=[m]); r = AV.t_video_ads(t, "s", {}, OWNER); _fake_render(r["pkg"])
        t2 = T("Launch the A/B hook test"); r2 = AV.t_video_ads_launch(t2, "s", {}, OWNER)
        env["fake"].fail_next = [(r"POST .*advideos$", 400, {"error": {"message": "x", "code": 100, "fbtrace_id": "T"}}, None)]
        out = meta_ads.decide(r2["action"], "approved", OWNER)
        assert out["status"] == "failed" and out["error"]["fix"]
        assert meta_ads.campaigns() == []

@needs_ffmpeg
def test_short_or_broken_video_is_explained(env, monkeypatch):
    with tenancy.use(tenant()):
        m = _upload(env, secs=30)
        p = uploads.file_path("boss", m["id"]); _mk(p, 2)                 # swap in a 2s clip
        t = T("cut this into ads", atts=[m]); r = AV.t_video_ads(t, "s", {}, OWNER)
        assert r["status"] == "failed" and r["kind"] == "too_short" and "too short" in " ".join(t.said)
        assert t.cards("video_ads")[0]["pkg"]["status"] == "failed"

@needs_ffmpeg
def test_student_cannot_launch_but_can_cut(env):
    with tenancy.use(tenant()):
        m = _upload(env); t = T("cut this into ads", atts=[m])
        assert AV.t_video_ads(t, "s", {}, {**STUDENT, "username": "boss"})["status"] == "awaiting_confirm"
        assert AV.t_video_ads_launch(T("launch the A/B hook test"), "s", {}, STUDENT)["status"] == "not_allowed"

def test_no_video_attached(env):
    with tenancy.use(tenant()):
        t = T("cut this into ads"); assert AV.t_video_ads(t, "s", {}, OWNER)["status"] == "no_video"
        gif = [{"id": "g", "name": "DEMO_wrong_format.gif", "ext": "gif", "kind": "image"}]
        assert agent._attachment_plan(T("Cut this into ads", atts=gif))[0]["calls"][0]["tool"] == "video_ads"
        t = T("Cut this into ads", atts=gif); assert AV.t_video_ads(t, "s", {}, OWNER)["status"] == "wrong_format"
        assert "is a GIF, not a video" in t.said[0] and "MP4" in t.said[0]

@needs_ffmpeg
def test_tiktok_hook_test_from_chat_practice_and_signed_file_route(env, monkeypatch):
    from operator_ai import exec_hub as hub, oauth_connect
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    t0 = tenant()
    with tenancy.use(t0):
        hub.load_areas(); hub.set_practice("tiktok_ads", True, OWNER)   # real workspaces only simulate after the owner opts the area into practice
        m = _upload(env); r = AV.t_video_ads(T("cut this into ads", atts=[m]), "s", {}, OWNER); _fake_render(r["pkg"])
        plan = AP.fast_plan("Test the hooks on TikTok", 1, OWNER)[0]; assert plan["calls"][0]["tool"] == "video_ads_tiktok"
        assert AP.fast_plan("Launch the A/B hook test", 1, OWNER)[0]["calls"][0]["tool"] == "video_ads_launch"
        assert agent._executor_routed("Test the hooks on TikTok", 1, OWNER)
        t = T("Test the hooks on TikTok at £60/day"); out = AV.t_video_ads_tiktok(t, "s", {}, OWNER)
        assert out["status"] == "awaiting", (out, t.said)
        d = hub.decide(out["action"], "approved", OWNER, wait=True); assert d["status"] == "done" and len(d["result"]["adgroups"]) >= 2, d
        assert AV.t_video_ads_tiktok(T("test the hooks on tiktok"), "s", {}, STUDENT)["status"] == "not_allowed"
        monkeypatch.setattr(oauth_connect, "public_base", lambda r=None: "https://ops.demo.example")
        v = VA.get("boss", r["pkg"])["variants"][0]; url = VA.sign_link("boss", r["pkg"], v["file"])
    c = TestClient(app); path = url.split("ops.demo.example", 1)[1]
    res = c.get(path); assert res.status_code == 200 and res.headers["content-type"] == "video/mp4" and len(res.content) > 1000
    assert c.get(path.replace(v["file"], v["thumb"])).status_code == 404          # the link is for one file only
    assert c.get(path[:-len(v["file"]) - 3] + "00/" + v["file"]).status_code == 404 # tampered signature

@needs_ffmpeg
def test_tiktok_live_without_public_address_says_so_before_queueing(env, monkeypatch):
    from operator_ai import exec_hub as hub, oauth_connect
    with tenancy.use(tenant()):
        m = _upload(env); r = AV.t_video_ads(T("cut this into ads", atts=[m]), "s", {}, OWNER); _fake_render(r["pkg"])
        monkeypatch.setattr(hub, "mode", lambda aid: "live"); monkeypatch.setattr(oauth_connect, "public_base", lambda r=None: "")
        t = T("Test the hooks on TikTok"); out = AV.t_video_ads_tiktok(t, "s", {}, OWNER)
        assert out["status"] == "needs_fix" and "public https link" in t.said[-1]

@needs_ffmpeg
def test_pending_approval_wording_says_waiting_and_where_it_will_run(env):
    from operator_ai import exec_hub as hub
    with tenancy.use(tenant()):
        hub.load_areas(); hub.set_practice("tiktok_ads", True, OWNER)   # real workspaces only simulate after the owner opts in
        m = _upload(env); r = AV.t_video_ads(T("cut this into ads", atts=[m]), "s", {}, OWNER); _fake_render(r["pkg"])
        t = T("Test the hooks on TikTok"); out = AV.t_video_ads_tiktok(t, "s", {}, OWNER)
        assert out["status"] == "awaiting" and hub.mode("tiktok_ads") == "practice"
        said = t.said[-1]
        assert "waiting for your approval" in said and "once approved it runs on the PRACTICE simulator" in said, said
        assert "ran on" not in said                     # nothing has run before the tap
        d = hub.decide(out["action"], "approved", OWNER, wait=True); assert d["status"] == "done"

@needs_ffmpeg
def test_tiktok_live_without_landing_page_asks_for_it(env, monkeypatch):
    from operator_ai import exec_hub as hub, oauth_connect
    with tenancy.use(tenant()):
        m = _upload(env); r = AV.t_video_ads(T("cut this into ads", atts=[m]), "s", {}, OWNER); _fake_render(r["pkg"])
        monkeypatch.setattr(hub, "mode", lambda aid: "live"); monkeypatch.setattr(oauth_connect, "public_base", lambda r=None: "https://ops.demo.example")
        before = len(hub.recent("tiktok_ads", 50))
        t = T("Test the hooks on TikTok"); out = AV.t_video_ads_tiktok(t, "s", {}, OWNER)
        assert out["status"] == "needs_fix", out
        assert "Which page should the ads send people to" in t.said[-1] and "https://" in t.said[-1], t.said
        assert "example.com/your-landing-page" not in " ".join(t.said)   # live never uses the practice placeholder
        assert len(hub.recent("tiktok_ads", 50)) == before                # nothing queued
