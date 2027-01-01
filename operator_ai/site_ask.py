"""live-fixes-2 (#10): "build me a website" and "make me a booking page" were routed to the VSL funnel (a 9-part VSL script, a video
page and its intake form). They are their own asks:
  - booking page -> a landing page + booking-request page + thank-you page for the member's offer (no video box, no VSL script);
  - website      -> the same hosted page set framed as the business's website (home with offer, who it's for, booking, thank-you).
Both are built as a private draft preview on the member's own link (sites.build, kind "vsl" with the landing + booking flags, the
builder that already serves "landing page" asks). Nothing is published, sent or emailed. In a paying workspace hosted pages are the
priced funnel_build action from the price book, so the price is quoted first and the build runs on "yes" (one charge)."""
import contextlib
import re
import traceback

WEBSITE = re.compile(r"\b(?:web\s?site|web\s+page|home\s?page|site\s+for\s+my\s+(?:business|clinic|studio|gym|practice|agency|company|brand)|"
                     r"(?:business|clinic|studio|gym|practice|agency|company|personal|portfolio)\s+site)\b", re.I)
BOOKING = re.compile(r"\b(?:booking|appointment|scheduling|book[- ]a[- ](?:call|session|consult\w*)|consult\w*|discovery[- ]call|calendar)\s+(?:page|site|form|link\s+page)\b", re.I)
# t976u: "set up a booking calendar so leads can book a call" opened the Google Calendar OAuth paste card (client id, secret, refresh
# token) instead of building anything. A booking calendar / booking system / scheduler for leads is the booking page build.
BOOKING2 = re.compile(r"\b(?:booking|appointment|scheduling)\s+(?:calendar|system|tool|link|widget)\b|\bscheduler\b"
                      r"|\bso\s+(?:that\s+)?(?:leads|people|clients|customers|prospects|patients|students|members|they)\s+can\s+book\b", re.I)
CAL_CONNECT = re.compile(r"\b(?:connect|link|sync|hook\s+up|integrate|google|outlook|calendly|cal\.com|acuity|icloud|gmail|zoom)\b", re.I)
VERB = re.compile(r"\b(?:make|build|create|design|set ?up|put together|give|need|want|get|spin up|launch|do)\b", re.I)
NOT_SITE = re.compile(r"\b(?:vsl|video sales letter|webinar|masterclass|funnel|sales page|opt-?in|squeeze|lead magnet|review|critique|score|audit|feedback|"
                      r"improve|fix|rewrite|edit|change|publish|word doc|docx|pdf|spreadsheet|excel|slides?|deck|copy for|analy[sz]e|"
                      r"web\s?app|database|login|dashboard|portal)\b", re.I)
_Q = re.compile(r"^\s*(?:how|what|why|which|should|is|are|do|does|can\s+you\s+explain|tell\s+me\s+about)\b", re.I)
_YES = re.compile(r"^\s*(?:yes|yep|yeah|ok(?:ay)?|sure|go(?:\s+ahead)?|do\s+it|confirm|no\s+thanks|no)\b", re.I)   # the answer to the price card, not a new ask


# t974u (Junior, 6 Dec: "when it's asked to build a landing page it just gives the copy"): landing / opt-in / sales / funnel page asks were
# sent to the VSL-funnel intake card (paying workspace) or to the copywriter (copy only, no page). They are a page build like the website:
# real designed HTML pages on the member's own link, a private preview in the chat, a download pack, edits by chat.
PAGE = re.compile(r"\b(?:(?P<optin>opt[- ]?in|optin|squeeze|lead[- ]?magnet|lead[- ]capture|capture|sign[- ]?up|signup|waitlist|wait[- ]list)"
                  r"|(?P<sales>sales)|landing|funnel)\s+pages?\b", re.I)
NOT_PAGE = re.compile(r"\b(?:vsl|video sales letter|webinar|masterclass|review|critique|score|audit|feedback|improve|fix|rewrite|edit|change|publish|"
                      r"word doc|docx|pdf|spreadsheet|excel|slides?|deck|analy[sz]e|web\s?app|database|login|dashboard|portal|"
                      r"(?:just|only)\s+(?:the\s+)?(?:copy|words|text|headlines?)|copy\s+only|copy\s+for|headlines?\s+for|ideas?\s+for|tips?\s+(?:for|on)|"
                      r"examples?\s+of|templates?\s+for|ads?\s+for|emails?\s+for|outline\s+(?:for|of)|wireframe|facebook|instagram|linkedin|"
                      r"tiktok|youtube|google business|landing\s+page\s+(?:views|visits|conversion|rate|traffic|speed))\b", re.I)
