"""Cold-video (Loom) review. Three inputs, one output shape (review_contract.ReviewResult):

  A  a Loom share URL        -> the link is saved on the chat and the reply asks for the recording or the transcript. The video is never
                                fetched or downloaded from Loom, and nothing is scored from a link alone.
  B  an uploaded recording   -> MP4 / WEBM / M4A / WAV up to the upload cap, transcribed locally (the caller passes the transcriber; the
                                default is the local speech-to-text worker), then reviewed with timestamps.
  C  a pasted transcript     -> the same review; timestamps are used when the transcript has them.

The rubric is the cold-video-pitch one: the first 5 seconds are personal, there is a specific observation, value comes before the ask,
there is one call to action, and the length suits a cold video. The checks are rule-based, so the review is the same with AI off."""
from __future__ import annotations
from . import plurals as _pl
import io, re, wave

from . import review_contract as RC

LOOM_URL = re.compile(r"^https://(?:www\.)?loom\.com/share/([0-9a-f]{16,64})(?:[?#]\S*)?$", re.I)
SUPPORTED = ("mp4", "webm", "m4a", "wav")
MAX_BYTES = 40 * 1024 * 1024
MAX_SECONDS = 120            # a cold video past two minutes loses a stranger
ASK = ("I've saved that link on this chat. I can't review a video from its link, and I won't guess at what's in it. "
       "Upload the recording (MP4, WEBM, M4A or WAV) or paste the transcript, and I'll go through it line by line.")
BAD_FORMAT = "I can review MP4, WEBM, M4A or WAV recordings, or a pasted transcript. That file type isn't one of them."
TOO_BIG = "That recording is over the 40 MB upload limit. Export a smaller file (audio only is fine) or paste the transcript."
NO_SPEECH = "I couldn't find any speech in that recording, so nothing was reviewed. Paste the transcript and I'll review that."


class LoomInputError(ValueError):
    """The input can't be reviewed; str(e) is the plain-words reason for the member."""


def is_loom_url(text): return bool(LOOM_URL.match((text or "").strip()))


def from_url(url, save=None):
    """Input A. Validates and stores the link, asks for the recording. Never touches the network."""
    u = (url or "").strip()
    if not LOOM_URL.match(u): raise LoomInputError("That doesn't look like a Loom share link (https://www.loom.com/share/...).")
    if save: save(u)
    return {"status": "needs_recording", "url": u, "message": ASK, "review": None, "scores": None}


# ------------------------------------------------------------------ transcript parsing
_STAMP = r"(?:(\d{1,2}):)?(\d{1,2}):(\d{2})(?:[.,](\d{1,3}))?"
_VTT = re.compile(rf"^\s*{_STAMP}\s*-->\s*{_STAMP}")
_LINE = re.compile(rf"^\s*[\[(]?{_STAMP}[\])]?\s*[-:]?\s*(\S.*)$")


def _secs(h, m, s, ms): return int(h or 0) * 3600 + int(m) * 60 + int(s) + (int((ms or "0").ljust(3, "0")) / 1000.0)


def parse_transcript(text):
    """[{'t_start', 't_end', 'text'}] from VTT / SRT, from '[00:12] words' lines, or from plain text (then the times are None)."""
    lines = [ln.rstrip() for ln in (text or "").replace("\r\n", "\n").split("\n")]
    segs, i = [], 0
    while i < len(lines):
        m = _VTT.match(lines[i])
        if m:
            g = m.groups(); a, b = _secs(*g[:4]), _secs(*g[4:]); body = []; i += 1
            while i < len(lines) and lines[i].strip() and not _VTT.match(lines[i]): body.append(lines[i].strip()); i += 1
            if body: segs.append({"t_start": a, "t_end": b, "text": " ".join(body)})
            continue
        i += 1
    if segs: return segs
    stamped = [(m.groups()) for m in (_LINE.match(ln) for ln in lines if ln.strip()) if m]
    if stamped and len(stamped) == len([ln for ln in lines if ln.strip()]):
        for k, g in enumerate(stamped):
            a = _secs(*g[:4]); b = _secs(*stamped[k + 1][:4]) if k + 1 < len(stamped) else None
            segs.append({"t_start": a, "t_end": b, "text": g[4].strip()})
        return segs
    out = []
    for s in re.split(r"(?<=[.!?])\s+", " ".join(ln.strip() for ln in lines if ln.strip())):
        if s.strip(): out.append({"t_start": None, "t_end": None, "text": s.strip()})
    return out


