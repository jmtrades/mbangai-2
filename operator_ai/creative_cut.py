"""Ad video cut plans (31 Oct): turn one 'make me a video ad' into a 10-15 s multi-shot ad with a hook overlay, per-shot captions,
a neutral voice-over script and 3 variations, then (only when the owner presses Render) stitch the rendered shots with ffmpeg.

Planning spends no Higgsfield credits. Rendering starts one Higgsfield job per shot, so it is a separate, owner-only action.
Every line goes through the same claim scrubs as the rest of the agent: no income, results, testimonials, before/after or scarcity."""
import json, os, re, shutil, subprocess, tempfile, threading, time
from pathlib import Path
from . import llm, config

def _font():
    """Bold font file for burned-in text on this OS (shared with video_ads), or None: then text isn't burned and the cut says so."""
    from . import video_ads as VA
    return VA.font_file()
FONT = _font() or ""   # kept for callers that read it; stitch() resolves the font at render time
SIZE = {"9:16": (1080, 1920), "1:1": (1080, 1080), "16:9": (1920, 1080)}
WPS = 2.6   # spoken words per second for a calm read
_L = threading.Lock()

def _store(): return Path(config.DATA_DIR) / "creative_cuts.json"
def _load():
    try: return json.loads(_store().read_text())
    except Exception: return {}
def _save_cut(c):
    with _L:
        d = _load(); d[c["id"]] = c; p = _store(); p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp"); tmp.write_text(json.dumps(d, indent=1)); os.replace(tmp, p)
    return c
def _scope():
    """Which workspace database is bound right now. Cuts live in one shared file, so each one records its workspace and
    is invisible from any other (hard tenant isolation, W6 31 Oct). Cuts saved before this carry no scope: owner workspace."""
    from . import db
    return str(Path(db.path()).resolve())
def _owner_scope():
    from . import db
    return str(Path(db.DB).resolve())
def get(cid):
    c = _load().get(cid)
    if not c: return None
    if "scope" not in c:   # saved before scoping (owner or pitch-demo workspace): never visible to a client workspace
        from . import tenancy
        return None if tenancy.is_client() else c
    return c if c["scope"] == _scope() else None

def _clean(t, n=160):
    from . import mbang, agent
    t = re.sub(r"\s+", " ", str(t or "")).strip()
    t = mbang._de_before_after(mbang._scrub_claims(mbang._deurge(t)))
    return agent.safe(t)[:n].strip()

def fallback_plan(offer, niche, aspect="9:16"):
    shots = [
        {"secs": 4, "prompt": f"Close-up of a cluttered desk with sticky notes and an overflowing inbox on a laptop, cool morning light, slow push-in, aimed at {niche}. No people, no text.",
         "caption": "Busy every day. Still no plan."},
        {"secs": 5, "prompt": "The same desk now tidy: a single notebook open to a simple three-step plan, warm light, smooth lateral camera move, premium commercial look. No people, no text.",
         "caption": "One clear plan, one step at a time."},
        {"secs": 4, "prompt": "Wide shot of a calm modern workspace at golden hour, laptop showing an abstract upward line, gentle pull-back, shallow depth of field. No people, no text.",
         "caption": f"See how {offer} works."},
    ]
    vo = f"Busy every day but still no plan? {offer} gives {niche} one clear plan, step by step. Tap to see how it works."
    return {"hook": "Busy every day. Still no plan?", "angle": "From chaos to one clear plan", "shots": shots, "vo_script": vo, "cta": "See how it works",
            "variations": [{"angle": "Time back", "hook": "Your week has no gaps left?", "vo_script": f"If your week has no gaps left, {offer} shows {niche} what to drop first."},
                           {"angle": "Clarity", "hook": "Doing everything. Moving nothing?", "vo_script": f"Doing everything and moving nothing? {offer} gives you the one next step."},
                           {"angle": "Simple system", "hook": "Three steps. That's the plan.", "vo_script": f"Three steps, in order. That's how {offer} keeps {niche} focused."}],
            "aspect": aspect}

