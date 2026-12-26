"""What kind of ask a chat message is, read from the member's own instruction and never from words inside text they pasted or from the
subject they want something written about. Rules only, no model. The routers use it so one word ("ads", "webinar", "scale") can't pick a tool.

- is_advice(text):      "Should I make a video or an image ad first?" asks for an opinion. It never starts a render, a build or a launch.
- review_paste(text):   "critique my headline: Build your funnel fast" -> what is being reviewed and the pasted words, however short.
- written(text):        "write a LinkedIn post about video ads" -> the written format asked for (post, email, bio, ...), whatever it is about.
- chat_copy(text):      a written ask that a keyword router used to turn into an ad build, a render, a webinar, a lead sweep or a live report."""
import re

_POLITE = r"(?:(?:hey|hi|yo|ok(?:ay)?|so|right|also|now|then|and|bro|mate|please|pls|quick one)\b[\s,:!.-]*)*(?:(?:can|could|would|will)\s+(?:you|u)\s+(?:please\s+|pls\s+|just\s+)?)?(?:please\s+|pls\s+|just\s+)?(?:help\s+me\s+(?:to\s+)?)?"

# ------------------------------------------------------------------ advice and comparison questions
# "do" orders something only with an object to make: "do me a video ad", never "do video ads work" or "do I need one"
_MAKE = r"(?:make|create|build|generate|render|produce|design|film|shoot|run|launch|write|draft|do(?=\s+(?:me|us|an?|\d+|it|one|them|both|that|this)\b))"
_LEADIN = re.compile(r"^\W*(?:(?:hey|hi|hello|yo|ok(?:ay)?|so|right|bro|mate|well|and|but|also|quick\s+(?:one|question|q))\b[\s,:!.-]*)+", re.I)
_ADVICE_START = re.compile(
    r"^\W*(?:(?:should|shud|shall)\s+(?:i|we|my|our|a|an|the)\b"
    r"|can\s+(?:i|we)\b(?!\s+(?:please\s+)?(?:get|have|see|grab)\b)"
    r"|(?:do|does)\s+(?:i|we|you\s+(?:think|recommend|reckon|suggest)|my|our|a|an|the|most|many|people|coaches|video|image|static|reels?|photo|ugc|carousel|short|long|meta|facebook|instagram|tiktok|google|youtube|linkedin|ads?|creatives?|thumbnails?)\b"
    r"|(?:is|are)\s+(?!(?:my|the|our|your)\s+(?:ads?|campaigns?)\s+(?:live|running|on|ready|done|approved)\b)"
    r"|which\b|would\s+(?:it|a|an|the|i|we|my|video|image|static)\b"
    r"|what\b|what's\b|how\b|why\b|when\s+should\b)", re.I)
# "Would you make a video ad for a $2k offer?" asks for an opinion. "Would you make me a video ad" and "... for my gym" order one.
_WOULD_YOU = re.compile(r"^\W*would\s+you\s+(?:ever\s+|personally\s+|rather\s+)?" + _MAKE + r"\b(?!\s+(?:me|us)\b)", re.I)
_WOULD_ORDER = re.compile(r"\bfor\s+(?:me|us|my|our)\b|\bplease\b|\bpls\b", re.I)
_WONDER = re.compile(r"\b(?:i\s+(?:want|need|would\s+like|'d\s+like)\s+to\s+know|i'?d\s+like\s+to\s+know|i\s+wonder|i'?m\s+wondering|wondering|not\s+sure|(?:can'?t|cannot)\s+decide|trying\s+to\s+decide|tell\s+me)\s+"
                     r"(?:if|whether|which)\b|\bif\s+(?:i|we)\s+should\b|\bwhether\s+(?:i|we)\s+(?:should|need)\b", re.I)
