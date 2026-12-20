"""TikTok / Reels post-production for finished Video Ads.

Burns phrase-timed captions, optional hook and CTA overlays, and mixes speech
with a generated music bed and light transition cues. Missing audio never
aborts the render.
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from .creative_cut import SIZE, _font, _wrap_lines


def available():
    return bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def _run(args, timeout=180, cwd=None):
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args]
    subprocess.run(cmd, check=True, timeout=timeout, capture_output=True, cwd=cwd)


def probe_duration(path):
    try:
        r = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
            capture_output=True, text=True, timeout=30, check=True,
        )
        return float(r.stdout.strip())
    except Exception:
        return None


def has_audio(path):
    try:
        r = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=codec_type",
             "-of", "csv=p=0", str(path)],
            capture_output=True, text=True, timeout=20,
        )
        return "audio" in (r.stdout or "")
    except Exception:
        return False


def phrases(script, max_words=5):
    words = [w for w in str(script or "").replace("\n", " ").split() if w]
    out, cur = [], []
    for w in words:
        cur.append(w)
        if len(cur) >= max_words or w[-1:] in ".!?":
            out.append(" ".join(cur))
            cur = []
    if cur:
        out.append(" ".join(cur))
    return out or [" "]


def caption_windows(script, duration):
    lines = phrases(script)
    duration = max(0.4, float(duration or 0) or 1.0)
    slot = duration / len(lines)
    windows = []
    t = 0.0
    for line in lines:
        windows.append({"text": line, "start": round(t, 2), "end": round(min(duration, t + slot), 2)})
        t += slot
    if windows:
        windows[-1]["end"] = round(duration, 2)
    return windows


def _music_bed(dest, seconds):
    seconds = max(1.0, float(seconds))
    _run([
        "-f", "lavfi", "-i", f"sine=frequency=196:sample_rate=44100:duration={seconds}",
        "-f", "lavfi", "-i", f"sine=frequency=247:sample_rate=44100:duration={seconds}",
        "-filter_complex", "[0:a][1:a]amix=inputs=2:duration=longest,volume=0.12,afade=t=in:st=0:d=0.4,afade=t=out:st={:.2f}:d=0.6".format(max(0.2, seconds - 0.6)),
        "-c:a", "aac", "-b:a", "128k", str(dest),
    ], timeout=60)
    return dest


def _sfx(dest, seconds):
    seconds = max(1.0, float(seconds))
    _run([
        "-f", "lavfi", "-i", "sine=frequency=880:sample_rate=44100:duration=0.12",
        "-af", f"afade=t=out:st=0.04:d=0.08,apad=whole_dur={seconds},volume=0.18",
        "-c:a", "aac", "-b:a", "96k", str(dest),
    ], timeout=40)
    return dest


def finish(src, dest, *, aspect="9:16", script="", hook="", cta="", captions=True,
           music=True, sfx=True, speech=None, music_volume=None, strict=False):
    """Burn captions and overlays, then mix audio. Returns dest, or src if finishing cannot run."""
    src, dest = Path(src), Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not src.is_file():
        raise ValueError("No video to finish.")
    if not available():
        if strict:
            raise ValueError("Editing is temporarily unavailable. Your previous version is safe.")
        if src.resolve() != dest.resolve():
            dest.write_bytes(src.read_bytes())
        return dest
    duration = probe_duration(src) or 1.0
    w, h = SIZE.get(aspect, SIZE["9:16"])
    font = _font()
    windows = caption_windows(script, duration) if captions else []
    if strict and not font and (windows or hook or cta):
        raise ValueError("Text couldn't be added to this version. Try again shortly.")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            if font:
                shutil.copy(font, d / "font.ttf")
            vf = [f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1,fps=30"]
            if font and captions:
                for i, win in enumerate(windows):
                    name = f"c{i}.txt"
                    (d / name).write_text(_wrap_lines(win["text"], 18), encoding="utf-8")
                    vf.append(
                        "drawtext=fontfile=font.ttf:textfile={}:fontsize={}:fontcolor=white:"
                        "borderw=4:bordercolor=black:shadowx=2:shadowy=2:shadowcolor=black@0.7:"
                        "line_spacing=8:x=(w-text_w)/2:y=(h-text_h)/2:"
                        "enable='between(t,{:.2f},{:.2f})'".format(
                            name, max(28, int(w * 0.055)), win["start"], win["end"])
                    )
            if font and hook:
                (d / "hook.txt").write_text(_wrap_lines(hook, 16), encoding="utf-8")
                vf.append(
                    "drawtext=fontfile=font.ttf:textfile=hook.txt:fontsize={}:fontcolor=black:"
                    "box=1:boxcolor=white@0.92:boxborderw=22:x=(w-text_w)/2:y=h*0.12:"
                    "enable='lt(t,2.6)'".format(max(32, int(w * 0.062)))
                )
            if font and cta:
                (d / "cta.txt").write_text(_wrap_lines(cta, 16), encoding="utf-8")
                vf.append(
                    "drawtext=fontfile=font.ttf:textfile=cta.txt:fontsize={}:fontcolor=white:"
                    "box=1:boxcolor=black@0.72:boxborderw=22:x=(w-text_w)/2:y=h*0.82:"
                    "enable='gte(t,{:.2f})'".format(max(30, int(w * 0.058)), max(0.0, duration - 2.8))
                )
            pictured = d / "picture.mp4"
            _run(["-i", str(src.resolve()), "-vf", ",".join(vf), "-an",
                  "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
                  "-movflags", "+faststart", str(pictured)], cwd=d, timeout=240)
            speech_path = Path(speech) if speech and Path(speech).is_file() else None
            if speech_path is None and has_audio(src):
                speech_path = src
            music_path = d / "bed.m4a"
            sfx_path = d / "sfx.m4a"
            music_ok = sfx_ok = False
            if music and music_volume != 0:
                try:
                    _music_bed(music_path, duration)
                    music_ok = music_path.is_file()
                except Exception:
                    music_ok = False
            if sfx:
                try:
                    _sfx(sfx_path, duration)
                    sfx_ok = sfx_path.is_file()
                except Exception:
                    sfx_ok = False
            if strict and ((music and music_volume != 0 and not music_ok) or (sfx and not sfx_ok)):
                raise ValueError("The audio mix could not be completed.")
            _mix(pictured, dest, duration, speech_path, music_path if music_ok else None,
                 sfx_path if sfx_ok else None, music_volume=music_volume)
    except Exception:
        if strict:
            raise ValueError("This edit couldn't finish. Your previous version is safe.") from None
        if src.resolve() != dest.resolve():
            dest.write_bytes(src.read_bytes())
        return dest
    if not dest.is_file() or dest.stat().st_size < 1000:
        if strict:
            raise ValueError("No usable video was produced. Your previous version is safe.")
        dest.write_bytes(src.read_bytes())
    return dest


def _mix(picture, dest, duration, speech, music, sfx, music_volume=None):
    inputs = ["-i", str(picture)]
    filters = []
    labels = []
    idx = 1
    if speech:
        inputs += ["-i", str(speech)]
        filters.append(f"[{idx}:a]aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo,volume=1.0,apad,atrim=0:{duration}[speech]")
        labels.append("[speech]")
        idx += 1
    if music:
        inputs += ["-i", str(music)]
        vol = "0.18" if speech else "0.35"
        if music_volume is not None:
            vol = str(max(0.0, min(1.0, float(music_volume))))
        filters.append(f"[{idx}:a]aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo,volume={vol},apad,atrim=0:{duration}[bed]")
        labels.append("[bed]")
        idx += 1
    if sfx:
        inputs += ["-i", str(sfx)]
        filters.append(f"[{idx}:a]aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo,volume=0.25,apad,atrim=0:{duration}[sfx]")
        labels.append("[sfx]")
        idx += 1
    if not labels:
        _run(["-i", str(picture), "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
              "-t", str(duration), "-c:v", "copy", "-c:a", "aac", "-shortest",
              "-movflags", "+faststart", str(dest)], timeout=120)
        return dest
    mix = "".join(labels) + f"amix=inputs={len(labels)}:duration=longest:dropout_transition=0[a]"
    graph = ";".join(filters + [mix])
    try:
        _run([*inputs, "-filter_complex", graph, "-map", "0:v", "-map", "[a]",
              "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-t", str(duration),
              "-movflags", "+faststart", str(dest)], timeout=180)
    except Exception:
        _run(["-i", str(picture), "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
              "-t", str(duration), "-c:v", "copy", "-c:a", "aac", "-shortest",
              "-movflags", "+faststart", str(dest)], timeout=120)
    return dest
