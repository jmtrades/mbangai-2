"""Video ad pipeline: one raw video in chat -> transcribed with word timestamps -> the strongest hook moments -> auto-edited
variants (hook-first cuts, 9:16 / 1:1 / 4:5 crops, burned-in captions, fillers + dead air removed, 15/30/60s lengths, on-screen
hook text, a thumbnail) -> guarded copy per variant -> an A/B hook test queued behind the owner's one-tap approval (practice
account unless the owner connected Meta and switched live on).

Everything heavy runs under `nice -n 15` with a couple of ffmpeg threads, one render at a time, so a live demo on the same box
stays smooth. Files stay in the workspace's own folder; nothing is uploaded anywhere until the launch is approved."""
import contextvars, json, math, os, re, secrets, shutil, subprocess, tempfile, threading, time
from pathlib import Path
from . import config

import logging
log = logging.getLogger("operator.video_ads")
NICE = ["nice", "-n", "15"] if shutil.which("nice") and os.name != "nt" else []   # Windows: Git's MSYS `nice` rewrites quotes/backslashes in ffmpeg filter args, so run plain
THREADS = os.environ.get("OPERATOR_FFMPEG_THREADS", "2")
MIN_SECS = 3.0
MAX_SECS = 15 * 60                       # longer sources: the first 15 minutes are used (and the card says so)
MAX_BYTES = 1024 * 1024 * 1024           # 1 GB upload cap (the audio sent to speech-to-text is a small mp3, not the video)
VIDEO_EXT = {"mp4", "mov", "m4v", "mkv", "webm", "avi"}
ASPECTS = {"9:16": (1080, 1920), "1:1": (1080, 1080), "4:5": (1080, 1350)}
LENGTHS = (15, 30, 60)
FILLERS = {"um", "uh", "er", "erm", "ah", "uhm", "umm", "hmm", "mm", "uhh"}
GAP_KEEP = 0.35                          # pauses longer than this are cut (dead air)
PAD = 0.06
RENDER_LOCK = threading.Semaphore(1)     # one render on the box at a time
_JOBS = {}

# ------------------------------------------------------------------ toolchain: honest about what this box can do
# A review or an edit may only claim the modalities it really used. "generate" is never set here: this module edits footage the
# member uploaded; paid generation lives behind its own approval (creative_cut.render / media_video) and is never auto-called.
MODALITIES = ("probe", "transcript", "audio", "visual", "edit", "generate")   # v4: "audio" = pause detection without a transcript
_FONT_CANDIDATES = ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
                    "C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/arial.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/Library/Fonts/Arial Bold.ttf")
_FONT_FAMILY = {"DejaVuSans-Bold.ttf": "DejaVu Sans", "LiberationSans-Bold.ttf": "Liberation Sans", "arialbd.ttf": "Arial", "arial.ttf": "Arial", "Arial Bold.ttf": "Arial"}

def font_file():
    """A bold TrueType file ffmpeg can burn text with on this OS (OPERATOR_FONT_FILE overrides), else None: then no text is burned and the result says so."""
    env = os.environ.get("OPERATOR_FONT_FILE", "").strip()
    for f in ([env] if env else []) + list(_FONT_CANDIDATES):
        if f and os.path.exists(f): return f
    return None

FONT_NAME = _FONT_FAMILY.get(os.path.basename(font_file() or ""), "DejaVu Sans")

def capabilities():
    """What the media toolchain on this server can really do. `ffmpeg: unavailable` means probing/rendering is BLOCKED, never faked."""
    ff, fp, font = shutil.which("ffmpeg"), shutil.which("ffprobe"), font_file()
    return {"ffmpeg": "available" if ff else "unavailable", "ffprobe": "available" if fp else "unavailable", "font": font, "nice": bool(NICE),
            "can_probe": bool(fp), "can_render": bool(ff), "can_burn_text": bool(ff and font)}

class VideoError(Exception):
    def __init__(self, msg, fix="", kind="error"):
        super().__init__(msg); self.msg, self.fix, self.kind = msg, fix, kind

def require_tools(*names):
    missing = [n for n in names if not shutil.which(n)]
    if missing: raise VideoError(f"The video tools aren't installed on this server ({', '.join(missing)}: unavailable), so I can't open or edit media here.",
                                 "Install ffmpeg (it includes ffprobe) and try again.", "tools")

def _run(cmd, timeout=600, cwd=None):
    require_tools(cmd[0])
    return subprocess.run(NICE + cmd, capture_output=True, timeout=timeout, cwd=cwd)

def _ff(args, timeout=900, cwd=None):
    r = _run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *args], timeout, cwd=cwd)
    if r.returncode != 0: raise VideoError("The video edit failed.", "Try a different export of the video (H.264 MP4).", "render") from RuntimeError(r.stderr.decode("utf-8", "replace")[-600:])
    return r