_COMPARE = re.compile(r"\bbetter\b|\bworth\s+it\b|\bwork(?:s|ing)?\s+(?:for|better|best)\b|\bneed\s+to\b", re.I)
_OR = re.compile(r"\b(?:videos?|images?|photos?|static|reels?|carousels?|ugc|ads?|tiktok|meta|facebook|instagram|google|youtube|vsl|webinar|picture|graphic)s?\b[^.?!\n]{0,40}\bor\b[^.?!\n]{0,40}"
                 r"\b(?:videos?|images?|photos?|static|reels?|carousels?|ugc|ads?|tiktok|meta|facebook|instagram|google|youtube|vsl|webinar|picture|graphic)s?\b", re.I)
# An order for the piece, wherever it sits in the message.
_ORDER = re.compile(
    r"^\W*" + _POLITE + r"(?:go\s+ahead\s+and\s+)?" + _MAKE + r"\b"
    r"|\b(?:can|could|will)\s+(?:you|u)\b(?!\s+(?:explain|tell|say|recommend|advise)\b)"
    r"|\b" + _MAKE + r"\s+(?:me|us)\b|\b(?:give|get|send)\s+(?:me|us)\b(?!\s+(?:your|some|an?)?\s*(?:advice|opinion|thoughts|view|tips))"
    r"|(?:[.!?\n;]|,\s*(?:and|then|so|and\s+then)|\band\s+then)\s*(?:then\s+|and\s+|now\s+|please\s+|pls\s+|just\s+|also\s+)*" + _MAKE + r"\s+(?:it|one|them|both|that|this|the|an?|my|\d+)\b"
    r"|\bi\s+(?:want|need)\s+(?:an?|\d+|some|the)\s", re.I)
MEDIA = re.compile(r"\b(?:videos?|images?|photos?|pictures?|statics?|reels?|carousels?|ugc|creatives?|thumbnails?|ads?|adverts?|graphics?|visuals?|clips?)\b", re.I)


def _instruction(text):
    return " ".join(str(text or "").split())


def is_advice(text):
    """The member asks for an opinion, a comparison or whether something works. No imperative to make the thing."""
    t = _LEADIN.sub("", _instruction(text), count=1)
    if not t or len(t) > 500 or "[Attached " in t or t.startswith("/"): return False
    if _WOULD_YOU.search(t): return not _WOULD_ORDER.search(t)
    if _ORDER.search(t): return False
    if _ADVICE_START.search(t) or _WONDER.search(t): return True
    return bool(t.endswith("?") and (_COMPARE.search(t) or _OR.search(t)))


# Tools an opinion question must never start: each one renders, builds, spends or changes something.
_PAID_BUILDS = frozenset({"creative", "video_edit", "meta_make_run", "meta_launch", "meta_scale", "meta_budget", "gads_run", "ad_creatives", "creative_pack", "ad_designs", "mockups", "funnel_run", "site_build"})


def guard(plan, text):
    """A planner result (plan, how) that would render, build ads or launch for an opinion question becomes the coach's answer."""
    try:
        p, how = plan
        calls = (p or {}).get("calls") or []
        if (p or {}).get("action") != "tools" or not calls or not MEDIA.search(str(text or "")) or not is_advice(text): return plan
        if not any(c.get("tool") in _PAID_BUILDS or (c.get("tool") == "build" and c.get("skill") != "optimise") for c in calls): return plan
        return {"action": "tools", "say": "", "calls": [{"tool": "coach", "question": str(text).strip()}]}, "coach"
    except (TypeError, ValueError, AttributeError):
        return plan


# ------------------------------------------------------------------ an order to build a page
_PAGE_NOUN = r"(?:(?:landing|sales?|opt-?in|squeeze|lead[- ]?magnet|sign[- ]?up|booking|home|web)[- ]?pages?|web\s?sites?|funnels?|pages?|site)"
_PAGE_BUILD = re.compile(r"\b(?:build|create|make|design|write|generate|put\s+together|set\s+up|spin\s+up)\b"
                         r"(?P<gap>(?:\s+(?!(?:my|our|audits?|reviews?|critiques?|checks?|checklists?|scans?|scores?|reports?|of|for|about|on|from|with|and|then|to)\b)[\w'&/-]+){0,8}?)"
                         r"\s+(?:(?:my|our)\s+(?:[\w'-]+\s+){0,2}?)?" + _PAGE_NOUN + r"\b(?!\s+(?:audits?|reviews?|checks?|checklists?|scans?|reports?|critiques?)\b)", re.I)