_NOUN_ASK = re.compile(r"^\s*(?:(?:a|an|my|our|new|the|simple|quick|one|single|basic|free|nice|modern|clean|proper|real|full|mobile|high[- ]converting)\s+)*(?:opt[- ]?in|optin|squeeze|lead[- ]?magnet|sales|landing|funnel|"
                       r"capture|sign[- ]?up|signup|waitlist)\s+pages?\b(?:\s*$|\s*[:,–—-]|\s+(?:for|about|to|that|which|selling|promoting|with)\b)", re.I)
NOT_PAGE_VERB = re.compile(r"^\s*(?:please\s+)?(?:check|export|import|post|share|delete|remove|open|find|list|track|test|show|send|copy|duplicate|archive|unpublish|rename|translate|read|summari[sz]e)\b", re.I)
PAGE_LABEL = {"landing": "landing page", "optin": "opt-in page", "sales": "sales page"}


def page_kind(text):
    """t974u: 'landing' | 'optin' | 'sales' | None. 'build me a landing page for my coaching offer', 'create an opt-in page',
    'landing page for my dog grooming business' -> a page build; questions, reviews, edits, copy-only and VSL / webinar asks are not."""
    from . import ask_shape
    t = str(text or "")
    if ask_shape.review_paste(t): return None   # pasted copy to look at, not an order for a page
    t = ask_shape.before_paste(t)
    if not t or len(t) > 800 or "[Attached " in t or _Q.search(t) or _YES.match(t) or t.rstrip().endswith("?") and not VERB.search(t): return None
    generic = re.match(r"(?i)^\s*(?:(?:can|could|would) you |please )?(?:put up|make|create|build|design|set up)\s+(?:me\s+)?(?:a|my|our|the)\s+page\s+(for|to sell|to promote)\s+", t)
    if generic and not NOT_PAGE.search(re.sub(r"(?i)\b(?:my|our|the|an) audit\b", "", t)):
        return "sales" if generic[1].lower() == "to sell" else "landing"
    m = PAGE.search(t)
    if not m or NOT_PAGE.search(ask_shape.without_offer_words(t)) or NOT_PAGE_VERB.search(t): return None
    if not (VERB.search(t) or _NOUN_ASK.search(t)): return None
    if re.search(r"(?i)^\s*(?:write|draft)\b", t) and not re.search(r"(?i)\b(?:build|make|create|design|set ?up|host)\b", t): return None   # 'write my sales page' = the copywriter
    if m.group("optin") or re.search(r"(?i)\bopt[- ]?in\s*(?:\+|&|and\b|,|/)", t): return "optin"   # v5 P0-4: "opt-in + booking funnel page" keeps its opt-in step
    if m.group("sales"): return "sales"
    return "landing"


# t974u: the follow-up after copy ("put it on a html", "turn this into a landing page", "give me the html") builds the page FROM that copy
REFERS = re.compile(r"\b(?:it|this|that|the copy|this copy|that copy|the above|my copy)\s+(?:in(?:to)?|on(?:to)?|as|to)\b|\bfrom (?:it|this|that|the copy|the above|my copy)\b", re.I)
FOLLOW = re.compile(r"\b(?:turn|convert|put|make|build|code|design|give|send|show|create|do)\b[^.?!\n]{0,40}?\b(?:it|this|that|the copy|this copy|the above|my copy)\s+"
                    r"(?:in(?:to)?|on(?:to)?|as|to)\s+(?:(?:a|an|the|real|actual|proper|full|live|working)\s+)*(?:html|web ?page|landing page|sales page|opt-?in page|page|site)\b"
                    r"|\b(?:give|send|show)\s+me\s+the\s+(?:full\s+)?html\b|\bwhere(?:'s| is)\s+the\s+(?:html|page)\b|\b(?:put|build|make|code)\b[^.?!\n]{0,30}?\bhtml\b", re.I)
PAGE_SKILLS = ("copy", "copywriter", "funnel", "vsl", "offer")


