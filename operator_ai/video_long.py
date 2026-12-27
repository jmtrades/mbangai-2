"""Multi-minute Video Ads and AI Presenter UGC.

Each generation clip is at most 15 seconds. Longer requests are split into
sequential clips and stitched into one file. Member-facing copy never names
the renderer.
"""
import math
import re
import subprocess
from pathlib import Path

SEGMENT_SECONDS = 15
MIN_SECONDS = 3
MAX_SECONDS = 300
_DURATION_RX = re.compile(
    r"\b(\d{1,3})\s*[-–]?\s*(?:s|sec|secs|second|seconds)\b|\b(\d{1,2})\s*[-–]?\s*(?:m|min|mins|minute|minutes)\b",
    re.I,
)


def parse_seconds(*texts, default=None):
    found = []
    # "1 minute 30 seconds" describes one request. Do not add durations
    # from different clauses, prompt fields or quoted alternatives.
    for text in texts:
        blob = str(text or "")
        prev = None
        for m in _DURATION_RX.finditer(blob):
            secs = int(m.group(1)) if m.group(1) else int(m.group(2)) * 60
            if (prev and prev.group(2) and m.group(1)
                    and re.fullmatch(r"\s*(?:and\s+)?", blob[prev.end():m.start()], re.I)):
                secs += found.pop()
            found.append(secs)
            prev = m
    if not found:
        return default
    return clamp(max(found))


def runtime(request, default=None):
    """Runtime belongs to the order. Quoted dialogue and the duration of an offer are copy."""
    text = re.sub(r'["“][^"”\n]*["”]', " ", str(request or ""))
    text = re.sub(r"(?i)\b\d{1,3}[- ]*(?:second|minute|min|sec)s?[- ]+(?:consultations?|calls?|appointments?|workshops?|lessons?|sessions?)\b", " ", text)
    return parse_seconds(text, default=default)


def clamp(seconds):
    try:
        n = int(seconds)
    except (TypeError, ValueError):
        return MIN_SECONDS
    return max(MIN_SECONDS, min(MAX_SECONDS, n))


def credits_for(seconds):
    return max(1, math.ceil(clamp(seconds) / SEGMENT_SECONDS))


def plan(seconds):
    total = clamp(seconds)
    # Balance the last two clips so a short tail never creates an
    # over-length provider request or a sub-minimum trailing clip.
    count = credits_for(total)
    length, extra = divmod(total, count)
    return [length + (i < extra) for i in range(count)]


def segment_prompt(brief, index, total, presenter=False):
    base = str(brief or "").strip()
    if total <= 1:
        return base
    role = "AI presenter" if presenter else "scene"
    return (
        f"{base} Continue this {role} as part {index + 1} of {total}. "
        "Keep the same person, wardrobe, lighting and offer. No on-screen text."
    )


def fast_cut_beats(seconds, beat=2.0):
    """Split a finished length into crisp 1.5–5s visual beats."""
    total = float(clamp(seconds) if seconds else MIN_SECONDS)
    try:
        size = float(beat)
    except (TypeError, ValueError):
        size = 2.0
    size = min(5.0, max(1.5, size))
    beats, left = [], total
    while left > 0.05:
        take = min(size, left)
        if left - take > 0 and left - take < 1.5:
            take = left
        beats.append(round(take, 2))
        left -= take
    return beats


def split_beats(src, beats, dest_dir):
    """Cut one clip into timed visual beats. Returns the written files."""
    src = Path(src)
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    out, start = [], 0.0
    for i, secs in enumerate(beats):
        dest = dest_dir / f"beat{i:02d}.mp4"
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{start:.2f}", "-i", str(src),
             "-t", f"{float(secs):.2f}", "-c:v", "libx264", "-c:a", "aac", "-movflags", "+faststart", str(dest)],
            check=True, timeout=120, capture_output=True,
        )
        out.append(dest)
        start += float(secs)
    return out


def assemble_fast_cut(src, dest, seconds, beat=2.0):
    """Split a joined ad into fast-cut beats and stitch them back with tight cuts."""
    dest = Path(dest)
    beats = fast_cut_beats(seconds, beat=beat)
    work = dest.parent / (dest.stem + "_beats")
    try:
        parts = split_beats(src, beats, work)
        return stitch(parts, dest)
    finally:
        if work.exists():
            for p in work.glob("*"):
                p.unlink(missing_ok=True)
            work.rmdir()