_LOOK_WORD = re.compile(r"\b(?:audits?|reviews?|checks?|check[- ]?ups?|scans?|critiques?|scores?|feedback|analysis|assessments?)\b", re.I)
# The word is the action asked for when it opens a clause ("... and check the copy") or acts on something of theirs ("a review of my site").
_LOOK_ORDER_FRONT = re.compile(r"(?:^|[.!?;:,\n]|\b(?:and|then|also|please|pls|just|to|you|u|i|we|me|us|or|now|first)\b|\b(?:(?:give|send)\s+(?:me|us|it)|do|run)\s+(?:an?|some|your)\b)\s*$", re.I)
_LOOK_ORDER_BACK = re.compile(r"^\s+(?:(?:on|of|over|out)\s+)?(?:my|our|this|that|these|those|it|its|the|your)\b", re.I)


def build_page_ask(text):
    """The member orders a page, site or funnel to be made and names no link: "create a landing page for my free posture audit".
    "Audit my landing page" and "write a review of my website" are looks at a page, so they are not one."""
    t = " ".join(str(text or "").split())
    return bool(t and not re.search(r"https?://|\bwww\.", t, re.I) and _PAGE_BUILD.search(t))


def without_offer_words(text):
    """The text with "audit", "check", "review" ... taken out where it only names what a page to be built is selling ("a free 15-minute
    posture audit"), so a router looking for a review does not find one there. Anything else comes back unchanged."""
    t = str(text or "")
    if not build_page_ask(t): return t
    def swap(m):
        acts = _LOOK_ORDER_FRONT.search(t[:m.start()]) or _LOOK_ORDER_BACK.search(t[m.end():])
        return m.group(0) if acts else "offer"
    return _LOOK_WORD.sub(swap, t)


# ------------------------------------------------------------------ a review of words the member pasted
_REVIEW = (r"(?:review|critique|rate|score|roast|audit|fix|improve|tighten|rewrite|punch\s+up|polish|edit|check|proof\s?read|feedback\s+on|thoughts\s+on|(?:give|get)\s+me\s+(?:some\s+)?feedback\s+on|"
           r"what\s+do\s+(?:you|u)\s+think\s+(?:of|about)|what(?:'?s|\s+is)\s+wrong\s+with|how\s+(?:good\s+)?is|is\s+(?:this|my))")
_THING = (r"(?:cold\s+|sales\s+|follow[- ]?up\s+|welcome\s+|outreach\s+|landing\s+page\s+|sales\s+page\s+|opt-?in\s+(?:page\s+)?|website\s+|page\s+|funnel\s+|webinar\s+|video\s+|ad\s+|ads\s+|facebook\s+|fb\s+|meta\s+|instagram\s+|insta\s+|ig\s+|"
          r"linkedin\s+|twitter\s+|tiktok\s+|youtube\s+|email\s+|call\s+|closing\s+|discovery\s+|setter\s+|vsl\s+|reel\s+|profile\s+|new\s+|first\s+|short\s+|main\s+|opening\s+)*"
          r"(?:e-?mail|subject\s+lines?|dm|dms|message|text|sms|whatsapp|script|sales\s+script|opener|opening|vsl|copy|headlines?|sub-?headline|hooks?|cta|captions?|bio|about(?:\s+section)?|post|tweet|thread|article|newsletter|"
          r"landing\s+page|sales\s+page|page|ad|ads|offer|pitch|tagline|slogan|loom|intro|p\.?s\.?)")
