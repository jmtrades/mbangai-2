"""Multi-style Video Ads: presets, character continuity, fast-cut boards, ffmpeg finish, and zero provider leaks."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from operator_ai import ad_finish as AF
from operator_ai import ad_styles as AS
from operator_ai import creative_jobs as CJ
from operator_ai import media_providers as M
from operator_ai import video_long as VL

BANNED = ("Higgsfield", "Kling", "Claude", "GPT", "Grok", "Anthropic", "OpenAI", "xAI")
PRESETS = (
    "3d_animated_story",
    "ugc_presenter",
    "hybrid_story_to_lifestyle",
    "cinematic_product_demo",
    "podcast_interview",
    "fast_cut_montage",
    "custom",
)
ROOT = Path(__file__).resolve().parents[1]
needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="ffmpeg required")


def _clip(path, color, seconds=2, size="320x568"):
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"color=c={color}:s={size}:d={seconds}",
         "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", "-shortest",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(path)],
        check=True, timeout=30,
    )
    return path


def test_all_style_presets_and_custom_resolve():
    ids = [row["id"] for row in AS.catalog()]
    assert ids == list(PRESETS)
    for sid in PRESETS:
        assert AS.resolve(sid) == sid
        board = AS.storyboard(sid, "Book more strategy calls for coaches", 51, "9:16",
                              custom="claymation kitchen" if sid == "custom" else None)
        assert board["style"] == sid
        assert board["seconds"] == 51
        assert board["aspect"] == "9:16"
        assert sum(s["seconds"] for s in board["scenes"]) == 51
        assert board["clips"]
        assert all(5 <= c["seconds"] <= 15 for c in board["clips"])
        blob = json.dumps(AS.public_board(board)) + json.dumps(AS.catalog())
        for word in BANNED:
            assert word.lower() not in blob.lower()
    custom = AS.storyboard("custom", "A clay figure finds a calmer morning", 15, "1:1", custom="handmade clay kitchen")
    assert custom["custom"] == "handmade clay kitchen"
    assert AS.infer("make a 3D animated story ad") == "3d_animated_story"
    assert AS.infer("hybrid story to lifestyle montage") == "hybrid_story_to_lifestyle"
    assert AS.resolve(None, None, "plain product film") is None


def test_aspects_and_lengths_clamp():
    assert AS.clamp_aspect("9:16") == "9:16"
    assert AS.clamp_aspect("16:9") == "16:9"
    assert AS.clamp_aspect("1:1") == "1:1"
    assert AS.clamp_aspect("4:5") == "9:16"
    assert AS.clamp_seconds(15) == 15
    assert AS.clamp_seconds(180) == 180
    assert AS.clamp_seconds(9) == 15
    assert AS.clamp_seconds(400) == 300
    board = AS.storyboard("fast_cut_montage", "Show the offer", 180, "16:9")
    assert board["seconds"] == 180 and board["aspect"] == "16:9"
    assert board["captions"] is False or board["aspect"] != "9:16"
    vertical = AS.storyboard("fast_cut_montage", "Show the offer", 15, "9:16")
    assert vertical["captions"] is True


def test_narrative_storyboard_has_hook_to_cta_arc_and_dialogue():
    board = AS.storyboard("3d_animated_story", "A coach rebuilds a quiet calendar", 51, "9:16")
    roles = [s["role"] for s in board["scenes"]]
    assert roles[0] == "hook" and roles[-1] == "cta"
    assert "problem" in roles and "discovery" in roles and "transformation" in roles
    assert board["character"] is True
    assert any(s.get("line") for s in board["scenes"])
    hybrid = AS.storyboard("hybrid_story_to_lifestyle", "From stuck to booked", 60, "9:16")
    assert any(s.get("live_action") for s in hybrid["scenes"])
    podcast = AS.storyboard("podcast_interview", "Two founders talk through the offer", 30, "9:16")
    speakers = {s["speaker"] for s in podcast["scenes"] if s.get("speaker")}
    assert speakers == {"A", "B"}


def test_fast_cut_beats_stay_in_range():
    board = AS.storyboard("fast_cut_montage", "Kinetic product beats", 15, "9:16")
    assert board["fast_cut"] is True
    assert board["beats"]
    assert all(1.5 <= b["seconds"] <= 5.0 or abs(b["seconds"] - board["scenes"][-1]["seconds"]) < 0.01 for b in board["beats"])
    planned = VL.fast_cut_beats(15, beat=2.0)
    assert abs(sum(planned) - 15) < 0.05
    assert all(1.5 <= x <= 5.0 for x in planned)


def test_character_reference_routes_to_image_to_video():
    path, body = M.body_for("video", {
        "mode": "std", "duration": 5, "aspect_ratio": "9:16", "sound": "on",
        "image_url": "https://cdn.example.com/character.jpg",
    }, "The same protagonist turns toward camera")
    assert path.endswith("/image-to-video")
    assert body["image_url"].startswith("https://")
    prompt = AS.character_prompt("coaching offer", "3d_animated_story")
    assert "protagonist" in prompt.lower()
    for word in BANNED:
        assert word.lower() not in prompt.lower()


def test_styled_job_keeps_member_fields_and_hides_provider_names(monkeypatch, tmp_path):
    monkeypatch.setattr(CJ.C, "ROOT", tmp_path)
    monkeypatch.setattr(CJ.C, "FILES", tmp_path / "files")
    store = {}
    monkeypatch.setattr(CJ, "_load", lambda: store)
    monkeypatch.setattr(CJ, "_save", lambda d: store.update(d))
    monkeypatch.setattr(CJ, "_view", lambda: store)
    monkeypatch.setattr(CJ, "run", lambda jid: None)
    monkeypatch.setattr(CJ, "_tenant_id", lambda: None)
    monkeypatch.setattr(CJ.M, "configured", lambda: True)
    job = CJ.start("video", "9:16", "A coach rebuilds a quiet calendar", user="boss",
                   style="3d_animated_story", seconds=51, captions=True, hook="Stop scrolling",
                   cta="GET STARTED BELOW")
    raw = store[job["id"]]
    assert raw["ad_style"] == "3d_animated_story"
    assert raw["seconds"] == 51
    assert raw["storyboard"]["character"] is True
    public = CJ.public(raw)
    assert public["style_label"] == "3D animated story"
    assert "storyboard" not in public
    assert "reference_image" not in public
    blob = json.dumps({k: public.get(k) for k in ("style_label", "ad_style", "hook", "cta", "message", "stage")})
    for word in BANNED:
        assert word.lower() not in blob.lower()


def test_character_anchor_passes_reference_into_scene_jobs(monkeypatch, tmp_path):
    seen = []

    def fake_retries(gen, kind, aspect, profile=None, base_extra=None, max_retries=0, mins_extra=None):
        live = CJ._load()[job_id]
        seen.append({"brief": live.get("brief"), "reference_image": live.get("reference_image"),
                     "duration": (base_extra or {}).get("duration")})
        clip = tmp_path / f"clip{len(seen)}.mp4"
        clip.write_bytes(b"fake")
        return {"ok": True, "attempts": [], "path": str(clip)}

    store = {}
    job_id = "ad-style-1"
    board = AS.storyboard("3d_animated_story", "A coach rebuilds a quiet calendar", 15, "9:16")
    store[job_id] = {"id": job_id, "brief": "A coach rebuilds a quiet calendar", "ad_style": "3d_animated_story",
                     "storyboard": board, "aspect": "9:16", "seconds": 15, "captions": False, "music": False,
                     "hook": "Stop scrolling", "cta": "GET STARTED BELOW"}
    monkeypatch.setattr(CJ, "_load", lambda: store)
    monkeypatch.setattr(CJ, "_set", lambda jid, **kw: store[jid].update(kw) or store[jid])
    monkeypatch.setattr(CJ, "_anchor_character", lambda job: "https://cdn.example.com/hero.jpg")
    monkeypatch.setattr(CJ.C, "FILES", tmp_path)
    monkeypatch.setattr(VL, "stitch", lambda clips, dest: Path(dest).write_bytes(b"joined" * 200) or Path(dest))
    monkeypatch.setattr(VL, "assemble_fast_cut", lambda src, dest, seconds, beat=2.0: Path(dest).write_bytes(b"cut" * 400) or Path(dest))
    monkeypatch.setattr(VL, "trim_clip", lambda src, dest, seconds: Path(dest).write_bytes(Path(src).read_bytes()) or Path(dest))
    from operator_ai import ad_finish
    monkeypatch.setattr(ad_finish, "finish", lambda src, dest, **kw: Path(dest).write_bytes(Path(src).read_bytes()) or Path(dest))
    out = CJ._run_styled(store[job_id], None, fake_retries, "video", "9:16", "1080p", {}, 0)
    assert out["ok"] is True
    assert seen
    assert all(row["reference_image"] == "https://cdn.example.com/hero.jpg" for row in seen)
    assert all(row["duration"] >= 5 for row in seen)


@needs_ffmpeg
def test_ffmpeg_finish_burns_captions_and_survives_missing_audio(tmp_path):
    src = _clip(tmp_path / "src.mp4", "navy", seconds=3)
    dest = tmp_path / "finished.mp4"
    AF.finish(src, dest, aspect="9:16", script="Stop scrolling. Get started below.",
              hook="Stop scrolling", cta="GET STARTED BELOW", captions=True, music=True, sfx=True)
    assert dest.is_file() and dest.stat().st_size > 1000
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(dest)],
        check=True, capture_output=True, text=True, timeout=20,
    )
    assert float(probe.stdout.strip()) >= 2.5
    silent = tmp_path / "silent.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=black:s=320x568:d=2",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", str(silent)],
        check=True, timeout=30,
    )
    out = tmp_path / "silent_finished.mp4"
    AF.finish(silent, out, aspect="9:16", script="A quiet open.", captions=True, music=False, sfx=False)
    assert out.is_file() and out.stat().st_size > 1000


@needs_ffmpeg
def test_fast_cut_assembly_joins_short_beats(tmp_path):
    src = _clip(tmp_path / "long.mp4", "teal", seconds=6, size="320x568")
    dest = VL.assemble_fast_cut(src, tmp_path / "fast.mp4", 6, beat=2.0)
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(dest)],
        check=True, capture_output=True, text=True, timeout=20,
    )
    assert float(probe.stdout.strip()) >= 5.0


def test_member_facing_style_ui_has_no_provider_names():
    files = [
        ROOT / "web/src/components/YourAds.tsx",
        ROOT / "web/src/components/FilmStudio.tsx",
        ROOT / "web/src/views/Agent.tsx",
        ROOT / "operator_ai/ad_styles.py",
        ROOT / "operator_ai/ad_finish.py",
        ROOT / "operator_ai/studio_video.py",
    ]
    text = "\n".join(p.read_text(encoding="utf-8") for p in files)
    # Agent.tsx may mention owner-only provenance in a gated block; member style copy must stay clean.
    member = "\n".join([
        (ROOT / "web/src/components/YourAds.tsx").read_text(encoding="utf-8"),
        (ROOT / "web/src/components/FilmStudio.tsx").read_text(encoding="utf-8"),
        json.dumps(AS.catalog()),
        json.dumps(AS.public_board(AS.storyboard("3d_animated_story", "A coach rebuilds a quiet calendar", 51, "9:16"))),
    ])
    for word in BANNED:
        assert word.lower() not in member.lower()
    assert "3D animated story" in text
    assert "GET STARTED BELOW" in (ROOT / "web/src/components/YourAds.tsx").read_text(encoding="utf-8")
    agent = (ROOT / "web/src/views/Agent.tsx").read_text(encoding="utf-8")
    assert "owner-provenance" not in agent
    assert "provenance.provider" not in agent
    assert "Higgsfield" not in agent and "Kling" not in agent


@pytest.mark.parametrize("status", ["queued", "generating", "checking", "done", "failed"])
def test_ad_cards_never_name_a_provider_in_any_state(status):
    job = {
        "id": "ad-leak-1", "kind": "video", "aspect": "9:16", "status": status,
        "stage": "Not charged" if status == "failed" else "Working",
        "message": "Video studio couldn't finish this render right now — nothing was charged. Try again in a moment.",
        "request_id": "req-live-1", "cost_usd": 0.357,
        "settings": {"model": "kling3_0", "duration": 5, "aspect_ratio": "9:16"},
        "ad_style": "3d_animated_story", "style_label": "3D animated story",
        "source": "xai_video",
    }
    public = CJ.public(job)
    blob = json.dumps(public)
    assert "provenance" not in public
    for word in BANNED:
        assert word.lower() not in blob.lower()
    assert "kling3_0" not in blob.lower()
