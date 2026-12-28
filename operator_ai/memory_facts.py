"""Items 7, 12 and 14: what is being remembered, and about whom.

cut(text)               -> (the facts, what was asked of the assistant). "Just confirm you saved it" and "write me an ad" are never part of a fact.
own_key(fact)           -> "my close rate" / "goal" / None. A second fact with the same key replaces the first.
client_facts(text)      -> Client(name, {field: value}, notes) when the words are about one named client.
save(user, fact)        saves by key; an older saved line about the same thing stops being used, keyed or not.
intent(text, user)      -> ("update" | "recall", ...) for a message about a named client's figures, or None. The pipeline readout asks this first.
Only the member's own words are read here. No model is called and nothing is sent."""
import hashlib
import re
from collections import namedtuple

from . import whose_fact

Client = namedtuple("Client", "name fields notes")
Saved = namedtuple("Saved", "client lines text")
Intent = namedtuple("Intent", "kind client asked own")
NOTHING = "That had no fact in it to save. Say it in one line, for example \"remember my close rate is 22%\"."

# ---------------------------------------------------------------- instructions to the assistant
_IT = r"(?:it|this|that|them|these|those|everything|the\s+(?:note|fact|update|change|details?)|all\s+(?:of\s+)?(?:it|this|that))"
_DONE = r"(?:saved?|got|stored|noted|remembered|recorded|updated|done|added|logged|received|understood|understand|have)"
_YOU_DID = (rf"(?:that\s+)?(?:(?:you|u)(?:['’]ve|\s+have|\s+did)?\s+(?:just\s+)?{_DONE}(?:\s+{_IT})?|{_IT}(?:['’]s|\s+is|\s+are|\s+has\s+been|\s+have\s+been|\s+was)\s+(?:been\s+)?{_DONE})")
_WHEN = r"(?:\s+(?:yet|now|for\s+now|right\s+now|at\s+(?:the\s+moment|this\s+(?:point|stage))|today|please|pls|just\s+yet|else|with\s+(?:it|this|that)|for\s+(?:me|this)|until\s+i\s+(?:say|ask|tell\s+you)(?:\s+so)?))*"
_INSTRUCTION = re.compile(
    r"^\W*(?:(?:and|then|but|also|so|ok(?:ay)?|please|pls|for\s+now|for\s+today|now)\W+)*(?:(?:can|could|will)\s+you\s+)?(?:please\s+)?(?:"
    rf"(?:just|only|simply)?\s*(?:confirm|acknowledge)(?:\s+(?:{_YOU_DID}|{_IT}|receipt|back|(?:when|once)\s+(?:you(?:['’]re|\s+are)\s+)?(?:it(?:['’]s|\s+is)\s+)?{_DONE}(?:\s+{_IT})?|to\s+me|with\s+(?:me|a\s+\w+|yes|ok)))*"
    rf"|(?:just\s+)?(?:let\s+me\s+know|tell\s+me|say)\s+(?:(?:when|once|if|that)\s+)?{_YOU_DID}"
    r"|(?:just|only|simply)\s+(?:reply|respond|answer|say|tell\s+me|write\s+back)\b.*|(?:reply|respond|answer)\s+(?:only\s+)?(?:with|in|yes|ok(?:ay)?|done|saved|got\s+it)\b.*"
    rf"|(?:do\s+not|don['’]?t|no\s+need\s+to|never\s+mind\s+about)\s+(?:you\s+)?(?:build|do|start|write|create|make|draft|run|send|reply|respond|act|generate|design|launch|change|say|add|use|touch)(?:ing)?(?:\s+(?:anything|something|any\s+(?:copy|ads?|pages?|content|work)|{_IT}|on\s+(?:it|this|that|anything)))?{_WHEN}"
    r"|hold\s+off(?:\s+(?:on\s+)?(?:building|writing|doing|anything|everything)(?:\s+anything)?)?" + _WHEN +
    rf"|(?:save|store|keep|log|record|note|remember|add|update|put)\s+(?:{_IT}|what\s+you\s+(?:know|have)|your\s+(?:notes?|memory|records?)|(?:their|his|her|its|the|my)\s+(?:records?|details|info(?:rmation)?|profile|notes?|memory|file))"
    r"(?:\s+(?:about|on|for|to|in|with|down|under|against)\b.{0,60})?" + _WHEN +
    r"|that(?:['’]s|\s+is)\s+(?:all|it|everything)" + _WHEN + r"|nothing\s+(?:else|more)" + _WHEN + r"|(?:no\s+)?(?:thanks?|thank\s+you|cheers|ta)(?:\s+(?:you|so\s+much|a\s+lot|in\s+advance))?|please|pls|ok(?:ay)?|got\s+(?:it|that))\W*$", re.I | re.S)
_TASK = re.compile(r"^\W*(?:(?:and|then|now|also|next|ok(?:ay)?|please|pls)\W+)*(?:(?:can|could|will|would)\s+you\s+)?(?:please\s+)?(?:write|build|create|make|draft|design|generate|give|show|plan|prepare|put\s+together)\s+"
                   r"(?:(?:me|us|them|him|her)\b|an?\s|some\s|\d+\s|(?:one|two|three|four|five|ten)\s)", re.I)
