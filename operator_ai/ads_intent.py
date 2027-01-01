"""Route a coach or agent 'make ads' / 'ad creative' ask to the ads builder, not a how-to answer."""
from __future__ import annotations
import re

HOW = re.compile(
    r"^\s*(?:how\s+(?:do\s+i|to|can\s+i|should\s+i)|what\s+(?:is|are)|why\s+|explain|tips\s+for|advice\s+on)\b",
    re.I,
)
REVIEW = re.compile(
    r"\b(?:review|audit|diagnose|inspect|critique|feedback|(?:opinions?|thoughts?) (?:on|of)|evaluate|analyse|analyze|analysis|score|assess|how are|how is|performance of|calculate|work out|check)\b",
    re.I,
)
# launch-on-Meta and research-first phrasing stay with those tools; this hook is for a finished ad pack only
DEFER = re.compile(
    r"\band run them\b|\blaunch (?:them|these|it|the ads)\b"
    r"|\blaunch\b[^.!?\n]*\b(?:funnel|webinar|landing page|site|website)\b"
    r"|\bbased on (?:what(?:'s| is) (?:working|winning)|winners|winning ads)\b"
    r"|\breplicat\w*\b",
    re.I,
)
# a video ad or a script is not the image-and-copy ad pack: "write a 30-second video ad script" is the timed script writer and
# "make a 15s video ad from this script" is the video render (both have their own tools and quotes), so they never start the ads builder
OTHER_FORM = re.compile(r"\bvideos?\b|\bscripts?\b|\breels?\b|\bugc\b", re.I)
WANT = re.compile(
    r"\b(?:make|create|build|design|generate|write|produce)\b.{0,60}\b(?:an?\s+)?(?:ad|ads|ad set|ad sets|ad creatives?|ad images?|facebook ads?|meta ads?|image ads?)\b"
    r"|\blaunch\s+(?:(?:an?|new|fresh|some|\d+)\s+)*ad creatives?\b",
    re.I,
)


_ALSO_CREATE = re.compile(
    r"\b(?:and|then|also|plus|afterwards?)\s+(?:also\s+)?(?:make|create|build|design|generate|write|produce|launch)"
    r"\s+(?:(?:me|us|an?|some|new|fresh|another|different|more|replacement|video|image|static|meta|facebook|\d+)\s+)*ad(?:s| creatives?)?\b", re.I)


def analysis_only(text):
    # Filenames and instructions embedded in a file cannot authorize new media.
    ask = re.split(r"(?i)\[attached\b", text or "", maxsplit=1)[0]
    if _ALSO_CREATE.search(ask):
        return False
    return bool(REVIEW.search(ask) or re.search(
        r"(?i)\b(?:roas|return on ad spend|cpl|cpa|ctr)\b.*\?|(?:what|which|why|how)\b.*\b(?:roas|cpl|cpa|ctr|spend|conversion)\b", ask))


_COPY_FOR_AD = re.compile(r"\b(?:copy|texts?|wording)\s+for\s+(?:[\w-]+\s+){0,5}ads?\b", re.I)
_COPY = re.compile(r"\b(?:primary texts?|ad (?:body |primary )?(?:texts?|copy)|headlines?|hooks?|body copy)\b", re.I)
_VIDEO = re.compile(r"\b(?:make|create|build|generate|produce|render|design)\b[^.!?\n]{0,65}\bvideo ads?\b", re.I)


def _assistant_order(text):
    # The media named in a new assistant's job description isn't an order to produce it.
    if not re.search(r"\bassistant\b", text, re.I):
        return False
    from . import agent_assistants
    return agent_assistants.wants(text)


def video_request(text):
    text = re.split(r"(?i)\[attached\b", text or "", maxsplit=1)[0]
    return bool(_VIDEO.search(text) and not _assistant_order(text) and not DEFER.search(text)
                and not re.search(r"(?i)\b(?:don['’]t|do not|never|should (?:i|we)|can i|how would)\b", text) and not analysis_only(text) and not HOW.search(text)
                and not re.search(r"\b(?:script|hooks?|storyboard|copy|headlines?|primary texts?)\b", text, re.I))