_REVIEW_HEAD = re.compile(r"\b" + _REVIEW + r"\s+(?:(?:on|of|for)\s+)?(?:this|my|our|the|these|his|her|their|a)?\s*(?P<what>" + _THING + r")\b", re.I)
_HERE_HEAD = re.compile(r"^\W*(?:(?:hey|hi|ok(?:ay)?|so|right|bro)\b[\s,]*)*(?:here(?:'?s|\s+is|\s+are)|this\s+is|these\s+are|my|our)\s+(?:my|our|the)?\s*(?P<what>" + _THING + r")(?:\s+(?:is|are|says?|reads?))?\s*$", re.I)
_ASK_TAIL = re.compile(r"(?:^|[.!?\n]\s*)((?:please\s+|can\s+you\s+|could\s+you\s+)?(?:review|critique|rate|score|roast|fix|improve|rewrite|tell\s+me\s+what|what\s+do\s+you\s+think|is\s+(?:it|this)\s+(?:any\s+)?good|thoughts|feedback|how\s+(?:can|do)\s+i\s+improve)\b[^\n]{0,160})$", re.I)
_QUOTE = re.compile("\"([^\"]{3,6000})\"|\u201c([^\u201d]{3,6000})\u201d|\u2018(.{3,6000}?)\u2019(?!\\w)|(?<![\\w'])'(\\S.{1,6000}?)'(?!\\w)", re.S)
# Something new to make from the pasted words: that is a build, not a review.
_BUILD_FROM = re.compile(r"\b(?:make|create|build|generate|render|turn|design|produce)\b[^:\"\u201c]{0,60}\b(?:page|site|website|funnel|video|image|ad|ads|creative|graphic|deck|slides|webinar|reel|app|calculator)\b", re.I)
_KINDS = ((r"\bloom\b", "loom_transcript"), (r"\be-?mails?\b|\bsubject\s+lines?\b|\bnewsletter\b", "email"),
          (r"\b(?:vsl|webinar\s+script|video\s+script)\b", "vsl"),
          (r"\b(?:sales|call|cold\s+call|closing|discovery)\s+(?:call\s+)?(?:script|pitch|opener|opening)\b", "sales_script"),
          (r"\b(?:dms?|dm\s+script|outreach|message|sms|whatsapp|text|setter)\b", "dm_script"),
          (r"\b(?:landing|sales?\s+page|opt-?in|page|website|funnel)\b", "landing"), (r"\b(?:ads?|creative|headlines?|hooks?)\b", "ad"),
          (r"\b(?:bio|captions?|post|tweet|thread|article|about|tagline|slogan)\b", "post"))


def work_kind(head):
    """The kind of work from the instruction only: 'my cold email' is an email even when the pasted words talk about ads."""
    return next((k for rx, k in _KINDS if re.search(rx, head or "", re.I)), "auto")


def split_paste(text):
    """-> (instruction, pasted words) for "<ask>: <words>", "<ask> 'words'" or "<ask>" with the words on the next lines; ('', '') otherwise."""
    t = str(text or "").strip()
    if not t or "[Attached " in t or t.startswith("/"): return "", ""
    m = re.match(r"([^:\n\"\u201c]{3,160}?)\s*:\s*(?!//)(\S.*)$", t, re.S)
    if m and not re.search(r"https?$", m.group(1), re.I): return m.group(1).strip(), m.group(2).strip()
    m = _QUOTE.search(t)
    if m and m.start() >= 3:
        body = next(g for g in m.groups() if g is not None).strip()
        return (t[:m.start()] + " " + t[m.end():]).strip(), body
    m = re.match(r"([^\n]{3,160})\n+(\S.*)$", t, re.S)
    if m: return m.group(1).strip(), m.group(2).strip()
    return "", ""


_COPY_LABEL = re.compile(r"^([^:\n]{0,160}?\b(?:copy|headlines?|scripts?|e-?mails?|dms?|messages?|captions?|posts?|bio|vsl|hooks?|subject\s+lines?|text))\s*:\s*(?!//)\S", re.I)


def before_paste(text):
    """The member's own instruction when they pasted copy after a label ("here's my landing page copy: Make a video ad ..."), else the text.
    Names, offers and orders are read from this, never from the pasted words."""
    m = _COPY_LABEL.match(str(text or "").strip())
    return m.group(1) if m else str(text or "")