_SENTENCES = re.compile(r"(?<=[.!?])\s+|\s*\n+\s*")
_PARTS = re.compile(r"\s*[;]\s*|\s*,\s+(?!\d{3}\b)|\s+(?:and|but|then)\s+", re.I)


def _ordered(sentence): return bool(_INSTRUCTION.match(sentence)) or all(_INSTRUCTION.match(p) for p in _PARTS.split(sentence) if p.strip())


def cut(text):
    """-> (the text without what was asked of the assistant, a task that was tacked on or "")."""
    if re.match(r"(?i)^\s*(?:remember|note|keep in mind)\b", text or ""):
        follow = re.search(r"(?i)(?:(?<=[.!?;])\s+|\n+)((?:what|when|where|who|why|how|which|should|can|could|would|do|does|is|are|write|draft|make|give|plan|build|suggest|list)\b.*|[^.!?]+\?)$", text, re.S)
        if follow: return cut(text[:follow.start()])[0], follow[1].strip()
        split = re.search(r"(?i)(?:(?<=[.!?])\s+|[,;]\s+|\s+(?=then\b))((?:also|then)\s+(?:what|when|why|where|how|can|should|could|write|draft|make|give|create|show|plan)\b.*)$", text, re.S)
        if split:
            return cut(text[:split.start()])[0], split[1].strip()
    kept, task = [], ""
    for i, s in enumerate(x for x in _SENTENCES.split(str(text or "").strip()) if x.strip()):
        if _ordered(re.sub(r"^\W*remember\b\W*", "", s, flags=re.I) or s): continue
        if i and _TASK.match(s): task = task or s.strip(); continue
        while True:   # "my close rate is 22%, just confirm"
            m = re.match(r"(?P<head>.+?)\s*(?:[,;:]|\s[-–—])\s+(?P<tail>[^,;]+)$", s, re.S)
            if not m or not _INSTRUCTION.match(m["tail"]): break
            s = m["head"] + (re.search(r"[.!?]*$", s)[0] or "")
        kept.append(s.strip())
    return " ".join(kept), task


# ---------------------------------------------------------------- the member's own facts
_SAME = {"closing rate": "close rate", "pricing": "price", "prices": "price", "show up rate": "show rate", "show-up rate": "show rate", "fee": "price", "retainer": "price", "timezone": "time zone", "goals": "goal", "target": "goal"}
_FIELD = (r"(?:niche|offer|price|prices|pricing|fee|retainer|close rate|closing rate|show rate|show[- ]up rate|booking rate|conversion rate|audience|market|business name|company name|brand name|ad budget|ad spend|budget|"
          r"revenue|mrr|goals?|target|ideal client|time zone|timezone|biggest problem|bottleneck|lead source|traffic source|website|webinar date|launch date)")
_NOISE = r"(?:(?:main|current|monthly|average|new|latest|usual|own|now|overall|typical|actual)\s+)*"
_LEAD = r"^\W*(?:(?:actually|ok(?:ay)?|so|now|update|correction|quick\s+update|fyi|also|and|sorry|wait|no|yes)\b\W*)*"
_MY = re.compile(_LEAD + rf"(?:my|our)\s+{_NOISE}(?P<kind>(?:(?!my\b|our\b|is\b|are\b|and\b|client|has\b|was\b|with\b|the\b|at\b)[\w-]+\s+){{0,2}}?)(?P<field>{_FIELD})\b(?P<of>\s+(?:on|for|from|in|with)\s+(?:(?!is\b|are\b|now\b|has\b|was\b)[\w'’-]+\s*){{1,3}}?)?\s*"
                 r"(?:(?:is|are|was|'s|’s|=|:|sits?|has|have|went|goes|moved|changed|dropped|rose|fell|increased|jumped|now)\b|[=:])\W*(?P<value>.+)$", re.I | re.S)
_AMOUNT = r"(?:[£$€]\s?\d[\d,]*(?:\.\d+)?\s?(?:k|m)?\b|\b\d[\d,]*(?:\.\d+)?\s?k\b)(?:\s*(?:/|\bper\b|\ban?\b|\beach\b)\s*(?:month|mo|week|wk|year|yr|day|client|call|person|head)\b)?(?:\s*(?:pcm|pm)\b)?"
_CHARGE = re.compile(_LEAD + rf"(?:i|we)\s+(?:now\s+|currently\s+)?(?:charge|am\s+charging|are\s+charging)\s+(?:clients?\s+)?(?:about\s+|around\s+)?{_AMOUNT}\W*$", re.I)
_CLOSE = re.compile(_LEAD + r"(?:i|we)\s+(?:now\s+|currently\s+)?close\s+(?:at\s+)?(?:about\s+|around\s+)?\d{1,3}(?:\.\d+)?\s?%(?:\s+of\s+(?:my\s+|our\s+)?(?:sales\s+)?calls)?\W*$", re.I)