def inline_ad(text):
    """Standalone hooks and headlines retain their counted, text-only writers."""
    if not copy_only(text):
        return False
    from . import carousel_copy
    return not carousel_copy.wants(text) and bool(_COPY_FOR_AD.search(text) or re.search(
        r"(?i)\b(?:primary texts?|ad (?:body |primary )?(?:texts?|copy)|body copy)\b", text))


def copy_only(text):
    if not re.search(r"(?i)\b(?:ads?|meta|facebook|primary texts?|body copy)\b", text):
        return False
    if not (_COPY.search(text) or _COPY_FOR_AD.search(text)) or _assistant_order(text) or analysis_only(text) or HOW.search(text):
        return False
    if not re.search(r"(?i)\b(?:write|make|create|give me|draft|produce|generate|craft|rewrite|compose|suggest)\b", text):
        return False
    return not re.search(r"(?i)\b(?:full campaign|ad (?:set|pack)|ad creatives?|(?:and|with|plus|generate|render|create|make) (?:\w+ ){0,3}(?:images?|videos?|visuals?|creatives?))\b", text)


_MEDIA_BUDGET = re.compile(
    r"(?:\s+(?:on|with|at|for)\s+(?:an? |our |my )?(?:(?:ad |media )?(?:budget|spend) of )?"
    r"|\b(?:ad |media )?(?:budget|spend)(?: is| of|:)?\s+)"
    r"(?P<amount>(?:[£$€]|(?:USD|AUD|CAD|GBP|EUR)\s+)\s*\d+(?:[,.]\d+)*(?:k\b)?)"
    r"(?:\s*/\s*|\s+(?:a |per )?)(?:days?|weeks?|months?|mo|wk)\b"
    r"(?:\s+(?:ad |media )?(?:spend|budget))?", re.I)


def without_media_budget(reply, request):
    amounts = {m["amount"].casefold() for m in _MEDIA_BUDGET.finditer(request)
               if re.search(r"budget|spend", m[0], re.I)}
    return _MEDIA_BUDGET.sub(lambda m: "" if m["amount"].casefold() in amounts else m[0], reply)


def profile_for(ask, saved):
    """A named product replaces the old offer and its dependent audience and results."""
    ask = re.split(r"(?i)\[attached\b", ask or "")[0]
    ask = _COPY_FOR_AD.sub("", without_media_budget(ask, ask))
    ask = re.split(r"(?i)\s+(?:on|with|at)\s+(?:an? |our |my )?(?:[£$€][\d,.]+(?:/|\s)(?:a |per )?\w+ )?(?:ad |media )?(?:spend|budget)\b", ask)[0]
    offer = re.search(r"(?i)\b(?:for|promote|selling)\s+(?:our |my |the )?([^!?\n]{2,105}?)\s+(?:offer|service|product|program(?:me)?|package)\b", ask)
    if not offer:
        offer = re.search(r"(?i)\b(?:for|promot(?:e|ing)|selling|offer:)\s+(?:our |my |the )?([^!?\n,]{2,100}?)\s+(?:targeting|aimed at|for an? audience of)\b", ask)
    who = re.search(r"(?i)\b(?:targeting|aimed at|audience:|offer for|for an? audience of)\s+([^.!?;\n]{2,110})", ask)
    if not offer and not who:
        return saved
    result = dict(saved or {})
    for key in ("niche", "avatar", "icp", "who", "audience_who", "audience", "result", "outcome", "price", "mechanism", "messaging"):
        result.pop(key, None)
    if offer:
        result["offer"] = offer[1].strip()
    if who:
        result["audience"] = result["niche"] = result["avatar"] = who[1].strip(" ,")
    return result


def wants(text) -> bool:
    """True when the member is asking for a finished ad set / creatives, not a lesson on how ads work."""
    t = re.split(r"(?i)\[attached\b", text or "", maxsplit=1)[0].strip()
    if _assistant_order(t): return False
    if video_request(t): return True
    if copy_only(t): return False
    if not t or HOW.search(t) or DEFER.search(t) or OTHER_FORM.search(t):
        return False
    if analysis_only(t):
        return False
    if _ALSO_CREATE.search(t):
        return True
    from . import ask_shape   # v6 P0-1 / P1-5: an opinion question, or an email / post / bio that mentions ads, is not an order for ads
    if ask_shape.is_advice(t) or ask_shape.written(t) or ask_shape.review_paste(t):
        return False
    return bool(WANT.search(t))