PLAN_SYS = ("You plan a 10-15 second paid-social VIDEO ad as 3 shots for a text-to-video model (each shot 4-5 s, one continuous camera move, no people, faces, hands, logos, "
            "brand names or on-screen text in the prompt). Pick one in-market buyer, the payoff they seek and one action. "
            "Build the first shot around an obstacle specific to their work. Demonstrate the mechanism visually with relevant props. "
            "Use a consistent setting, light and palette matching the client. Keep the action fixed across hook tests. Write: hook (max 7 words, burned in on screen for the first 2.5 s), a caption per shot (max 8 words, plain), "
            "a voice-over script that fits the total length at about 2.6 words/second (neutral stock voice, says it plainly; never first person as a real person), "
            "a CTA (max 5 words) and 3 variations with a different angle, hook and voice-over each. No income figures, results, testimonials, before/after, guarantees "
            "or scarcity. British spelling. JSON {\"hook\":\"\",\"angle\":\"\",\"shots\":[{\"secs\":4,\"prompt\":\"\",\"caption\":\"\"}],\"vo_script\":\"\",\"cta\":\"\","
            "\"variations\":[{\"angle\":\"\",\"hook\":\"\",\"vo_script\":\"\"}]}")

def plan(req, profile_ctx, offer="the programme", niche="business owners", aspect="9:16", chat=None):
    """A safe, timed cut plan. `chat` lets tests inject a fake model; no Higgsfield call happens here."""
    if chat is None and (llm.available() or llm._proxied()):
        from functools import partial
        from . import member_method
        chat = partial(member_method.writer_chat, member_method.writer_notes("video", req))
    p, ai = None, False
    if chat:
        try:
            out, _ = chat(PLAN_SYS, f"BUSINESS PROFILE: {profile_ctx or '(none saved)'}\nUSER ASKED: {str(req)[:800]}", json_mode=True, max_tokens=900, temperature=0.7)
            if isinstance(out, dict) and len(out.get("shots") or []) >= 2: p, ai = out, True
        except Exception: p = None
    p = p or fallback_plan(offer, niche, aspect)
    shots = []
    for s in (p.get("shots") or [])[:4]:
        if not isinstance(s, dict): continue
        try: secs = max(3, min(6, int(float(s.get("secs") or 4))))
        except (ValueError, TypeError, OverflowError): secs = 4
        pr = _clean(s.get("prompt"), 600)
        if len(pr.split()) < 6: continue
        shots.append({"n": len(shots) + 1, "secs": secs, "prompt": pr, "caption": _clean(s.get("caption"), 60)})
    if len(shots) < 2: return plan(req, profile_ctx, offer, niche, aspect, chat=lambda *a, **k: (None, None))
    total = sum(s["secs"] for s in shots)
    while total > 15: big = max(shots, key=lambda s: s["secs"]); big["secs"] -= 1; total -= 1
    while total < 10: shots[-1]["secs"] += 1; total += 1
    vo = _fit(_clean(p.get("vo_script"), 400), total)
    var = [{"angle": _clean(v.get("angle"), 60), "hook": _clean(v.get("hook"), 60), "vo_script": _fit(_clean(v.get("vo_script"), 400), total)}
           for v in (p.get("variations") or [])[:3] if v.get("hook")]
    return {"hook": _clean(p.get("hook"), 60), "angle": _clean(p.get("angle"), 120), "shots": shots, "duration": total, "vo_script": vo, "vo_words": len(vo.split()),
            "cta": _clean(p.get("cta"), 40), "variations": var, "aspect": aspect if aspect in SIZE else "9:16", "ai": ai}

def _fit(text, secs):
    """Trim the voice-over to what a calm read fits in the cut (whole sentences first, then words)."""
    words = text.split(); cap = int(secs * WPS)
    if len(words) <= cap: return text
    out = ""
    for s in re.split(r"(?<=[.?!])\s+", text):
        if len((out + " " + s).split()) > cap: break
        out = (out + " " + s).strip()
    return out or " ".join(words[:cap]).rstrip(",;:") + "."

def new_cut(plan_, user):
    cid = f"cut{int(time.time() * 1000)}"
    return _save_cut({"id": cid, "user": user, "scope": _scope(), "plan": plan_, "status": "planned", "created": time.time(), "jobs": [], "file": None, "message": "",
                      "estimate": cost_estimate(plan_)})