def _unquote(s):
    s = s.strip()
    m = re.fullmatch("[\"\u201c'\u2018](.*)[\"\u201d'\u2019]\\s*[.!?]*", s, re.S)
    return m.group(1).strip() if m else s


def review_paste(text):
    """-> {"kind", "what", "text", "ask"} when the member pasted words of their own to be reviewed or fixed, else None."""
    if len(str(text or "")) > 12000: return None
    head, body = split_paste(text)
    if not head or not re.search(r"[A-Za-z]{2,}", body) or re.match(r"https?://\S+\s*$", body): return None
    if len(head.split()) > 28 or _BUILD_FROM.search(head): return None
    m = _REVIEW_HEAD.search(head); tail = ""
    if not m:
        h = _HERE_HEAD.match(head)
        if not h: return None
        k = _ASK_TAIL.search(body)
        if k and k.start(1) > 3: tail, body = k.group(1).strip(), body[:k.start(1)].strip()
        m = h
    if not body or not _unquote(body): return None
    if re.search(r"\b(?:write|draft|compose|create|make|build|generate|design)\b(?![^.?!]{0,30}\breview\b)", head[:m.start()], re.I): return None   # "write a 3-email sequence and critique this hook: ..." is two jobs
    what = m.group("what").strip().lower()
    return {"kind": work_kind(what), "what": what, "text": _unquote(body), "ask": (head + ". " + tail).strip(". ")}


# ------------------------------------------------------------------ a piece of writing
_WRITE = r"(?:write|draft|compose|craft|word|give\s+me|get\s+me|send\s+me|i\s+need|need|create|make|come\s+up\s+with|do|prepare)"
_COUNT = r"(?:\d{1,2}|an?|one|two|three|four|five|six|seven|eight|nine|ten|some|a\s+few|a\s+couple\s+of|another|the|my|our|me|us|his|her|their)"
_SOCIAL = r"(?:linkedin|instagram|insta|ig|facebook|fb|twitter|x|tiktok|threads|youtube|social(?:\s+media)?)"
_FORMATS = (("subject", r"(?:e-?mail\s+)?subject\s+lines?"), ("newsletter", r"newsletters?"),
            ("email", r"e-?mails?"), ("dm", r"(?:dms?|direct\s+messages?|inbox\s+messages?)"),
            ("sms", r"(?:whats\s?app(?:\s+(?:message|text|follow[- ]?ups?(?:\s+message)?))?|sms(?:\s+(?:message|text|follow[- ]?ups?(?:\s+message)?))?|text(?:\s+message)?s?|messages?)"),
            ("bio", r"(?:" + _SOCIAL + r"\s+)?(?:bios?|about\s+(?:me\s+)?section)"), ("caption", r"captions?"),
            ("article", r"(?:articles?|blog(?:\s+posts?)?)"), ("thread", r"threads?"), ("post", r"(?:posts?|tweets?|carousel\s+copy)"))
_FORMAT = "|".join(f"(?P<{k}>{rx})" for k, rx in _FORMATS)
_ADJ = r"(?:(?!about\b|for\b|to\b|that\b|which\b|saying\b|who\b|on\b|with\b|from\b|of\b|and\b|or\b|in\b|like\b|ads?\b)[\w'\u2019-]+\s+){0,5}?"
_WRITTEN = re.compile(r"^\W*" + _POLITE + _WRITE + r"\s+(?:up\s+)?(?:" + _COUNT + r"\s+){0,3}(?P<adj>" + _ADJ + r")(?:" + _FORMAT + r")\b(?P<rest>.*)$", re.I | re.S)
_SEQUENCE = re.compile(r"\b(?:sequences?|series|cadence|campaign|flow|autoresponder|automation|nurture|drip)\b", re.I)
_NOT_WRITING = re.compile(r"\b(?:images?|pictures?|photos?|graphics?|visuals?|designs?|videos?|reels?|render(?:ed)?|templates?\s+design|schedule|publish|send\s+(?:it|them)|calendar)\b", re.I)