def norm(field):
    f = re.sub(r"\s+", " ", str(field or "").lower()).strip()
    return _SAME.get(f, f)


GOAL_SUBJECT = r"(?:(?!(?:clients?|customers?|prospects?|students?|their|is|was|and|for)\b)[\w-]+\s+){0,6}(?:goal|target)\b"


def own_key(fact):
    """The one thing about the member's own business this line states, or None."""
    f = re.sub(r"\s+", " ", str(fact or "")).strip()
    if not f or len(_clauses(f)) > 1: return None
    if re.match(_LEAD + r"(?:my|our)\s+" + GOAL_SUBJECT + r"\s*(?:is\b|:|=)", f, re.I):
        return "goal"
    if _CHARGE.match(f): return "my price"
    if _CLOSE.match(f): return "my close rate"
    m = _MY.match(f)
    if not m: return None
    field = norm(m["field"]); extra = " ".join(x for x in (re.sub(r"\s+", " ", m["kind"]).strip().lower(), ) if x)
    if field == "offer" and not extra and re.fullmatch(rf"(?:now\s+|at\s+|priced\s+at\s+|about\s+|around\s+)*{_AMOUNT}\W*", m["value"].strip(), re.I): field = "price"
    if field == "goal" and not m["of"] and (not extra or re.fullmatch(r"big|\d+[- ]day|yearly|weekly|income|revenue|business|personal", extra)): return "goal"
    return re.sub(r"\s+", " ", f"my {extra} {field}{(m['of'] or '').lower()}").strip()


GOAL_SCOPE = re.compile(
    _LEAD + r"(?:my|our)\s+(?P<subject>" + GOAL_SUBJECT + r")"
    r"(?:\s+for\s+(?P<scope>[^:;=.!?]{1,80}?))?\s*(?:is\b|:|=)", re.I)


def storage_key(fact):
    """Separate the broad recall category from the scope of a correction."""
    m = GOAL_SCOPE.match(fact)
    if not m:
        return own_key(fact)
    qualifier = " ".join(m["subject"].casefold().split()[:-1])
    if qualifier == "main":
        qualifier = ""
    scope = m["scope"]
    if not scope:
        brand = re.search(r"\bfor\s+([A-Z][\w-]*(?:\s+[A-Z][\w-]*){0,5})[.!]?\s*$", fact)
        if brand:
            scope = brand[1]
    if scope:
        qualifier = " ".join((qualifier + " " + scope).casefold().split())
    return "goal:" + qualifier if qualifier else "goal"


def _clauses(fact):
    """The separate statements in a line; a second "show rate is 40%" keeps the "my" of the first."""
    parts = [p.strip(" ,;.") for p in re.split(rf"\s*;\s*|\.\s+(?=[A-Z])|\s*,?\s+(?:and|but)\s+(?=(?:my|our|i|we)\s|{_FIELD}\s+(?:is|are|=)\s)|,\s+(?=(?:my|our|i|we)\s|{_FIELD}\s+(?:is|are|=)\s)", fact, flags=re.I)]
    parts = [p for p in parts if len(p) > 3]
    return [p if i == 0 or not re.match(rf"{_FIELD}\s", p, re.I) else "my " + p for i, p in enumerate(parts)] or [fact]


# ---------------------------------------------------------------- a client's facts
LABELS = ("city", "bottleneck", "offer", "offer details", "revenue", "show rate", "close rate", "booking rate", "conversion rate", "ad spend", "goal")
_CLIENT_WORD = r"(?:(?:my|our|the|this|that)\s+)?(?:(?:new|other|current|biggest|latest|first|old|existing)\s+)?client"
_AFTER_NAME = (r"(?:just|now|currently|recently|finally|has|have|had|is|are|was|were|does|do|did|makes?|made|making|charges?|charged|charging|raised|raises|increased|lowered|dropped|cut|changed|updated|moved|hit|hits|reached|went|grew|sells?|spends?|"
               r"wants?|needs?|runs?|gets?|got|closes?|books?|earns?|brings?|turns?|offers?|works?|likes?|loves?|hates?|prefers?|never|always|signed|launched|started|stopped|uses?|serves?|helps?|lost|won|in|based|with|who|whose|that|which)")
