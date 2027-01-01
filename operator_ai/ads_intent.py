"""Route a coach or agent 'make ads' / 'ad creative' ask to the ads builder, not a how-to answer."""
from __future__ import annotations
import re

HOW = re.compile(
    r"^\s*(?:how\s+(?:do\s+i|to|can\s+i|should\s+i)|what\s+(?:is|are)|why\s+|explain|tips\s+for|advice\s+on)\b",
    re.I,
)
REVIEW = re.compile(
    r"\b(?:review|audit|diagnose|inspect|critique|evaluate|analyse|analyze|analysis|score|assess|how are|how is|performance of|calculate|work out|check)\b",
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


def wants(text) -> bool:
    """True when the member is asking for a finished ad set / creatives, not a lesson on how ads work."""
    t = re.split(r"(?i)\[attached\b", text or "", maxsplit=1)[0].strip()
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