def written(text):
    """-> {"format", "adj", "about"} when the piece asked for is writing, whatever subject it mentions, else None."""
    t = str(text or "").strip()
    if not t or len(t) > 1200 or "[Attached " in t or t.startswith("/"): return None
    m = _WRITTEN.match(t)
    if not m: return None
    fmt = next(k for k, _ in _FORMATS if m.group(k))
    adj = (m.group("adj") or "").strip()
    if _NOT_WRITING.search(adj) and not (fmt == "caption" and re.search(r"\breel\b", adj, re.I)): return None   # "make a video post", "an image for ..."
    return {"format": fmt, "adj": adj, "about": (m.group("rest") or "").strip(" .!?\n"), "ask": t}


_ADS = re.compile(r"\b(?:ads?|adverts?|campaigns?|creatives?|ad\s+sets?)\b", re.I)
_SCALE = re.compile(r"\bscal(?:e|es|ing)\b", re.I)
_WEBINAR = re.compile(r"\b(?:webinar|workshop|masterclass|live\s+training)\b", re.I)
_LEADS = re.compile(r"\b(?:leads?|prospects?|people|everyone|enquir\w+|inquir\w+|contacts?)\b", re.I)
_CHANNEL = re.compile(r"\b(?:whats\s?app|sms|text|e-?mail|dm|message)\b", re.I)
_ONE_PERSON = re.compile(r"\b(?:named|called)\s+[A-Z]|\b(?:to|for)\s+(?!A\b|I\b|An\b|The\b|My\b|Our\b|Meta\b|Facebook\b|Instagram\b|LinkedIn\b|TikTok\b|Google\b|YouTube\b|WhatsApp\b)[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?\b(?!\s+(?:ads?|coaches|clients|leads|owners))")
_WELCOME = re.compile(r"\b(?:welcome|onboarding|on-?boarding|kick-?off)\b", re.I)
_CLIENT = re.compile(r"\b(?:clients?|customers?|members?|students?)\b", re.I)
_REPORT_TEMPLATE = re.compile(r"\b(?:report|update|recap|summary)\b", re.I)
_TEMPLATE = re.compile(r"\b(?:templates?|example|sample|format|layout|skeleton|blank)\b", re.I)


def report_template(text):
    """"write a weekly client report template" asks for a reusable document, not for this week's numbers."""
    t = str(text or "").strip()
    if not t or len(t) > 300 or "[Attached " in t: return False
    return bool(re.search(r"\b(?:weekly|monthly|client|progress|performance|results?|ads?|campaign)\b[^.?!\n]{0,40}\breports?\s+(?:templates?|examples?|samples?|formats?|layouts?|skeleton)\b"
                          r"|\b(?:templates?|example|sample|format|layout|skeleton)\b[^.?!\n]{0,20}\b(?:of|for)\s+(?:an?|my|our|the)?\s*(?:[\w'-]+\s+){0,3}reports?\b", t, re.I)
                and re.search(r"\b(?:write|draft|give|make|create|build|need|show|want|send|do|design)\b", t, re.I))


def _has_webinar(user):
    try:
        from . import webinar_system as W
        if W.mine(user): return True
    except Exception: pass
    try:
        from . import sites
        return any(x.get("kind") in ("webinar", "webr") and not x.get("demo") for x in sites.mine(user))
    except Exception: return False


