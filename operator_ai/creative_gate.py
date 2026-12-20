"""Hard quality gate for every Higgsfield creative. A file that fails is never shown or marked done.

check(path, kind, aspect, job_status) -> {"ok": bool, "reasons": [...], "stats": {...}}
- job status must be "completed" (when given), file must exist and be non-trivial in size
- image: opens + verifies (not corrupt), long side >= locked min, aspect within 4%, not blank (luma stddev, colour count,
  no single colour covering > 92% of pixels)
- video: ffprobe has a video stream, short side >= locked min, duration >= locked min, frames > 0; a middle frame is
  decoded and gets the same not-blank test. Fresh ordered clips get a decoded motion and sound check before delivery.
run_with_retries(generate, kind, aspect) wraps a generator callable with the locked retry ladder (creatives.HIGGSFIELD_QUALITY):
up to max_retries more attempts with the stricter/alternate settings, then an honest failure, never a bad file."""
from . import plurals as _pl
import json, shutil, subprocess, tempfile
import math
from pathlib import Path
from . import creatives as C

_NICE = ["nice", "-n", "15"] if shutil.which("nice") else []   # Windows without Git tools has no `nice`: run plain rather than fail

def _ratio(a):
    w, h = (float(x) for x in a.split(":")); return w / h

def _blank(im):
    from PIL import ImageStat
    g = im.convert("L").resize((256, 256))
    sd = ImageStat.Stat(g).stddev[0]
    small = im.convert("RGB").resize((128, 128))
    cols = small.getcolors(128 * 128) or []
    top = max(c for c, _ in cols) / (128 * 128) if cols else 1.0
    st = {"luma_stddev": round(sd, 1), "colours": len(cols), "top_colour_share": round(top, 3)}
    why = []
    if sd < 6: why.append(f"blank/flat image (luma stddev {sd:.1f} < 6)")
    if len(cols) < 48: why.append(f"too few colours ({len(cols)})")
    if top > 0.92: why.append(f"one colour covers {top:.0%} of the frame")
    return why, st

def check_image(p, aspect=None, min_long=None):
    from PIL import Image
    q = C.HIGGSFIELD_QUALITY["image"]; r, st = [], {}
    # 4K square from the locked model is 2880x2880 (8.3 MP, the same pixel budget as 4K at 4:5); the 3000px long side applies to the tall/wide ratios
    min_long = min_long or (q.get("min_long_side_by_aspect") or {}).get(aspect or "", q["min_long_side"])
    try:
        with Image.open(p) as im: im.verify()
        im = Image.open(p); im.load()
    except Exception as e:
        return [f"corrupt/unreadable image ({type(e).__name__})"], st
    w, h = im.size; st.update(width=w, height=h, format=im.format)
    if max(w, h) < min_long: r.append(f"resolution {w}x{h} below locked minimum long side {min_long}px")
    if aspect and aspect != "auto" and abs((w / h) / _ratio(aspect) - 1) > 0.04: r.append(f"aspect {w}x{h} does not match {aspect}")
    why, s2 = _blank(im); r += why; st.update(s2)
    return r, st

