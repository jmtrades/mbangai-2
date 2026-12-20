"""Exercise delivery checks on decoded DEMO clips. No network or paid renders."""
import os
import subprocess

import pytest

from operator_ai import creative_gate as gate
from tests import _tools


@pytest.fixture(autouse=True)
def decoder(monkeypatch):
    tools = _tools.ffmpeg_dir()
    assert tools, "The video delivery gate requires ffmpeg and ffprobe"
    monkeypatch.setenv("PATH", tools + os.pathsep + os.environ.get("PATH", ""))


def media(*args):
    return subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-threads", "2", *args],
                          timeout=60, capture_output=True, check=True).stdout


def clip(tmp_path, audio=None, frozen=False):
    p = tmp_path / "DEMO.mp4"
    cmd = ["-f", "lavfi", "-i", "testsrc2=size=640x360:rate=24:duration=3"]
    if audio:
        cmd.extend(["-f", "lavfi", "-i", audio])
    if frozen:
        cmd.extend(["-vf", "loop=loop=71:size=1:start=0", "-g", "1"])
    media(*cmd, "-t", "3", "-threads", "2", "-pix_fmt", "yuv420p", "-c:v", "libx264",
          "-preset", "ultrafast", "-c:a", "aac", str(p))
    assert p.stat().st_size > 200_000
    return p


def deliver(path, sound, seconds=3):
    return gate.check(path, "video", "16:9", "completed", min_short=360, min_dur=2.5,
                      generated_seconds=seconds, generated_sound=sound)


@pytest.mark.parametrize("audio", [None, "anullsrc", "aevalsrc=if(eq(n\\,0)\\,1\\,0)"])
def test_presenter_requires_audible_audio_on_new_clip_and_final_edit(tmp_path, audio):
    path = clip(tmp_path, audio)
    for result in (deliver(path, "on"), gate.check(path, "video", "16:9", "completed",
                                                   min_short=360, min_dur=2.5, joined_presenter=True)):
        assert not result["ok"]
        assert any("soundtrack" in reason for reason in result["reasons"])


def test_audible_order_keeps_original_and_silent_order_keeps_the_video_bitstream(tmp_path):
    p = clip(tmp_path, "sine=frequency=220")
    original = p.read_bytes()

    def video():
        return media("-i", str(p), "-map", "0:v:0", "-c:v", "copy", "-f", "hash", "-")

    fingerprint = video()
    assert deliver(p, "on")["ok"]
    assert gate.check(p, "video", "16:9", min_short=360, min_dur=2.5)["ok"]
    assert p.read_bytes() == original
    result = deliver(p, "off")
    assert result["ok"] and not result["stats"]["has_audio"]
    assert fingerprint == video()
    assert not gate.check_video(p, "16:9", 360, 2.5)[1]["has_audio"]
    assert set(tmp_path.iterdir()) == {p}


def test_still_fails_delivery_without_overwriting_existing_file(tmp_path):
    p = clip(tmp_path, "sine=frequency=440", frozen=True)
    before = p.read_bytes()
    assert gate.check(p, "video", "16:9", min_short=360, min_dur=2.5)["ok"]
    result = deliver(p, "off")
    assert not result["ok"] and "frozen" in str(result["reasons"])
    assert p.read_bytes() == before
    assert list(tmp_path.iterdir()) == [p]


def test_clip_length_is_checked_against_the_actual_order(tmp_path):
    p = clip(tmp_path)
    assert deliver(p, "off")["ok"]
    for seconds in (2, 4):
        result = deliver(p, "off", seconds)
        assert not result["ok"] and "length" in str(result["reasons"])


def test_real_attempt_rejects_missing_sound_and_removes_only_the_new_file(tmp_path):
    p = clip(tmp_path)
    attempts = []

    def generate(params):
        attempts.append(params)
        return p, "completed", "DEMO"

    result = gate.run_with_retries(generate, "video", "16:9", "1080p",
                                   base_extra={"duration": 3, "sound": "on"},
                                   mins_extra={"min_short": 360, "min_dur": 2.5}, max_retries=0)
    assert len(attempts) == 1
    assert not result["ok"] and not p.exists()
    assert "soundtrack" in str(result["attempts"][0]["reasons"])


@pytest.mark.parametrize("exception", [ValueError("DEMO malformed duration"),
                                      subprocess.TimeoutExpired("DEMO decoder", 60)])
def test_bad_metadata_and_decoder_timeout_fail_closed(tmp_path, monkeypatch, exception):
    def unavailable(*args):
        raise exception

    path = tmp_path / "DEMO.mp4"
    path.write_bytes(b"A" * 210000)
    monkeypatch.setattr(gate, "check_video", unavailable)
    result = deliver(path, "off")
    assert not result["ok"] and result["reasons"] == ["Could not decode the clip for review."]
    assert path.is_file()


@pytest.mark.parametrize("exception,reason", [
    (subprocess.CalledProcessError(1, "DEMO probe"), "This video is corrupt or unreadable. Try a fresh export."),
    (subprocess.TimeoutExpired("DEMO probe", 60), "The video check could not finish. Try again later."),
])
def test_probe_distinguishes_corruption_from_temporary_failure(tmp_path, monkeypatch, exception, reason):
    def fail(*args, **kwargs):
        raise exception

    path = tmp_path / "DEMO.mp4"
    path.write_bytes(b"A" * 210000)
    monkeypatch.setattr(gate.subprocess, "run", fail)
    result = deliver(path, "off")
    assert result["ok"] is False and result["reasons"] == [reason]