def chat_copy(text, user=None):
    """-> written() with a "job" when this is copy to write in the chat that a keyword router would have turned into something else, else None.
    The other written asks keep the builders they already have (cold email, sequences, posts with a design, one named lead)."""
    w = written(text)
    if not w: return None
    t = str(text); about = w["about"]; every = f"{w['adj']} {about}"
    if _SEQUENCE.search(w["adj"]) or re.match(r"\W*" + _SEQUENCE.pattern, about, re.I): return None
    if re.search(r"\b(?:and|then|plus)\s+(?:send|schedule|post|publish|launch|run|queue|book)\b", about, re.I): return None
    if w["format"] == "email" and _WELCOME.search(every) and _CLIENT.search(every) and not re.search(r"\bemails\b", t, re.I): return {**w, "job": "welcome"}
    if _WEBINAR.search(every) and w["format"] in ("email", "subject", "sms", "dm", "post", "caption"):
        if user is not None and w["format"] != "subject" and _has_webinar(user): return None   # their real webinar has its own emails: the webinar tool shows and queues them
        return {**w, "job": "webinar"}
    follow = re.search(r"\bfollow[- ]?ups?\b", every + " " + t, re.I)
    if follow and _LEADS.search(every) and _CHANNEL.search(t) and not _ONE_PERSON.search(about) and not re.search(r"\b(?:my|our|all|every|open|crm|ghl)\s+(?:\w+\s+)?(?:leads?|contacts?|prospects?)\b", about, re.I):
        return {**w, "job": "followup"}
    if _ADS.search(every) or _SCALE.search(every) or re.search(r"\b(?:videos?|reels?|images?|photos?)\b", about, re.I):
        if w["format"] in ("post", "thread") and re.match(r"^\W*" + _POLITE + r"(?:make|create|do)\b", t, re.I) and not re.search(r"\b(?:linkedin|twitter|tweet|x|thread|blog)\b", t, re.I): return None   # "make an Instagram post for my reel" may want the picture
        return {**w, "job": "copy"}
    if (w["format"] == "caption" and re.search(r"\bcaption\b", t, re.I)) or (w["format"] == "bio" and len(t.split()) <= 25): return {**w, "job": "copy"}
    return None


# ------------------------------------------------------------------ the plan
_JUDGE = re.compile(r"\b(?:review|critique|rate|score|roast|audit|check|proof\s?read|feedback|thoughts|what\s+do\s+(?:you|u)\s+think|wrong\s+with|how\s+(?:good\s+)?is|is\s+(?:this|my|it)|tell\s+me\s+what)\b", re.I)
_MEND = re.compile(r"\b(?:fix|improve)\b", re.I)
_USE_IT = re.compile(r"\b(?:make|create|write|turn|build|use|give|design|generate|render)\b[^.?!\n]{0,60}\b(?:from|with|using|into|for|about|on)\s+(?:this|it|that|these|them|the\s+above)\b", re.I)


def _review_call(text):
    r = review_paste(text)
    if not r: return None
    ask, body = r["ask"], r["text"]; short = len(body.split()) < 15
    bare = not _REVIEW_HEAD.search(ask) and not _ASK_TAIL.search(ask)   # "here's my landing page copy: ..." with no verb at all
    if bare:
        if re.search(r"\b(?:offer|pitch|ads?|script|message|text)$", r["what"]) or _USE_IT.search(body) or "?" in ask: return None
    elif not _JUDGE.search(ask) and not (_MEND.search(ask) and short): return None   # "rewrite my email: ..." keeps the rewrite it already gets
    return {"action": "tools", "say": "", "calls": [{"tool": "review_work", "kind": r["kind"], "what": r["what"], "text": body, "ask": ask}]}, "review"


def _limits(ask):
    """The member set limits on the answer ("don't rewrite it", "no email") or wants a whole sequence: the writer that follows those takes it."""
    from . import request_scope
    return request_scope.purpose(ask) in ("constrained", "sequence draft", "sequence edit")


def route(text, user=None):
    """-> (plan, how) for a piece of writing or a review of pasted words, which no keyword inside it may turn into another job; else None."""
    if report_template(text):
        return {"action": "tools", "say": "", "calls": [{"tool": "written_copy", "job": "report", "format": "document", "ask": str(text).strip()}]}, "write"
    r = _review_call(text)
    if r and not _limits(r[0]["calls"][0]["ask"]): return r
    w = chat_copy(text, user)
    if w and not _limits(text): return {"action": "tools", "say": "", "calls": [{"tool": "written_copy", **w}]}, "write"
    return None