# ------------------------------------------------------------------ the rubric
_YOU = re.compile(r"\byou(?:r|'re|rs)?\b", re.I)
_OBSERVE = re.compile(r"\b(?:I (?:saw|noticed|spotted|watched|read|was (?:looking|reading))|looking at your|on your (?:site|website|page|ad|ads|profile|homepage|funnel|video|listing))\b", re.I)
_DETAIL = re.compile(r"\b(?:headline|button|form|pricing|price|checkout|menu|photo|image|video|testimonial|review|reviews|booking|headline|banner|link|offer|post|caption|"
                     r"page speed|load(?:s|ing)?|mobile|\d+)\b|[\"“][^\"”]{3,}[\"”]", re.I)
_ASK = re.compile(r"\b(?:hop on|jump on|book|schedule|call|chat|reply|let me know|get in touch|message me|dm me|reach out|15 minutes|quick conversation)\b", re.I)
_VALUE = re.compile(r"\b(?:one thing|here'?s (?:what|an idea|one)|you could|I'?d (?:change|move|swap|add|test|try)|try (?:moving|changing|adding)|a quick (?:fix|win|idea)|"
                    r"that (?:would|should) (?:lift|help|stop)|instead of)\b", re.I)
_GENERIC_OPEN = re.compile(r"\b(?:hey there|hi there|hello there|hope you'?re well|my name is|I made this video for you|quick video)\b", re.I)
CRITERIA = (("first_5_seconds", "The first 5 seconds are personal"), ("specific_observation", "There is a specific observation"),
            ("value_before_ask", "Value comes before the ask"), ("one_cta", "There is one call to action"), ("length", "The length suits a cold video"))


def _span(seg, duration):
    if seg.get("t_start") is None: return {}
    end = seg.get("t_end")
    if end is None: end = duration if duration is not None else seg["t_start"]
    if duration is not None: end = min(end, duration)
    return {"t_start": float(seg["t_start"]), "t_end": float(max(end, seg["t_start"]))}


