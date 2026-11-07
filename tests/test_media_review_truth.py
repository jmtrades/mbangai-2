"""Package 22, media review truth: a review record may only claim the modalities it really accessed (probe / transcript / visual / edit /
generate), each with time or line evidence; corrupt, missing or unreadable media is BLOCKED with a reason; a rendered cut is DONE only when
the file exists on disk and opens; captions come from the input word timings; member footage and consent stay inside the tenant; paid
generation is quoted and gated, never auto-called. Offline: fakes only, DEMO clips only. Tests that need ffmpeg skip with that reason."""
import json, uuid, pytest
from pathlib import Path
from operator_ai import video_ads as VA, creative_gate as G, media_video as MV, media_providers as MP, creative_cut as CC
from tests.test_video_ads import _mk, words_for, needs_ffmpeg, CAPS

# ------------------------------------------------------------------ review(): honest modality record
def test_text_document_review_discloses_it_only_read_text(tmp_path):
    f = tmp_path / "DEMO_offer.pdf"; f.write_bytes(b"%PDF-1.4 DEMO " * 100)
    r = VA.review(f, "DEMO_offer.pdf")                                     # no text extracted: nothing to review yet, and it says so
    assert r["kind"] == "document" and r["status"] == "BLOCKED" and r["modalities_accessed"] == [] and "not opened" in " ".join(r["limits"]).lower()
    r2 = VA.review(f, "DEMO_offer.pdf", text="Line one\nLine two\nLine three")
    assert r2["status"] == "DONE" and r2["modalities_accessed"] == ["transcript"] and r2["evidence"][0]["lines"] == 3
    assert any("layout, images, charts" in l for l in r2["limits"])
    r3 = VA.review(tmp_path / "notes.txt", "notes.txt", text="hello"); assert r3["status"] == "DONE" and any("plain text" in l for l in r3["limits"])

def test_unknown_format_and_missing_video_are_blocked_with_reasons(tmp_path):
    r = VA.review(tmp_path / "x.zip", "x.zip"); assert r["status"] == "BLOCKED" and r["kind"] == "other" and "isn't a format" in r["reason"]
    r = VA.review(tmp_path / "gone.mp4", "gone.mp4")                     # expired/missing is reported as such, with or without ffmpeg
    assert r["status"] == "BLOCKED" and r["error_kind"] == "missing" and r["modalities_accessed"] == [] and "could not be opened" in " ".join(r["limits"])

@needs_ffmpeg
def test_corrupt_video_is_blocked_and_real_video_review_never_claims_to_have_watched(tmp_path):
    bad = tmp_path / "DEMO_corrupt.mp4"; bad.write_bytes(b"\xff\xd8 not really a video " * 300)
    r = VA.review(bad); assert r["status"] == "BLOCKED" and r["error_kind"] == "format" and r["modalities_accessed"] == [] and r["evidence"] == []
    clip = _mk(tmp_path / "DEMO_clip.mp4", 12)
    r = VA.review(clip)                                                     # probe only
    assert r["status"] == "DONE" and r["modalities_accessed"] == ["probe"] and 11 < r["evidence"][0]["duration"] < 13
    assert any("No transcript" in l for l in r["limits"]) and any("picture was not watched" in l for l in r["limits"])
    w = words_for()
    r = VA.review(clip, words=w)                                            # transcript-only review: line + time evidence, still no "visual"
    assert r["modalities_accessed"] == ["probe", "transcript"] and "visual" not in r["modalities_accessed"] and "generate" not in r["modalities_accessed"]
    lines = r["evidence"][1]["lines"]; assert lines and all(len(l["t"]) == 2 and l["t"][0] <= l["t"][1] and l["text"] for l in lines)
    assert any("picture was not watched" in l for l in r["limits"])

# ------------------------------------------------------------------ rendered artifacts: exist on disk and open before DONE
def _tenant():
    from operator_ai import tenancy
    t = f"mr{uuid.uuid4().hex[:8]}"; tenancy.provision(t, "Media Co", "client", owner_username="boss", owner_password="correct-horse-battery-1"); return t

