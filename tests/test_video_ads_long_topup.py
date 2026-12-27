"""Multi-minute Video Ads, monthly allowance, top-up grants, funded long renders, and zero provider leaks."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from operator_ai import commas_billing as C, media_approval as MA, media_providers as M
from operator_ai import studio_video as SV, video_long as VL

BANNED = ("Higgsfield", "Kling", "Claude", "GPT", "Grok", "Anthropic", "OpenAI", "xAI")


def test_duration_plan_covers_multi_minute_requests():
    assert VL.parse_seconds("make a 60 second video ad") == 60
    assert VL.parse_seconds("a 2 minute presenter ad") == 120
    assert VL.parse_seconds("180s ugc") == 180
    assert VL.parse_seconds("make it 9 minutes") == 300
    assert VL.plan(60) == [15, 15, 15, 15]
    assert VL.plan(120) == [15] * 8
    assert VL.plan(180) == [15] * 12
    assert VL.credits_for(5) == 1
    assert VL.credits_for(60) == 4
    assert VL.credits_for(180) == 12


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg required")
def test_stitch_joins_clips_into_one_file(tmp_path):
    clips = []
    for i, color in enumerate(("red", "blue")):
        p = tmp_path / f"c{i}.mp4"
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"color=c={color}:s=320x568:d=1",
             "-f", "lavfi", "-i", "sine=frequency=440:duration=1", "-shortest", "-c:v", "libx264", "-c:a", "aac", str(p)],
            check=True, timeout=30,
        )
        clips.append(p)
    dest = VL.stitch(clips, tmp_path / "joined.mp4")
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(dest)],
        check=True, capture_output=True, text=True, timeout=20,
    )
    assert float(probe.stdout.strip()) >= 1.8


def test_image_to_video_routes_when_a_reference_image_is_supplied():
    path, body = M.body_for("video", {
        "mode": "std", "duration": 5, "aspect_ratio": "9:16", "sound": "on",
        "image_url": "https://cdn.example.com/frame.jpg",
    }, "A product turns toward camera")
    assert path.endswith("/image-to-video")
    assert body["image_url"].startswith("https://")
    text_path, text_body = M.body_for("video", {"mode": "pro", "duration": 10, "aspect_ratio": "9:16", "sound": "on"}, "A street scene")
    assert text_path.endswith("/text-to-video") and "image_url" not in text_body


def test_monthly_allowance_and_long_ad_credit_draw(monkeypatch):
    monkeypatch.setattr(SV, "is_paid", lambda tid: True)
    tid = "tenant-long-video"
    monkeypatch.setattr(SV, "period", lambda now=None: "2099-03")
    assert SV.balance(tid)["included_remaining"] == 3
    assert SV.consume(tid, 4) is None
    assert SV.grant(tid, 2, "topup-long-1") is True
    draw = SV.consume(tid, 4)
    assert draw == "mixed:3:1"
    b = SV.balance(tid)
    assert b["included_remaining"] == 0 and b["purchased"] == 1
    assert SV.refund(tid, draw) is True
    b2 = SV.balance(tid)
    assert b2["included_remaining"] == 3 and b2["purchased"] == 2


def test_funded_fifteen_second_clip_is_inside_the_raised_cap():
    assert MA.estimate("higgsfield:/kling-video/v3.0/std/text-to-video", seconds=15) == pytest.approx(1.071)
    assert MA.estimate("higgsfield:/kling-video/v3.0/std/text-to-video#presenter", seconds=15) == pytest.approx(1.6065)
    st = MA.state()
    assert st["state"] == "ACTIVE", st["reasons"]
    video = st["record"]["models"]["higgsfield:/kling-video/v3.0/std/text-to-video"]
    assert video["max_cost_usd"] >= 1.071
    assert st["record"]["daily_usd_ceiling"] >= 100


def test_member_facing_video_copy_has_no_provider_names():
    root = Path(__file__).resolve().parents[1]
    blobs = [
        (root / "web/src/views/Credits.tsx").read_text(encoding="utf-8"),
        (root / "operator_ai/studio_video.py").read_text(encoding="utf-8"),
        json.dumps(C.catalog()),
        SV.public_view.__doc__ or "",
    ]
    view = None
    text = "\n".join(blobs)
    for word in BANNED:
        assert word.lower() not in text.lower()
    assert "Video Ads" in (root / "web/src/views/Credits.tsx").read_text(encoding="utf-8")
    assert "Buy more credits" in (root / "web/src/views/Credits.tsx").read_text(encoding="utf-8")
    assert "workspace credits" in (root / "web/src/views/Credits.tsx").read_text(encoding="utf-8")
    assert view is None


def test_commas_video_packs_use_white_label_titles(monkeypatch):
    monkeypatch.setenv("OPERATOR_BILLING_PROVIDER", "commas")
    monkeypatch.setenv("OPERATOR_PUBLIC_URL", "https://qa.example.com")
    monkeypatch.setenv("OPERATOR_COMMAS_API_KEY", "k" * 24)
    monkeypatch.setenv("OPERATOR_COMMAS_WEBHOOK_SECRET", "s" * 24)
    monkeypatch.setenv("OPERATOR_COMMAS_MODE", "sandbox")
    monkeypatch.setenv("OPERATOR_COMMAS_ADDONS", json.dumps({
        "video3": {"kind": "video", "units": 3, "amount_cents": 4900},
        "video10": {"kind": "video", "units": 10, "amount_cents": 12900},
    }))
    monkeypatch.setattr(C, "ready", lambda: True)
    packs = C.video_packs()
    assert [p["videos"] for p in packs] == [3, 10]
    blob = json.dumps(packs)
    for word in BANNED:
        assert word.lower() not in blob.lower()
    assert all("Video Ad credit" in p["label"] for p in packs)
