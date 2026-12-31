"""Voice note -> cited slide outline (Junior 21 Oct: go clearly beyond the team's voice-note-to-deck bot). Zero AI.
Input: a transcript, or a voice note transcribed LOCALLY (faster-whisper on CPU via call_review.transcribe_audio; no paid AI).
Output: a slide outline mapped onto the Mastering Webinars SOP's seven segments. Every bullet cites the voice-note line it came
from (L#, with the timestamp when audio was transcribed), and every segment carries a supporting passage from the course library
(file + line, licence label). The outline then feeds (a) the webinar chain's slide script (webinar_chain.run(student=
{"voice_outline": ...})) and (b) a Canva-ready design brief (text only: nothing is created in Canva, nothing is published).
Model-quality slide copy (rewriting the speaker's words into tight headlines) needs AI budget."""
import re
from . import workers
from .runtime import scrub

SEGMENTS = ["1. Introduction & authority", "2. The big opportunity", "3. Personal authority, story & proof", "4. Core teaching: the framework",
            "5. The offer", "6. Objections & Q&A", "7. Final close & call to action"]
CUES = [(0, r"\b(?:welcome|by the end|today you'll|i'm |my name|who i am|why listen)\b"),
        (1, r"\b(?:opportunity|most people|the problem|the truth is|why now|everyone thinks|myth)\b"),
        (2, r"\b(?:my story|when i|i used to|i was|struggled|turning point|proof|results?|case study|client of mine)\b"),
        (3, r"\b(?:step one|step two|step three|first|second|third|pillar|framework|the way to|here's how|method|system)\b"),
        (4, r"\b(?:the offer|programme|program|you get|includes|price|invest|join|coaching)\b"),
        (5, r"\b(?:objection|you might be thinking|what if|but i don't|i don't have time|question)\b"),
        (6, r"\b(?:book|call to action|next step|link|sign up|apply|today|recap)\b")]
QUERY = ["webinar introduction frame outcome why stay", "webinar big opportunity belief shift", "webinar personal story rapport proof",
         "webinar teaching framework three pillars", "webinar offer stack price upfront", "webinar objections q&a", "webinar close call to action book call"]

def _sentences(text, times=None):
    out = []
    for i, line in enumerate([l for l in text.splitlines() if l.strip()], 1):
        line = re.sub(r"^\s*[\w .'-]{1,25}:\s*", "", line)
        for s in re.split(r"(?<=[.!?])\s+", line):
            if len(s.split()) >= 4: out.append({"line": i, "t": (times or {}).get(i), "text": s.strip()})
    return out

def _title(s):
    w = re.sub(r"^(?:so|and|but|now|okay|ok|right|well|um|uh)[, ]+", "", s, flags=re.I).split()
    phrase = re.split(r"[.;:!?] |, (?:and|but|so) ", " ".join(w))[0].rstrip(",.;:!?")
    return phrase if len(phrase.split()) <= 14 else "Key point"

def build(text, title="Voice note", times=None, corpora=None, *, internal=False):
    text = scrub(text or "").strip()
    if len(text.split()) < 40: raise ValueError("The voice note needs at least 40 words of transcript")
    sents = _sentences(text, times); seg_of, cur = [], 0
    for s in sents:   # assign each sentence to a segment: an explicit cue moves forward (never back more than one segment)
        hit = [k for k, rx in CUES if re.search(rx, s["text"], re.I)]
        fwd = [k for k in hit if k >= cur]
        if fwd: cur = min(fwd)
        seg_of.append(cur)
    slides, gaps = [], []
    for k, seg in enumerate(SEGMENTS):
        mine = [s for s, g in zip(sents, seg_of) if g == k]
        if not mine: gaps.append(seg); continue
        for chunk in [mine[i:i + 3] for i in range(0, min(len(mine), 9), 3)]:
            slides.append({"segment": seg, "title": _title(chunk[0]["text"]),
                           "bullets": [{"text": c["text"][:220], "cite": f"note L{c['line']}" + (f" @{int(c['t']) // 60}:{int(c['t']) % 60:02d}" if c["t"] is not None else "")} for c in chunk]})
    if not internal:
        return _member_outline({"title": title, "slides": slides, "segments_missing": gaps, "sentences": len(sents)})
    support = {}
    for k, seg in enumerate(SEGMENTS):
        ev = workers.evidence(QUERY[k], corpora, k=1)
        if ev: support[seg] = {k2: ev[0].get(k2) for k2 in ("title", "file", "lines", "at", "quote", "licence", "method", "provenance")}
    for s in slides: s["library"] = support.get(s["segment"])
    return {"title": scrub(title)[:120], "slides": slides, "segments_missing": gaps, "sentences": len(sents),
            "note": "Bullets are the speaker's own words, each cited to the voice-note line. Segments with nothing in the note are listed so you can fill them.",
            "ai_slot": {"status": "inactive", "reason": "needs AI budget", "would_add": "Rewrite the speaker's words into tight slide headlines and speaker notes."}}