_TITLED = whose_fact._NAME
_IS_CLIENT = re.compile(rf"^(?P<n>{_TITLED})\s+(?i:is\s+(?:a|my|our)\s+client)\b")
_FOR_UPDATE = re.compile(rf"^(?i:for)\s+(?P<n>{_TITLED}),?\s+(?i:update|change|correct)\b")
_NAMED = re.compile(rf"\b(?i:{_CLIENT_WORD})\s*(?i:(?:is\s+)?(?:called|named)\s+|[:,]\s*)?(?P<n>{_TITLED})")
_NAMED_LOW = re.compile(rf"\b(?:my|our)\s+(?:new\s+)?client\s+(?:called\s+|named\s+)?(?P<n>(?!{_AFTER_NAME}\b)[a-z][\w&'’-]*(?:\s+(?!{_AFTER_NAME}\b)[a-z][\w&'’-]*){{0,3}}?)(?=\s+(?:now\s+|just\s+)?(?:does|makes|charges|has|is|raised|hit|sells|spends|wants|went|closes)\b)")
_UPDATE = re.compile(rf"\b(?i:update|news|change|changes)\s+(?i:on|about|for|from|to)\s+(?i:{_CLIENT_WORD}\s+)?(?P<n>{_TITLED})")
_UPDATE_YOU = re.compile(rf"\b(?i:update|change|correct)\s+(?i:what\s+you\s+(?:know|have|remember|saved)|your\s+(?:notes|records?|memory))\s+(?i:about|on|for)\s+(?i:{_CLIENT_WORD}\s+)?(?P<n>{_TITLED})")
_STARTS = re.compile(rf"^\W*(?i:(?:(?:quick|small|another|new)\s+)?(?:update|news|fyi|heads[- ]up|correction)\b\W*)?(?P<n>{_TITLED})(?:['’]s)?\s+(?=(?i:{_AFTER_NAME}|offer|price|revenue|close\s+rate|show\s+rate)\b)")
_PUBLIC = re.compile(r"^(?:Meta|Facebook|Instagram|Google|YouTube|TikTok|LinkedIn|Twitter|X|WhatsApp|Snapchat|Pinterest|Reddit|Apple|Amazon|Microsoft|Tesla|Nvidia|Netflix|Shopify|Stripe|PayPal|Klarna|HubSpot|Salesforce|Zoom|Slack|Notion|Canva|Calendly|"
                     r"Zapier|Kajabi|Skool|Whop|ClickFunnels|GoHighLevel|HighLevel|OpenAI|ChatGPT|Claude|Gemini|Anthropic|Uber|Airbnb|Spotify|Nike|Adidas|Tesco|Asda|Walmart|Starbucks|Mc\w+|Coca[- ]Cola|Disney|HMRC|VAT|MBang.*)$", re.I)
_NOT_START = re.compile(r"^(?:What|Who|When|Where|Why|How|Which|Is|Are|Was|Were|Do|Does|Did|Has|Have|Can|Could|Will|Would|Should|My|Our|We|They|He|She|It|I|You|The|This|That|These|Those|Remember|Note|Update|Quick|Please|Write|Build|Make|Create|Draft|Show|Give|Tell|"
                        r"Revenue|Pipeline|Sales|Leads?|Clients?|Everyone|Nobody|People|Someone|If|And|But|So|Yes|No|Ok|Okay|Hi|Hey|Hello|Thanks|Actually|Today|Yesterday|Now|Also|There|Here|Not|Just|Let|In|On|At|For|From|To|A|An)$", re.I)


def _name(raw):
    n = re.sub(r"\s+", " ", str(raw or "")).strip(" .,:;'’")
    n = re.sub(r"['’]s$", "", n)
    first = n.split(" ")[0] if n else ""
    if len(n) < 2 or _NOT_START.match(first) and len(n.split()) == 1 or whose_fact._NOT_NAME.match(n) or _PUBLIC.match(n): return ""
    return n


def canon(name):
    """"DEMO Client Apex Roofers" and "Apex Roofers" are one client."""
    words = re.findall(r"[\w&'’-]+", str(name or "").lower())
    while len(words) > 1 and words[0] in ("demo", "client", "my", "our", "the", "test"): words = words[1:]
    return re.sub(r"['’]s$", "", " ".join(words))