def cost_estimate(plan_):
    """What pressing Render would spend, stated before anyone presses it: one paid Higgsfield video job per shot (no job starts here).
    `credits` is the locked per-job figure from creatives.HIGGSFIELD_QUALITY when present; None means the price is unknown, never 0."""
    shots = (plan_ or {}).get("shots") or []
    try:
        from . import creatives as C
        per = C.HIGGSFIELD_QUALITY.get("video", {}).get("credits")
    except Exception: per = None
    n = len(shots)
    return {"provider": "higgsfield", "jobs": n, "seconds": sum(int(s.get("secs") or 0) for s in shots), "credits_per_job": per,
            "credits_total": (round(per * n, 2) if isinstance(per, (int, float)) else None), "outgoing": True, "paid": True,
            "requires": "the owner presses Render (one-tap approval); planning alone spends nothing"}

def capabilities():
    from . import video_ads as VA
    return VA.capabilities()

# ------------------------------------------------------------------ stitching (ffmpeg, local, free)
def _ff(args, timeout=240, cwd=None):
    if not shutil.which("ffmpeg"): raise RuntimeError("ffmpeg: unavailable")
    r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args], capture_output=True, text=True, timeout=timeout, cwd=cwd)
    if r.returncode != 0: raise RuntimeError("ffmpeg: " + r.stderr[-400:])

def _txt(d, name, text):
    """Caption text file inside the working dir; the filter graph refers to it by its bare name (cwd=d), which is the only form that
    survives on every OS (absolute Windows paths with drive colons break inside filter option strings)."""
    (Path(d) / name).write_text(text or " ", encoding="utf-8"); return name

def _wrap_lines(text, width):
    out, line = [], ""
    for w in (text or "").split():
        if len(line) + len(w) + 1 > width and line: out.append(line); line = w
        else: line = (line + " " + w).strip()
    if line: out.append(line)
    return "\n".join(out)

def stitch(clips, plan_, out_path, vo_audio=None):
    """clips: one local video file per shot (same order as plan['shots']). Burns the hook (first 2.5 s) and each shot's caption,
    lays the voice-over under it (or a silent track), returns {"path", "duration"}. Pure ffmpeg; no network."""
    if not shutil.which("ffmpeg"): raise RuntimeError("ffmpeg: unavailable")
    W, H = SIZE.get(plan_.get("aspect") or "9:16", SIZE["9:16"])
    shots = plan_["shots"][:len(clips)]
    fs_cap, fs_hook = int(W * 0.052), int(W * 0.074)
    font = _font(); burned = bool(font)
    with tempfile.TemporaryDirectory() as d:
        if font: shutil.copy(font, Path(d) / "font.ttf")   # relative names only inside the filter graph (cwd=d)
        parts = []
        for i, (clip, s) in enumerate(zip(clips, shots)):
            part = f"p{i}.mp4"; cap = _txt(d, f"c{i}.txt", _wrap_lines(s.get("caption") or "", 26))
            vf = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,fps=30"
            if burned:
                vf += (f",drawtext=fontfile=font.ttf:textfile={cap}:fontsize={fs_cap}:fontcolor=white:line_spacing=10:box=1:boxcolor=black@0.55:boxborderw=22:"
                       f"x=(w-text_w)/2:y=h*0.78-text_h/2")
                if i == 0 and plan_.get("hook"):
                    hook = _txt(d, "hook.txt", _wrap_lines(plan_["hook"], 18))
                    vf += (f",drawtext=fontfile=font.ttf:textfile={hook}:fontsize={fs_hook}:fontcolor=black:line_spacing=12:box=1:boxcolor=white@0.92:boxborderw=28:"
                           f"x=(w-text_w)/2:y=h*0.16:enable='lt(t,2.5)'")
            _ff(["-stream_loop", "-1", "-i", str(Path(clip).resolve()), "-t", str(s["secs"]), "-vf", vf, "-an", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", part], cwd=d)
            parts.append(part)
        (Path(d) / "list.txt").write_text("".join(f"file '{p}'\n" for p in parts))   # concat resolves names beside the list file
        _ff(["-f", "concat", "-safe", "0", "-i", "list.txt", "-c", "copy", "v.mp4"], cwd=d)
        total = sum(s["secs"] for s in shots)
        audio = ["-i", str(Path(vo_audio).resolve())] if vo_audio else ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo"]
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        _ff(["-i", "v.mp4", *audio, "-filter_complex", f"[1:a]apad,atrim=0:{total}[a]", "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "128k",
             "-t", str(total), "-movflags", "+faststart", str(Path(out_path).resolve())], cwd=d)
    dur = probe_duration(out_path)
    if dur is None or not Path(out_path).exists() or Path(out_path).stat().st_size < 1000:   # the file must exist and open before anyone calls it done
        raise RuntimeError("the stitched file did not open (ffprobe)")
    return {"path": str(out_path), "duration": dur, "text_burned": burned,
            "limits": [] if burned else ["No font on this server: the hook and captions were NOT burned in (the voice-over still carries them)."]}

def probe_duration(p):
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)], capture_output=True, text=True, timeout=30)
        return round(float(r.stdout.strip()), 2)
    except Exception: return None

