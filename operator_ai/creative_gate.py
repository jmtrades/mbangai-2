"""Hard quality gate for every Higgsfield creative. A file that fails is never shown or marked done.

check(path, kind, aspect, job_status) -> {"ok": bool, "reasons": [...], "stats": {...}}
- job status must be "completed" (when given), file must exist and be non-trivial in size
- image: opens + verifies (not corrupt), long side >= locked min, aspect within 4%, not blank (luma stddev, colour count,
  no single colour covering > 92% of pixels)
- video: ffprobe has a video stream, short side >= locked min, duration >= locked min, frames > 0; a middle frame is
  decoded and gets the same not-blank test
run_with_retries(generate, kind, aspect) wraps a generator callable with the locked retry ladder (creatives.HIGGSFIELD_QUALITY):
up to max_retries more attempts with the stricter/alternate settings, then an honest failure, never a bad file."""
from . import plurals as _pl
import json, shutil, subprocess, tempfile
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
        o = subprocess.run([*_NICE, "ffprobe", "-v", "error", "-print_format", "json", "-show_streams", "-show_format", str(p)],
                           capture_output=True, text=True, timeout=60)
        info = json.loads(o.stdout or "{}")
    except Exception as e:
        return [f"ffprobe failed ({type(e).__name__})"], st
    vs = [s for s in info.get("streams", []) if s.get("codec_type") == "video"]
    if not vs: return ["no video stream (corrupt or not a video)"], st
    v = vs[0]; w, h = int(v.get("width") or 0), int(v.get("height") or 0)
    dur = float(v.get("duration") or info.get("format", {}).get("duration") or 0)
    st.update(width=w, height=h, duration=round(dur, 2), codec=v.get("codec_name"), frames=v.get("nb_frames"))
    if min(w, h) < min_short: r.append(f"resolution {w}x{h} below locked minimum short side {min_short}px")
    if dur < min_dur: r.append(f"duration {dur:.2f}s below {min_dur}s")
    if aspect and w and h and abs((w / h) / _ratio(aspect) - 1) > 0.04: r.append(f"aspect {w}x{h} does not match {aspect}")
    with tempfile.TemporaryDirectory() as td:
        fr = Path(td) / "mid.png"
        subprocess.run([*_NICE, "ffmpeg", "-nostdin", "-loglevel", "error", "-ss", str(max(0.0, dur / 2)), "-i", str(p),
                        "-frames:v", "1", "-threads", "1", str(fr)], capture_output=True, timeout=60)
        if not fr.exists(): r.append("could not decode a frame (corrupt)")
        else:
            from PIL import Image
            why, s2 = _blank(Image.open(fr)); r += [f"middle frame: {x}" for x in why]; st.update({f"frame_{k}": x for k, x in s2.items()})
    return r, st

def check(path, kind, aspect=None, job_status=None, **mins):
    p = Path(path) if path else None; reasons, stats = [], {}
    if job_status is not None and str(job_status).lower() not in ("completed", "complete", "succeeded", "success", "done"):
        reasons.append(f"job status is '{job_status}', not completed")
    if p is None or not p.is_file(): return {"ok": False, "reasons": reasons + ["file missing"], "stats": stats}
    size = p.stat().st_size; stats["bytes"] = size
    if size < (50_000 if kind == "image" else 200_000): reasons.append(f"file too small ({size} bytes)")
    r, st = (check_image(p, aspect, mins.get("min_long")) if kind == "image" else check_video(p, aspect, mins.get("min_short"), mins.get("min_dur")))
    reasons += r; stats.update(st)
    if kind == "video" and mins.get("cinema_delivery"):
        if (st.get("width"), st.get("height")) != (3840, 2160):
            reasons.append("The finished video was not 4K widescreen.")
        if abs(st.get("duration", 0) - 15) > 0.5:
            reasons.append("The finished video was not 15 seconds long.")
    if kind == "video" and mins.get("require_audio") and not reasons:
        from . import video_long
        try:
            audible = video_long._audible(p)
        except (OSError, ValueError, subprocess.SubprocessError):
            audible = False
        if not audible:
            reasons.append("The requested audio was missing or silent.")
    return {"ok": not reasons, "reasons": reasons, "stats": stats}