def page_source(d):
    """t974u: is this saved piece page copy the member may want built? (the copy skills, or a title that says page / funnel)"""
    d = d or {}
    return bool(d.get("id")) and (str(d.get("skill") or "") in PAGE_SKILLS or bool(re.search(r"(?i)\b(?:page|landing|opt-?in|funnel|squeeze)\b", str(d.get("title") or ""))))


def follow_kind(text):
    """t974u: 'landing' | 'optin' | 'sales' when the message asks to turn the copy just written into the real page, else None."""
    t = str(text or "")
    if not t or len(t) > 400 or "[Attached " in t or not FOLLOW.search(t): return None
    if re.search(r"(?i)\b(?:word doc|docx|pdf|spreadsheet|slides?|deck|email|ad)\b", t): return None
    if re.search(r"(?i)opt-?in|squeeze|lead magnet", t): return "optin"
    if re.search(r"(?i)sales page", t): return "sales"
    return "landing"


def kind(text):
    """'booking' | 'website' | 'landing' | 'optin' | 'sales' | None for a chat message."""
    from . import intent_gate
    if intent_gate.inline(text): return None
    if re.search(r"(?i)\b(?:put on|for|add to|use on)\s+(?:my|our|the)\s+(?:(?:sales|landing)\s+page|website)\b",text or "") and not re.search(r"(?i)\b(?:build|design|create)\s+(?:me\s+)?(?:a |my |our )?(?:sales page|landing page|website)\b",text or ""):
        return None
    pk = page_kind(text)
    if pk: return pk
    from . import ask_shape
    t = str(text or "")
    if ask_shape.review_paste(t): return None
    t = ask_shape.before_paste(t)
    if not t or len(t) > 800 or "[Attached " in t or NOT_SITE.search(ask_shape.without_offer_words(t)) or _Q.search(t) or _YES.match(t) or not VERB.search(t): return None
    if BOOKING.search(t) or (BOOKING2.search(t) and not CAL_CONNECT.search(t)): return "booking"
    if WEBSITE.search(t): return "website"
    return None


def _agent():
    from . import agent
    return agent


_OFFER_NOUN = (r"(?:programme|program|course|coaching|bootcamp|membership|package|plan|challenge|mentorship|retreat|classes|class|sessions?|clinic|services?|academy|workshop|"
               r"assessment|consultation|consult|treatment|check[- ]?up|audit|appointment|scan|screening|survey|valuation|inspection|makeover|training)")
_NAME = r"((?:[A-Z0-9][\w&'’.-]*)(?:\s+(?:[A-Z0-9][\w&'’.-]*|&|of|and|the)){0,5})"
_AUD_STOP = re.compile(r"^(?:my|our|me|us|a|an|the|this|that|it|free|website|site|page|business|company|brand|offer)\b", re.I)


_LABEL_PAREN = r"\s*\((?:(?i:test|demo|sample|example|fake|dummy|internal|draft|practice|not real)\b[^()]{0,30}|[A-Z][A-Z ]{2,38})\)"
_BIZ_NOUN = r"(?:clinic|firm|practice|agency|company|studio|business|shop|store|salon|gym|brand|consultancy|surgery|centre|center|group|team|provider|specialists?)"
_AMOUNT = r"[$\u00a3\u20ac]\s?\d[\d,]*(?:\.\d{1,2})?\s?(?:k\b)?"
_CLIENT_NAME = (re.compile(r"\b(?i:for|with)\s+(?i:my|our|a|the)\s+(?i:new\s+)?(?i:client|customer)(?i:'s\s+business)?\s*[,:\u2013\u2014-]?\s*(?i:called|named)?\s*[\"\u201c']?" + _NAME),
                re.compile(r"\b(?i:for|with)\s+(?i:my|our)\s+(?i:new\s+)?(?i:client|customer)\s*[,:]?\s*(?i:called|named)?\s+([\w'\u2019&-]+(?:\s+[\w'\u2019&-]+){0,4}?)(?=\s*\(\s*(?i:an?|the)\s)"),
                re.compile(r"\b(?i:client)(?i:\s+name)?\s*[:=\u2013\u2014-]\s*[\"\u201c']?" + _NAME),
                re.compile(r"\b(?i:for)\s+" + _NAME + r"\s*(?=[(,]\s*(?i:an?|the)\s+[a-z])"))