def review_transcript(transcript, duration=None, demo=False):
    """Inputs B and C meet here. `transcript` is text or parsed segments. Returns a validated ReviewResult."""
    segs = parse_transcript(transcript) if isinstance(transcript, str) else [dict(s) for s in (transcript or [])]
    segs = [s for s in segs if (s.get("text") or "").strip()]
    source = " ".join(s["text"] for s in segs)
    if len(source.split()) < 15: raise LoomInputError(NO_SPEECH)
    timed = all(s.get("t_start") is not None for s in segs)
    if duration is None and timed: duration = max((s.get("t_end") or s["t_start"]) for s in segs)
    words = len(source.split())
    est = duration if duration is not None else round(words / 2.5)          # about 150 spoken words a minute
    opening = [s for s in segs if (s["t_start"] is not None and s["t_start"] < 5)] if timed else segs[:1]
    opening = opening or segs[:1]
    open_text = " ".join(s["text"] for s in opening)
    asks = [s for s in segs if _ASK.search(s["text"])]
    obs = [s for s in segs if _OBSERVE.search(s["text"])]
    obs_specific = [s for s in obs if _DETAIL.search(s["text"])]
    vals = [k for k, s in enumerate(segs) if _VALUE.search(s["text"])]
    first_ask = next((k for k, s in enumerate(segs) if _ASK.search(s["text"])), None)

    fixes, scores, facts = [], {}, [f"The transcript has {words} words" + (f" over about {int(est)} seconds." if est else ".")]
    def fix(seg, problem, how): fixes.append({"quote": seg["text"], "problem": problem, "fix": how, "citation": None, **_span(seg, duration)})

    personal = bool(_YOU.search(open_text)) and not _GENERIC_OPEN.search(open_text) and bool(_DETAIL.search(open_text) or _OBSERVE.search(open_text))
    scores["first_5_seconds"] = 9 if personal else (4 if _YOU.search(open_text) else 2)
    if not personal: fix(opening[0], "The opening could be sent to anyone, so a stranger has no reason to keep watching.",
                         "Open with their name and the one thing you saw on their page, in your first sentence.")
    scores["specific_observation"] = 9 if obs_specific else (4 if obs else 1)
    if not obs_specific:
        fix(obs[0] if obs else segs[min(1, len(segs) - 1)], "It says you looked, but not what you saw." if obs else "There is no observation about their business at all.",
            "Name one exact thing you saw (the headline, a button, a page) and why it matters to them.")
    value_first = bool(vals) and (first_ask is None or vals[0] < first_ask)
    scores["value_before_ask"] = 9 if value_first else (4 if vals else 2)
    if not value_first and asks: fix(asks[0], "The ask arrives before you have given them anything they can use.", "Give one idea they could use today, then ask.")
    scores["one_cta"] = 9 if len(asks) == 1 else (3 if not asks else max(2, 7 - 2 * (len(asks) - 1)))
    if len(asks) > 1: fix(asks[-1], f"There are {len(asks)} different asks, so none of them is clear.", "Keep one ask: a short call, with one way to say yes.")
    elif not asks: fix(segs[-1], "The video ends without asking for anything.", "End with one ask: a short call, and how to say yes.")
    elif re.search(r"\blet me know\b|\bif you want\b", asks[0]["text"], re.I):
        fix(asks[0], "The ask is soft: it leaves the next step to them.", "Ask for one thing: a short call, and offer two times.")
    scores["length"] = 9 if est <= MAX_SECONDS else (5 if est <= 180 else 2)
    if est > MAX_SECONDS: fix(segs[len(segs) // 2], f"At about {int(est)} seconds it runs long for a cold video.", "Cut to one observation, one idea and one ask: under two minutes.")
    if not fixes: fix(asks[0] if asks else segs[-1], "This is the line that decides whether they reply.", "Say the ask once, slowly, and stop the recording there.")

    order = sorted(CRITERIA, key=lambda c: scores[c[0]])
    problems = {"first_5_seconds": "The first 5 seconds are not personal to this viewer.", "specific_observation": "There is no specific observation about their business.",
                "value_before_ask": "The ask comes before any value.", "one_cta": "There is not one clear call to action.", "length": "The video is too long for a cold pitch."}
    ranked = [problems[k] for k, _ in order if scores[k] < 9] or ["The ask could be sharper."]
    facts += [f"It makes {_pl.n(len(asks), 'ask')}.", ("It mentions something seen on their side." if obs else "It never says what was seen on their side.")]
    result = RC.ReviewResult(
        asset_type="loom", constraint=ranked[0], facts=facts,
        assumptions=["The viewer has never heard of you." , "The transcript matches what was said on the recording."],
        ranked_constraints=ranked, do_not_do_yet=["Do not send this to the whole list before the first 5 seconds are fixed."],
        attack_point={"action": "Re-record with the fixes below and send it to 10 people; count the replies.", "days": 7},
        confidence="med" if timed else "low",
        would_change_my_mind=["Reply numbers from the current version.", "The recording itself, if what is on screen already shows their page."],
        line_fixes=fixes, scores=scores, citations=[], no_source=True, demo=bool(demo))
    return RC.check(result, source)


# ------------------------------------------------------------------ uploads
def wav_seconds(data):
    try:
        with wave.open(io.BytesIO(data)) as w: return w.getnframes() / float(w.getframerate() or 1)
    except Exception: return None


def _local_stt(data, name):
    """The local speech-to-text worker. Returns [{'t_start','t_end','text'}]."""
    from . import voice_agent
    out = voice_agent.STT.transcribe_bytes(data, name) if hasattr(getattr(voice_agent, "STT", None), "transcribe_bytes") else None
    if not out: raise LoomInputError("I couldn't transcribe that recording here. Paste the transcript and I'll review it.")
    return out


def from_upload(name, data, transcribe=None, demo=False):
    """Input B. Checks type and size, transcribes locally, reviews. Raises LoomInputError with plain words otherwise."""
    ext = (name or "").rsplit(".", 1)[-1].lower() if "." in (name or "") else ""
    if ext not in SUPPORTED: raise LoomInputError(BAD_FORMAT)
    if len(data or b"") > MAX_BYTES: raise LoomInputError(TOO_BIG)
    if not data: raise LoomInputError(NO_SPEECH)
    segs = (transcribe or _local_stt)(data, name)
    duration = wav_seconds(data) if ext == "wav" else None
    if isinstance(segs, str): segs = parse_transcript(segs)
    if duration is not None:
        segs = [{**s, "t_end": min(s["t_end"], duration) if s.get("t_end") is not None else None} for s in segs if s.get("t_start") is None or s["t_start"] <= duration]
    return {"status": "reviewed", "name": name, "duration": duration, "review": review_transcript(segs, duration=duration, demo=demo).as_dict()}