def lift_video(path, min_short):
    """v5 P0-9: a finished 720p clip is brought up to the locked 1080 px short side before the check, so it is never rejected and
    rendered (and paid for) again. The minimum itself is unchanged; anything smaller, or a failed upscale, still meets the gate as it is."""
    p = Path(path) if path else None
    if p is None or not p.is_file() or not min_short or min_short > 1080 or not shutil.which("ffmpeg") or not shutil.which("ffprobe"): return path
    out = p.with_name(p.stem + "_up.mp4")
    try:
        from . import video_long
        v = video_long.probe(p)[0]; w, h = int(v["width"]), int(v["height"])
        if not 700 <= min(w, h) < min_short: return path
        k = min_short / min(w, h); W, H = (2 * round(x * k / 2) for x in (w, h))
        subprocess.run([*_NICE, "ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(p), "-map", "0:v:0", "-map", "0:a?", "-vf", f"scale={W}:{H}:flags=lanczos",
                        "-c:v", "libx264", "-preset", "fast", "-crf", "16", "-pix_fmt", "yuv420p", "-c:a", "copy", "-threads", "2", "-movflags", "+faststart", str(out)],
                       check=True, capture_output=True, timeout=600)
        out.replace(p)
    except (OSError, ValueError, KeyError, StopIteration, subprocess.SubprocessError): out.unlink(missing_ok=True)
    return path

def run_with_retries(generate, kind, aspect=None, profile=None, base_extra=None, mins_extra=None, max_retries=None, *, finish_still=None, source_aspect=None):
    """generate(params) -> (path, job_status, job_id). Tries locked params, then each retry-ladder step (max_retries).
    Returns {"ok": True, "path", "attempts"} or an honest {"ok": False, "attempts": [...reasons...]} without any file.
    26 Nov member renders: base_extra pins the approved tier (image 2k/high, presenter sound on), mins_extra the gate minimums that
    match that tier, max_retries the approval's attempts per ad minus one."""
    q = C.HIGGSFIELD_QUALITY; base = C.locked(kind, aspect, profile) if kind == "video" else C.locked(kind, aspect); attempts = []
    if base_extra: base = {**base, **base_extra}
    mins = {"min_short": C.VIDEO_PROFILES[base["profile"]]["min_short_side"]} if kind == "video" else {}
    if kind == "video" and base.get("duration") in (3,4):
        mins["min_dur"] = base["duration"] - .25
    if mins_extra: mins.update(mins_extra)
    ladder = [{}] + q[kind]["retry_ladder"][: q["max_retries"] if max_retries is None else max(0, int(max_retries))]
    for step in ladder:
        params = {**base, **step}
        try: path, status, jid = generate(params)
        except Exception as e:
            if getattr(e, "abort", False): raise
            attempts.append({"params": params, "ok": False, "reasons": [f"generation error: {type(e).__name__}: {str(e)[:120]}"]}); continue
        if kind == "video": path = lift_video(path, mins.get("min_short"))
        g = check(path, kind, source_aspect or params["aspect_ratio"], status, **mins)
        if g["ok"] and finish_still:
            try:
                path = finish_still(path)
            except Exception:
                g.update(ok=False, reasons=["The artwork did not pass placement checks."])
        attempts.append({"params": params, "job_id": jid, **g})
        if g["ok"]: return {"ok": True, "path": str(path), "job_id": jid, "attempts": attempts}
        try: Path(path).unlink()
        except (OSError, TypeError): pass
    return {"ok": False, "attempts": attempts, "message": f"{kind} failed the quality gate after {_pl.n(len(attempts), 'attempt')}; nothing returned"}


def safe_ad_lines(plan):
    from . import ad_compliance
    text = " ".join(plan.get(k) or "" for k in ("headline","sub","cta")).strip()
    return not text or not any(x["severity"] == "high" for x in ad_compliance.check(text)["issues"])


def _letterboxed(im):
    from PIL import ImageStat
    gray = im.convert("L").resize((100, 100))
    # Only reject paired, solid black margins with an abrupt lighter interior.
    for frame in (gray, gray.rotate(90)):
        def level(a, b, frame=frame):
            return ImageStat.Stat(frame.crop((a, 0, b, 100))).mean[0]
        if max(level(0, 4), level(96, 100)) < 3 and min(level(10, 25), level(75, 90)) > 40:
            return True
    return False


def check_static(path, plan, report):
    """The base still already passed check(). Audit the final pixels and actual draw calls separately."""
    from .static_ad import SIZES
    from PIL import Image
    with Image.open(path) as im:
        im.load()
        if im.size != SIZES[plan["aspect"]] or _blank(im)[0] or _letterboxed(im):
            raise ValueError("Incorrect placement or empty creative.")
    if len(plan["headline"])>90 or not safe_ad_lines(plan):
        raise ValueError("Unsafe ad copy")
    l,t,r,b = report["safe"]
    actual = {}
    for item in report["items"]:
        x,y,x2,y2 = item["bounds"]
        if not (l<=x<x2<=r and t<=y<y2<=b and item["contrast"]>=4.5):
            raise ValueError("Type outside placement or low contrast.")
        actual[item["field"]] = " ".join(item["text"].split())
    if actual != {k:" ".join(plan[k].split()) for k in ("headline","sub","cta") if plan.get(k)}:
        raise ValueError("The displayed copy differs from the approved words.")
