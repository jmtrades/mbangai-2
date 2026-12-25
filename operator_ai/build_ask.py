"""Is this message an order to BUILD a page, or a request to look at one? Rules only, no model.

"Build a landing page offering a free posture audit" was sent to the page-audit tool, because "audit" was read as the job when it is the thing
the page sells. Both routers, the hosted-page builder and the page kind use this file, so the word means the same everywhere.

- build_page_ask(text): the member orders a landing / sales / opt-in page, website or funnel, and gives no link.
- own_verbs(text):      the text with "audit", "review", "check" ... taken out where they name an offer ("free audit", "audit call").
- reviews(text, rx):    does `rx` (a review-verb pattern) match as something the member asks for?"""
import re

_POLITE = r"(?:(?:hey|hi|hello|ok(?:ay)?|so|right|also|now|please|pls|and|then|just)\b[\s,:!.-]*)*(?:(?:can|could|would|will)\s+(?:you|u)\s+)?(?:please\s+|pls\s+|just\s+)?"
_MAKE = (r"(?:build|create|make|design|write|draft|generate|produce|code|host|put\s+together|set\s*up|spin\s+up|knock\s+up|whip\s+up|need|want|give\s+(?:me|us)|get\s+(?:me|us))")
_PAGE = (r"(?:(?:landing|sales|opt[- ]?in|squeeze|lead[- ]?magnet|lead[- ]?capture|capture|sign[- ]?up|registration|waitlist|wait[- ]list|booking|home|web|funnel|offer|application)[\s-]*pages?"
         r"|web\s?sites?|(?:sales\s+|webinar\s+|lead\s+)?funnels?|(?:micro)?sites?|(?:one[- ])?pages?)")
_JUDGE = r"(?:audit|review|check|critique|score|scor|rat(?:e|ing)|roast|feedback|analys|analyz|assess|teardown|evaluat|improv|fix|edit|rewrit)"
# words between the verb and the page: "me a clean demo", "a brand new high-converting". Never "an audit of my", never a second object.
_GAP = rf"(?:(?!{_JUDGE}\w*\b|of\b|on\b|for\b|from\b|about\b|to\b|and\b|or\b|with\b|my\s+(?:\w+\s+)?{_PAGE}\s+(?:better|load|look|convert|more)\b)[\w'\u2019-]+\s+){{0,7}}?"
_ORDER = re.compile(rf"\b{_MAKE}\s+{_GAP}(?P<page>{_PAGE})\b(?!\s*(?:{_JUDGE}|copy\b|headlines?\b|checklist|template|better\b|more\b|convert\b|faster\b|load\b))", re.I)
_BARE = re.compile(rf"^\W*(?:(?:an?|new|simple|quick|one|single|basic|free|nice|modern|clean|demo|proper|full)\s+)*(?!{_JUDGE})(?P<page>{_PAGE})\s+(?:for|about|offering|selling|promoting|that\s+(?:sells|offers|promotes))\b", re.I)
_SOCIAL = re.compile(r"\b(?:facebook|fb|instagram|linkedin|youtube|tiktok|google\s+business|business|company)\s+$", re.I)
_LOOK_FIRST = re.compile(rf"^\W*{_POLITE}(?:scan|audit|check|review|critique|score|rate|roast|assess|evaluate|look\s+(?:at|over)|tear\s+down|(?:give|get)\s+(?:me|us)\s+(?:some\s+|an?\s+)?(?:quick\s+)?(?:feedback|audit|review|critique))\b", re.I)
_LOOK_THEN = re.compile(rf"\b(?:audit|review|critique|check|scan|look\s+(?:at|over))\s+(?:my|our|this|their|his|her)\s+(?:[\w'-]+\s+){{0,3}}?{_PAGE}\b", re.I)
_URL = re.compile(r"https?://|\bwww\.|\b[\w-]+\.(?:com|co|io|ai|org|net|app|dev|uk|shop|store)\b(?:/|\b)", re.I)

# "audit" and friends as the name of an offer. Before a verb stands nothing, a comma or one of these words ("and audit it", "please check").
_NOUN = r"(?:audits?|reviews?|check(?:[- ]?ups?)?|critiques?|scores?|scans?|assessments?|analysis|feedback|teardowns?|diagnos(?:is|tics?))"
_NOT_BEFORE = (r"and|then|to|please|pls|also|just|or|you|u|now|can|could|would|will|me|us|it|i|we|they|like|want|need|let|let's|lets|not|don't|dont|first|quickly|"
               r"help|go|should|must|your|some|any|give|get|do|run|this|that|after|before|but")
_TARGET = r"(?:my|our|the|this|that|these|those|his|her|their|its|it)"
_OFFER_NOUN = re.compile(rf"(?<![\w'\u2019-])(?P<lead>(?!(?:{_NOT_BEFORE})\s)[\w%'\u2019-]+\s+){_NOUN}\b(?!\s+{_TARGET}\b)(?!\s+(?:of|on|for)\s+{_TARGET}\s+(?:[\w'-]+\s+){{0,3}}?{_PAGE}\b)", re.I)
_AS_NAME = re.compile(rf"\b{_NOUN}(?=\s+(?:offers?|calls?|sessions?|services?|packages?|bookings?|appointments?|requests?|days?)\b)", re.I)
_LOOK_ANY = re.compile(r"\b(?:scan|audit|check|look\s+(?:at|over))\b", re.I)
_MAKES = re.compile(r"\b(?:build|create|make|design|write|draft|generate|produce|put\s+together)\b", re.I)


def _flat(text): return " ".join(str(text or "").split())


def build_page_ask(text):
    """The job is to make a page, website or funnel. A link in the message, or a review asked for first, is a different job."""
    t = _flat(text)
    if not t or "[Attached " in t or _URL.search(t) or _LOOK_FIRST.search(t): return False
    m = next((x for x in _ORDER.finditer(t) if not _SOCIAL.search(t[:x.start("page")])), None)
    if not m:
        m = _BARE.match(t)
        return bool(m) and not _LOOK_ANY.search(own_verbs(t, True))
    return not _LOOK_THEN.search(t[:m.start()])


def own_verbs(text, page=None):
    """The text without the review words that name an offer. In a message that builds no page, "website audit" stays a request."""
    t = str(text or "")
    if page is None: page = build_page_ask(t)
    t = _AS_NAME.sub("offer", t)
    def swap(m):
        lead = m.group("lead")
        if not page and re.fullmatch(rf"(?:{_PAGE}|an?|the|my|our)\s+", lead, re.I) and not re.search(r"\b(?:free|paid|offering|promoting|selling)\s+(?:[\w'-]+\s+){0,3}$", t[:m.end("lead")], re.I): return m.group(0)
        return lead + "offer"
    return _OFFER_NOUN.sub(swap, t)


def reviews(text, rx):
    """True when the member asks for the review themselves. False when every match only names what is being sold on the page."""
    t = str(text or "")
    if not rx.search(t): return False
    if build_page_ask(t): return False
    return not _MAKES.search(t) or bool(rx.search(own_verbs(t, False)))