_REV = r"(?:revenue|turnover|sales|mrr|income|takings)"
_OFFER = r"(?:offer|price|prices|pricing|fee|fees|retainer|package|programme|program|service)"
_UP = r"(?:(?:is|are|was|=|:|of|at|to|now|goes?|went|up|down|from|sits?|has|have|gone|been|raised|increased|changed|dropped|moved|costs?|priced|currently|about|around|roughly|just|over)\s*)*"
_FIELDS = (
    ("city", re.compile(r"^(?i:in|based in|located in)\s+([A-Z][\w’-]*(?:\s+[A-Z][\w’-]*){0,3})$")),
    ("bottleneck", re.compile(r"^(?:bottleneck\s*(?:is|:)?\s+(.+)|((?:low|poor|weak)\s+(?:show[- ]?up|close|conversion|booking)\s+rate))$", re.I)),
    ("offer", re.compile(rf"\b{_OFFER}\b(?:\s+price)?\W{{0,3}}{_UP}(?P<v>{_AMOUNT})|\b(?:charg(?:es?|ed|ing)|sells?\s+(?:it|this|that|them|for|at)(?:\s+(?:for|at))?)\s+(?:(?:now|clients?|customers?|about|around|people|each|them)\s+)*(?P<v2>{_AMOUNT})|(?P<v3>{_AMOUNT})\s+(?:offer|retainer|package|fee)\b", re.I)),
    ("goal", re.compile(rf"\b(?:goal|target)\b\W{{0,3}}{_UP}(?P<v>{_AMOUNT})|\b(?:wants?|aim(?:s|ing)|plans?|hop(?:es|ing)|trying)\s+(?:to\s+(?:hit|reach|get\s+to|make|do)|for)\s+(?P<v2>{_AMOUNT})", re.I)),
    ("ad spend", re.compile(rf"\b(?:ad\s+(?:spend|budget)|adspend)\b\W{{0,3}}{_UP}(?P<v>{_AMOUNT})|\bspend(?:s|ing)?\s+(?:about\s+|around\s+)?(?P<v2>{_AMOUNT})(?=[^,.;]{{0,20}}\bads?\b)|(?P<v3>{_AMOUNT})\s+(?:in\s+|on\s+)?(?:ad\s+spend|ads)\b", re.I)),
    ("revenue", re.compile(rf"\b{_REV}\b\W{{0,3}}{_UP}(?P<v>{_AMOUNT})|(?P<v2>{_AMOUNT})\s+(?:in\s+|of\s+)?(?:monthly\s+|yearly\s+)?{_REV}\b|\b(?:does|do|did|doing|makes?|making|made|earns?|earning|brings?\s+in|turns?\s+over|hit|hits|hitting|reached|(?:is|are|now)\s+(?:at|on|doing)|grew\s+to|went\s+to|up\s+to)\s+(?:about\s+|around\s+|roughly\s+|over\s+|nearly\s+)?(?P<v3>{_AMOUNT})", re.I)),
) + tuple((label, re.compile(rf"(?P<v>\d{{1,3}}(?:\.\d+)?\s?%)\s+(?:{rx})|\b(?:{rx})\b\W{{0,3}}{_UP}(?P<v2>\d{{1,3}}(?:\.\d+)?\s?%)", re.I)) for label, rx in (
    ("show rate", r"show(?:[- ]?up)?\s+rate"), ("close rate", r"clos(?:e|ing)\s+rate"), ("booking rate", r"book(?:ing|ed)?\s+rate"), ("conversion rate", r"conversion\s+rate")))
_CLOSES = re.compile(r"\bcloses?\s+(?:at\s+|about\s+|around\s+)*(?P<v>\d{1,3}(?:\.\d+)?\s?%)", re.I)
_DETAILS = re.compile(r"\b(?:their|his|her|its)\s+offer\s+(?:is|was|has\s+changed\s+to|changed\s+to)\s+(?P<v>[^.;]{4,120})", re.I)


def _value(v): return re.sub(r"\s+", " ", v).strip(" .,")


def _fields(body):
    """-> ({field: value}, the clauses that state something else)."""
    found, notes = {}, []
    body = re.sub(rf"\bfrom\s+(?:{_AMOUNT}|\d{{1,3}}(?:\.\d+)?\s?%)\s+(?=(?:up\s+|down\s+)?to\b)", "", body, flags=re.I)   # "went from 20% to 31%" is 31% now
    pieces = [p for p in re.split(r"(?<=[.!?])\s+|\s*[;\n]\s*|\s*,\s+(?!\d{3}\b)|\s+(?:and|but|while|plus)\s+", body) if p and re.search(r"\w", p)]
    for p in pieces:
        hit, left = False, p
        for label, rx in _FIELDS + (("close rate", _CLOSES),):
            m = rx.search(left)
            if m:
                found[label] = _value(next(g for g in m.groups() if g)); hit = True; left = left[:m.start()] + " " + left[m.end():]
        if hit: continue
        m = _DETAILS.search(p)
        if m: found["offer details"] = _value(m["v"]); continue
        notes.append(p.strip(" ,;:."))
    return found, notes


def _whole_note(body, notes):
    """Words with no figure in them are kept as they were said, not in pieces."""
    return [re.sub(r"\s+", " ", body).strip(" ,;:.")] if notes and len(notes) == len([p for p in re.split(r"(?<=[.!?])\s+|\s*[;\n]\s*|\s*,\s+(?!\d{3}\b)|\s+(?:and|but|while|plus)\s+", body) if p and re.search(r"\w", p)]) else notes


def _split_name(text):
    """-> (name, the words about them) for the first named client, else ("", "")."""
    for rx in (_FOR_UPDATE, _IS_CLIENT, _UPDATE_YOU, _UPDATE, _NAMED, _NAMED_LOW, _STARTS):
        for m in rx.finditer(text):
            n = _name(m["n"])
            if rx is _NAMED and m[0][0] == "C" and re.search(r"[A-Z][\w&'’-]*\s+$", text[:m.start()]): continue   # "DEMO Client Northstar": part of the name
            if not n or rx is _STARTS and _NOT_START.match(n.split(" ")[0]): continue
            if rx is _UPDATE_YOU: return n, text[:m.start()] or text[m.end():]
            return n, (text[:m.start()] if rx is not _STARTS else "") + " " + text[m.end():]
    return "", ""


