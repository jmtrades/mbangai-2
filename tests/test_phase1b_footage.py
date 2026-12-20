"""Phase 1B: a member's OWN video turned into ads. Self-made, clearly labelled DEMO clips only (ffmpeg colour bars + tone, never a real
person); speech-to-text is faked; no network (link imports use injected fetchers; DNS is never resolved).

Covers: the cost is shown and nothing renders before Go ahead; 100+ credits need the confirm step; credits are held, then charged only for
ads that really rendered (a failed ad is refunded) and only the ads paid for render; every part of a finished ad is labelled yours / AI and
the member's own audio is never re-voiced; library b-roll is only ever the same member's own upload; packages and libraries are invisible to
another member and another workspace; link import (Drive / Dropbox normalising, private addresses refused at every redirect hop, 1 GB cap,
HTML pages refused, Vimeo without yt-dlp answers honestly); the filming script; limits; the per-ad price."""
import json, shutil, uuid, pytest
from pathlib import Path
from operator_ai import tenancy, db, credits, price_book, cost_confirm, uploads, video_ads as VA, footage_ads as FA, footage_import as FI, agent_video as AV
from tests.test_video_ads import _mk, words_for, needs_ffmpeg

PW = "correct-horse-battery-1"
OWNER = {"role": "client_owner", "username": "boss"}


class T:
    def __init__(self, text, tid=1, atts=None):
        self.user_text = self.raw_text = text; self.tid, self.events, self.said = tid, [], []; self.atts = atts or []
        self.att_kinds = [a["kind"] for a in self.atts]
    def step(self, sid, **kw): self.events.append({"t": "step", "id": sid, **kw})
    def emit(self, ev, save=True): self.events.append(ev); return {**ev, "at": 0}
    def say(self, text, pace=True): self.said.append(text)
    def cards(self, kind): return [e for e in self.events if e.get("t") == "card" and e.get("kind") == kind]


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.delenv("OPERATOR_BILLING_V2", raising=False)
    monkeypatch.setattr(VA, "STT", lambda mp3: {"text": "", "words": words_for()})
    started = []
    monkeypatch.setattr(VA, "start_render", lambda user, pid: started.append(pid))   # tests render synchronously with render_all
    from operator_ai import browse, workspace
    monkeypatch.setattr(browse, "check", lambda u: workspace.check_url(u, resolve=False))   # same refusals, no DNS lookups offline
    with db.use(db.DB): db.init()
    t = f"fb{uuid.uuid4().hex[:8]}"; tenancy.provision(t, "Footage Co (TEST)", "client", owner_username="boss", owner_password=PW)
    with tenancy.use(t):
        credits.set_plan("growth"); credits._wallet()
        yield {"tmp": tmp_path, "started": started, "tenant": t}


def _bal(): return float(credits.balance()["balance"])

def _upload(env, name="DEMO_test_clip.mp4", secs=30, user="boss"):
    src = _mk(env["tmp"] / f"src-{uuid.uuid4().hex[:6]}.mp4", secs); tmp = env["tmp"] / f"in-{uuid.uuid4().hex[:6]}.bin"; shutil.copy(src, tmp)
    return uploads.save_video(user, name, tmp)


# ------------------------------------------------------------------ cost first, nothing renders before Go ahead
@needs_ffmpeg
def test_cost_is_shown_and_nothing_renders_before_go_ahead(env):
    m = _upload(env); before = _bal()
    t = T("cut this into ads", atts=[m]); r = AV.t_video_ads(t, "s", {}, OWNER)
    assert r["status"] == "awaiting_confirm" and env["started"] == []                 # nothing started
    pkg = t.cards("video_ads")[0]["pkg"]; q = pkg["quote"]
    assert pkg["status"] == "awaiting_confirm" and q["charged"] and q["per_ad"] == 40 and q["credits"] == 40 * len(pkg["variants"]) == r["credits"]
    assert pkg["limits"]["max_bytes"] == 1024 ** 3 and pkg["limits"]["max_minutes"] == 15 and pkg["finish"]["end_card"]
    assert all(v["status"] == "queued" for v in pkg["variants"]) and _bal() == before    # nothing held or charged yet
    said = " ".join(t.said); assert "Go ahead" in said and f"{q['credits']:,.0f} credits" in said and "exactly as filmed" in said
    # launching before the go-ahead is refused with the reason
    t2 = T("Launch the A/B hook test"); assert AV.t_video_ads_launch(t2, "s", {}, {"role": "owner", "username": "boss"})["status"] == "not_ready" and "Go ahead" in t2.said[0]
    # Cancel: nothing edited, nothing charged
    out = FA.cancel("boss", r["pkg"]); assert out["status"] == "cancelled" and _bal() == before and env["started"] == []


