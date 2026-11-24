"""F-144 (sweep 2, 14 Nov): questions ABOUT the product get an answer, never a paid job.
'Can I upload my own footage for the video ad? How?' used to start a 60-credit in-house render; 'Which formats can you make?'
went to the coach. These two answer in chat from the app's own facts (the creative registry and the footage switch). No tool runs,
nothing is charged."""
import re

_Q = r"(?:^|[.!?]\s+)\s*(?:can|could|do|does|is|how|where|what|which|am)\b"
FOOTAGE_HOWTO = re.compile(r"\b(?:can|could|how)\b[^.?!\n]{0,40}\b(?:i|we|you)\b[^.?!\n]{0,25}\b(?:upload|use|add|send|attach|give you|share)\b[^.?!\n]{0,30}\b(?:my|our)\s+(?:own\s+)?"
                           r"(?:footage|videos?|clips?|recordings?|filmed|raw)\b", re.I)
FORMATS_Q = re.compile(r"\b(?:which|what)\s+(?:ad\s+|creative\s+|video\s+|kind of\s+|kinds of\s+|types? of\s+)?(?:ad\s+)?formats?\b[^.?!\n]{0,40}\b(?:can|do|does|could)\s+you\b"
                       r"|\b(?:which|what)\s+(?:ad\s+)?formats?\s+(?:are|is)\s+(?:there|available|supported)\b", re.I)
BUILD_VERB = re.compile(r"\b(?:make|build|create|write|render|generate|design|do)\s+(?:me\s+)?(?:an?\s+|\d+\s+|some\s+|the\s+|my\s+)", re.I)

# F-145 (d): "make me a video ad from my own footage" with no file attached used to start a generic in-house render. Without the file
# there is nothing to cut, so it gets the honest next step (attach the video, or 'coming soon' while footage cuts are off). No tool runs.
FROM_FOOTAGE = re.compile(r"\b(?:from|using|with|out of|of)\s+(?:my|our)\s+(?:own\s+)?(?:footage|videos?|clips?|recordings?|raw footage|filmed (?:footage|clips?|videos?))\b", re.I)
AD_WORD = re.compile(r"\b(?:ads?|creatives?|reels?|clips?|cuts?|videos?)\b", re.I)

def footage_build_answer():
    if _footage_on():
        return ("Happy to. Attach the video first: tap the paperclip in this chat (or drop the file here), MP4 or MOV up to 1 GB. "
                "Then I'll find the strongest moments, show you the cost, and cut the ads once you confirm. Nothing has been charged.")
    return footage_answer()

def _footage_on():
    try:
        from . import footage_ads
        return footage_ads.renders_enabled()
    except Exception: return False

def footage_answer():
    if _footage_on():
        return ("Yes. Tap the paperclip in this chat (or drop the file here) and attach your video: MP4 or MOV, up to 1 GB. "
                "I'll find the strongest moments and cut ads from it, keeping your own face and voice. "
                "You see the cost before anything renders, and nothing is charged until you confirm the cut.")
    return ("I can't cut ads from your own footage in this workspace. Nothing has been charged. "   # C-21: fix-or-hide, never "coming soon"
            "Right now I can make in-house image ads, carousels and short motion video ads, or write you a video script to film yourself. "
            "Want me to write the script?")

def formats_answer():
    lines = ["Here's what I can make for ads right now:",
             "- **Image ads**: square (1:1), portrait (4:5) or story (9:16).",
             "- **Carousels**: one card per point, square (1:1) or portrait (4:5).",
             "- **Short motion video ads**: vertical (9:16), square (1:1), portrait (4:5) or landscape (16:9).",
             "- **Ad copy and video scripts**: hooks, primary text, headlines and a script you can film."]
    if _footage_on(): lines.append("- **Ads cut from your own footage**: upload a video and I'll cut it into ads.")   # C-21: hidden when off
    lines.append("Tell me which ones you want. Anything that uses credits shows the cost first, and nothing runs until you say go.")
    return "\n".join(lines)

def route(text):
    """-> a plan dict {'action': 'reply', ...} for a product how-to question, else None. A message that also asks for a build
    ('make me 3 ads… which formats can you make?') is left to the normal planner."""
    t = (text or "").strip()
    if not t or len(t) > 400 or "[Attached " in t: return None
    asks = "?" in t or re.search(_Q, t, re.I)
    if FOOTAGE_HOWTO.search(t) and asks and not BUILD_VERB.search(t) and not re.search(r"\b(?:here(?:'s| is)|attached|i(?:'ve| have) (?:uploaded|attached))\b", t, re.I):
        return {"action": "reply", "reply": footage_answer()}
    if BUILD_VERB.search(t) and FROM_FOOTAGE.search(t) and AD_WORD.search(t):
        return {"action": "reply", "reply": footage_build_answer()}
    if FORMATS_Q.search(t) and not BUILD_VERB.search(t):
        return {"action": "reply", "reply": formats_answer()}
    return None