_CURRENCY = {"$": "USD", "\u00a3": "GBP", "\u20ac": "EUR"}


def client_brief(text):
    """v5 P0-4: "... for my client Peak Physio (a London sports physiotherapy clinic offering a \u00a395 injury assessment)" -> the business
    the page is for, in the member's words: {business_name, offer, price, currency, avatar, about}. {} when no business is named that way."""
    t = re.sub(_LABEL_PAREN, "", " ".join(str(text or "").split()))
    m = next((x for x in (rx.search(t) for rx in _CLIENT_NAME) if x), None)
    if not m: return {}
    name = re.sub(r"\s+(?:of|and|the|&)$", "", re.split(r"(?<=\w{4})\.\s", m.group(1) + " ")[0].strip(" .,'\u2019-")).strip()
    if not 2 < len(name) <= 48: return {}
    out = {"business_name": name}
    if re.search(r"(?i)\b(?:client|customer)\b", m.group(0)): out["client"] = True
    rest = t[m.end():].lstrip(" \"\u201d'")
    p = re.match(r"\(([^()]{3,400})\)", rest) or re.match(r"(?:[,:\u2013\u2014-]|(?=who\b|that\b|which\b|offering\b|selling\b))\s*([^\n]{3,400}?)(?=$|[.!?](?:\s|$)|\n)", rest)
    about = (p.group(1) if p else "").strip()
    if not about:
        theirs = re.search(r"(?i)\b(?:for|about|selling|promoting)\s+their\s+(.{3,80}?)(?=$|[,.;!?]|\s+(?:for|to|who|that)\b)", t)
        if theirs: out["offer"] = theirs.group(1).strip()
        return out
    money = re.search(_AMOUNT, about)
    if money: out["price"] = money.group(0).replace(" ", ""); out["currency"] = _CURRENCY[money.group(0)[0]]
    who = re.search(r"(?i)\b(?:for|helps?|helping|aimed\s+at|serving)\s+((?!\d|[$\u00a3\u20ac])[a-z][\w'\u2019 -]{2,60}?)(?=$|[,.;!?)]|\s+(?:who|that|to|in|with|so|from|at|for|offering|selling)\b)", about)
    if who and not re.match(r"(?i)(?:the|a|an|my|our|free|just|only)\b", who.group(1)): out["avatar"] = out["niche"] = who.group(1).strip()
    sold = re.search(r"(?i)\b(?:offer(?:ing|s)?|sell(?:ing|s)?|provid(?:ing|es?)|speciali[sz](?:ing|es?)\s+in)\s+(?:an?\s+|the\s+|their\s+)?(.{3,90}?)(?=$|[.;]|,\s+(?:and\s+)?(?:who|which|aimed|based|with)\b|\s+(?:to|for|aimed\s+at)\s+(?![$\u00a3\u20ac\d]))", about)
    if sold: offer = sold.group(1)
    else:
        offer = re.split(r"[;.]|\s+(?:for|to|who|that|which|based\s+in|in)\s+(?![$\u00a3\u20ac\d])", about)[0]
        offer = re.sub(r"(?i)^(?:an?|the)\s+", "", offer)
        offer = re.sub(r"(?i)\s+" + _BIZ_NOUN + r"$", " services", offer)
    offer = re.sub(r"(?i)^(?:an?|the|their)\s+", "", offer).strip(" ,.-")
    if 2 < len(offer) <= 90 and re.search(r"[A-Za-z]{3}", offer): out["offer"] = offer
    out["about"] = about[:300]
    return out


def for_client(text):
    """The page is for somebody else's business, named or not."""
    return bool(re.search(r"(?i)\b(?:for|with)\s+(?:my|our|a|the)\s+(?:new\s+)?(?:client|customer)\b(?!s)", str(text or ""))) or bool(client_brief(text).get("client"))


