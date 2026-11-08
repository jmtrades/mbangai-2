"""Ad video cut plans: 10-15 s multi-shot plan with hook overlay, captions, VO and 3 variations; render+stitch with a MOCKED Higgsfield (no spend)."""
import shutil, subprocess, pytest
from pathlib import Path
from operator_ai import creative_cut as CC
from operator_ai import creatives as C
from tests.test_video_ads import needs_ffmpeg

def fake_chat(*a, **k):
    return ({"hook": "Stop guessing your week", "angle": "Clarity", "cta": "See how it works",
             "shots": [{"secs": 6, "prompt": "Slow push-in across a messy desk with sticky notes and a glowing laptop, cool light", "caption": "Too many tabs, no plan"},
                       {"secs": 6, "prompt": "Lateral move across a tidy desk with one notebook open to a three step plan, warm light", "caption": "One plan. Three steps."},
                       {"secs": 6, "prompt": "Wide pull-back of a calm studio at golden hour, laptop showing an abstract rising line", "caption": "Guaranteed results in 30 days"}],
             "vo_script": " ".join(["Stop guessing your week and follow one clear plan."] * 8),
             "variations": [{"angle": "Time", "hook": "Your week has no gaps?", "vo_script": "Short one."}, {"angle": "Focus", "hook": "Doing it all, moving nothing?", "vo_script": "x"},
                            {"angle": "System", "hook": "Three steps. That's it.", "vo_script": "y"}]}, {})

def test_plan_is_10_to_15_seconds_safe_and_has_variations():
    p = CC.plan("make me a video ad", "", chat=fake_chat)
    assert 10 <= p["duration"] <= 15 and len(p["shots"]) == 3 and p["hook"] and len(p["variations"]) == 3
    assert p["vo_words"] <= int(p["duration"] * CC.WPS) + 1
    assert not any("guarantee" in s["caption"].lower() for s in p["shots"])
    fb = CC.plan("make me a video ad", "", offer="Focus Club", niche="coaches", chat=lambda *a, **k: (None, None))
    assert 10 <= fb["duration"] <= 15 and fb["ai"] is False and len(fb["variations"]) == 3

def _clip(path, colour):
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"color=c={colour}:s=360x640:d=2", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)], check=True)

@needs_ffmpeg
def test_render_stitches_mocked_shots_with_hook_captions_and_voice(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "FILES", tmp_path)
    p = CC.plan("video ad", "", chat=fake_chat); cut = CC.new_cut(p, "owner1")
    started = []
    def start(kind, aspect, prompt, user="-"):
        jid = f"j{len(started)}"; _clip(tmp_path / f"{jid}.mp4", ["red", "green", "blue"][len(started)]); started.append(prompt)
        return {"id": jid, "status": "queued", "file": f"{jid}.mp4"}
    def tts(text):
        a = tmp_path / "vo.mp3"; subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=f=440:d=4", str(a)], check=True); return a.read_bytes(), "audio/mpeg"
    out = CC.render(cut["id"], "owner1", start=start, wait=lambda j: {**j, "status": "done"}, tts=tts)
    assert out["status"] == "done" and out["voice"] and len(started) == 3
    assert abs(out["duration"] - p["duration"]) < 0.6
    assert (tmp_path / out["file"]).stat().st_size > 10000
    assert out["text_burned"] is True and out["limits"] == [] and out["modalities_accessed"] == ["generate", "edit", "probe"]   # generation happened here (mocked), and says so
    assert out["estimate"]["jobs"] == 3 and out["estimate"]["outgoing"] and out["estimate"]["paid"]

@needs_ffmpeg
def test_no_credits_stops_after_the_first_shot(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "FILES", tmp_path)
    cut = CC.new_cut(CC.plan("video ad", "", chat=fake_chat), "owner1"); n = []
    def start(*a, **k): n.append(1); return {"id": "x", "status": "no_credits", "message": "Higgsfield is out of credits."}
    out = CC.render(cut["id"], "owner1", start=start, wait=lambda j: j, tts=lambda t: (b"", "audio/mpeg"))
    assert out["status"] == "no_credits" and len(n) == 1
    with pytest.raises(PermissionError): CC.render(cut["id"], "someone-else", start=start)

def test_planning_spends_nothing_and_states_the_cost_before_render():
    p = CC.plan("video ad", "", chat=fake_chat); cut = CC.new_cut(p, "owner1")
    est = cut["estimate"]
    assert est["provider"] == "higgsfield" and est["jobs"] == 3 and est["seconds"] == p["duration"] and est["outgoing"] and est["paid"] and "Render" in est["requires"]
    per = C.HIGGSFIELD_QUALITY["video"]["credits"]   # the locked per-job price is configured, so the estimate must state it and the total
    assert per and est["credits_per_job"] == per and est["credits_total"] == round(per * 3, 2)
    assert CC.cost_estimate({"shots": []})["credits_total"] == 0 and CC.cost_estimate({"shots": []})["jobs"] == 0
    try:   # unknown price stays None, never 0
        C.HIGGSFIELD_QUALITY["video"].pop("credits")
        assert CC.cost_estimate(p)["credits_per_job"] is None and CC.cost_estimate(p)["credits_total"] is None
    finally: C.HIGGSFIELD_QUALITY["video"]["credits"] = per
    assert CC.public(cut)["estimate"] == est and cut["status"] == "planned" and cut["jobs"] == []            # nothing started

def test_without_ffmpeg_render_is_blocked_before_any_paid_job(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "FILES", tmp_path)
    cut = CC.new_cut(CC.plan("video ad", "", chat=fake_chat), "owner1"); n = []
    monkeypatch.setattr(CC.shutil, "which", lambda name, *a, **k: None)
    out = CC.render(cut["id"], "owner1", start=lambda *a, **k: n.append(1) or {"id": "x", "status": "queued"}, wait=lambda j: j, tts=lambda t: (b"", "audio/mpeg"))
    assert out["status"] == "blocked" and "ffmpeg: unavailable" in out["message"] and out["capabilities"]["ffmpeg"] == "unavailable" and n == []
    with pytest.raises(RuntimeError, match="ffmpeg: unavailable"): CC.stitch([], {"shots": [], "aspect": "9:16"}, tmp_path / "x.mp4")