# ------------------------------------------------------------------ render (owner-only; spends one Higgsfield job per shot)
def render(cid, user, start=None, wait=None, tts=None):
    """Start one Higgsfield job per shot, wait, then stitch with a neutral voice-over. start/wait/tts are injectable for tests.
    With no credits, the first job comes back no_credits and the cut stops there: nothing else is started."""
    from . import creative_jobs, voice
    from . import creatives as C
    start = start or creative_jobs.start; wait = wait or _wait_job; tts = tts or voice.tts
    c = get(cid)
    if not c or c["user"] != user: raise PermissionError("not your cut")
    pl = c["plan"]
    if not shutil.which("ffmpeg"):   # checked BEFORE any paid job starts: no credits are spent on shots this box can't stitch
        c.update(status="blocked", message="ffmpeg: unavailable on this server, so nothing was rendered and no Higgsfield credits were spent.",
                 capabilities={"ffmpeg": "unavailable"}); return _save_cut(c)
    c.update(status="rendering", message="Rendering the shots", jobs=[], estimate=cost_estimate(pl)); _save_cut(c)
    clips = []
    for s in pl["shots"]:
        kw = {"user": user}
        try:
            import inspect as _ins
            if "fallback" in _ins.signature(start).parameters:
                kw["fallback"] = False
        except (TypeError, ValueError):
            pass
        j = start("video", pl["aspect"], s["prompt"], **kw)
        c["jobs"].append({"n": s["n"], "id": j.get("id"), "status": j.get("status")}); _save_cut(c)
        if j.get("status") in ("needs_key", "cap", "busy", "no_credits", "failed", "spend_blocked"):
            from . import creative_jobs as _cj
            msg = j.get("message") or _cj.VIDEO_HOLD
            c.update(status=j["status"], message=msg); return _save_cut(c)
        j = wait(j)
        c["jobs"][-1]["status"] = j.get("status"); _save_cut(c)
        if j.get("status") != "done" or not j.get("file"):
            c.update(status="no_credits" if j.get("status") == "no_credits" else "failed", message=j.get("message") or "A shot didn't pass the quality check."); return _save_cut(c)
        clips.append(str(Path(C.FILES) / j["file"]))
    vo = None
    try:
        audio, mime = tts(pl["vo_script"])
        vo = str(Path(C.FILES) / f"{cid}_vo.{'wav' if 'wav' in mime else 'mp3'}"); Path(vo).write_bytes(audio)
    except Exception: vo = None   # captions still carry the message; never block the cut on the voice
    out = Path(C.FILES) / f"{cid}.mp4"
    try: r = stitch(clips, pl, out, vo)
    except Exception:
        c.update(status="failed", message="The stitch step failed; the single shots are still in the library."); _save_cut(c); raise
    burned = r.get("text_burned", True)
    msg = ("Ready: hook, captions" + (" and voice-over" if vo else "") + " burned in.") if burned else ("Ready" + (" with voice-over" if vo else "") + ", but no text was burned in (no font on this server).")
    c.update(status="done", file=out.name, duration=r["duration"], voice=bool(vo), text_burned=burned, limits=r.get("limits") or [], message=msg,
             modalities_accessed=["generate", "edit", "probe"])
    return _save_cut(c)

def _wait_job(j, limit=1800):
    from . import creative_jobs
    t0 = time.time()
    while time.time() - t0 < limit:
        j = creative_jobs.get(j["id"]) or j
        if j.get("status") not in ("queued", "generating", "checking"): return j
        time.sleep(6)
    return {**j, "status": "failed"}

def public(c):
    if not c: return None
    out = {k: c.get(k) for k in ("id", "status", "message", "plan", "jobs", "duration", "voice", "created", "estimate", "text_burned", "limits", "modalities_accessed", "capabilities")}
    if c.get("file"): out["url"] = f"/api/assistant/creatives/{c['file']}"
    return out