def facts(text):
    """t936u (B): the business details a member spelled out in the ask itself, so the page is never built from placeholders.
    'Build me a website for my demo coaching offer: Demo Fitness Coaching, 12-week programme for busy dads'
      -> {business_name: 'Demo Fitness Coaching', offer: '12-week programme', avatar: 'busy dads'}"""
    label = re.search(r"(?i)\b(?:business(?: name)?|brand|company)\s*:\s*([^\n;|:]{2,64}?)(?=[.,;\n|]|$)", text or "")
    named = client_brief(text)
    if label and not named.get("client"):
        return {**_facts(text), "business_name": label[1].strip(" *\"'")}
    if named.get("offer") or named.get("client"):
        got = {k: v for k, v in named.items() if k not in ("client", "about")}
        if not got.get("offer") or not got.get("avatar"):   # what the brief says elsewhere ("... Offer: a \u00a3500 starter plan for new dads")
            for k, v in _facts(text).items():
                if k != "business_name" and not (k == "offer" and re.search(r"(?i)\bclient\b", v)) and not (k in ("avatar", "niche") and named["business_name"].lower() in v.lower()): got.setdefault(k, v)
        return got
    return _facts(text)


def _facts(text):
    from . import ask_shape
    text = ask_shape.before_paste(text)   # v6 P1-1: "landing page copy: Make a video ad ..." named the business "Make"
    t = re.sub(r"\s*\([^)]{0,40}\)", "", str(text or "")).strip()   # '(TEST DATA)' labels are not part of a name
    out = {}
    m = (re.search(r"\b(?:called|named)\s+[\"“']?" + _NAME, t) or re.search(r"[\"“]([^\"”]{3,48})[\"”]", t)
         or re.search(r":\s*" + _NAME, t))
    name = (m.group(1) if m else "").strip(" .,'’")
    if not name:
        from . import sites
        name = sites._ask_brand(t)
    if not name:   # a details reply: "Acme Fitness, 12-week programme for busy dads"
        for lm in re.finditer(r"(?m)^\s*" + _NAME + r"\s*[,–—-]\s", t):
            if not VERB.search(lm.group(1)): name = lm.group(1); break
    if name and 2 < len(name) <= 48 and not re.match(r"(?i)(?:yes|no|website|booking|landing)\b", name): out["business_name"] = name
    parts = [x.strip() for x in re.split(r"(?:,(?!\d{3}(?!\d))|[;:\n])|\.\s", t) if x.strip()]
    for x in parts:
        if name and x.startswith(name): x = x[len(name):].strip(" ,-–")
        if not x or re.search(r"(?i)\b(?:web\s?site|web\s?page|home\s?page|booking page|landing page|build|make|create)\b", x): continue
        om = re.search(r"(?i)((?:\d+[- ](?:week|month|day|session)s?\s+)?(?:[\w'’-]+\s+){0,3}" + _OFFER_NOUN + r")\b", x)
        if om:
            out["offer"] = re.sub(r"(?i)^(?:a|an|the|my|our)\s+", "", om.group(1)).strip(); break
    if not out.get("offer"):   # 'a website for my demo gym coaching business' -> what the business is, in the member's words
        dm = re.search(r"(?i)\bfor\s+(?:my|our)\s+((?:[\w'’-]+\s+){0,4}?[\w'’-]+?)(\s+(?:business|company|brand|studio|practice|shop|clinic|gym|salon|agency))?(?=$|[,.:;!?]|\s+(?:who|that|for|in|with|called|named)\b)", t)
        if dm:
            d = (dm.group(1) + (dm.group(2) or "")).strip()
            d = re.sub(r"(?i)\s+offer$", "", d)
            if not re.fullmatch(r"(?i)(?:own|new|demo|(?:new )?client|(?:new )?customer|business|company|brand|offer|website|site)", d): out["offer"] = d
    aud = ""
    for am in re.finditer(r"(?i)\b(?:for|helps?|helping|who help|to help)\s+([a-z][\w'’ -]{2,48}?)(?=$|[,.;!?)\n]|\s+(?:who|that|to|in|with|so|for)\b)", t):
        a = am.group(1).strip()
        if a[:1].isupper() or (name and a in name): continue   # a capitalised phrase after 'for' is a name ('for Acme Fitness'), not the audience
        if not _AUD_STOP.match(a) and not re.search(r"(?i)\b(?:web\s?site|page)\b", a): aud = a
    if aud: out["avatar"] = aud; out["niche"] = aud
    return out