def client_facts(text, name="", body=""):
    if not name: name, body = _split_name(str(text or ""))
    if not name: return None
    body = re.sub(r"^\W*(?:['’]s\b)?\W*(?:(?:they|he|she|it)\b(?:['’]ve|['’]re)?\s*)?", "", re.sub(rf"\b(?i:{re.escape(name)})\b(?:['’]s)?", "they", body)).strip()
    fields, notes = _fields(body)
    notes = [re.sub(r"^(?:they|he|she|it|who|which|that)(?:['’](?:ve|re|s))?\s+(?:(?:is|are)\s+)?", "", n, flags=re.I) for n in _whole_note(body, notes)]
    return Client(name, fields, [n for n in notes if len(re.findall(r"[^\W\d_]{2,}", n)) >= 2])


def client_key(name, field): return f"client:{canon(name)}:{field}"


# ---------------------------------------------------------------- what is saved
def _live(user):
    from . import agent_memory
    return agent_memory.rows(user)


def client_of(row):
    """The client a saved line is about, or "". Lines saved before facts had keys are read the same way."""
    k = str(row.get("key") or "")
    if k.startswith("client:"): return str(row.get("text") or row.get("fact") or "").split(":", 1)[0].strip()
    if k or row.get("source") == "auto": return ""
    t = str(row.get("fact") or row.get("text") or "")
    for rx in (_IS_CLIENT, _FOR_UPDATE, _NAMED, _NAMED_LOW):
        m = rx.search(t)
        if m and _name(m["n"]): return _name(m["n"])
    return ""


def own(rows): return [r for r in rows if not client_of(r)]


def newest(rows):
    """rows oldest first: of the lines that state the same thing, only the latest."""
    out, seen = [], set()
    for r in reversed(rows):
        k = r.get("key") or storage_key(r.get("fact") or "")
        if k and k in seen: continue
        if k: seen.add(k)
        out.append(r)
    return out[::-1]


def clients(user):
    """{canonical name: (name, {field: value}, [notes], when)} with the latest value of each field."""
    out = {}
    for r in _live(user):
        n = client_of(r)
        if not n: continue
        c = out.setdefault(canon(n), [n, {}, [], 0]); k = str(r.get("key") or "")
        if k.startswith("client:"):
            field = k.split(":", 2)[2]; v = str(r["fact"]).split(":", 1)[-1].strip()
            if field.startswith("note"): c[2].append(v)
            else: c[1][field] = re.sub(rf"^{re.escape(field)}\s+", "", v, flags=re.I)
        else:
            f = client_facts(cut(r["fact"])[0])   # an old line still has its "just confirm you saved it"
            for a, b in (f.fields if f else {}).items(): c[1].setdefault(a, b)
            c[2] += f.notes if f else []
        c[3] = max(c[3], r.get("at") or 0)
    return {k: tuple(v) for k, v in out.items()}


def find(user, text):
    """The saved client this message names, in any case, or None -> (name, fields, notes, at)."""
    low = " " + re.sub(r"['’]s\b", "", str(text or "").lower()) + " "
    hits = [c for k, c in clients(user).items() if re.search(rf"(?<!\w){re.escape(k)}(?!\w)", low)]
    return max(hits, key=lambda c: len(c[0])) if hits else None


def described(fields, notes=(), only=None):
    out = [f"{('offer' if f == 'offer details' else f)} {fields[f]}" for f in LABELS if f in fields and (only is None or f in only)]
    return ", ".join(out + ([] if only else list(notes)))


def card(user, name):
    c = clients(user).get(canon(name))
    if not c: return []
    return [(("Offer details" if f == "offer details" else f[0].upper() + f[1:]) + ": " + c[1][f]) for f in LABELS if f in c[1]] + list(c[2])


def block(user, text):
    """Prompt line with the facts of the client this message names. Facts about any other client are never in a prompt."""
    c = find(user, text)
    return f"SAVED FACTS ABOUT THE CLIENT {c[0]} (the member told you these; they are that client's, never the member's own and never proof for anybody else): " + described(c[1], c[2]) if c else ""


def save_client(user, f):
    from . import member_memory as mm
    before = clients(user).get(canon(f.name)); name = before[0] if before else f.name
    old = [r for r in _live(user) if not r.get("key") and client_of(r) and canon(client_of(r)) == canon(f.name)]
    fields = {**(before[1] if old and before else {}), **f.fields}   # a line saved before facts had keys is split up, then replaced
    notes = list(dict.fromkeys((before[2] if old and before else []) + f.notes)); nid = None
    for k, v in fields.items(): nid = mm.save(user, "fact", f"{name}: {k} {v}"[:240], "remembered", key=client_key(f.name, k)) or nid
    for n in notes: nid = mm.save(user, "fact", f"{name}: {n}"[:240], "remembered", key=client_key(f.name, "note:" + hashlib.sha1(n.lower().encode()).hexdigest()[:8])) or nid
    if nid: mm.retire(user, [r["id"] for r in old], nid)
    return name