# ------------------------------------------------------------------ confirm, hold, render, settle per ad; parts labelled; own voice kept
@needs_ffmpeg
def test_go_ahead_confirms_holds_and_charges_only_rendered_ads(env, monkeypatch):
    m = _upload(env); broll = _upload(env, name="DEMO_broll_hands.mp4", secs=8)
    from operator_ai import voice
    monkeypatch.setattr(voice, "tts", lambda *a, **k: pytest.fail("the member's voice must never be re-generated"))
    t = T("cut this into ads", atts=[m]); r = AV.t_video_ads(t, "s", {}, OWNER); pid = r["pkg"]
    lib = FA.library("boss", exclude=m["id"]); assert [x["id"] for x in lib["video"]] == [broll["id"]]
    keys = [v["key"] for v in VA.get("boss", pid)["variants"] if v["aspect"] == "9:16"][:3]; assert len(keys) == 3
    opts = {"intro": "frame", "end_card": True, "cta": "Book a free call", "music": "generated", "broll": "library", "broll_ids": [broll["id"], "someone-elses-id"]}
    before = _bal()
    with pytest.raises(cost_confirm.ConfirmCost) as e: FA.start("boss", pid, opts, keys)       # 3 x 40 = 120 credits: confirm first
    assert e.value.credits == 120 and _bal() == before and env["started"] == []
    tok = cost_confirm.set_header(120)
    try: p = FA.start("boss", pid, opts, keys)
    finally: cost_confirm.reset(tok)
    assert p["status"] == "rendering" and env["started"] == [pid] and len(p["holds"]) == 1 and p["holds"][0]["ads"] == keys
    assert p["finish"]["broll_ids"] == [broll["id"]]                                             # an id that isn't theirs is dropped
    assert {v["status"] for v in p["variants"] if v["key"] not in keys} == {"not_selected"}      # only the ads paid for will render
    real = FA.finish
    def finish(user, pkg, v, base, out):
        if v["key"] == keys[2]: raise RuntimeError("DEMO: forced render failure")
        return real(user, pkg, v, base, out)
    monkeypatch.setattr(FA, "finish", finish)
    out = VA.render_all("boss", pid)
    st = {v["key"]: v["status"] for v in out["variants"]}
    assert st[keys[0]] == st[keys[1]] == "done" and st[keys[2]] == "failed"
    # A correct refund alone cannot detect a worker that also encoded unapproved cuts.
    skipped = [v for v in out["variants"] if v["key"] not in keys]
    assert skipped and all(v["status"] == "not_selected" for v in skipped)
    assert all(VA.file("boss", pid, v["file"]) is None for v in skipped)
    assert VA.public(out)["total"] == len(keys)
    assert _bal() == before - 80 and out["holds"][0]["charged_ads"] == 2                         # the failed ad was refunded
    assert db.q("SELECT COUNT(*) n FROM credit_holds WHERE action='footage_ad' AND status='committed'", one=True)["n"] == 1
    v = next(x for x in out["variants"] if x["key"] == keys[0]); parts = v["parts"]; src = {x["source"] for x in parts}
    assert {"yours", "ai", "yours+ai"} <= src
    assert any(x["source"] == "yours" and x["what"].startswith("Your footage and your voice, exactly as filmed") for x in parts)
    assert any(x["source"] == "ai" and "End card" in x["what"] and "Book a free call" in x["what"] for x in parts)
    assert any(x["source"] == "yours" and "B-roll from your library" in x["what"] for x in parts)
    assert any(x["source"] == "ai" and "music" in x["what"].lower() for x in parts) and v["parts_summary"]
    i = VA.probe(VA.file("boss", pid, v["file"])); assert i["has_audio"] and abs(i["duration"] - v["final_duration"]) < 1.2
    assert v["final_duration"] > v["duration"] + FA.END_SECS - 0.5                              # intro + their cut + end card
    assert "generate" not in out.get("modalities_accessed", [])
    # the other ads can still be picked later (a new, separate confirm + hold)
    assert {x["key"] for x in FA._todo(out)} >= {keys[2]} and all(x["status"] in ("not_selected", "failed") for x in FA._todo(out))


def test_settle_refunds_everything_when_nothing_renders(env):
    hid = credits.reserve_action(FA.ACTION, 2, job_id="demo-none", detail="DEMO"); before = _bal()
    pkg = {"variants": [{"key": "a", "status": "failed"}, {"key": "b", "status": "failed"}], "holds": [{"id": hid, "ads": ["a", "b"]}]}
    FA.settle(pkg); assert pkg["holds"][0]["charged_ads"] == 0 and _bal() >= before
    assert db.q("SELECT status FROM credit_holds WHERE id=?", (hid,), one=True)["status"] != "committed"
    FA.settle(pkg); assert pkg["holds"][0]["settled"]                                            # idempotent