def resume(tid, text, pending):
    """t936u: the member's reply to "tell me your business name, offer and who it's for" resumes the website build, even without the word
    'website'. -> the site_build call, or None when the reply isn't the details (a question, a new ask, empty)."""
    c0 = next((x for x in ((pending or {}).get("calls") or []) if x.get("tool") == "site_build" and x.get("needs_details")), None)
    t = str(text or "").strip()
    if not c0 or not t or len(t) > 600 or _Q.search(t) or t.endswith("?") or "[Attached " in t: return None
    if re.match(r"(?i)^\s*(?:no|nah|cancel|stop|never ?mind|forget it)\b", t): return None
    req = (c0.get("request") or "") + "\n" + t
    if not (facts(t) or facts(req).get("business_name") or facts(req).get("offer")): return None
    return {"tool": "site_build", "kind": c0.get("kind") or "website", "request": req[:1200]}


def merged(prof, request):
    """The ask's own details win over the saved profile; the profile fills the gaps. A page for a CLIENT the ask names takes nothing from
    the member's own business (v5 P0-4): their offer, audience and results are not the client's."""
    from . import member_context as _mc
    p = {} if for_client(request) and not _mc.FOR_CLIENT.get() else dict(prof or {})
    for k, v in facts(request).items():
        if v: p[k] = v
    return p


def _md(k, prof, request=""):
    """The brief the page copy is written from: only the member's real details (the ask + profile), never placeholder text."""
    p = prof or {}
    biz = p.get("business_name") or p.get("business") or ""
    offer = p.get("offer") or ""; who = p.get("avatar") or p.get("ideal_client") or p.get("niche") or ""
    result = p.get("result") or ""
    brief = re.sub(_LABEL_PAREN, "", str(request or "")).strip()
    if re.match(r"[$\u00a3\u20ac]", offer): say = f"the {offer}"   # "You start the \u00a395 injury assessment", never "You start \u00a395 injury assessment"
    else: say = offer
    sec = lambda h, v: f"## {h}\n{v}\n\n" if v else ""
    if k == "booking":
        return (f"# Booking page: {biz or offer}\n\n" + sec("Headline", f"Book your call about {say}" if offer else "") + sec("Who it's for", who) + sec("What you get", result)
                + "## How it works\n1. Pick three times that suit you.\n2. We confirm one by email.\n3. We talk.\n\n## Call to action\nRequest a time\n\n" + sec("The member's brief", brief))
    return (f"# {biz or offer}\n\n" + sec("Offer", offer) + sec("Who we help", who) + sec("What changes", result)
            + sec("What you get (outcomes and deliverables, from the brief only)", "\n".join(x for x in (f"- {offer}" + (f", made for {who}" if who else "") if offer else "", f"- Progress towards {result}" if result else "") if x))
            + "## How it works\n1. Tell us where you are now and what you want to change.\n2. " + ((f"We plan {say} around your week." if say != offer else f"We plan your {offer} around your week.") if offer else "We plan it around your week.")
            + "\n3. " + (f"You start {say} with a clear plan." if offer else "You start with a clear plan.") + "\n\n## Call to action\nBook a call\n\n" + sec("The member's brief", brief))


def _from_thread(turn, request):
    """v5 P0-4: a bare "build the page for my client" after the brief was given earlier in this chat builds from that brief."""
    try: said = [h["text"] for h in _agent()._prior_turns(turn.tid, 8) if h["role"] == "user" and h["text"]] if getattr(turn, "tid", None) else []
    except Exception: return request
    for t in reversed(said):
        if len(t) <= 800 and (client_brief(t).get("client") or (kind(t) and not for_client(request))):
            f = facts(t)
            if f.get("business_name") or f.get("offer"): return f"{t.strip()}\n{request}"[:1200]
    return request