def trim_clip(src, dest, seconds):
    """Keep the first `seconds` of a generated clip for the planned story beat."""
    src, dest = Path(src), Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-t", f"{float(seconds):.2f}",
         "-c:v", "libx264", "-c:a", "aac", "-movflags", "+faststart", str(dest)],
        check=True, timeout=120, capture_output=True,
    )
    return dest


def probe(src):
    import json
    raw = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(src)],
                         check=True, timeout=30, capture_output=True)
    data = json.loads(raw.stdout)
    v = next(s for s in data["streams"] if s["codec_type"] == "video")
    audio = next((s for s in data["streams"] if s["codec_type"] == "audio"), {})
    return v, audio, float(v.get("duration") or data["format"]["duration"])


def _ff(*args, timeout=300):
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-xerror", "-filter_threads", "1",
                    "-threads", "2", *map(str, args)], check=True, timeout=timeout, capture_output=True)


def verify(src, seconds, aspect, audio=False):
    """Reject truncated, partial, or silent deliveries even if the first frame decoded."""
    v, a, duration = probe(src)
    x, y = map(int, aspect.split(":"))
    if (abs(duration - seconds) > .45 or abs(v["width"] * y / (v["height"] * x) - 1) > .02
            or v["codec_name"] != "h264" or (audio and (a.get("codec_name") != "aac"
                or float(a.get("duration") or 0) < seconds - .5))):
        raise ValueError("The finished film does not match the plan.")
    _ff("-i", src, "-map", "0:v:0", "-map", "0:a?", "-f", "null", "-", timeout=600)