_TOOL_WORD = re.compile(r"\b(?:calculators?|trackers?)\b", re.I)
_A_FILE = re.compile(r"\b(?:excel|xlsx?|spread\s?sheets?|google\s+sheets?|sheets?|csv|pdf|word|docx?|notion|airtable|template|printable)\b", re.I)
_MY_WEEK = re.compile(r"^\W*" + _POLITE + r"(?:summari[sz]e|sum\s+up|recap|give\s+me\s+(?:a\s+)?(?:summary|recap)\s+of)\s+(?:my|this|the|last)\s+week\b[^\n]{0,40}$", re.I)
_LOW = re.compile(r"\bmy\s+(?:[\w'-]+\s+){0,3}?(?:rates?|leads?|calls?|sales|conversions?|ctr|cpl|cpa|roas|bookings?|engagement|views|numbers|revenue|profit|show[- ]?ups?|retention|churn)\s+(?:is|are|has|have|keeps?|went|looks?|seems?)\s+"
                  r"(?:\w+\s+){0,3}?(?:low|bad|down|dropp\w+|terrible|awful|poor|high|stuck|flat|falling|fell|rubbish|weak|slow|dead|tank\w+|declin\w+)\b", re.I)
_HELP_WITH = re.compile(r"^\W*(?:hey\W+|hi\W+)?(?:i\s+)?(?:(?:really\s+)?(?:need|want|could\s+use)\s+(?:some\s+|your\s+)?(?:help|advice)|(?:can\s+you\s+|please\s+)?help(?:\s+me)?|(?:i'?m|i\s+am)\s+(?:struggling|stuck))\s+(?:with|on)\s+(?:my|our|the)\s+[\w' -]{3,60}[.!?]*$", re.I)


def mini_app(text):
    """"make me a tracker for my leads", "build a calculator that shows my cost per booked call": a working page, never a written plan."""
    t = str(text or "").strip()
    if not t or len(t) > 600 or "[Attached " in t or not _TOOL_WORD.search(t) or _A_FILE.search(t) or is_advice(t): return None
    from . import tools_builder
    if not tools_builder.detect(t): return None
    return {"action": "tools", "say": "", "calls": [{"tool": "mini_app", "request": t}]}, "fast"


def _instead_of_menu(got, text):
    """The "what do you want me to build first?" menu is for a message that says nothing. One that names the problem gets coached on it."""
    p = got[0] if isinstance(got, tuple) else got
    if not (isinstance(p, dict) and p.get("action") == "clarify" and (_LOW.search(text or "") or _HELP_WITH.match(text or ""))): return got
    return {"action": "tools", "say": "", "calls": [{"tool": "coach", "question": str(text).strip()}]}, "coach"


def _week(text):
    return ({"action": "tools", "say": "", "calls": [{"tool": "report_now"}]}, "fast") if _MY_WEEK.match(str(text or "")) else None


def _numbers(text):
    from . import adset_diagnosis
    return ({"action": "tools", "say": "", "calls": [{"tool": "ad_sets", "text": str(text).strip()}]}, "answer") if adset_diagnosis.answer(text) else None


def _pause_live(text):
    """"pause my ads" is the ads on Meta for every role, exactly as the chat reads it (v6 P0-2). A member who may not touch the ad account
    gets told so by the tool; it is never an ads build."""
    from . import control_intent
    return ({"action": "tools", "say": "", "calls": [{"tool": "meta_pause"}]}, "control") if control_intent.live_ads(text) else None


def _pipeline(text):
    """"set up a pipeline with stages: ..." is answered by crm_setup in the chat, so the plan says the same and never "what do you want?" (v6 P1-10)."""
    from . import crm_setup
    return ({"action": "tools", "say": "", "calls": [{"tool": "crm_setup"}]}, "rules") if crm_setup.wants(text) else None


def routed(fn):
    """plan(text, tid, user) with the two rules above it: writing and pasted reviews first, and no paid build for an opinion question."""
    import functools

    @functools.wraps(fn)
    def plan(text, tid, user):
        from . import intent_gate
        if intent_gate.inline(text):
            return fn(text, tid, user)
        return _pause_live(text) or route(text, user) or _numbers(text) or mini_app(text) or _week(text) or _pipeline(text) or _instead_of_menu(guard(fn(text, tid, user), text), text)
    return plan