def t_site_build(turn, sid, c, user):
    A = _agent()
    k = c.get("kind") or kind(turn.user_text) or "website"
    label = "booking page" if k == "booking" else PAGE_LABEL.get(k, "website")
    pages_say = {"optin": "an opt-in page (name and email), a landing page for your offer, a booking-request page and a thank-you page",
                 "sales": "a sales page for your offer, a booking-request page and a thank-you page"}.get(
        k, "a landing page for your offer, a booking-request page and a thank-you page")
    from . import price_book, usage
    try: paying = bool(A._paying())
    except Exception: paying = False
    request = c.get("request") or turn.user_text or ""   # t936u (B): the confirm turn ("yes") builds from the ORIGINAL ask, not from "yes"
    from . import member_context as _mc
    if not (facts(request).get("business_name") or facts(request).get("offer")): request = _from_thread(turn, request)
    try: prof = merged(_mc.profile(user["username"]), request)
    except Exception: prof = merged({}, request)
    if not (prof.get("business_name") or prof.get("offer")):   # t936u (B): no name or offer anywhere: ask, never build "Your Main Service"
        say = (f"Happy to build your {label}. So it's written about your business and not placeholder text, tell me in one message: "
               "your business name, what you sell and who it's for. For example: \"Build my website: Acme Fitness, 12-week coaching for busy dads\".")
        turn.step(sid, label=f"Your {label}: a few details first", status="done", detail="business name, offer, who it's for")
        turn.emit({"t": "offer_build", "calls": [{"tool": "site_build", "kind": k, "needs_details": True, "request": request[:800]}], "ask": say})   # t936u: the reply resumes this build
        turn.question(say, [])
        return {"tool": "site_build", "needs": "details", "final": True}
    if paying and not c.get("confirmed"):
        cr = price_book.action_credits("funnel_build")
        say = (f"I'll build your {label} as real, designed pages on your own link: {pages_say}, "
               f"written for {prof.get('business_name') or prof.get('offer')}" + (f" ({prof.get('offer')})" if prof.get('business_name') and prof.get('offer') else "") + (f" for {prof.get('avatar')}" if prof.get('avatar') else "") + f". It's a hosted page build, {cr:,.0f} credits from the price book. It stays a private preview until you say "
               "'publish it'. Nothing is sent. Start?")
        turn.emit({"t": "offer_build", "calls": [{"tool": "site_build", "kind": k, "confirmed": True, "request": request[:800],
                                                  **({"deliverable_id": c["deliverable_id"]} if c.get("deliverable_id") else {})}], "say": f"Building your {label} now.", "ask": say})
        turn.step(sid, label=f"Your {label}: price first", status="done", detail=f"{cr:,.0f} credits")
        turn.question(say, [f"Yes, build my {label}", "No thanks"])
        return {"tool": "site_build", "needs": "confirm", "credits": cr, "final": True}
    from . import sites
    turn.step(sid, label=f"Building your {label}: " + ("opt-in, landing, booking and thank-you pages" if k == "optin" else f"{'sales' if k == 'sales' else 'landing'}, booking and thank-you pages"),
              status="running", detail="private preview; nothing is published or sent")
    if k == "optin":   # t974u: an opt-in ask keeps its opt-in step ('booking page' / 'landing page' in the ask would drop it: sites.NO_OPTIN)
        ask = re.sub(r"(?i)\b(?:landing|booking|sales)\s+page\b", "page", request) + " booking step opt-in"
    else:
        ask = request + (" booking page" if not sites.BOOK_ASK.search(request) else "") + " landing page"
    title = ("Booking page" if k == "booking" else {"landing": "Landing page", "optin": "Opt-in page", "sales": "Sales page"}.get(k, "Website")) + (f": {prof.get('business_name') or prof.get('offer')}" if (prof.get("business_name") or prof.get("offer")) else "")
    lock = {k2: prof[k2] for k2 in ("offer",) if prof.get(k2)}
    if prof.get("business_name"): lock["brand"] = prof["business_name"]
    md = _md(k, prof, request)
    src_d = None
    if c.get("deliverable_id"):   # t974u: 'yes, build the page' after the copywriter wrote it: the page is built from that copy
        try:
            from . import mbang as _mb
            src_d = _mb.deliverable(int(c["deliverable_id"]))
            if src_d and src_d.get("owner") in (None, "", user.get("username")) and (src_d.get("markdown") or "").strip():
                md = src_d["markdown"]
            else: src_d = None
        except Exception: src_d = None
    from . import offer_scope
    given = facts(request)
    # v5 P0-4: the page of a client named in the ask is built from that brief alone; every profile read below sees it, never the member's own business
    alone = offer_scope.bound({k2: v for k2, v in given.items() if v}) if for_client(request) and given and not _mc.FOR_CLIENT.get() else contextlib.nullcontext()
    try:
        with alone:
            if paying:
                with usage.billed("funnel_build", detail=title[:120]):
                    site = sites.build("vsl", user, md, title, thread_id=getattr(turn, "tid", None), lock=lock, ask=ask, facts=given)
            else:
                site = sites.build("vsl", user, md, title, thread_id=getattr(turn, "tid", None), lock=lock, ask=ask, facts=given)
    except usage.OutOfCredits as e:
        turn.step(sid, label="Not enough credits for this build", status="blocked", detail=f"{e.cost:,.0f} credits needed, {e.balance:,.0f} left")
        turn.say(f"Your {label} is a hosted page build ({e.cost:,.0f} credits) and you have {e.balance:,.0f} credits left, so nothing was built or charged. "
                 "Top up on the Credits page (or wait for your monthly allowance), then say \"build my " + label + "\" again.")
        return {"tool": "site_build", "status": "no_credits", "final": True}
    except Exception:
        traceback.print_exc()
        turn.step(sid, label=f"The {label} didn't build this time", status="error")
        turn.say(f"The {label} didn't build this time and nothing was charged. Ask again and I'll retry.")
        return {"tool": "site_build", "error": "build failed", "final": True}
    did = _save_asset(user, k, title, request, site, src_d)   # t974u: the page is a saved asset in Deliverables too, with its preview + download pack
    if did: site = {**site, "deliverable_id": did}
    turn.emit({"t": "card", "kind": "site", "site": site, "label": "Draft preview: only you can see this. Say 'publish it' when you're happy. Nothing is emailed or sent."})
    turn.step(sid, label=f"Built {len(site['pages'])} draft preview pages", status="done", detail="Only you can open them until you say 'publish it'")
    names = ", ".join(p["label"] for p in site["pages"])
    try:
        from .webapp_chat import _base
        full = _base() + site["url"]; zfull = _base() + site["zip"]
    except Exception: full = site["url"]; zfull = site["zip"]
    if getattr(turn, "evidence", None):
        turn.evidence.sources.update((full, zfull))
    turn.say(f"Your {label} is built as a private draft preview: {names}. [Open the preview]({full})\n\nOnly you can open it until you say 'publish it'. "
             "Anyone who fills in the request form lands in your lead inbox; nothing is emailed. Say 'change the headline to …', 'make it blue' or 'add my Calendly link' to change it."
             + (f" The full HTML is yours too: [download the pages]({zfull})." if k in PAGE_LABEL else ""))
    return {"tool": "site_build", "kind": k, "site": {"url": site["url"], "pages": [p["label"] for p in site["pages"]]}, "final": True}