def last_frame(src, dest, aspect):
    """Do not carry a black transition or a white flash into the next shot."""
    from PIL import Image, ImageStat
    w, h = {"9:16": (1080, 1920), "16:9": (1920, 1080), "1:1": (1080, 1080)}[aspect]
    for offset in (.12, .4, .8, 1.3):
        # At low or variable frame rates the first seek can land past the
        # last video frame. ffmpeg -xerror treats an empty output as a failure.
        Path(dest).unlink(missing_ok=True)
        try:
            _ff("-sseof", -offset, "-i", src, "-frames:v", "1", "-vf",
                f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1", "-threads", "1", dest)
        except subprocess.CalledProcessError:
            Path(dest).unlink(missing_ok=True)
            continue
        if Path(dest).is_file():
            with Image.open(dest) as frame:
                stats = ImageStat.Stat(frame.convert("L").resize((128, 128)))
                if 10 < stats.mean[0] < 245 and stats.stddev[0] > 6:
                    return Path(dest)
            Path(dest).unlink()
    raise ValueError("No usable continuation frame")


def _audible(src):
    """Normalising a silent still-image track can produce non-finite samples in ffmpeg."""
    meter = subprocess.run(["ffmpeg","-nostdin","-hide_banner","-nostats","-v","info","-xerror",
                            "-i", str(src), "-map","0:a:0","-vn","-af","volumedetect","-f","null","-"],
                           capture_output=True,timeout=90,check=True)
    peak = re.search(rb"max_volume:\s*(-?\d+(?:\.\d+)?|-inf) dB",meter.stderr)
    if not peak:
        raise ValueError("Audio levels could not be verified.")
    return float(peak[1]) > -90.0


def stitch(paths, dest, *, fades=(), canvas=None, stills=None, keep_clips=None):
    """Encode constant-format segments first. Joining streams from unrelated encoders is unsafe."""
    import tempfile
    files = [Path(p) for p in paths]
    if not files or any(not p.is_file() or not p.stat().st_size for p in files):
        raise ValueError("A requested clip is missing.")
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    # For member uploads keep every edge, including captions and product packaging.
    # One normalisation pass also produces the editor's reusable scene clips.
    streams = [({}, {}, stills[i]) if stills and i in stills else probe(p) for i,p in enumerate(files)]
    v = streams[0][0]
    w, h = canvas or (v["width"] // 2 * 2, v["height"] // 2 * 2)
    sound = any(a for _, a, _ in streams)
    with tempfile.TemporaryDirectory(dir=dest.parent) as td:
        work = Path(td)
        for i, (src, (_, audio, duration)) in enumerate(zip(files, streams)):
            vf = f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1,fps=30,format=yuv420p"
            args = ["-i", src]
            if canvas:
                args = ["-protocol_whitelist", "file", "-i", src]
                vf = (f"scale={w}:{h}:force_original_aspect_ratio=decrease,"
                      f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p,")
                if stills and i in stills:
                    vf += f"tpad=stop_mode=clone:stop_duration={duration},"
                vf += "fps=30"
            if sound and not audio:
                args += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
            args += ["-map", "0:v:0", "-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-threads", "2", "-crf", "17"]
            if sound:
                norm = "loudnorm=I=-14:TP=-1.5:LRA=11," if audio and _audible(src) else ""
                args += ["-map", "0:a:0" if audio else "1:a:0", "-af",
                         "aformat=channel_layouts=stereo," + norm +
                         "aformat=sample_rates=48000:channel_layouts=stereo,apad", "-ar", "48000", "-ac", "2", "-c:a", "aac"]
            _ff(*args, "-t", duration, work / f"{i}.mp4")
        listing = work / "clips.txt"
        listing.write_text("".join(f"file '{i}.mp4'\nduration {info[2]:.6f}\n" for i, info in enumerate(streams)))
        args = ["-f", "concat", "-safe", "1", "-i", listing]
        if fades:
            # Hold the preceding frame through the overlap so the narration never loses time.
            graph = ["[0:v]fps=30,settb=AVTB[v0]"]
            t = 0
            for i, (_, _, sec) in enumerate(streams):
                if i and i in fades:
                    graph.extend([f"[v{i-1}]split=2[l{i}][r{i}]",
                                  f"[l{i}]trim=end={t},tpad=stop_mode=clone:stop_duration=0.2,settb=AVTB[a{i}]",
                                  f"[r{i}]trim=start={t},setpts=PTS-STARTPTS,settb=AVTB[b{i}]",
                                  f"[a{i}][b{i}]xfade=duration=0.2:offset={t}[v{i}]"])
                elif i:
                    graph.append(f"[v{i-1}]null[v{i}]")
                t += sec
            args += ["-filter_complex_threads", "1", "-filter_complex", ";".join(graph), "-map", f"[v{len(files)-1}]",
                     "-map", "0:a?", "-c:v", "libx264", "-threads", "2", "-pix_fmt", "yuv420p", "-c:a", "copy"]
        else:
            args += ["-c:v", "copy", "-c:a", "aac", "-af", "aresample=async=1:first_pts=0"] if sound else ["-c:v", "copy"]
        _ff(*args, "-movflags", "+faststart", dest, timeout=600)
        if keep_clips:
            if len(keep_clips) != len(files):
                raise ValueError("Scene count changed")
            for i, target in enumerate(keep_clips):
                (work / f"{i}.mp4").replace(target)
    if abs(probe(dest)[2] - sum(s[2] for s in streams)) > .45:
        raise ValueError("Unexpected merged duration")
    return dest


def shots(job):
    """One plan for quoting, recovery and rendering. Keep spoken sentences whole."""
    board = job.get("storyboard") or {}
    clips = board.get("clips") or [{"seconds": sec, "prompt":job["brief"]} for sec in job.get("long_form", [])]
    lines = re.split(r"(?<=[.!?])\s+", str((job.get("copy") or {}).get("vo") or job.get("script") or "").strip())
    result = []
    at = 0
    for index, clip in enumerate(clips):
        seconds = int(clip["seconds"])
        planned = int(clip.get("planned") or seconds)
        spoken = clip.get("line", "")
        if not board:
            while lines and len((spoken + " " + lines[0]).split()) <= int(planned * 2.6):
                spoken = (spoken + " " + lines.pop(0)).strip()
        shot = ("presenter" if board.get("dialogue") or job.get("kind") == "presenter" else
                "end card" if index and index == len(clips)-1 else "product" if index == 0 else "B-roll")
        prompt = str(clip["prompt"]) + f" {shot}. Same fictional adult, wardrobe, voice, lighting, environment and product. No text."
        if spoken and not board:
            prompt += " Say exactly: " + spoken
        result.append(dict(clip, prompt=prompt, start=at, planned=planned, shot=shot, dialogue=spoken, state="pending"))
        at += planned
    if not board and any(lines):
        raise ValueError("Shorten the script or choose a longer video so each sentence fits.")
    return result