@needs_ffmpeg
def test_render_that_does_not_open_is_failed_not_done(tmp_path, monkeypatch):
    from operator_ai import tenancy
    monkeypatch.setattr(VA, "STT", lambda mp3: {"text": "", "words": words_for()})
    with tenancy.use(_tenant()):
        p = VA.analyse(VA.create("boss", {"id": "20261031abcdef0123", "name": "DEMO_clip.mp4"}, _mk(tmp_path / "DEMO_clip.mp4", 30), thread_id=1))
        key = p["variants"][0]["key"]
        real_render = VA.render
        def bad_render(src, info, plan, aspect, out, **kw):                 # a render that "finishes" but writes junk: must not count as done
            Path(out).write_bytes(b"\x00" * 4000); return out
        monkeypatch.setattr(VA, "render", bad_render)
        monkeypatch.setattr(VA, "thumbnail", lambda mp4, out, at=0.6: Path(out).write_bytes(b"\xff\xd8\xff" + b"\x00" * 3000))
        out = VA.render_all("boss", p["id"], only={key})
        v = next(x for x in out["variants"] if x["key"] == key)
        assert v["status"] == "failed" and "verified" not in v and VA.public(out)["done"] == 0 and "edit" not in out["modalities_accessed"]
        monkeypatch.setattr(VA, "render", real_render); monkeypatch.setattr(VA, "thumbnail", lambda mp4, out, at=0.6: Path(out).write_bytes(b""))
        v["status"] = "queued"; VA._save(out)
        out = VA.render_all("boss", p["id"], only={key}); v = next(x for x in out["variants"] if x["key"] == key)
        assert v["status"] == "failed"                                      # a real cut with a missing thumbnail is still not done
        with pytest.raises(VA.VideoError) as e: VA.verify_artifact(VA._pdir("boss", p["id"]) / v["file"], None, planned_duration=v["duration"] + 10)
        assert e.value.kind == "verify"                                     # a cut whose length doesn't match its plan is not done either

# ------------------------------------------------------------------ paid generation: quoted, gated, never auto-called
def test_xai_video_generation_is_off_by_default_quoted_and_never_called(monkeypatch, tmp_path):
    called = []
    monkeypatch.setattr(MV.urllib.request, "urlopen", lambda *a, **k: called.append(a) or (_ for _ in ()).throw(AssertionError("network")))
    q = MV.quote(6, "9:16", member="t1")
    assert q["on"] is False and q["outgoing"] and q["paid"] and q["requires_approval"] and q["usd"] == round(6 * MV.PRICE[(MV.DEFAULT_MODEL, MV.DEFAULT_RES)], 4)
    assert "switched off" in q["note"] and q["room"] is False
    with pytest.raises(MV.VideoOff): MV.generate("a calm desk", tmp_path / "x.mp4", seconds=6, member="t1")
    with pytest.raises(MP.BlockedProvider): MP.guard_url("https://api.x.ai/v1/videos/generations")     # the endpoint stays refused while the flag is off
    with pytest.raises(MP.BlockedProvider): MP.generate("video", "a calm desk", provider="runway")
    assert called == [] and not (Path(MV._ledger())).exists() or MV.usage()["n"] == 0

def test_higgsfield_cut_quotes_cost_and_plan_never_starts_a_job(monkeypatch):
    from tests.test_creative_cut import fake_chat
    started = []
    from operator_ai import creative_jobs
    monkeypatch.setattr(creative_jobs, "start", lambda *a, **k: started.append(1) or {"id": "x", "status": "queued"})
    p = CC.plan("make me a video ad", "", chat=fake_chat); cut = CC.new_cut(p, "owner1")
    assert started == [] and cut["status"] == "planned" and cut["estimate"]["jobs"] == len(p["shots"]) and cut["estimate"]["outgoing"]
    assert "generate" not in (cut.get("modalities_accessed") or [])

# ------------------------------------------------------------------ the quality gate cannot approve what it cannot verify
def test_gate_without_ffprobe_blocks_instead_of_approving(tmp_path, monkeypatch):
    f = tmp_path / "DEMO.mp4"; f.write_bytes(b"\x00" * 300_000)
    monkeypatch.setattr(G.shutil, "which", lambda name, *a, **k: None)
    r = G.check(f, "video", "9:16", "completed")
    assert not r["ok"] and any("ffmpeg: unavailable" in x for x in r["reasons"]) and r["stats"]["ffmpeg"] == "unavailable"

@needs_ffmpeg
def test_gate_rejects_corrupt_video_honestly(tmp_path):
    f = tmp_path / "DEMO_bad.mp4"; f.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 300_000)
    r = G.check(f, "video", "9:16", "completed"); assert not r["ok"] and any("corrupt" in x or "no video stream" in x for x in r["reasons"])

# ------------------------------------------------------------------ tenant isolation of footage, consent and cuts
def test_footage_and_consent_do_not_cross_tenants(tmp_path):
    from operator_ai import tenancy
    t1, t2 = _tenant(), _tenant()
    with tenancy.use(t1):
        p = VA.create("boss", {"id": "20261031abcdef0123", "name": "DEMO_clip.mp4"}, tmp_path / "DEMO_clip.mp4", thread_id=3)
        assert p["rights"]["tenant"] == t1 and p["rights"]["scope"] == "ads for this workspace only"
        assert VA.get("boss", p["id"]) and VA.sign_link("boss", p["id"], "h1-9x16-30.mp4") is None      # no public address, no rendered file: no link
    with tenancy.use(t2):
        assert VA.get("boss", p["id"]) is None and VA.latest("boss") is None and VA.revoke_rights("boss", p["id"]) is None
        cut = CC.new_cut({"shots": [{"n": 1, "secs": 4, "prompt": "x" * 40, "caption": "a"}], "hook": "h", "aspect": "9:16", "duration": 4}, "boss")
    with tenancy.use(t1):
        assert CC.get(cut["id"]) is None                                    # a cut planned in tenant 2 is invisible from tenant 1