def test_out_of_credits_is_a_clear_402(env, monkeypatch):
    p = {"id": "va" + uuid.uuid4().hex[:10], "user": "boss", "tenant": env["tenant"], "status": "awaiting_confirm", "variants": [{"key": "h1-9x16-15", "status": "queued"}],
         "finish": {"logo": False, "end_card": True, "cta": None, "music": "none", "broll": "none", "intro": "none"}}
    monkeypatch.setattr(VA, "get", lambda user, pid: p if user == "boss" else None)
    credits.grant(-_bal(), why="test drain")
    # F-002: at 0 credits the single guard stops it first (the API answers 402 with the M-1 message and the paid-plan button)
    from operator_ai import usage
    with pytest.raises((FA.FootageError, usage.OutOfCredits)) as e: FA.start("boss", p["id"], {}, None)
    if isinstance(e.value, FA.FootageError): assert e.value.status == 402 and e.value.kind == "credits" and "Top up" in e.value.msg


# ------------------------------------------------------------------ isolation: own library only, other members / workspaces see nothing
def _fake_upload(user, name, ext="mp4", **meta):
    d = uploads._dir(user); fid = uuid.uuid4().hex[:18]
    (d / f"{fid}.{ext}").write_bytes(b"DEMO" * 100); (d / f"{fid}.json").write_text(json.dumps({"id": fid, "name": name, "ext": ext, **meta}))
    return fid

def test_library_and_packages_are_private_to_the_member_and_workspace(env, tmp_path):
    mine = _fake_upload("boss", "DEMO_broll.mp4"); song = _fake_upload("boss", "DEMO_track.mp3", ext="mp3")
    theirs = _fake_upload("eve", "DEMO_eve_broll.mp4")
    assert [x["id"] for x in FA.library("boss")["video"]] == [mine] and [x["id"] for x in FA.library("boss")["audio"]] == [song]
    assert [x["id"] for x in FA.library("eve")["video"]] == [theirs]
    p = VA.create("boss", {"id": "20261111abcdef0123", "name": "DEMO_clip.mp4"}, tmp_path / "DEMO_clip.mp4", thread_id=3)
    f = FA.clean_options("boss", p, {"broll": "library", "broll_ids": [theirs, mine], "music": "library", "music_id": theirs})
    assert f["broll_ids"] == [mine] and f["music_id"] == song                                    # eve's files can never be picked
    assert VA.get("eve", p["id"]) is None
    with pytest.raises(FA.FootageError) as e: FA.start("eve", p["id"], {}, None)
    assert e.value.status == 404
    with pytest.raises(FA.FootageError): FA.cancel("eve", p["id"])
    other = f"fb{uuid.uuid4().hex[:8]}"; tenancy.provision(other, "Other Co (TEST)", "client", owner_username="boss", owner_password=PW)
    with tenancy.use(other):   # another workspace, same username: nothing from the first workspace
        assert VA.get("boss", p["id"]) is None and FA.library("boss") == {"video": [], "audio": []}


# ------------------------------------------------------------------ link import
def test_link_kinds_and_direct_urls():
    assert FI.kind("https://drive.google.com/file/d/1AbCdEfGhIjKlMnOp/view?usp=sharing") == "drive"
    assert FI.direct_url("https://drive.google.com/file/d/1AbCdEfGhIjKlMnOp/view") == "https://drive.google.com/uc?export=download&id=1AbCdEfGhIjKlMnOp"
    assert FI.direct_url("https://www.dropbox.com/s/abc123/DEMO.mp4?dl=0").endswith("DEMO.mp4?dl=1")
    assert FI.kind("https://vimeo.com/123456789") == "vimeo" and FI.kind("https://www.loom.com/share/0123456789abcdef0123") == "loom"
    assert FI.kind("https://cdn.example.com/DEMO.mov") == "direct" and FI.kind("https://example.com/page") is None
    assert FI.find_link("cut this into ads https://www.dropbox.com/s/abc123/DEMO.mp4?dl=0.") == "https://www.dropbox.com/s/abc123/DEMO.mp4?dl=0"

def test_private_addresses_refused_including_redirect_hops(env, monkeypatch):
    for bad in ("http://127.0.0.1/DEMO.mp4", "http://169.254.169.254/latest/DEMO.mp4", "http://10.0.0.5/DEMO.mp4", "http://localhost/DEMO.mp4"):
        with pytest.raises(FI.ImportError_): FI.fetch("boss", bad)
    import requests
    calls = []
    class R:
        status_code = 302; headers = {"location": "http://127.0.0.1/secret.mp4"}
        def close(self): pass
    monkeypatch.setattr(requests, "get", lambda url, **k: (calls.append(url), R())[1])
    with pytest.raises(FI.ImportError_) as e: FI.fetch("boss", "https://cdn.example.com/DEMO.mp4")
    assert "public links" in e.value.msg and calls == ["https://cdn.example.com/DEMO.mp4"]       # the internal hop was never requested