def save(user, fact):
    """-> Saved(the client's name or "", the lines saved, the fact). ValueError when there is no fact in it."""
    from . import member_memory as mm
    fact = re.sub(r"\s+", " ", cut(fact)[0]).strip().rstrip(".")
    if len(fact) < 3: raise ValueError(NOTHING)
    f = client_facts(fact) if (_IS_CLIENT.match(fact) or _FOR_UPDATE.match(fact) or _NAMED.search(fact) or _NAMED_LOW.search(fact) or _UPDATE.search(fact) or find(user, fact) and _STARTS.match(fact)) else None
    if f and (f.fields or f.notes):
        name = save_client(user, f)
        return Saved(name, [described(f.fields, f.notes)], fact)
    parts = _clauses(fact[:240]); keys = [storage_key(p) for p in parts]
    if not all(keys): parts, keys = [fact[:240]], [None if len(parts) > 1 else keys[0]]
    for p, k in zip(parts, keys):
        nid = mm.save(user, "goal" if k == "goal" or (k or "").startswith("goal:") else "fact", p, "remembered", key=k)
        if k and nid: _replace(user, k, nid)
    return Saved("", parts, fact[:240])


def _replace(user, key, nid):
    """Older lines about the same thing, saved without a key or under another kind, stop being live. A line that said something else as well keeps the rest."""
    from . import member_memory as mm
    gone = []
    for r in own(_live(user)):
        if r["id"] == nid or r.get("key") not in (None, "", key): continue
        parts = _clauses(r["fact"])
        if (r.get("key") or storage_key(r["fact"])) == key: gone.append(r["id"]); continue
        rest = [p for p in parts if storage_key(p) != key]
        if not r.get("key") and len(parts) > 1 and rest and len(rest) < len(parts): mm.edit(user, r["id"], "; ".join(rest))
    if gone: mm.retire(user, gone, nid)


# ---------------------------------------------------------------- is this message about a named client's facts?
_WORDS = (("city", r"city|location"), ("bottleneck", r"bottleneck"), ("offer", r"offers?|prices?|pricing|fees?|retainers?|charg(?:e|es|ing)"), ("revenue", r"revenue|turnover|sales|mrr|income|make|makes|making|earn|earns"), ("show rate", r"show(?:[- ]?up)?\s+rates?"), ("close rate", r"clos(?:e|ing)\s+rates?"),
          ("booking rate", r"booking\s+rates?"), ("conversion rate", r"conversion\s+rates?"), ("ad spend", r"ad\s+(?:spend|budget)|spend(?:s|ing)?"), ("goal", r"goals?|targets?"))
_ANY = "(?:" + "|".join(w for _, w in _WORDS) + ")"
_KNOW = re.compile(rf"\b(?i:(?:what|anything|everything|all)\b[^?.!\n]{{0,40}}?\b(?:know|remember|recall|have|got|saved|stored)\b[^?.!\n]{{0,20}}?\b(?:about|on|for|of)|remind\s+me\s+(?:about|of)|(?:notes|facts|details|info(?:rmation)?)\s+(?:on|about|for))\s+(?i:{_CLIENT_WORD}\s+)?(?P<n>{_TITLED})")
_ASK_OF = re.compile(rf"\b(?i:what(?:['’]s|\s+is|\s+are|\s+was)?|tell\s+me|remind\s+me|do\s+you\s+(?:know|remember)|how\s+(?:much|big|high)\s+is)\b[^?.!\n]{{0,25}}?\b(?P<n>{_TITLED})['’]s?\s+(?=[^?!\n]{{0,60}}\b(?i:{_ANY})\b)")
_ASK_DOES = re.compile(rf"\b(?i:what|how\s+much|has|have|did|does|do|is|are)\b[^?.!\n]{{0,30}}?\b(?i:does|do|is|has|have|did)?\s*(?i:{_CLIENT_WORD}\s+)?(?P<n>{_TITLED})\s+(?=(?i:now\s+|currently\s+|recently\s+|just\s+)?(?i:charg\w*|mak\w+|earn\w*|chang\w+|rais\w+|updat\w+|increas\w+|lower\w+|spend\w*|doing|do)\b)")
_ASK_FOR = re.compile(rf"\b(?i:what(?:['’]s|\s+is|\s+are)|tell\s+me|remind\s+me)\b[^?.!\n]{{0,60}}?\b(?i:{_ANY})\b[^?.!\n]{{0,20}}?\b(?i:for|of|at)\s+(?i:{_CLIENT_WORD}\s+)?(?P<n>{_TITLED})")
_PRIVATE = re.compile(r"\b(?:offer|close\s+rate|closing\s+rate|show\s+rate|booking\s+rate|ad\s+(?:spend|budget)|goal|monthly\s+revenue|retainer|mrr)\b", re.I)
_MORE = re.compile(r"\b(?:write|build|create|make\s+(?:me|a|an|some)|draft|design|generate|research|look\s+up|search|google|find\s+out|online|public(?:ly)?|website|compare|calculate|work\s+out|should|how\s+(?:do|can|should|could)\s+(?:i|we)|ideas?|email|message|proposal|"
                   r"pipeline|deals?|crm|stripe|next\s+call|book(?:ed)?\s+(?:a\s+)?calls?)\b", re.I)