def check_video(p, aspect=None, min_short=None, min_dur=None):
    q = C.HIGGSFIELD_QUALITY["video"]; min_short = min_short or q["min_short_side"]; min_dur = min_dur or q["min_duration"]; r, st = [], {}
    if not shutil.which("ffprobe") or not shutil.which("ffmpeg"):   # can't verify -> can't pass; say so instead of guessing
        st["ffmpeg"] = "unavailable"; return ["ffmpeg: unavailable on this server, so the video could not be verified (blocked, not approved)"], st
    try:
        o = subprocess.run([*_NICE, "ffprobe", "-v", "error", "-protocol_whitelist", "file",
                            "-print_format", "json", "-show_streams", "-show_format", str(p)],
                           capture_output=True, text=True, timeout=60, check=True)
        info = json.loads(o.stdout or "{}")
    except (subprocess.CalledProcessError, json.JSONDecodeError, UnicodeDecodeError):
        return ["This video is corrupt or unreadable. Try a fresh export."], st
    except (OSError, subprocess.TimeoutExpired):
        return ["The video check could not finish. Try again later."], st
    vs = [s for s in info.get("streams", []) if s.get("codec_type") == "video" and not (s.get("disposition") or {}).get("attached_pic")]
    st["has_audio"] = any(s.get("codec_type") == "audio" for s in info.get("streams", []))
    if not vs: return ["no video stream (corrupt or not a video)"], st
    v = vs[0]; w, h = int(v.get("width") or 0), int(v.get("height") or 0)
    dur = float(v.get("duration") or info.get("format", {}).get("duration") or 0)
    if dur <= 0 or not math.isfinite(dur):
        return ["invalid video duration"], st
    st.update(width=w, height=h, duration=round(dur, 2), codec=v.get("codec_name"), frames=v.get("nb_frames"))
    if min(w, h) < min_short: r.append(f"resolution {w}x{h} below locked minimum short side {min_short}px")
    if dur < min_dur: r.append(f"duration {dur:.2f}s below {min_dur}s")
    if aspect and w and h and abs((w / h) / _ratio(aspect) - 1) > 0.04: r.append(f"aspect {w}x{h} does not match {aspect}")
    with tempfile.TemporaryDirectory() as td:
        fr = Path(td) / "mid.png"
        subprocess.run([*_NICE, "ffmpeg", "-nostdin", "-loglevel", "error", "-protocol_whitelist", "file",
                        "-ss", str(max(0.0, dur / 2)), "-threads", "2", "-i", str(p), "-map", "0:V:0",
                        "-frames:v", "1", "-threads", "1", str(fr)], capture_output=True, timeout=60, check=True)
        if not fr.exists(): r.append("could not decode a frame (corrupt)")
        else:
            from PIL import Image
            with Image.open(fr) as frame:
                why, s2 = _blank(frame)
            r += [f"middle frame: {x}" for x in why]; st.update({f"frame_{k}": x for k, x in s2.items()})
    return r, st