def test_html_pages_size_cap_and_vimeo_without_ytdlp(env, monkeypatch):
    monkeypatch.setattr(FI, "FETCH", lambda url: (url, iter([b"<html>"]), "text/html", "x.html"))
    with pytest.raises(FI.ImportError_) as e: FI.fetch("boss", "https://www.dropbox.com/s/abc123/DEMO.mp4?dl=0")
    assert "isn't a video" in e.value.msg
    monkeypatch.setattr(VA, "MAX_BYTES", 1000)
    monkeypatch.setattr(FI, "FETCH", lambda url: (url, iter([b"0" * 600, b"0" * 600]), "video/mp4", "DEMO.mp4"))
    with pytest.raises(FI.ImportError_) as e: FI.fetch("boss", "https://cdn.example.com/DEMO.mp4")
    assert e.value.status == 413 and not list(uploads._dir("boss").glob(".import-*"))           # the partial file is removed
    monkeypatch.setattr(FI, "ytdlp", lambda: None)
    with pytest.raises(FI.ImportError_) as e: FI.fetch("boss", "https://vimeo.com/123456789")
    assert e.value.status == 501 and "upload the file" in e.value.msg

def test_link_lands_in_the_members_own_uploads(env, monkeypatch):
    seen = {}
    def save(user, name, tmp): seen.update(user=user, name=name, dir=Path(tmp).parent); return {"id": "x" * 18, "name": name, "kind": "recording", "video": True}
    monkeypatch.setattr(uploads, "save_video", save)
    monkeypatch.setattr(FI, "FETCH", lambda url: (url, iter([b"DEMO" * 50]), "video/mp4", "DEMO_from_dropbox.mp4"))
    rec = FI.fetch("boss", "https://www.dropbox.com/s/abc123/DEMO.mp4?dl=0")
    assert rec["source"] == "dropbox" and seen["user"] == "boss" and seen["dir"] == uploads._dir("boss") and seen["name"] == "DEMO_from_dropbox.mp4"

@needs_ffmpeg
def test_chat_link_then_cut_goes_to_the_confirm_step(env, monkeypatch):
    m = _upload(env)
    monkeypatch.setattr(FI, "fetch", lambda user, url, name=None: {**m, "source": "dropbox"})
    assert AV.fast("cut this into ads https://www.dropbox.com/s/abc123/DEMO.mp4?dl=0", 1, OWNER)[0]["calls"][0]["tool"] == "video_ads"
    t = T("cut this into ads https://www.dropbox.com/s/abc123/DEMO.mp4?dl=0"); r = AV.t_video_ads(t, "s", {}, OWNER)
    assert r["status"] == "awaiting_confirm" and env["started"] == []

def test_chat_link_failure_is_explained(env, monkeypatch):
    monkeypatch.setattr(FI, "ytdlp", lambda: None)
    t = T("cut this into ads https://vimeo.com/123456789"); r = AV.t_video_ads(t, "s", {}, OWNER)
    assert r["status"] == "link_failed" and "upload the file" in t.said[0]


# ------------------------------------------------------------------ script help, limits, price
def test_filming_script_routes_and_has_shots_and_tips(env):
    for q in ("what should I film for my ads?", "give me a script to record on camera", "make me a shot list"):
        assert AV.fast(q, 1, OWNER)[0]["calls"][0]["tool"] == "video_script", q
    assert AV.fast("write me a VSL script", 1, OWNER) is None or AV.fast("write me a VSL script", 1, OWNER)[0]["calls"][0]["tool"] != "video_script"
    for a in FA.ANGLES:
        s = FA.filming_script({"avatar": "busy coaches", "offer": "DEMO Programme"}, a)
        assert s["angle"] == a and len(s["script"]) >= 4 and len(s["shots"]) == 4 and len(s["tips"]) >= 5 and "own words" in s["note"]
    t = T("give me a script for a story angle to film"); r = AV.t_video_script(t, "s", {}, OWNER)
    assert r["angle"] == "story" and t.cards("filming_script")[0]["script"]["angle"] == "story" and "cut this into ads" in t.said[0]

def test_limits_and_per_ad_price():
    assert FA.LIMITS["max_bytes"] == 1024 ** 3 and FA.LIMITS["max_minutes"] == 15 and "mp4" in FA.LIMITS["formats"]
    assert price_book.action_credits("footage_ad", 3) == 120 and not price_book.floor_check()["below"]
    assert price_book.floor_check()["ratios"]["footage_ad"] >= price_book.FLOOR_MULTIPLE
    old = {**price_book.current()}; old["actions"] = {k: v for k, v in old["actions"].items() if k != "footage_ad"}
    with pytest.raises(KeyError): price_book.action_credits("footage_ad", 1, old)                # an explicit book is taken as-is
