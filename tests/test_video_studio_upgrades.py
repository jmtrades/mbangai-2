"""Unbounded ad styles, editable video timelines, unified credits, and zero leaks."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from operator_ai import ad_styles as AS
from operator_ai import ad_trends as AT
from operator_ai import media_credits as MC
from operator_ai import video_projects as VP

BANNED = (
    "Higgsfield", "Kling", "Claude", "GPT", "Grok", "Anthropic", "OpenAI", "xAI",
    "GoHighLevel", "GHL", "Jeremy Haynes",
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


def _clean(blob):
    text = blob if isinstance(blob, str) else json.dumps(blob)
    for word in BANNED:
        assert word.lower() not in text.lower()


def test_presets_are_inspiration_and_any_style_is_allowed():
    assert all(row.get("inspiration") for row in AS.catalog())
    assert AS.resolve("neon claymation courtroom") == "custom"
    board = AS.storyboard(
        "custom", "Book calls for coaches", 30, "9:16",
        custom="UGC talking head -> split-screen podcast -> live-action founder -> product demo",
    )
    assert board["style"] == "custom"
    assert len(board["acts"]) >= 3
    directives = {scene["style_directive"] for scene in board["scenes"]}
    assert len(directives) >= 2
    for scene in board["scenes"]:
        for key in ("style_directive", "source_type", "character_ref", "transition", "duration_s",
                    "dialogue", "voiceover", "caption_text", "overlay_text", "sfx"):
            assert key in scene
        assert scene["source_type"] in AS.SOURCE_TYPES
    _clean(AS.public_board(board))


def test_trend_planner_synthesizes_a_fresh_style_without_live_web():
    board = AT.plan("A calm morning offer for coaches", seconds=15, research_live=False, salt="a")
    other = AT.plan("A calm morning offer for coaches", seconds=15, research_live=False, salt="b")
    assert board["style"] == "custom"
    assert board["style_directive"]
    assert board["trend"]["label"]
    assert board["scenes"]
    assert AT.wants_trends("what's working in video ads right now")
    _clean(board)
    _clean(other)


def test_scene_credits_scale_and_rerender_is_free():
    short = MC.estimate("video", 15)
    long = MC.estimate("video", 60)
    assert long["credits"] > short["credits"] > 0
    assert MC.scene_credits({"source_type": "generated_video", "duration_s": 5}) > 0
    assert MC.scene_credits({"source_type": "member_real_face", "duration_s": 4}) == 0
    assert MC.scene_credits({"source_type": "uploaded_clip", "duration_s": 3}) == 0
    assert short["rerender_credits"] == 0
    _clean(short)
    _clean(MC.gate(10**9) or {})


def test_low_balance_gate_asks_to_buy_credits(monkeypatch):
    monkeypatch.setattr(MC, "balance_available", lambda: 10)
    blocked = MC.gate(1500)
    assert blocked["status"] == "needs_credits"
    assert "Buy more credits" in blocked["message"]
    assert blocked["choice"]["buy_url"] == "#/credits"
    _clean(blocked)
    monkeypatch.setattr(MC, "balance_available", lambda: 5000)
    assert MC.gate(1500) is None


@needs_ffmpeg
def test_timeline_edit_reorder_trim_real_face_and_free_rerender(tmp_path, monkeypatch):
    monkeypatch.setattr(VP, "root", lambda: tmp_path / "projects")
    from operator_ai import creatives
    monkeypatch.setattr(creatives, "FILES", tmp_path / "files")
    a = _clip(tmp_path / "a.mp4", "red", 2)
    b = _clip(tmp_path / "b.mp4", "blue", 2)
    face = tmp_path / "face.png"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=green:s=320x568:d=1", "-frames:v", "1", str(face)],
        check=True, timeout=20,
    )
    job = {
        "id": "ad-edit1", "kind": "video", "aspect": "9:16", "seconds": 4, "file": None,
        "hook": "Wait", "cta": "GET STARTED BELOW", "captions": True, "music": False,
        "storyboard": {"scenes": [
            {"n": 1, "duration_s": 2, "source_type": "generated_video", "style_directive": "UGC talking head", "caption_text": "Wait"},
            {"n": 2, "duration_s": 2, "source_type": "generated_video", "style_directive": "UGC talking head", "caption_text": "Now"},
        ], "script": "Wait. Now."},
        "scene_clips": [str(a), str(b)],
    }
    created = VP.create_from_job(job, [str(a), str(b)])
    pid = created["id"]
    VP.reorder(pid, [1, 0])
    VP.trim_scene(pid, 0, 1.5)
    VP.append_scene(pid, {
        "source_type": "member_real_face", "style_directive": "Real face direct to camera",
        "duration_s": 2, "caption_text": "GET STARTED BELOW", "dialogue": "Get started below.",
    })
    raw = VP.get_raw(pid)
    VP.attach_upload(pid, len(raw["scenes"]) - 1, face, source_type="member_real_face")
    VP.update_post(pid, {"hook": "New hook", "cta": "BOOK A CALL", "captions": True, "music": False})
    kept = VP.get_raw(pid)["scenes"][0]["clip"]
    VP.regenerate_scene(pid, 1, generate=lambda scene: str(_clip(tmp_path / "regen.mp4", "yellow", 2)))
    assert VP.get_raw(pid)["scenes"][0]["clip"] == kept
    out = VP.rerender(pid)
    assert out["credits"] == 0
    assert out["hook"] == "New hook"
    assert out["scenes"][-1]["source_type"] == "member_real_face"
    assert (tmp_path / "files").exists()
    _clean(out)
    chat = VP.apply_chat(pid, "trim scene 1 to 1 seconds and change the hook caption")
    assert chat["id"] == pid


def test_member_facing_upgrade_copy_has_no_provider_names():
    blobs = [
        (ROOT / "web/src/components/VideoEditor.tsx").read_text(encoding="utf-8"),
        (ROOT / "web/src/views/Credits.tsx").read_text(encoding="utf-8"),
        (ROOT / "web/src/components/YourAds.tsx").read_text(encoding="utf-8"),
    ]
    _clean("\n".join(blobs))
    _clean(MC.estimate("video", 30))
    _clean(AT.synthesize("coach offer", [], salt="z"))
    assert "Edit Video" in blobs[0]
    assert "Buy more credits" in blobs[1]