def _mine(user, name):
    """The member's own business is not one of its clients."""
    try:
        from . import member_context
        n = canon((member_context.profile(user) or {}).get("business_name") or "")
        if n and (canon(name) == n or canon(name) in n and len(canon(name)) > 6): return True
    except Exception: pass
    try:
        from . import tenancy
        cur = tenancy.current(); t = cur if isinstance(cur, dict) else tenancy.get(cur) if cur else None
        return bool(t and t.get("name") and canon(name) == canon(t["name"]))
    except Exception: return False


def _profile_client(user, text):
    try:
        from . import client_memory
        return client_memory.match_in_text(user, text)
    except Exception: return None


def _asked(text): return [f for f, w in _WORDS if re.search(rf"\b(?:{w})\b", text, re.I)]


def names_other(text, user=None):
    """A question about the figures of a business that is not the member's own: never answered with the member's own pipeline."""
    for rx in (_ASK_OF, _ASK_DOES, _ASK_FOR):
        for m in rx.finditer(str(text or "")):
            n = re.sub(r"['’]s$", "", m["n"].strip())
            if n and not _NOT_START.match(n.split(" ")[0]) and not whose_fact._NOT_NAME.match(n) and not (user and _mine(user, n)): return True
    return False


def intent(text, user=None):
    """Intent("update" | "recall", Client or name, asked fields, own fact) when the whole message is about saved facts, else None. `user` is the username."""
    raw = re.sub(r"[ \t]+", " ", str(text or "")).strip()
    if not raw or len(raw) > 700 or "[Attached " in raw: return None
    t, task = cut(raw)
    if task or not t: return None
    known = find(user, t) if user else None; prof = _profile_client(user, t) if user else None
    if re.search(r"\?\s*$", t) or re.match(r"\W*(?:what|which|how|has|have|did|does|do|is|are|remind|tell|show|give|anything)\b", t, re.I):
        if _MORE.search(t) or len(re.findall(r"\?", t)) > 1: return None
        name = ""
        for rx in (_KNOW, _ASK_OF, _ASK_DOES, _ASK_FOR):
            m = rx.search(t)
            if m and _name(m["n"]) and not _NOT_START.match(_name(m["n"]).split(" ")[0]): name = _name(m["n"]); break
        asked = _asked(re.sub(re.escape(name or (known or [""])[0]), " ", t, flags=re.I) if name or known else t)
        if known and (name and canon(name) == canon(known[0]) or asked or re.search(r"\b(?:know|remember|saved|remind)\b", t, re.I)): return Intent("recall", known[0], asked, "")
        if not name or user and _mine(user, name): return None
        marked = re.search(rf"\bclients?\b", t, re.I) or prof
        if marked or _PRIVATE.search(t) and asked or re.search(r"\b(?:saved|stored)\b", t, re.I): return Intent("recall", (prof or {}).get("name") or name, asked, "")
        return None
    if re.search(r"\?", t) or _TASK.match(t) or _MORE.search(re.sub(r"\bmake\s+(?:a|an|some)\b", "", t)): return None
    m = _MY.match(t)
    if m and re.match(r"\W*(?:(?:quick|small)\s+)?(?:update|correction|actually)\b", t, re.I) and own_key(t.rstrip(". ")) and re.search(r"\d", m["value"]): return Intent("update", None, [], re.sub(_LEAD, "", t, flags=re.I))
    name, body = _split_name(t)
    if known and (not name or canon(name) == canon(known[0])):
        name = known[0]
        body = re.sub(rf"(?i)(?<!\w){re.escape(canon(name))}(?!\w)", " they ", t) if not body else body
    if not name or user and _mine(user, name): return None
    f = client_facts(t, name, body)
    said = _UPDATE.search(t) or _UPDATE_YOU.search(raw) or known or prof or re.search(r"\b(?:client|update)\b", t, re.I)
    return Intent("update", f, [], "") if f and f.fields and said else None


def recall(user, name, asked=()):
    """One plain answer from what is saved for this client: the latest values only."""
    c = clients(user).get(canon(name))
    if not c or not (c[1] or c[2]): return f"I don't have anything saved for {name} yet. Tell me what you'd like me to keep, starting \"Remember: my client {name} ...\", and I'll have it in every chat."
    have = [f for f in asked if f in c[1] or f == "offer" and "offer details" in c[1]]
    miss = [f for f in asked if f not in have]
    if asked and have:
        only = set(have) | ({"offer details"} if "offer" in have else set())
        out = f"{c[0]}: {described(c[1], (), only)}. That's the latest I have saved."
    elif asked: return f"I don't have the {' or '.join(asked)} of {c[0]} saved. What I do have: {described(c[1], c[2])}."
    else: return f"Here's what I have saved for {c[0]}:\n\n" + "\n".join("- " + x for x in card(user, c[0]))
    return out + (f" I don't have their {' or '.join(miss)} saved." if miss else "")