def page_markdown(slug):
    """t974u: the built page's words as a document (headline, sections, CTA), so the asset reads and edits like every other deliverable."""
    from . import sites
    m = sites._meta(slug); c = m.get("copy") or {}
    out = [f"# {m.get('title') or 'Landing page'}", "", f"_Built page: open the preview at /s/{slug}/{sites.page_path(m, m['pages'][0])}_", ""]
    for h, v in (("Headline", c.get("optin_head") if m["pages"][0] == "optin" else c.get("headline")), ("Subheadline", c.get("sub"))):
        if v: out += [f"## {h}", str(v), ""]
    for h, key in (("What you get", "bullets"), ("Who it's for", "for_who"), ("How it works", "how")):
        if c.get(key): out += [f"## {h}"] + [f"- {x}" for x in c[key]] + [""]
    if c.get("faq"): out += ["## Questions"] + [f"**{x.get('q')}**\n{x.get('a')}\n" for x in c["faq"] if isinstance(x, dict)]
    if c.get("cta"): out += ["## Call to action", str(c["cta"]), ""]
    return "\n".join(out).strip() + "\n"


def _save_asset(user, k, title, request, site, src_d=None):
    """t974u: a landing / opt-in / sales page build is saved to Deliverables (skill 'funnel') with the site stamped on it."""
    if k not in PAGE_LABEL: return None
    try:
        from . import mbang as _mb
        if src_d and src_d.get("id"):
            did = int(src_d["id"])
        else:
            did = _mb.save(user.get("username", ""), "funnel", title[:160], request[:2000], page_markdown(site["slug"]), [], {"page_build": k}, None, False)
        _mb._attach(did, site)
        return did
    except Exception:
        traceback.print_exc(); return None


def register():
    A = _agent()
    A.TOOLS["site_build"] = t_site_build
    A.LABELS["site_build"] = "Build the pages"


try: register()
except Exception: pass