# ------------------------------------------------------------------ probe
def probe(path):
    """Streams, duration, size; raises VideoError for the cases the chat explains (not a video, damaged, too short)."""
    p = Path(path)
    if not p.exists(): raise VideoError("That file isn't on disk any more (expired or never finished uploading).", "Attach it again.", "missing")
    if p.stat().st_size < 1000: raise VideoError("That file is empty or didn't finish uploading.", "Upload it again.", "empty")
    r = _run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(p)], 60)
    try: j = json.loads(r.stdout or b"{}")
    except Exception: j = {}
    streams = j.get("streams") or []
    v = next((s for s in streams if s.get("codec_type") == "video" and not (s.get("disposition") or {}).get("attached_pic")), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if r.returncode != 0 or not j.get("format"):
        raise VideoError("I can't read that file as a video. It may be damaged or an unusual format.", "Export it again as an MP4 (H.264) or MOV and re-upload.", "format")
    if not v:
        raise VideoError("That file has no picture, only sound." if a else "That file has no video in it.",
                         "Attach the video itself (MP4 or MOV). For a voice-only recording, ask me to review the call instead.", "no_video")
    try: dur = float(j["format"].get("duration") or v.get("duration") or 0)
    except Exception: dur = 0.0
    if dur <= 0: raise VideoError("That video has no length I can read. It may be damaged.", "Export it again as an MP4 and re-upload.", "format")
    if dur < MIN_SECS: raise VideoError(f"That clip is only {dur:.1f}s, too short to cut into ads.", "Upload a clip of at least 5 seconds (15-90s of you talking works best).", "too_short")
    w, h = int(v.get("width") or 0), int(v.get("height") or 0)
    rot = 0
    for sd in v.get("side_data_list") or []:
        if "rotation" in sd: rot = int(float(sd["rotation"]))
    rot = int((v.get("tags") or {}).get("rotate") or rot)
    if abs(rot) % 180 == 90: w, h = h, w
    return {"duration": round(dur, 3), "width": w, "height": h, "has_audio": bool(a), "vcodec": v.get("codec_name"),
            "bytes": p.stat().st_size, "trimmed": dur > MAX_SECS, "used": round(min(dur, MAX_SECS), 3)}

def audio_stats(path, secs=None):
    """Mean/max loudness (dB). Quiet = no usable sound; loud but wordless = music."""
    r = _run(["ffmpeg", "-nostdin", "-hide_banner", "-threads", THREADS, "-i", str(path), "-t", str(int(secs or MAX_SECS)), "-vn", "-af", "volumedetect", "-f", "null", "-"], 300)
    t = r.stderr.decode("utf-8", "replace")
    def g(k):
        m = re.search(rf"{k}:\s*(-?[\d.]+|-inf) dB", t)
        return -99.0 if not m or m.group(1) == "-inf" else float(m.group(1))
    return {"mean": g("mean_volume"), "max": g("max_volume")}

def scene_changes(path, secs):
    """Timestamps of visual cuts (low-res pass), used to pick hook starts when there is no speech."""
    r = _run(["ffmpeg", "-nostdin", "-hide_banner", "-threads", THREADS, "-t", str(int(secs)), "-i", str(path), "-an",
              "-vf", "scale=240:-2,select='gt(scene,0.30)',showinfo", "-f", "null", "-"], 300)
    return sorted({round(float(m), 2) for m in re.findall(r"pts_time:([\d.]+)", r.stderr.decode("utf-8", "replace"))})

def speech_segments(path, secs, noise_db=-32, min_silence=0.35, min_len=0.5):
    """v4 L-W1: spoken stretches between natural pauses (ffmpeg silencedetect), for cutting without a transcript."""
    r = _run(["ffmpeg", "-nostdin", "-hide_banner", "-threads", THREADS, "-t", str(int(math.ceil(secs))), "-i", str(path), "-vn",
              "-af", f"silencedetect=noise={noise_db}dB:d={min_silence}", "-f", "null", "-"], 300)
    t = r.stderr.decode("utf-8", "replace")
    starts = [float(x) for x in re.findall(r"silence_start:\s*(-?[\d.]+)", t)]
    ends = [float(x) for x in re.findall(r"silence_end:\s*([\d.]+)", t)]
    segs, cur = [], 0.0
    for i, st in enumerate(starts):
        st = max(0.0, st)
        if st - cur >= min_len: segs.append((round(cur, 3), round(st, 3)))
        cur = ends[i] if i < len(ends) else secs
    if secs - cur >= min_len: segs.append((round(cur, 3), round(float(secs), 3)))
    return segs

# ------------------------------------------------------------------ transcribe (word timestamps)
def _extract_audio(path, secs):
    d = tempfile.mkdtemp(prefix="va-"); out = Path(d) / "a.mp3"
    _ff(["-threads", THREADS, "-i", str(path), "-t", str(int(math.ceil(secs))), "-vn", "-ac", "1", "-ar", "16000", "-b:a", "48k", str(out)], 600)
    return out

def xai_words(mp3_path):
    """xAI speech-to-text with word timings; fillers kept (filler_words=true) so the editor can cut them."""
    import httpx
    from . import llm, voice
    if not voice.available(): raise VideoError("Captions need speech-to-text, which isn't switched on for your workspace yet.", "I've cut your clip on its natural pauses instead; nothing is charged until you tap Go ahead.", "stt_off")
    if voice._usage().get("stt_s", 0) >= voice.STT_DAILY_S: raise VideoError("Today's speech-to-text allowance is used up, so there are no captions today.", "I've cut your clip on its natural pauses instead; nothing is charged until you tap Go ahead.", "stt_cap")
    from . import ai_ledger
    try:   # Package 42: paid speech-to-text behind the mandatory spend gate (worst case from the mp3 size, actual seconds committed)
        with ai_ledger.charge("xai", voice.STT_MODEL, "audio_second", max(1.0, Path(mp3_path).stat().st_size / 2000.0), purpose="stt") as ch:
            with open(mp3_path, "rb") as f:
                ch.sent()
                try:
                    r = httpx.post(f"{voice.BASE}/stt", headers={"Authorization": f"Bearer {llm._load_key()}"}, timeout=600,
                                   data={"model": voice.STT_MODEL, "language": "en", "filler_words": "true"}, files={"file": ("audio.mp3", f, "audio/mpeg")})
                except (httpx.ConnectError, httpx.ConnectTimeout) as ex:
                    ch.not_billed(f"connection never established ({type(ex).__name__})"); raise
            if r.status_code >= 500: ch.outcome_unknown(f"HTTP {r.status_code}")
            elif r.status_code >= 400: ch.not_billed(f"HTTP {r.status_code}: refused")
            else:
                try: secs = float(r.json().get("duration") or 0)
                except Exception: secs = 0.0
                if secs > 0: ch.settle(ai_ledger.estimate_units(voice.STT_MODEL, secs), {"seconds": secs})
                else: ch.outcome_unknown("no duration in the reply: cannot price")
    except ai_ledger.LedgerHeld as e:
        # v4 L-W1: the ledger detail (model, pricing state) goes to the owner log only; the member gets plain words
        try:
            from . import db as _db; _db.audit("system", "stt_spend_blocked", "video_ads", ai_ledger.blocked_message(e)[:300])
        except Exception: pass
        ve = VideoError("Captions need speech-to-text, which isn't switched on for your workspace yet.", "I've cut your clip on its natural pauses instead; nothing is charged until you tap Go ahead.", "stt_spend_blocked")
        ve.detail = ai_ledger.blocked_message(e)   # owner/audit only; never shown to a member
        raise ve from None
    if r.status_code >= 400: raise VideoError("Speech-to-text hit a snag, so there are no captions this time.", "I've cut your clip on its natural pauses instead; nothing is charged until you tap Go ahead.", "stt_failed")
    j = r.json(); voice._bump(stt_s=float(j.get("duration") or 0), stt_n=1)
    words = [{"w": str(w.get("text") or w.get("word") or "").strip(), "s": float(w.get("start") or 0), "e": float(w.get("end") or 0)}
             for w in (j.get("words") or []) if str(w.get("text") or w.get("word") or "").strip()]
    return {"text": (j.get("text") or "").strip(), "words": words, "duration": j.get("duration")}

STT = None   # tests inject a fake: fn(mp3_path) -> {"text", "words"}

def transcribe(path, info, cache=None):
    """{"text","words":[{w,s,e}],"source"}; cached beside the upload so a re-cut never pays for speech-to-text twice."""
    if cache and Path(cache).exists():
        try: return json.loads(Path(cache).read_text())
        except Exception: pass
    if not info.get("has_audio"): out = {"text": "", "words": [], "source": "no_audio"}
    else:
        mp3 = _extract_audio(path, info["used"])
        try: out = {**(STT or xai_words)(str(mp3)), "source": "stt"}
        finally: shutil.rmtree(mp3.parent, ignore_errors=True)
        out["words"] = [w for w in out.get("words") or [] if w["e"] > w["s"] and w["s"] < info["used"]]
    if cache: Path(cache).write_text(json.dumps(out))
    return out

def plain_text(words): return re.sub(r"\s+", " ", " ".join(w["w"] for w in words if _norm(w["w"]) not in FILLERS)).strip()

# ------------------------------------------------------------------ speech kind + sentences
def classify(info, tr, path):
    """speech | music | silent: decides between a captioned hook cut and a music cut with on-screen hook text."""
    n, dur = len(tr.get("words") or []), info["used"]
    if not info.get("has_audio"): return "silent"
    if n >= max(4, dur * 0.4): return "speech"
    lv = audio_stats(path, dur)
    if lv["max"] < -45 or lv["mean"] < -55: return "silent"
    return "music" if n < max(4, dur * 0.4) else "speech"

def _norm(w): return re.sub(r"[^a-z0-9']", "", (w or "").lower())

def sentences(words, gap=0.7):
    out, cur = [], []
    for i, w in enumerate(words):
        cur.append(w)
        nxt = words[i + 1] if i + 1 < len(words) else None
        end = re.search(r"[.?!]['\"]?$", w["w"]) or nxt is None or (nxt["s"] - w["e"]) > gap
        if end or len(cur) >= 40:
            spoken = [x for x in cur if _norm(x["w"]) not in FILLERS]
            if spoken:
                txt = re.sub(r"\s+", " ", " ".join(x["w"] for x in spoken)).strip()
                out.append({"i": len(out), "s": spoken[0]["s"], "e": spoken[-1]["e"], "text": txt, "words": cur})
            cur = []
    return out

# ------------------------------------------------------------------ hooks
INTERRUPT = re.compile(r"^(?:stop|here'?s (?:why|what|the (?:truth|mistake|problem|catch))|the truth|the (?:biggest|real|number one|#1)|most (?:people|coaches)|why|what if|imagine|nobody|no one|"
                       r"if you(?:'re| are)|you(?:'re| are)|don'?t|never|forget|this is (?:why|the)|i was|i used to|the mistake|the secret|ever)\b", re.I)
CONTRAST = re.compile(r"\b(?:but|instead|without|actually|wrong|mistake|myth|truth|nobody|never|stop)\b", re.I)
MIDTHOUGHT = re.compile(r"^(?:then|and|so|but|that|it|also|next|because|after that|you pick|first,)\b", re.I)
_LEADFILL = re.compile(r"^(?:(?:um+|uh+|erm+|er|ah+|like|so|okay|ok|well|right)[,.]?\s+)+", re.I)
def defill(t): return re.sub(r"\s{2,}", " ", re.sub(r"\b(?:um+|uh+|erm+)\b[,.]?\s*", "", _LEADFILL.sub("", t.strip()))).strip()
CTA_LINE = re.compile(r"\b(?:tap|click|link|button|below|dm me|comment|sign up|subscribe|book (?:a|your)|grab (?:it|the|your)|download|follow (?:me|for))\b", re.I)
INTRO = re.compile(r"^(?:this is an? (?:demo|test|quick|short)?\s*(?:test |demo )?video|hi\b|hey\b|hello\b|welcome|in this video|today i|so,? today|my name is|thanks for)", re.I)
PAIN = re.compile(r"\b(?:no|zero|still|struggl\w*|stuck|problem|can'?t|waste\w*|losing|lose|nobody|tired of|frustrat\w*)\b", re.I)
# Lines that could open any video: no subject, no pain, no promise. They read as filler in the first 2 seconds.
GENERIC = re.compile(r"^(?:here'?s (?:the thing|the deal|how it works|what (?:i|we) (?:do|did)|my point)|the thing is|let me (?:explain|tell you|show you)|listen( up)?|"
                     r"check (?:this|it) out|let'?s (?:go|get (?:into it|started)|dive in|talk about (?:it|this))|you know what|look|okay|right|"
                     r"so,? (?:yeah|anyway)|anyway|that'?s (?:it|all|the thing)|it'?s (?:simple|easy|that simple)|trust me|think about it)[.!?,]*$", re.I)
_STOP = set("a an the and or but so to of for in on at it its it's is are was be this that these those here there what how why who i you we they me my your our "
            "do does did just really very thing things it's here's let's let me show tell explain look listen okay ok right know yeah".split())
def content_words(t): return [w for w in re.findall(r"[a-z']+", t.lower()) if w not in _STOP and len(w) > 2]
BANNED = re.compile(r"(?:£|\$|€)\s?\d|\b\d+\s?(?:k|grand|figures?)\b|\b(?:guarantee|guaranteed|get rich|quit your job|passive income|overnight)\b", re.I)

def score(sent, n_total):
    t = defill(sent["text"]); words = len(t.split())
    s, why = 0.0, []
    if t.rstrip().endswith("?"): s += 3; why.append("asks a question the viewer wants answered")
    if re.search(r"\byou(?:r|'re|'ll)?\b", t, re.I): s += 2; why.append("speaks straight to the viewer")
    if INTERRUPT.search(t): s += 2; why.append("opens with a pattern-interrupt")
    if CONTRAST.search(t): s += 1; why.append("sets up a contrast or myth")
    if PAIN.search(t): s += 1.5; why.append("names a problem the viewer already feels")
    if CTA_LINE.search(t): s -= 5; why = [w for w in why if "pattern" not in w]   # a closing call to action, not an opener
    if INTRO.search(t): s -= 4; why = []                                           # throat-clearing / meta intro
    if re.search(r"\b\d+\b|\b(?:three|five|seven|ten)\b", t, re.I): s += 1; why.append("promises something specific")
    if GENERIC.search(t) or len(content_words(t)) < 2:   # 'Here's the thing.' says nothing on its own
        s -= 5; why = []
    if MIDTHOUGHT.search(t): s -= 2.5   # 'then/and/so…' leans on the line before it, so it can't open an ad
    if 4 <= words <= 16: s += 2; why.append(f"short enough to land in {max(1, round(sent['e'] - sent['s']))}s")
    elif words == 3 and len(content_words(t)) >= 2: s += 1; why.append("punchy at three words")
    elif words < 3: s -= 2
    else: s -= min(3, (words - 16) / 4)
    if n_total and sent["i"] <= max(1, n_total // 4): s += 1.5; why.append("comes early, where the speaker sets up the problem")
    if n_total >= 5 and sent["i"] >= n_total - max(1, n_total // 5): s -= 1   # the closing stretch is usually the pitch
    return round(s, 2), why

def find_hooks(sents, k=5):
    """3-5 non-overlapping hook moments with the reason each was chosen; income/guarantee lines never become hooks."""
    from .creative_cut import _clean
    ranked, skipped = [], []
    for st in sents:
        if BANNED.search(st["text"]): skipped.append({"text": st["text"][:120], "why": "skipped: sounds like an income or results claim"}); continue
        sc, why = score(st, len(sents))
        txt = defill(st["text"]); txt = txt[:1].upper() + txt[1:]
        ranked.append({**{x: st[x] for x in ("i", "s", "e")}, "text": txt, "score": sc, "why": why})
    ranked.sort(key=lambda h: (-h["score"], h["s"]))
    ranked = _dedupe(ranked)   # people repeat their best line (and looped/re-recorded takes repeat everything): one hook per idea
    MIN_HOOK = 2.0   # below this a line reads as filler, a mid-thought or a pitch; better 3 strong hooks than 5 padded ones
    good = [h for h in ranked if h["score"] >= MIN_HOOK]
    picks = (good or [h for h in ranked[:1] if h["score"] > -2])[:k]
    if _llm_ok() and len(good) > 3: picks = _llm_rerank(good[:12], k) or picks
    for n, h in enumerate(picks, 1):
        h["n"] = n; h["overlay"] = _clean(_overlay(h["text"]), 60)
        h["reason"] = h.get("reason") or ("Chosen because it " + _join(h["why"][:3]) + "." if h["why"] else "Chosen as the clearest opening line in the video.")
    return picks, skipped

def _dedupe(hooks):
    """Drop a hook whose content words mostly match a stronger one already kept (same line said twice, or a near-identical retake)."""
    kept, seen = [], []
    for h in hooks:
        w = set(content_words(h["text"])) or {h["text"].lower()}
        if any(len(w & o) / max(1, len(w | o)) >= 0.75 for o in seen): continue
        kept.append(h); seen.append(w)
    return kept

def _join(xs): return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]
def _overlay(t):
    w = re.sub(r"[\"“”]", "", t).split()
    return " ".join(w[:7]).rstrip(",;:") + ("…" if len(w) > 7 else "")

def _llm_ok():
    from . import llm
    try: return (llm.available() or llm._proxied()) and not config.DISABLE_LLM
    except Exception: return False

def _ask(system, user, **kw):
    """llm.chat returns (data, cost); always hand back a dict (or raise)."""
    from . import llm
    r = llm.chat(system, user, json_mode=True, **kw)
    if isinstance(r, tuple): r = r[0]
    if isinstance(r, str): r = json.loads(r)
    if not isinstance(r, dict): raise ValueError("not json")
    return r

def _llm_rerank(cands, k):
    lines = "\n".join(f"{c['i']}: {c['text']}" for c in cands)
    try:
        j = _ask("You pick hook lines for short-form video ads (Reels/TikTok). The hook is the first 2-3 seconds. Prefer lines that stop the scroll: a question, a bold "
                     "contrarian statement, a specific promise, speaking to 'you'. Never pick income claims, guarantees or testimonials. Return JSON "
                     '{"picks":[{"i":<sentence id>,"reason":"<one sentence, plain English, why this stops the scroll>"}]} with 3 to 5 picks, best first.',
                     "Never pick generic filler that could open any video ('Here's the thing', 'Let me explain'). "
                     f"Candidate lines (id: text):\n{lines}", max_tokens=500, temperature=0.2)
        by = {c["i"]: c for c in cands}; out = []
        for p in (j.get("picks") or [])[:k]:
            c = by.get(int(p.get("i", -1)))
            if c and c not in out: out.append({**c, "reason": str(p.get("reason") or "")[:200] or None})
        return out if len(out) >= min(3, len(cands)) else None
    except Exception: return None

# ------------------------------------------------------------------ edit plan
def _spans(words, lo=None, hi=None):
    """Kept spans for a run of words: fillers dropped, pauses over GAP_KEEP cut."""
    ws = [w for w in words if _norm(w["w"]) not in FILLERS]
    spans = []
    for w in ws:
        s, e = max(0.0, w["s"] - PAD), w["e"] + PAD
        if spans and s - spans[-1][1] <= GAP_KEEP - 2 * PAD: spans[-1][1] = max(spans[-1][1], e); spans[-1][2].append(w)
        else: spans.append([s, e, [w]])
    return spans

def plan(hook, sents, target, src_dur):
    """Hook sentence first, then the rest in order until the target length; returns clips + remapped caption words."""
    order = [hook["i"]] + [s["i"] for s in sents if s["i"] != hook["i"] and s["s"] >= hook["e"] - 0.05] + [s["i"] for s in sents if s["e"] <= hook["s"] + 0.05]
    clips, cap, t = [], [], 0.0
    for idx in order:
        st = sents[idx]; sp = _spans(st["words"])
        if not sp: continue
        ln = sum(e - s for s, e, _ in sp)
        if clips and t + ln > target + 1.0: 
            if t >= target * 0.8: break
            continue
        for s, e, ws in sp:
            e = min(e, src_dur)
            for w in ws:
                cap.append({"w": w["w"], "s": round(t + max(0, w["s"] - s), 3), "e": round(t + min(e, w["e"]) - s, 3)})
            clips.append((round(s, 3), round(e, 3))); t += e - s
    return {"clips": clips, "duration": round(t, 2), "captions": cap}

def music_plan(start, target, src_dur):
    e = min(src_dur, start + target)
    return {"clips": [(round(start, 3), round(e, 3))], "duration": round(e - start, 2), "captions": []}

def matrix(hooks, speech_secs, kind):
    """Default renders: every hook at its best length in 9:16; the top hook also in 1:1 + 4:5 and at the other lengths. ~9 renders."""
    fits = [L for L in LENGTHS if speech_secs >= L * 0.8] or [0]          # 0 = the full (short) cut
    best = 30 if 30 in fits else max(fits)
    out = [(h["n"], "9:16", best) for h in hooks]
    top = hooks[0]["n"] if hooks else None
    if top is not None:
        out += [(top, "1:1", best), (top, "4:5", best)]
        out += [(top, "9:16", L) for L in fits if L != best]
    seen, res = set(), []
    for x in out:
        if x not in seen: seen.add(x); res.append(x)
    return res

# ------------------------------------------------------------------ render
def _ass_time(t):
    t = max(0.0, t); h, r = divmod(t, 3600); m, s = divmod(r, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"

def _ass_esc(t): return re.sub(r"[{}\\]", "", t).replace("\n", " ")

def ass(captions, overlay, W, H, dur):
    """Captions in 2-3 word chunks at the lower third (clear of the Reels UI) + the hook text up top for the first 2.5s."""
    fs, hs = int(W * 0.068), int(W * 0.062)
    head = (f"[Script Info]\nScriptType: v4.00+\nPlayResX: {W}\nPlayResY: {H}\nWrapStyle: 0\nScaledBorderAndShadow: yes\n\n[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
            f"Style: Cap,{FONT_NAME},{fs},&H00FFFFFF,&H000000FF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,{max(3, fs // 12)},2,2,60,60,{int(H * 0.24)},1\n"
            f"Style: Hook,{FONT_NAME},{hs},&H00111111,&H000000FF,&H00FFFFFF,&H00FFFFFF,-1,0,0,0,100,100,0,0,3,{max(10, hs // 4)},0,8,70,70,{int(H * 0.11)},1\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    ev, chunk = [], []
    def flush():
        if chunk:
            txt = _ass_esc(" ".join(w["w"] for w in chunk)).upper()
            ev.append(f"Dialogue: 0,{_ass_time(chunk[0]['s'])},{_ass_time(max(chunk[-1]['e'], chunk[0]['s'] + 0.3))},Cap,,0,0,0,,{txt}")
            chunk.clear()
    for w in captions:
        if chunk and (len(chunk) >= 3 or w["s"] - chunk[0]["s"] > 1.3 or re.search(r"[.?!,]$", chunk[-1]["w"])): flush()
        chunk.append(w)
    flush()
    if overlay: ev.append(f"Dialogue: 1,{_ass_time(0)},{_ass_time(min(2.5, dur))},Hook,,0,0,0,,{_ass_esc(overlay)}")
    return head + "\n".join(ev) + "\n"

def render(src, info, p, aspect, out_mp4, overlay=None, captions=True):
    W, H = ASPECTS[aspect]; clips = p["clips"]
    with tempfile.TemporaryDirectory(prefix="va-r-") as d:
        sub = Path(d) / "c.ass"; sub.write_text(ass(p["captions"] if captions else [], overlay, W, H, p["duration"]), encoding="utf-8")
        font = font_file(); fontsdir = ""
        if font: shutil.copy(font, Path(d) / "font.ttf"); fontsdir = ":fontsdir=."   # the filter graph sees relative names only (cwd=d)
        fc, cat = [], ""
        for i, (s, e) in enumerate(clips):
            fc.append(f"[0:v]trim={s}:{e},setpts=PTS-STARTPTS[v{i}]")
            if info.get("has_audio"):
                dd = max(0.02, e - s - 0.02)
                fc.append(f"[0:a]atrim={s}:{e},asetpts=PTS-STARTPTS,afade=t=in:d=0.015,afade=t=out:st={dd:.3f}:d=0.015[a{i}]")
                cat += f"[v{i}][a{i}]"
            else: cat += f"[v{i}]"
        n = len(clips); has_a = info.get("has_audio")
        fc.append(f"{cat}concat=n={n}:v=1:a={1 if has_a else 0}[vc]" + ("[ac]" if has_a else ""))
        fc.append(f"[vc]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,fps=30,subtitles=filename=c.ass{fontsdir}[vo]")
        if has_a: args = ["-threads", THREADS, "-i", str(src), "-filter_complex", ";".join(fc), "-map", "[vo]", "-map", "[ac]", "-c:a", "aac", "-b:a", "128k", "-ar", "44100"]
        else: args = ["-threads", THREADS, "-i", str(src), "-f", "lavfi", "-t", str(p["duration"]), "-i", "anullsrc=r=44100:cl=stereo",
                      "-filter_complex", ";".join(fc), "-map", "[vo]", "-map", "1:a", "-c:a", "aac", "-shortest"]
        args += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-threads", THREADS, str(Path(out_mp4).resolve())]
        _ff(args, 1200, cwd=d)
    return out_mp4

def verify_artifact(mp4, thumb=None, planned_duration=None, tolerance=1.5):
    """A rendered cut counts as DONE only if the file exists on disk and opens (ffprobe) at about the planned length, with its thumbnail.
    Returns the probe facts; raises VideoError otherwise, so nothing is ever marked done from a filename."""
    chk = probe(mp4)
    if planned_duration is not None and abs(chk["duration"] - float(planned_duration)) > tolerance:
        raise VideoError(f"The rendered cut is {chk['duration']:.1f}s but the plan was {float(planned_duration):.1f}s.", "Ask me to cut it again.", "verify")
    if thumb is not None and not (Path(thumb).exists() and Path(thumb).stat().st_size > 0):
        raise VideoError("The thumbnail didn't render.", "Ask me to cut it again.", "verify")
    return {k: chk[k] for k in ("duration", "width", "height", "has_audio", "bytes")}

def thumbnail(mp4, out_jpg, at=0.6):
    _ff(["-ss", str(at), "-i", str(mp4), "-frames:v", "1", "-q:v", "3", str(out_jpg)], 120)
    return out_jpg

# ------------------------------------------------------------------ copy
CTA = "Learn More"
_DANGLE = re.compile(r"\s+(?:a|an|the|and|or|but|to|of|for|with|in|on|at|it'?s|is|that|if|you|your|tap|so|still|just|really|every|very|no|get|got)$", re.I)
def _headline(t, limit=48):
    """The hook as a headline: whole words, no dangling 'the/and/tap' at the end, no ellipsis."""
    from .creative_cut import _clean
    t = re.sub(r"[\"“”]", "", t).strip().rstrip(".!")
    first = re.split(r"(?<=[.!?,;:])\s+", t)[0].rstrip(",;:")
    out = first if len(first) <= limit else first[:limit].rsplit(" ", 1)[0]
    while _DANGLE.search(out): out = _DANGLE.sub("", out)
    return _clean(out[:1].upper() + out[1:], limit) or "Watch this first"

TESTIMONIAL = re.compile(r"\b(?:testimonial|clients? (?:say|said|told)|(?:he|she|they|[A-Z][a-z]+) went from|before\s*(?:/|and|&)\s*after|results? (?:like|from) (?:my|our) clients|"
                         r"\d+\s?(?:x|%)\s+(?:more|growth|increase)|\d+\s+(?:clients?|calls?|leads?|sales)\s+(?:in|per|a)\s+\w+|"
                         r"(?:only|just)\s+\d+\s+(?:spots?|places?|seats?)|ends? (?:tonight|soon|at midnight)|last chance|hurry|act now|limited time)\b", re.I)
CTAS = ("Learn More", "Sign Up", "Book Now", "Get Offer", "Watch More")

def copy_flags(text):
    """Why a piece of ad copy can't run: income/result claims, guarantees, testimonials, fake urgency, made-up numbers."""
    from . import runtime, guardrails
    t = text or ""; out = []
    if BANNED.search(t) or runtime.INCOME_CLAIM.search(t): out.append("income or results claim")
    if re.search(r"\bguarantee", t, re.I): out.append("guarantee")
    if TESTIMONIAL.search(t): out.append("testimonial, made-up number or fake urgency")
    try:
        if guardrails.deception_flags(t): out.append("deceptive framing")
    except Exception: pass
    return out

def _template_copy(hook, offer):
    from .creative_cut import _clean
    return {"headline": _headline(hook["text"]) or "Watch this first", "text": _clean(f"{hook['text']} Watch to the end, then tap below to see {offer}.", 220), "cta": CTA, "source": "template"}

def copy_for(hook, profile, n, cache=None):
    """Ad copy for one hook. AI-written when the AI is on; every AI line passes the claims guard or the template is used (and the reason kept)."""
    from .creative_cut import _clean
    offer = str((profile or {}).get("offer") or "").strip()
    if hook.get("music"):
        from .vslfunnel import public_name
        from . import verifier
        safe = public_name(offer or str((profile or {}).get("business_name") or ""))
        if (not safe or copy_flags(safe) or verifier.LEAK.search(safe) or verifier.WRAPPER.search(safe)
                or verifier.INTERNAL.search(safe)):
            return {"headline": "", "text": "", "cta": CTA, "source": "needs_brief"}
        return {"headline": _headline(safe, 40), "text": _clean(safe, 200), "cta": CTA, "source": "brief"}
    offer = offer or "the details"
    key = (hook.get("text"), offer)
    if cache is not None and key in cache: return dict(cache[key])
    base = _template_copy(hook, offer)
    if _llm_ok() and hook.get("text"):
        try:
            j = _ask("You write Meta/TikTok video ad copy for a UK coaching business. Plain, honest, specific, no hype, British spelling. NEVER: income or earnings "
                     "claims, results promises, guarantees, testimonials or quotes from clients, before/after, fake urgency or scarcity, made-up numbers or people. "
                     "The headline must not just repeat the hook word for word. Return JSON {\"headline\":<=40 chars,\"text\":<=200 chars (primary text, ends by "
                     "telling them what they get when they tap),\"cta\":one of " + "|".join(CTAS) + "}.",
                     f"Hook line spoken in the first seconds of the video: {hook['text']}\nOffer behind the button: {offer}\nVariant {n}.", max_tokens=220, temperature=0.5)
            h, t = _clean(j.get("headline"), 40), _clean(j.get("text"), 220)
            bad = copy_flags(f"{j.get('headline') or ''}\n{j.get('text') or ''}\n{h}\n{t}")   # raw AI text too: cleaning must not launder a claim
            if h and t and not bad: base = {"headline": h, "text": t, "cta": j.get("cta") if j.get("cta") in CTAS else CTA, "source": "ai"}
            elif bad: base["guard"] = "AI copy dropped (" + ", ".join(bad) + "); using the plain version."
        except Exception as e:
            log.info("ai copy fell back to template: %s", type(e).__name__)
    if cache is not None: cache[key] = dict(base)
    return base

# ------------------------------------------------------------------ signed links (TikTok downloads the video from a public https URL)
LINK_TTL = 3 * 3600
def _link_key():
    from . import config as _c
    p = Path(_c.DATA_DIR) / "video_ads_link.key"
    if not p.exists():
        p.write_text(secrets.token_hex(32)); os.chmod(p, 0o600)
    return p.read_text().strip().encode()

def sign_link(user, pid, name, ttl=LINK_TTL, now=None):
    """Short-lived, single-file link on the workspace's public address, made only when an approved launch runs. None without a public https address."""
    import base64, hashlib, hmac
    from . import oauth_connect, tenancy
    base = oauth_connect.public_base(None) or ""
    if not base.startswith("https://") or not file(user, pid, name): return None
    body = json.dumps({"t": (tenancy.current() or {}).get("id"), "u": user, "p": pid, "n": name, "x": int((now or time.time()) + ttl)}, separators=(",", ":")).encode()
    b = base64.urlsafe_b64encode(body).decode().rstrip("=")
    sig = hmac.new(_link_key(), b.encode(), hashlib.sha256).hexdigest()[:32]
    return f"{base}/api/assistant/agent/video_ads/pub/{b}.{sig}/{name}"

def check_link(token, now=None):
    import base64, hashlib, hmac
    try:
        b, sig = token.rsplit(".", 1)
        if not hmac.compare_digest(hmac.new(_link_key(), b.encode(), hashlib.sha256).hexdigest()[:32], sig): return None
        d = json.loads(base64.urlsafe_b64decode(b + "=" * (-len(b) % 4)))
        return d if d.get("x", 0) >= (now or time.time()) else None
    except Exception: return None

# ------------------------------------------------------------------ packages (one per uploaded video)
def _root(user):
    from .agent_memory import scope_dir
    d = scope_dir("video_ads") / re.sub(r"[^a-zA-Z0-9_.-]", "_", user)[:60]; d.mkdir(parents=True, exist_ok=True); return d

def _pdir(user, pid):
    if not re.fullmatch(r"va[a-f0-9]{10}", pid or ""): return None
    return _root(user) / pid

def _tenant_id():
    from . import tenancy
    return (tenancy.current() or {}).get("id")

def _mine(pkg):
    """A package belongs to the workspace it was made in: one recorded under another tenant is invisible here (defence in depth over the per-tenant folder)."""
    return bool(pkg) and ("tenant" not in pkg or pkg.get("tenant") == _tenant_id())

def get(user, pid):
    d = _pdir(user, pid)
    if not d or not (d / "pkg.json").exists(): return None
    try: pkg = json.loads((d / "pkg.json").read_text())
    except Exception: return None
    return pkg if _mine(pkg) else None

def _save(pkg):
    d = _pdir(pkg["user"], pkg["id"]); d.mkdir(parents=True, exist_ok=True)
    tmp = d / "pkg.json.tmp"; tmp.write_text(json.dumps(pkg)); tmp.replace(d / "pkg.json")

def file(user, pid, name):
    d = _pdir(user, pid)
    if not d or not re.fullmatch(r"[a-z0-9_-]{1,40}\.(?:mp4|jpg)", name or ""): return None
    p = d / name; return p if p.exists() else None

def latest(user, thread_id=None):
    best = None
    for d in _root(user).glob("va*/pkg.json"):
        try: p = json.loads(d.read_text())
        except Exception: continue
        if not _mine(p) or (thread_id is not None and p.get("thread_id") != thread_id): continue
        if not best or p["created"] > best["created"]: best = p
    return best

def public(pkg):
    if not pkg: return None
    base = f"/api/assistant/agent/video_ads/{pkg['id']}/files/"
    vs = [{**{k: v[k] for k in ("key", "hook", "aspect", "length", "duration", "status", "copy", "reason", "hook_text", "verified", "modalities_accessed",
                                "parts", "parts_summary", "final_duration") if k in v},
           "url": base + v["file"] if v.get("status") == "done" else None, "thumb": base + v["thumb"] if v.get("thumb") and v.get("status") == "done" else None,
           "error": v.get("error")} for v in pkg.get("variants", []) if v.get("status") != "not_selected"]
    return {k: pkg.get(k) for k in ("id", "status", "stage", "name", "source", "kind", "hooks", "skipped", "warnings", "error", "fix", "created", "words", "speech_secs", "launch",
                                    "modalities_accessed", "evidence", "review_limits", "rights", "tenant", "finish", "quote", "limits")} | {
        "variants": vs, "done": sum(1 for v in vs if v["status"] == "done"), "total": len(vs), "demo": pkg.get("demo", False)}

def create(user, upload, path, thread_id=None, demo=False):
    pid = "va" + secrets.token_hex(5)
    tid = _tenant_id()
    pkg = {"id": pid, "user": user, "thread_id": thread_id, "upload": upload.get("id"), "name": upload.get("name"), "src": str(path), "status": "analysing",
           "stage": "Reading the video", "created": time.time(), "variants": [], "hooks": [], "skipped": [], "warnings": [], "demo": bool(demo),
           "tenant": tid, "modalities_accessed": [], "evidence": [], "review_limits": [],
           # the member who attached the footage asserts the right to use it in this workspace's ads; nothing crosses to another tenant
           "rights": {"uploaded_by": user, "tenant": tid, "asserted_by_uploader": True, "revoked": False, "scope": "ads for this workspace only"}}
    _save(pkg); return pkg

def revoke_rights(user, pid, reason=""):
    """The uploader (or owner) withdraws consent for this footage: finished cuts stay on disk for them but can no longer be launched."""
    pkg = get(user, pid)
    if not pkg: return None
    pkg["rights"] = {**pkg.get("rights", {}), "revoked": True, "revoked_at": time.time(), "reason": str(reason)[:200]}
    pkg["warnings"] = list(pkg.get("warnings") or []) + ["Rights to this footage were withdrawn, so these cuts can't be launched."]
    _save(pkg); return pkg

def _accessed(pkg, modality, **evidence):
    if modality not in MODALITIES: raise ValueError(modality)
    if modality not in pkg["modalities_accessed"]: pkg["modalities_accessed"].append(modality)
    pkg["evidence"].append({"modality": modality, **evidence})

def analyse(pkg, profile=None, words_cache=None):
    """Probe + transcribe + hooks + the variant list (fast part, run inside the chat turn). Raises VideoError for the explained cases."""
    src = pkg["src"]
    try:
        info = probe(src); pkg["source"] = info
        for k in ("modalities_accessed", "evidence", "review_limits"): pkg.setdefault(k, [])
        _accessed(pkg, "probe", tool="ffprobe", duration=info["duration"], size=[info["width"], info["height"]], has_audio=info["has_audio"])
        if info["trimmed"]: pkg["warnings"].append(f"The video is {round(info['duration'] / 60)} minutes long; I used the first 15 minutes.")
        pkg["stage"] = "Transcribing with word timings"; _save(pkg)
        try: tr = transcribe(src, info, words_cache)
        except VideoError as e:
            if e.kind not in ("stt_off", "stt_cap", "stt_failed", "stt_spend_blocked"): raise
            tr = {"text": "", "words": [], "source": "none"}; pkg["warnings"].append(f"{e.msg} {e.fix}")
        if tr.get("words"): _accessed(pkg, "transcript", source=tr.get("source"), words=len(tr["words"]), span=[round(tr["words"][0]["s"], 2), round(tr["words"][-1]["e"], 2)])
        kind = ("music" if info["has_audio"] else "silent") if tr.get("source") == "none" else classify(info, tr, src)
        segs = []
        if tr.get("source") == "none" and info["has_audio"]:   # v4 L-W1: no transcript -> cut on the natural pauses (ffmpeg only, no captions)
            segs = speech_segments(src, info["used"])
            if len(segs) >= 2 and sum(e - s for s, e in segs) >= 3: kind = "pauses"
        pkg["kind"], pkg["words"] = kind, len(tr.get("words") or [])
        pkg["stage"] = "Finding the strongest hooks"; _save(pkg)
        if kind == "speech":
            sents = sentences(tr["words"]); hooks, skipped = find_hooks(sents)
            if len(hooks) < 3 and len(sents) >= 1 and not pkg["warnings"]: pkg["warnings"].append(f"Only {len(hooks)} clear opening line{'s' if len(hooks) != 1 else ''} in this clip, so fewer hook variants.")
            speech_secs = sum(e - s for st in sents for s, e, _ in _spans(st["words"]))
            pkg["skipped"] = skipped
            if not hooks: raise VideoError("Every line in this video reads like an income or results claim, so I won't build ads from it.", "Record a version that teaches or asks a question instead.", "claims")
            for h in hooks: h["evidence"] = {"modality": "transcript", "t": [round(h["s"], 2), round(h["e"], 2)]}
            pkg["review_limits"].append("Hooks were chosen from the transcript and its word timings; no frame of the picture was inspected or judged.")
        elif kind == "pauses":
            _accessed(pkg, "audio", tool="ffmpeg silence detection", segments=len(segs))
            sents = [{"i": i, "s": a, "e": b, "text": "", "words": [{"w": "_", "s": a, "e": b}]} for i, (a, b) in enumerate(segs)]
            cand = [x for x in sents if x["e"] - x["s"] >= 1.2][:4] or sents[:3]
            hooks = [{"n": n, "i": x["i"], "s": x["s"], "e": x["e"], "text": "", "score": 0, "why": [], "music": False, "overlay": None,
                      "reason": "Opens on your first line." if x["i"] == 0 else f"Opens on the line that starts at {x['s']:.1f}s, after a natural pause.",
                      "evidence": {"modality": "audio", "t": [round(x["s"], 2), round(x["e"], 2)]}} for n, x in enumerate(cand, 1)]
            speech_secs = sum(b - a for a, b in segs)
            pkg["review_limits"].append("Cuts were placed on natural pauses in the sound; no words were transcribed, so there are no captions.")
        else:
            pkg["warnings"].append("No speech detected. Your original soundtrack is kept without captions." if kind == "music"
                                   else "This clip has no sound. The picture opens without added text unless you supply a line.")
            sc = [t for t in scene_changes(src, info["used"]) if t < info["used"] - 3][:8]
            _accessed(pkg, "visual", tool="ffmpeg scene-change detection", cuts=sc)
            pkg["review_limits"].append("Visual inspection here is scene-change detection only; nobody judged what is in the frame.")
            starts = sorted({0.0, *sc})[:4]
            hooks = [{"n": n, "i": -1, "s": s, "e": s + 2.5, "text": "", "score": 0, "why": [], "music": True,
                      "overlay": None, "reason": "Opens on the first frame." if s == 0 else f"Starts at a scene change {s:.1f}s into your clip.",
                      "evidence": {"modality": "visual", "t": [round(s, 2), round(s + 2.5, 2)]}}
                     for n, s in enumerate(starts, 1)]
            # Never put invented first-person claims or recycled hooks on silent footage.
            # For a music-only short the suggested cue can be removed before approval.
            for h in hooks:
                h["overlay"] = "Sound on" if kind == "music" else None
                h["text"] = ""
            sents, speech_secs = [], info["used"]
        pkg["speech_secs"] = round(speech_secs, 1)
        pkg["hooks"] = [{k: h.get(k) for k in ("n", "s", "e", "text", "overlay", "reason", "score", "music", "evidence")} for h in hooks]
        if not capabilities()["can_burn_text"]: pkg["warnings"].append("No font is installed on this server, so captions and the on-screen hook can't be burned in.")
        variants, cc = [], {}
        for hn, aspect, L in matrix(hooks, speech_secs, kind):
            h = next(x for x in hooks if x["n"] == hn)
            p = plan(h, sents, L or 999, info["used"]) if kind in ("speech", "pauses") else music_plan(h["s"], L or info["used"], info["used"])
            if kind == "pauses": p["captions"] = []
            if not p["clips"] or p["duration"] < 2: continue
            key = f"h{hn}-{aspect.replace(':', 'x')}-{L or 'full'}"
            variants.append({"key": key, "hook": hn, "aspect": aspect, "length": L or round(p["duration"]), "duration": p["duration"], "plan": p, "status": "queued",
                             "file": key + ".mp4", "thumb": key + ".jpg", "hook_text": h["overlay"], "reason": h["reason"], "copy": copy_for(h, profile, hn, cc)})
        pkg["variants"] = variants; pkg["status"] = "rendering"; pkg["stage"] = f"Editing {len(variants)} variants"
        _save(pkg); return pkg
    except VideoError as e:
        pkg.update(status="failed", error=e.msg, fix=e.fix, error_kind=e.kind, stage="Stopped"); _save(pkg); raise

def render_all(user, pid, only=None):
    """Background: render each queued variant (one at a time on the box) and save progress after each so the card fills in."""
    with RENDER_LOCK:
        # Read after acquiring the slot. A previous worker may already have
        # finished or refunded this package while we were waiting.
        pkg = get(user, pid)
        if not pkg or (only is not None and not only):
            return pkg
        confirmed_flow = pkg.get("finish") is not None or bool(pkg.get("holds"))
        # Legacy local callers explicitly requeue a named failed cut. Paid
        # packages must always go through start() and a fresh reservation.
        if pkg.get("status") != "rendering":
            if confirmed_flow or not only or pkg.get("status") not in ("failed", "partial"):
                return pkg
            if not any(v["key"] in only and v["status"] == "queued" for v in pkg["variants"]):
                return pkg
        info = pkg["source"]; d = _pdir(user, pid)
        # A paid retry must be explicitly requeued on a fresh hold. Older holds
        # and the other suggestions in this package are not permission to edit.
        approved = {key for h in pkg.get("holds", []) if not h.get("settled") for key in h["ads"]}
        for v in pkg["variants"]:
            if v["status"] != "queued":
                continue
            if confirmed_flow and v["key"] not in approved:
                v["status"] = "not_selected"
                continue
            if only is not None and v["key"] not in only:
                continue
            v["status"] = "rendering"; pkg["stage"] = f"Editing {v['key']}"; _save(pkg)
            for attempt in (1, 2):   # one quiet retry: a busy box can kill a single ffmpeg run
                try:
                    if pkg.get("finish") is not None:   # Phase 1B (footage_ads): their cut first, then intro / b-roll / music / logo / end card around it
                        from . import footage_ads as FA
                        base = d / (v["key"] + "-base.mp4")
                        render(pkg["src"], info, v["plan"], v["aspect"], base, overlay=None if (pkg["finish"].get("intro") == "frame") else v.get("hook_text"),
                               captions=pkg.get("kind") == "speech")
                        fin = FA.finish(pkg["user"], pkg, v, base, d / v["file"]); base.unlink(missing_ok=True)
                        v["parts"], v["parts_summary"], v["final_duration"] = fin["parts"], FA.summary_line(fin["parts"]), fin["duration"]
                        planned = fin["duration"]
                    else:
                        render(pkg["src"], info, v["plan"], v["aspect"], d / v["file"], overlay=v.get("hook_text"), captions=pkg.get("kind") == "speech")
                        planned = v["duration"]
                    thumbnail(d / v["file"], d / v["thumb"], at=min(0.6, max(0.1, planned / 3)))
                    v["verified"] = verify_artifact(d / v["file"], d / v["thumb"], planned)   # exists on disk and opens, or it is not done
                    v["modalities_accessed"] = ["edit", "probe"]
                    v["status"], v["error"] = "done", None; break
                except Exception as e:
                    cause = e.__cause__ or e
                    log.warning("video_ads render %s/%s attempt %d failed: %s", pid, v["key"], attempt, str(cause)[-300:])
                    v["status"] = "failed"; v["error"] = getattr(e, "msg", None) or "That cut failed to render."
            _save(pkg)
        total = sum(v["status"] != "not_selected" for v in pkg["variants"])
        ok = sum(1 for v in pkg["variants"] if v["status"] == "done")
        if ok:
            pkg.pop("error", None)
            pkg.pop("fix", None)
            for k in ("modalities_accessed", "evidence", "review_limits"): pkg.setdefault(k, [])
            _accessed(pkg, "edit", tool="ffmpeg", variants=ok, captions="burned from the input word timings" if pkg.get("kind") == "speech" else "none (no speech)")
        pkg["status"] = "done" if ok and ok == total else ("partial" if ok else "failed")
        if not ok: pkg.update(error="None of the cuts rendered.", fix="Try exporting the video again as an H.264 MP4.")
        pkg["stage"] = f"{ok} of {total} variants ready"
        if pkg.get("holds"):   # Phase 1B: charge only the ads that really rendered, refund the rest
            from . import footage_ads as FA
            FA.settle(pkg)
        _save(pkg)
        return pkg

def start_render(user, pid):
    ctx = contextvars.copy_context()
    t = threading.Thread(target=lambda: ctx.run(_safe_render, user, pid), daemon=True, name=f"video-ads-{pid}")
    _JOBS[pid] = t; t.start(); return t

def _safe_render(user, pid):
    try: render_all(user, pid)
    except Exception:
        p = get(user, pid)
        if p:
            p.update(status="failed", error="The edit stopped unexpectedly.", fix="Ask me to cut it again.")
            if p.get("holds"):
                try:
                    from . import footage_ads as FA
                    FA.settle(p)   # whatever didn't render is refunded
                except Exception: pass
            _save(p)

# ------------------------------------------------------------------ A/B hook test (Meta, behind the approval gate)
def launch_creatives(pkg, aspect="9:16", limit=5, hold_copy_fixed=True):
    """One ad per hook: the best-length cut of each hook in the chosen crop.

    A hook test changes ONE thing. With hold_copy_fixed (default) every ad carries the control's headline, primary text and button (the
    control is the top-ranked hook), so the opening line really is the only difference and the set is labelled `single_factor:hook`. With it
    off, each ad keeps its own copy and the set is honestly labelled a `multivariate` creative comparison. Footage whose rights were withdrawn
    is never offered. Only cuts verified on disk (status done) qualify."""
    if (pkg.get("rights") or {}).get("revoked"): return []
    d = _pdir(pkg["user"], pkg["id"]); seen, out = set(), []
    for v in pkg["variants"]:
        if v["status"] != "done" or v["aspect"] != aspect or v["hook"] in seen: continue
        seen.add(v["hook"])
        out.append({"kind": "video", "path": str(d / v["file"]), "thumb": str(d / v["thumb"]), "headline": v["copy"]["headline"], "text": v["copy"]["text"],
                    "cta": v["copy"]["cta"], "preview_url": f"/api/assistant/agent/video_ads/{pkg['id']}/files/{v['thumb']}", "job": f"{pkg['id']}:{v['key']}",
                    "hook": v["hook"], "hook_text": v.get("hook_text"), "variant_copy": dict(v["copy"])})
        if len(out) >= limit: break
    if not out: return out
    out.sort(key=lambda c: c["hook"])   # hook 1 is the top-ranked opening line: the control
    control = out[0]
    for c in out:
        c["control"] = c is control
        if hold_copy_fixed:
            c.update(headline=control["variant_copy"]["headline"], text=control["variant_copy"]["text"], cta=control["variant_copy"]["cta"], comparison="single_factor:hook")
        else: c["comparison"] = "multivariate"
    return out

def comparison_label(creatives):
    """What the set of launch creatives really is: one changed factor, or a multivariate creative comparison."""
    kinds = {c.get("comparison") for c in creatives or []}
    if not kinds: return "none"
    if kinds == {"single_factor:hook"}:
        fixed = {(c["headline"], c["text"], c["cta"]) for c in creatives}
        if len(fixed) == 1: return "single_factor:hook"
    return "multivariate"

# ------------------------------------------------------------------ honest media review record (what was actually accessed)
AUDIO_EXT = {"mp3", "m4a", "wav", "aac", "ogg", "flac"}
TEXT_EXT = {"pdf", "txt", "md", "docx", "html", "htm", "csv"}

def review(path, name=None, words=None, text=None):
    """Before anyone 'reviews' an attachment: which modalities were really accessed (with time/line evidence) and what was NOT.
    Nothing here claims to have watched a video from its title or transcript. Returns status DONE (a record exists, with limits spelled
    out) or BLOCKED (nothing could be opened). `words` are word timings already transcribed; `text` is text already extracted from a document."""
    p = Path(path) if path else None
    nm = name or (p.name if p else "") or ""
    ext = nm.rsplit(".", 1)[-1].lower() if "." in nm else ""
    out = {"name": nm or None, "kind": None, "status": "BLOCKED", "reason": None, "modalities_accessed": [], "evidence": [], "limits": [], "capabilities": capabilities()}
    def acc(m, **ev):
        if m not in out["modalities_accessed"]: out["modalities_accessed"].append(m)
        out["evidence"].append({"modality": m, **ev})
    if ext in VIDEO_EXT or ext in AUDIO_EXT:
        out["kind"] = "video" if ext in VIDEO_EXT else "audio"
        try: info = probe(p)
        except VideoError as e:
            if e.kind == "no_video" and out["kind"] == "audio": info = {"duration": None, "has_audio": True, "width": 0, "height": 0}
            else:
                out.update(reason=f"{e.msg} {e.fix}".strip(), error_kind=e.kind)
                out["limits"].append("Nothing in this media was seen or heard: the file could not be opened, so no review of its content is possible.")
                return out
        acc("probe", tool="ffprobe", duration=info.get("duration"), size=[info.get("width"), info.get("height")], has_audio=info.get("has_audio"))
        if words:
            sents = sentences(words)
            acc("transcript", words=len(words), lines=[{"t": [round(s["s"], 2), round(s["e"], 2)], "text": s["text"][:160]} for s in sents[:200]])
            out["limits"].append("Reviewed as a transcript with word timings only.")
        else: out["limits"].append("No transcript: nothing said in this media was heard.")
        if out["kind"] == "video": out["limits"].append("The picture was not watched; nothing about what is on screen (faces, text, visuals, pacing) is supported by this review.")
        out["status"] = "DONE"
    elif ext in TEXT_EXT:
        out["kind"] = "document"
        if text:
            lines = str(text).splitlines()
            acc("transcript", source="extracted text", lines=len(lines), chars=len(text))
            out["limits"].append("Read as extracted text only: layout, images, charts and anything not in the text were not seen." if ext in ("pdf", "docx", "html", "htm")
                                 else "Read as plain text; nothing beyond the text itself was reviewed.")
            out["status"] = "DONE"
        else:
            out.update(reason="No text was extracted from this document, so there is nothing to review yet.")
            out["limits"].append("The document was not opened; its title alone says nothing about its content.")
    else:
        out["kind"] = "other"; out.update(reason=f"'{ext or 'this'}' isn't a format I can review (video, audio or a text document).")
        out["limits"].append("Not opened.")
    return out
