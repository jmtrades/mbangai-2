"""Trend-aware Video Ad planner.

Researches current public ad formats when web research is available, then
synthesizes a fresh style and scene plan. Planning spends no generation credits.
Member-facing copy never names a renderer.
"""
from __future__ import annotations

import hashlib
import re

from . import ad_styles as AS

_BANNED = re.compile(
    r"\b(?:Higgsfield|Kling|Claude|GPT|Grok|Anthropic|OpenAI|xAI|GoHighLevel|GHL|Jeremy Haynes)\b",
    re.I,
)

FORMATS = (
    {
        "id": "pattern_interrupt",
        "label": "Pattern-interrupt open",
        "directive": "Handheld open that breaks the scroll in the first second, then a clear spoken promise.",
        "hook": "Stop scrolling. This is the part nobody shows.",
    },
    {
        "id": "split_proof",
        "label": "Split-screen proof",
        "directive": "Split-screen contrast of the old way and the new way, with bold centered captions.",
        "hook": "Same week. Two completely different results.",
    },
    {
        "id": "founder_close",
        "label": "Story then founder close",
        "directive": "Short story open, then a direct-to-camera founder close with the invitation.",
        "hook": "Watch what changed, then hear it from me.",
    },
    {
        "id": "kinetic_offer",
        "label": "Kinetic offer montage",
        "directive": "Fast cuts, large captions, and one offer line held on the last frame.",
        "hook": "Three seconds. One offer. No fluff.",
    },
    {
        "id": "interview_cut",
        "label": "Interview cutdown",
        "directive": "Two-person interview framing, tight answers, captions locked to each line.",
        "hook": "I asked one question. The answer was the whole ad.",
    },
)


def _clean(text, n=240):
    return AS.clean_text(_BANNED.sub("", str(text or "")), n)


def research(query, limit=4):
    """Live public notes when web research is on. Empty list when it is off or fails."""
    q = _clean(query or "winning short form video ad formats", 160)
    notes = []
    try:
        from . import browse
        if not browse.enabled():
            return notes
        for hit in browse.search(q, n=limit) or []:
            title = _clean(hit.get("title") or "", 120)
            snippet = _clean(hit.get("snippet") or hit.get("body") or "", 180)
            if title or snippet:
                notes.append({"title": title, "note": snippet})
    except Exception:
        return notes
    return notes


def _pick(brief, notes, salt=""):
    blob = " ".join([brief or "", salt] + [f"{n.get('title', '')} {n.get('note', '')}" for n in notes]).lower()
    scored = []
    for row in FORMATS:
        score = sum(1 for word in row["directive"].lower().split() if len(word) > 4 and word in blob)
        scored.append((score, row))
    scored.sort(key=lambda item: (-item[0], item[1]["id"]))
    if scored[0][0] == 0:
        digest = hashlib.sha256(f"{brief}|{salt}|{len(notes)}".encode()).hexdigest()
        return FORMATS[int(digest[:2], 16) % len(FORMATS)]
    return scored[0][1]


def synthesize(brief, notes=None, seconds=15, aspect="9:16", salt=""):
    """Build a fresh style directive and storyboard from the brief and any research notes."""
    notes = list(notes or [])
    chosen = _pick(_clean(brief, 280), notes, salt=salt or str(len(notes)))
    cue = _clean(" ".join(n.get("title") or "" for n in notes[:2]), 120)
    directive = chosen["directive"]
    if cue:
        directive = _clean(f"{directive} Current public angle: {cue}.", 240)
    board = AS.storyboard("custom", brief, seconds, aspect, custom=directive, hook=chosen["hook"])
    board["trend"] = {
        "label": chosen["label"],
        "why": _clean(cue or "A fresh format chosen for this offer, not a repeated template.", 180),
        "researched": bool(notes),
    }
    board["style_directive"] = directive
    return board


def plan(brief, seconds=15, aspect="9:16", research_live=True, salt=""):
    notes = research(f"short form video ad hooks and formats for {_clean(brief, 80)}") if research_live else []
    return synthesize(brief, notes, seconds=seconds, aspect=aspect, salt=salt)


def wants_trends(text):
    return bool(re.search(
        r"\b(?:trend|trending|what's working|whats working|winning format|keep up with|current ads?)\b",
        str(text or ""), re.I))