def _member_outline(outline):
    """Project only presentation fields, including when exporting a saved, previously cited outline."""
    from .member_face import clean_draft

    def visible(value):
        text = re.sub(r"(?im)^[ \t]*(?:library support|based on):[^\n]*", "", str(value or ""))
        text = re.sub(r"(?i)(?:,\s*)?\blines? \d+(?:\s*[-–—]\s*\d+)?|\b(?:at )?\d{1,2}:\d\d(?::\d\d)?\b", "", text)
        return clean_draft(text).strip()

    slides = []
    for slide in outline["slides"]:
        segment = visible(slide.get("segment"))
        title = visible(slide.get("title"))
        slides.append({"segment": segment, "title": title if title and title != "Key point" else segment,
                       "bullets": [{"text": t} for b in slide.get("bullets", []) if (t := visible(b["text"]))]})
    return {"title": visible(outline.get("title")), "slides": slides,
            "segments_missing": [visible(s) for s in outline.get("segments_missing", [])],
            "sentences": outline.get("sentences", 0), "note": "Review the outline and fill any missing sections before presenting."}


def canva_brief(outline, brand="Your business"):
    outline = _member_outline(outline)
    L = [f"CANVA DESIGN BRIEF: {outline['title']} ({len(outline['slides'])} slides). Text only: nothing is created in Canva or published.",
         f"Brand: {brand}. 16:9 presentation. One idea per slide, headline max 8 words, max 3 bullets, high contrast, no stock 'success' imagery, no income claims.", ""]
    for i, s in enumerate(outline["slides"], 1):
        L.append(f"Slide {i} [{s['segment']}] Headline: {s['title']}")
        L += [f"  • {b['text']}" for b in s["bullets"]]
    if outline["segments_missing"]: L += ["", "Needs content before design: " + "; ".join(outline["segments_missing"])]
    return "\n".join(L)

def to_pptx(outline, *, internal=False):
    """The cited outline as a real .pptx (made locally with python-pptx): one title slide, one slide per outline slide, citations
    and library evidence in the speaker notes, a final 'gaps' slide. Plain layout (no brand assets); styling happens in Canva."""
    import io
    from pptx import Presentation
    from pptx.util import Pt
    if not internal:
        outline = _member_outline(outline)
    prs = Presentation()
    s0 = prs.slides.add_slide(prs.slide_layouts[0]); s0.shapes.title.text = outline.get("title") or "Voice note"
    s0.placeholders[1].text = "Draft presentation"
    for sl in outline.get("slides", []):
        s = prs.slides.add_slide(prs.slide_layouts[1]); s.shapes.title.text = sl.get("title") or sl.get("segment", "")
        tf = s.placeholders[1].text_frame; tf.clear()
        for i, b in enumerate(sl.get("bullets", [])):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph(); p.text = b["text"]; p.font.size = Pt(18)
        notes = [(b.get("cite", "") + ": " if internal else "") + b["text"] for b in sl.get("bullets", [])]
        s.notes_slide.notes_text_frame.text = "\n".join(notes)
    if outline.get("segments_missing"):
        g = prs.slides.add_slide(prs.slide_layouts[1]); g.shapes.title.text = "Still to fill"
        g.placeholders[1].text = "\n".join(outline["segments_missing"])
    buf = io.BytesIO(); prs.save(buf); return buf.getvalue()