def _audible(p, seconds):
    """Require more than a click in the first playable soundtrack. No speech transcription."""
    import array
    import sys

    result = subprocess.run(
        [*_NICE, "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-protocol_whitelist", "file",
         "-threads", "1", "-i", str(p), "-map", "0:a:0", "-t", str(min(15, seconds)),
         "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
        capture_output=True, check=True, timeout=30)
    pcm = array.array("h", result.stdout)
    if sys.byteorder != "little":
        pcm.byteswap()
    # At least three 50 ms windows above roughly -48 dBFS RMS.
    active = 0
    for i in range(0, len(pcm) - 399, 400):
        if sum(x*x for x in pcm[i:i+400]) > 400 * 130**2:
            active += 1
            if active == 3:
                return True
    return False


def _generated(p, stats, seconds, sound):
    """Only fresh, uncommitted generator files. Saved edits and uploads never enter this path."""
    from . import film_edit
    duration = stats["duration"]
    if not 1 <= seconds <= 15 or not seconds * .95 <= duration <= seconds * 1.1:
        return ["The clip length does not match the order."]
    try:
        if sound == "on" and (not stats["has_audio"] or not _audible(p, seconds)):
            return ["The clip has no audible soundtrack."]
        if sound == "off" and stats["has_audio"]:
            # A backup may include its own audio. Remux without re-encoding,
            # and replace only the new file after the video itself passes.
            with tempfile.TemporaryDirectory(dir=p.parent) as td:
                muted = Path(td) / ("video" + p.suffix)
                subprocess.run(
                    [*_NICE, "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-protocol_whitelist", "file",
                     "-i", str(p), "-map", "0:V:0", "-an", "-map_metadata", "-1", "-map_chapters", "-1",
                     "-c:v", "copy", str(muted)],
                    capture_output=True, check=True, timeout=45)
                if muted.stat().st_size < 200_000:
                    return ["Too little video after removing the soundtrack."]
                film_edit.check_motion(muted, seconds)
                muted.replace(p)
                stats.update(has_audio=False, bytes=p.stat().st_size)
        else:
            film_edit.check_motion(p, seconds)
    except film_edit.EditError as exc:
        return [str(exc)]
    except (OSError, subprocess.SubprocessError, ValueError):
        return ["The clip could not be checked for picture and sound."]
    return []


def check(path, kind, aspect=None, job_status=None, **mins):
    p = Path(path) if path else None; reasons, stats = [], {}
    if job_status is not None and str(job_status).lower() not in ("completed", "complete", "succeeded", "success", "done"):
        reasons.append(f"job status is '{job_status}', not completed")
    if p is None or not p.is_file(): return {"ok": False, "reasons": reasons + ["file missing"], "stats": stats}
    size = p.stat().st_size; stats["bytes"] = size
    if size < (50_000 if kind == "image" else 200_000): reasons.append(f"file too small ({size} bytes)")
    if kind == "image":
        r, st = check_image(p, aspect, mins.get("min_long"))
    else:
        try:
            r, st = check_video(p, aspect, mins.get("min_short"), mins.get("min_dur"))
        except (ValueError, TypeError, OSError, subprocess.SubprocessError):
            r, st = ["Could not decode the clip for review."], {}
    reasons += r; stats.update(st)
    if kind == "video" and not reasons and "generated_seconds" in mins:
        reasons += _generated(p, stats, mins["generated_seconds"], mins.get("generated_sound"))
    if kind == "video" and not reasons and mins.get("joined_presenter"):
        try:
            if not stats["has_audio"] or not _audible(p, stats["duration"]):
                reasons.append("The finished presenter video has no audible soundtrack.")
        except (OSError, subprocess.SubprocessError, ValueError):
            reasons.append("Could not verify the finished soundtrack.")
    return {"ok": not reasons, "reasons": reasons, "stats": stats}

def run_with_retries(generate, kind, aspect=None, profile=None, base_extra=None, mins_extra=None, max_retries=None):
    """generate(params) -> (path, job_status, job_id). Tries locked params, then each retry-ladder step (max_retries).
    Returns {"ok": True, "path", "attempts"} or an honest {"ok": False, "attempts": [...reasons...]} without any file.
    26 Nov member renders: base_extra pins the approved tier (image 2k/high, presenter sound on), mins_extra the gate minimums that
    match that tier, max_retries the approval's attempts per ad minus one."""
    q = C.HIGGSFIELD_QUALITY; base = C.locked(kind, aspect, profile) if kind == "video" else C.locked(kind, aspect); attempts = []
    if base_extra: base = {**base, **base_extra}
    mins = {"min_short": C.VIDEO_PROFILES[base["profile"]]["min_short_side"]} if kind == "video" else {}
    if mins_extra: mins.update(mins_extra)
    ladder = [{}] + q[kind]["retry_ladder"][: q["max_retries"] if max_retries is None else max(0, int(max_retries))]
    for step in ladder:
        params = {**base, **step}
        try: path, status, jid = generate(params)
        except Exception as e:
            if getattr(e, "abort", False): raise
            attempts.append({"params": params, "ok": False, "reasons": [f"generation error: {type(e).__name__}: {str(e)[:120]}"]}); continue
        if kind == "video" and base_extra and base_extra.get("sound") in ("on", "off"):
            mins.update(generated_seconds=int(params["duration"]), generated_sound=base_extra["sound"])
        g = check(path, kind, params["aspect_ratio"], status, **mins)
        attempts.append({"params": params, "job_id": jid, **g})
        if g["ok"]: return {"ok": True, "path": str(path), "job_id": jid, "attempts": attempts}
        try: Path(path).unlink()
        except (OSError, TypeError): pass
    return {"ok": False, "attempts": attempts, "message": f"{kind} failed the quality gate after {_pl.n(len(attempts), 'attempt')}; nothing returned"}
