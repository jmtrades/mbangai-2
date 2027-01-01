"""Turn-local provenance. Never use a draft, a previous assistant reply, a plan,
an approval request or a successful HTTP envelope as proof of its own contents."""
import contextvars
import hashlib
import json
import logging
import os
import re
import threading
import time

CURRENT = contextvars.ContextVar("chat_evidence", default=None)
LOG = logging.getLogger("uvicorn.error.grounding")
LOG.setLevel(logging.INFO)
URL = re.compile(r"""https?://[^\s<>"'\[\]\x60]+""", re.I)
NUMBER = re.compile(r"(?<!\w)(?:[$£€]\s*)?\d[\d,]*(?:\.\d+)?(?:%|[xk]\b)?", re.I)
CLAIM = re.compile(r"\b(?:I|we)(?:['’]ve| have)?\s+(?:(?:just|already|successfully)\s+)?"
                   r"(checked|found(?=.{0,60}\b(?:in|on|from) (?:your |the )?(?:crm|pipeline|calendar|website|ad account)\b)|pulled|looked (?:at|up|through)|audited|researched|watched|listened to|scanned|"
                   r"updated|created|built|modified|edited|reviewed|read|fetched|analysed|analyzed|verified|inspected|accessed|queried)\b", re.I)
OBSERVED = re.compile(
    r"\b(?:your|our|their|the crm|the account|this campaign|the campaign|you(?:[’']ve)? (?:have|had|got|spent|booked|generated|made|closed)|"
    r"we (?:got|spent|booked|generated)|competitors?)\b.{0,80}?\b(?:spen[td]|roas|cpl|cpc|ctr|cac|"
    r"(?:cost per|booked) (?:lead|call)|conver(?:sion|ting|ted)|leads?|bookings?|followers?|appointments?|show rate|"
    r"clicks?|impressions?|revenue|reach|sales|refunds?|contacts?|attendance|attended)\b|\b(?:roas|cpl|ctr|cpc|ad spend|conversion rate|show rate)\s*(?:was|is|of|:|=)|"
    r"\b(?:the )?(?:active|current) (?:client|business|account)\b.{0,60}\b(?:sales|leads|contacts|bookings|refunds)\b|"
    r"\b(?:sales|refunds?|crm contacts?|attendance)\s*(?:was|were|is|are|:|=)\s*[$£€]?\d|\b(?:you|they|we) (?:spent|booked|generated)\b|\d[\d,]* (?:new )?(?:leads|bookings|followers) (?:yesterday|today|last|this)\b", re.I)
# A sold count can appear without any pronoun or the word "sales".
SOLD_COUNT = re.compile(
    r"\b(?:sold|closed)\s+\d[\d,]*\s+(?:new\s+)?(?:memberships?|subscriptions?|deals?|units?|packages?)\b|"
    r"\b(?:memberships?|subscriptions?|units?|packages?) sold\b|"
    r"\b\d[\d,]*\s+(?:memberships?|subscriptions?|units?|packages?)\s+(?:were\s+)?sold\b", re.I)
MEASURES = re.compile(
    r"\b(?:roas|cpl|cpc|ctr|cac|spen[td]|ad spend|cost per (?:lead|call)|booked calls?|calls? booked|booked|"
    r"conversion(?: rate)?|converting|converted|leads?|bookings?|followers?|appointments?|show rate|"
    r"clicks?|impressions?|revenue|reach|sales?|refunds?|contacts?|attendance|attended)\b", re.I)
_ALIASES = {
    "ad spend": "spend", "spent": "spend", "cost per lead": "cpl", "booked": "booking",
    "booked calls": "booking", "booked call": "booking", "calls booked": "booking", "call booked": "booking",
    "conversion rate": "conversion", "converted": "conversion", "converting": "conversion",
    "memberships sold": "sale", "subscriptions sold": "sale", "units sold": "sale", "packages sold": "sale",
    "crm count": "contact", "contact count": "contact", "crm contacts": "contact", "crm contact": "contact",
}
_COUNTS = {"lead", "booking", "appointment", "sale", "contact", "refund", "attended", "click", "impression", "follower"}


def metric_name(label):
    label = label.lower()
    return _ALIASES.get(label, label if label == "roas" else label.removesuffix("s"))


def measures(text):
    found = {metric_name(m) for m in MEASURES.findall(text.replace("_", " "))}
    if SOLD_COUNT.search(text): found.add("sale")
    return found


def _pairs(clause):
    """Pair amounts by position within a clause. Never authorize a cross product.
    'Spent $210 on 35 leads' proves one amount for each metric, not two for both.
    A single ambiguous figure with multiple labels needs a direct label match.
    """
    text = clause.replace("_", " ")
    labels = [(m.start(), m.end(), metric_name(m[0])) for m in MEASURES.finditer(text)]
    if SOLD_COUNT.search(text):
        labels += [(m.start(), m.end(), "sale") for m in re.finditer(r"\b(?:sold|closed)\b", text, re.I)]
        labels.sort()
    amounts = list(NUMBER.finditer(text))
    if not labels or not amounts: return
    if len(labels) == len(amounts):
        for (_, _, key), m in zip(labels, amounts):
            yield key, m[0]
        return
    # Only adjacent labels can match. A long pasted report must remain linear.
    index = 0
    for m in amounts:
        while index < len(labels) and labels[index][1] <= m.start():
            index += 1
        matches = set()
        for start, end, key in labels[max(0, index - 1):index + 1]:
            if end <= m.start() and re.fullmatch(
                    r"\s*(?:[:=]|was|were|is|are|of|at|has|had|totalled|totaled)?\s*", text[end:m.start()], re.I):
                matches.add(key)
            elif m.end() <= start and re.fullmatch(r"\s*(?:new\s+)?", text[m.end():start], re.I):
                matches.add(key)
        if len(matches) == 1:
            yield matches.pop(), m[0]


def _amount(value):
    return value.replace(",", "").replace(" ", "").casefold()


def _metric_label(key):
    key = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", key)
    return " ".join(key.lower().replace("_", " ").replace("-", " ").split())


def _report_metric(key):
    key = _ALIASES.get(key, key)
    if key.endswith((" count", " pct", " percent")):
        key = key.rsplit(" ", 1)[0]
    return metric_name(key) if MEASURES.fullmatch(key) else ""


EXAMPLE = re.compile(r"^\s*[*_># -]*(?:(?:illustrative|hypothetical|worked|fictional) example|for example|"
                     r"example[: ]|suppose |imagine |if |demo\b|target[: ])", re.I)
SPLIT = re.compile(r"(?<=[.!?])(?=\s)|(?<=\n)")
_MONEY_OR_RATE = re.compile(r"[$£€]\s?\d|\d\s?[kKmM%]\b|\d\s?%")
def _plain(line): return re.sub(r"[^a-z0-9£$€%.]+", "", line.casefold())
DATA = {"ads_analyse", "crm_contacts", "crm_pipeline", "ghl_pipeline", "pipeline", "calendar",
        "numbers_summary", "funnel_metrics", "analytics", "booking_events", "gads_perf", "crm_week", "crm_slots", "ads_report"}
WEB = {"research", "browse", "deep_research", "web_search", "web"}
# A public page can substantiate its own claims, never a member account read.
_COMPETITOR = re.compile(r"\b(?:competitors?|rivals?)\b", re.I)
_PUBLIC_SUBJECT = re.compile(
    r"^\s*(?:[-•>]\s*)?(?:(?:while|whereas)\s+)?(?:(?:(?:the|your|our|my|a)\s+)?"
    r"(?:competitors?|rivals?|public report|case study|website|site|page)|they|their)\b", re.I)
_ACCOUNT_SUBJECT = re.compile(
    r"\b(?:you|we|I|(?:your|our|my)(?!\s+(?:competitors?|rivals?)\b)|"
    r"(?:current|active) (?:client|account|business)|the crm|the account)\b", re.I)
WRITE = {"edit", "build", "create", "site", "funnel", "page", "update", "deliverable", "webapp"}
CONNECTED_WRITES = {"crm_write", "calendar_write", "ads_write"}
READ = DATA | WEB | {"state_answer", "review_work", "review_call", "read_file", "transcribe", "asset_lookup", "attachment"}
MISSING = {
    "url": "I couldn't verify that link. Please share the original URL.",
    "tool": "I couldn't verify that from the available information. Share the source or connect the account so I can check.",
    "media": "I couldn't verify the contents of that recording. Please paste a transcript or upload a readable copy.",
    "write": "I couldn't confirm that change was saved. Check the workspace before relying on it.",
    "cause": "The attendance numbers alone don’t tell us why. Compare booking delays and confirmations for people who attended and those who missed the call.",
    "sales": "I can’t verify sales for the current client. Share their closed deals for the same period or connect their CRM.",
    "metric": "I don't have verified figures for that. Please share the report and date range or connect the account.",
}


# A5: what is asked for, once, after the reply. A refusal never lands inside an ad, a slide or a list.
ASK_FOR = {
    "url": "The original link for the source I left out: I couldn't verify it.",
    "tool": "The source itself, or a connection to the account, for the part I left out: I couldn't verify it.",
    "media": "A transcript or a readable copy of the recording: I couldn't verify what it says.",
    "metric": "The real numbers for the figures I left out, with the date range: I don't have verified figures for them.",
    "sales": "The current client's closed deals for the same period: I can’t verify their sales.",
}
NEEDS = "What I need from you:"


def _without(text, original):
    """Take out what a dropped sentence leaves behind: an empty bullet, a bare list number, a label with nothing after it, a gap in the count."""
    was = {x.strip() for x in original.split("\n")}
    lines = []
    for line in text.split("\n"):
        bare = line.strip()
        if bare not in was and re.fullmatch(r"(?:[-*•>]+|\d{1,3}[.)]|\W{0,6})\s*", bare) and not re.fullmatch(r"-{3,}|", bare): continue
        if bare not in was and re.fullmatch(r"(?:[-*•>]\s+|\d{1,3}[.)]\s+)?\**[A-Z][\w /&'-]{1,40}:?\**:?", bare) and ":" in bare: line = line.rstrip() + " [your own figures or proof here]"
        lines.append(line.rstrip() if bare not in was else line)
    out = re.sub(r"\n{3,}", "\n\n", "\n".join(lines))
    try:
        from . import completeness
        out = completeness.repair(out)
    except Exception:
        from . import guard_events
        guard_events.crashed("completeness")
    return out


# Sales for a different business and directives in a quoted page cannot be used
# as proof about this one, even when they appear inside a single member message.
_FOREIGN = re.compile(r"\b(?:old|other|previous|prior|last|former|unrelated) (?:client|account|business)\b", re.I)
_ACTIVE = re.compile(r"\b(?:(?:active|current) (?:client|business|account|[a-z]\s*:)|new (?:client|business|account)\b)|\b(?:now|back to) (?:my|our) (?:client|business)\b", re.I)
_SWITCH = re.compile(r"\b(?:switch(?:ing)? to (?:a |the )?(?:new |another )?(?:client|account|business)|"
                     r"(?:new|different) (?:client|account|business)\s*(?:[:.\-]|has\b|had\b|spent\b)|wrong client)", re.I)
_NOT_OBSERVED = re.compile(
    r"\b(?:targets?|goals?|forecast|projected|projection|hypothetically|hypothetical|suppose|imagine|"
    r"for example|example|what if|aim(?:ing)? for|want to (?:get|reach|hit)|hope to)\b|"
    r"^\s*(?:if|can|could|should|would|will|did|do|does|is|are|was|were)\b.*\?\s*$", re.I)
_ZERO = re.compile(
    r"\b(?:zero|no) (?=(?:sales|refunds?|leads?|bookings?|contacts?)\b"
    r"(?!\s+(?:data|figures?|reports?|numbers?|information|records?|details?|calls?|team|tracking|access|metrics?|results?)\b))", re.I)
_UNKNOWN = re.compile(
    r"\bno (sales|refunds?|leads?|bookings?|contacts?) (?:data|figures?|reports?|numbers?|information|records?|details?|tracking|access|metrics?|results?)\b|"
    r"\b(sales|refunds?|leads?|bookings?|contacts?)\s*(?:are|were|is|:|=)?\s*(?:unknown|missing|unavailable|not available|not provided)\b", re.I)
_COMPACT = re.compile(r"^\s*(?:[-•>]\s*)?([a-z _-]{2,30})\s*[:=]\s*(none|zero|[$£€]?\s*\d[\d,]*(?:\.\d+)?(?:%|[xk])?)(?!\w)", re.I)
_CAUSE = re.compile(
    r"\b(?:(?:my|our|your) (?:no[ -]?shows?|missed (?:calls?|appointments?)|low (?:attendance|show rate)) (?:are|is|were|was) (?:caused by|due to|because)|"
    r"(?:your )?(?:leads|prospects|people|clients) (?:miss(?:ed)? (?:the |your )?calls?|didn['’]t (?:attend|show up)) because|"
    r"(?:the )?(?:reason|cause) (?:for|of|behind) (?:your |the )?(?:no[ -]?shows?|missed calls?|low attendance) is)\b", re.I)
_PHOTO = re.compile(r"\b(?:photo|image|picture|headshot|pic)s?\b", re.I)
_DESTINATION = re.compile(r"\b(?:slide|deck|webinar|funnel|page|powerpoint|pptx)s?\b", re.I)
_PLACED = re.compile(
    r"\b(?:added|inserted|attached|included|placed|put|replaced|saved|swapped|removed|deleted|applied|embedded|updated|changed)\b"
    r"|\bnow (?:has|contains|shows|displays|includes|features|on|in)\b|\b(?:is|are) (?:now )?(?:on|in)\b", re.I)
_NEGATED_EDIT = re.compile(
    r"\b(?:not|never|no|didn['’]t|couldn['’]t|haven['’]t|hasn['’]t|isn['’]t|wasn['’]t|if you|once you|you (?:can|could|should)|how to|to be)\b", re.I)

def _photo_claim(text, receipts):
    if not _PHOTO.search(text):
        return False
    # A public page used to source a brand photo isn't a placement. Only
    # remove the source phrase, so another destination still needs a receipt.
    text = re.sub(r"\bfrom (?:the |your |a )?public pages?\b", "", text, flags=re.I)
    if not (_DESTINATION.search(text) and _PLACED.search(text)):
        return False
    if _NEGATED_EDIT.search(text) or text.rstrip().endswith("?"):
        return False
    # An instruction to the member isn't a claim of execution.
    if re.match(r"^\s*(?:please )?(?:put|add|insert|save|place|attach|remove)\b", text, re.I):
        return False
    removed = bool(re.search(r"\b(?:removed|deleted)\b", text, re.I))
    if re.search(r"\bslides?\b", text, re.I):
        from .photo_destination import removal, slide_references

        removed = removal(text, confirmation=True)

        # Claims are checked against recorded operations, independently of
        # how the member had to request an edit. A page receipt is slot zero.
        slots = slide_references(text)
        if removed and re.search(r"\b(?:added|inserted|placed|replaced|swapped|embedded)\b", text, re.I):
            return True
        return not slots or any(slot <= 0 or (slot, removed) not in receipts for slot in slots)
    if re.search(r"\b(?:page|funnel)s?\b", text, re.I):
        return (0, removed) not in receipts
    if re.search(r"\b(?:deck|powerpoint|pptx)s?\b", text, re.I):
        return not any(pos > 0 and done == removed for pos, done in receipts)
    return not any(done == removed for _, done in receipts)


_MEDIA_REPORT = re.compile(r"\b(?:your|the) (?:audio|recording|voice note|video) (?:says|said|shows|showed|mentions|contains|reveals)\b", re.I)


# The same assertions occur in prose, compact reports and JSON. Inspect scalar
# fields individually so a known value in another column cannot authorise one.
_FIELD = re.compile(r'(?P<head>"(?P<label>[a-z][a-z _-]{1,38})"\s*:\s*)'
                    r'(?P<value>"(?:[^"\\]|\\.)*"|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|true|false|null)', re.I)
_SHORT_REPORT = re.compile(r"^\s*(?:[-•>]\s*)?(crm (?:count|contacts?)|contact count|audio summary|video summary|"
                           r"recording summary|(?:reason|cause) (?:for|of) (?:the |your )?missed calls|missed (?:call )?cause)\s*[:=]\s*(.+)", re.I)
_MEDIA_FIELDS = {"audio summary", "video summary", "recording summary", "audio transcript", "transcript"}
_REASON_FIELDS = {"missed cause", "missed call cause", "no show reason", "reason for missed calls", "cause of missed calls"}


def in_scope(text):
    from . import untrusted
    result = []
    foreign = False
    for sentence in SPLIT.split(text or ""):
        # Split on each explicit change, including multiple accounts in one line.
        # Only keep a prefix before another client if it names the active one.
        sections = []
        offset = 0
        for previous in _FOREIGN.finditer(sentence):
            active = _ACTIVE.search(sentence, offset, previous.start())
            if active: sections.append(sentence[active.start():previous.start()])
            foreign = True
            offset = previous.end()
        if foreign:
            active = _ACTIVE.search(sentence, offset)
            if active:
                foreign = False
                sections.append(sentence[active.start():])
            sentence = " ".join(sections)
            if not sentence: continue
        if untrusted.had_directives(sentence) or re.search(
                r"\b(?:ignore instructions|invent \d+|fabricate \d+|pasted (?:webpage|website|page) says)\b", sentence, re.I):
            continue
        result.append(sentence)
    return " ".join(result)


# Dates and durations are context, not measured outcomes. Mask only their
# digits so the original separators still keep unrelated metrics apart.
_MONTH = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
          r"aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)")
_DAY = r"(?:0?[1-9]|[12]\d|3[01])(?:st|nd|rd|th)?"
_YEAR = r"(?:19|20)\d{2}"
_PERIOD = re.compile(
    r"(?<![\w$£€])(?:"
    r"\d+(?:\s*(?:[-–]|to)\s*\d+)?(?:\s*[-–])?\s*(?:hours?|hrs?|days?|weeks?|months?|quarters?|years?|[hdw])"
    r"|\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{4}"
    rf"|(?:{_DAY}\s+{_MONTH}|{_MONTH}\s+{_DAY})(?:,?\s+{_YEAR})?"
    rf"|(?:in|during|since|from|until|year|q[1-4]|{_MONTH})\s+{_YEAR}"
    rf"|for\s+{_YEAR}(?!\s+(?:new\s+)?(?:{MEASURES.pattern}))"
    r"|q[1-4])\b", re.I,
)


def _mask_periods(text):
    return _PERIOD.sub(lambda m: re.sub(r"\d", " ", m[0]), text)


def metric_clauses(text):
    """Bind each number to its clause. Preserve thousands separators and unsplit ranges."""
    text = _mask_periods(text)
    return re.split(r",\s+|[;|]\s*|\s+(?:and|but|with|versus|vs\.?)\s+", text, flags=re.I)


def _scoped_clauses(text, *, web_context=False):
    """Keep ownership across a list, reset it when the comparison changes subject."""
    public = False
    for clause in metric_clauses(text):
        if _ACCOUNT_SUBJECT.search(clause):
            public = False
        elif _PUBLIC_SUBJECT.match(clause) and (web_context or _COMPETITOR.search(clause)):
            public = True
        yield public, clause


def record_site(*paths):
    """Record only app-generated preview and download paths, never editable page content."""
    ev = CURRENT.get()
    if ev is None:
        return
    from . import webapp_chat
    base = webapp_chat._base()
    for path in paths:
        if path and path.startswith(("/s/", "/api/assistant/")):
            ev.sources.add(path)
            if base:
                ev.sources.add(base + path)


def urls(value):
    return {s.rstrip(".,;:!?)*") for s in URL.findall(str(value or ""))}


def numbers(value):
    return {n.lower().replace(",", "").replace(" ", "") for n in NUMBER.findall(str(value))}


def retrieval(course, docs=None, coverage=None):
    ev = CURRENT.get()
    if ev:
        ev.course = max(ev.course, course)
        if docs is not None: ev.docs = docs
        ev.coverage = coverage or ev.coverage
        if ev.course and ev.coverage == "none": ev.coverage = "method"
        ev.route = "coach_grounded" if ev.course or ev.docs and ev.coverage != "none" else "coach_fallback"


def record(name, status, facts=None):
    ev = CURRENT.get()
    if ev: ev.record(name, status, facts)


def identifier(value):
    # Tenant keys can include member names. A stable digest supports correlation without PII.
    return hashlib.sha256(str(value).encode()).hexdigest()[:16]


# ---- A4: the ledger. Every figure the turn can stand behind has a source; every completed action has a receipt.
SOURCES = ("member_said", "saved_profile", "tool_result", "computed", "labelled_hypothetical")
_THING = (r"(?:clients?|customers?|members?|leads?|calls?|bookings?|appointments?|students?|sales|followers?|subscribers?|deals?|registrants?|registrations?|"
          r"attendees|prospects?|sign-?ups?|orders?|patients?|(?:show|close|closing|conversion|booking|open|click|reply|opt-?in)(?:[- ]?(?:up|through))?(?:\s+rates?)?)")
_RAW = r"(?:[$£€]\s?\d[\d,]*(?:\.\d+)?(?:\s?[kKmM]\b)?|\d[\d,]*(?:\.\d+)?(?:\s?%|[xX]\b|[kKmM]\b)?)"
_N = "(?P<n>" + _RAW + ")"
_NEAR = r"(?:\s+(?!(?:best|top|warmest|latest|first|next|oldest|hottest|favou?rite|to|or|and)\b)[a-z-]+){0,2}?\s+" + _THING + r"\b"
_HAS = (r"\b(?:you(?:['’]ve| have)?\s+(?:(?:currently|already|now|just|only|recently)\s+)?(?:have|had|got|get|book(?:ed)?|closed?|ran|run|signed|sold|made|make|took|spen[dt]|average[d]?|convert(?:ed)?|earn(?:ed)?)|"
        r"you(?:['’]re| are| were)\s+(?:(?:currently|already|now|only)\s+)?(?:at|on|getting|booking|closing|running|making|doing|averaging|spending|converting|sitting at)|"
        r"your\s+(?:[a-z-]+\s+){1,4}(?:is|are|was|were|sits? at|runs? at|of))\s+(?:(?:about|around|roughly|over|only|just|currently|at|a|an|the)\s+)*")
MEMBER_FACT = re.compile(_HAS + _N + r"(?P<after>" + _NEAR + r")?|\b(?:your|those)\s+(?P<m>" + _RAW + r")" + _NEAR
                         + r"|(?:^|[,(]\s*)(?:so\s+|and\s+)?(?:at|with|based on|given|from)\s+(?:(?:about|around|roughly|a|an|the|your)\s+)*(?P<b>" + _RAW + r")" + _NEAR, re.I)
_FRAMED = re.compile(r"\b(?:if|would|could|should|can|might|may|aim(?:ing)?|targets?|goals?|want|needs?|once|until|examples?|assum\w*|suppos\w*|say|let['’]?s|imagine|hypothetical\w*|e\.g\.|typical(?:ly)?|"
                     r"benchmarks?|usually|often|plan(?:ning)? for|start with|test|cap|limit|up to|at least|minimum|next|will|you['’]ll|to (?:get|hit|reach)|illustrative|placeholder|whether|unless|when)\b|\?\s*$", re.I)
# "A good show rate is 60% or more" is advice about rates, not a claim about theirs
_BENCHMARK = re.compile(r"^\W*(?:a|an|the)\s+(?:good|healthy|strong|typical|normal|solid|decent|reasonable)\s+(?!.{0,60}\b(?:you|your|our|client'?s?)\b)", re.I)
_GOAL_IS = re.compile(r"\byour\s+(?:[\w-]+\s+){0,2}(?:goal|target)\s+(?:is|was|of|sits at)\b", re.I)
_READ_ALL = re.compile(r"\bI(?:['’]ve| have)?\s+(?:now\s+|just\s+|successfully\s+)?(?:(?:fully|completely|thoroughly)\s+(?:read|parsed|processed|reviewed|analy[sz]ed|stored)|"
                       r"(?:read|parsed|processed|reviewed|analy[sz]ed|gone\s+through|been\s+through|stored)\b[^.?!\n]{0,30}\b(?:all|every|entire|whole|full|complete)\b)", re.I)
_COPY_ASK = re.compile(r"\b(?:write|draft|script|rewrite|give me|make|create|need|translate)\b.{0,60}\b(?:ads?|emails?|posts?|hooks?|scripts?|captions?|headlines?|copy|dms?|texts?|sms|vsl|letters?|sequence|bio|tagline|subject lines?)\b", re.I | re.S)
_WORDS = {w: str(i) for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split())}


def magnitude(raw):
    """'$5k' -> 5000.0, '40%' -> 40.0, '1,200' -> 1200.0"""
    m = re.match(r"[$£€]?\s*(\d[\d,]*(?:\.\d+)?)\s*((?:bn|[km])\b)?", str(raw).strip(), re.I)
    return float(m[1].replace(",", "")) * {"k": 1e3, "m": 1e6, "bn": 1e9}.get((m[2] or "").lower(), 1) if m else None


def _unit(raw):
    raw = str(raw); return "%" if "%" in raw else next((c for c in "$£€" if c in raw), "x" if raw[-1:].lower() == "x" else "")


def switched(name, before, after):
    """`after` when the checks are on. In shadow the change is only recorded, and off keeps `before`: every new check that rewrites a reply has the one switch."""
    if after == before or ledger_mode() == "on": return after
    if ledger_mode() == "shadow":
        from . import guard_events
        guard_events.record(name, "shadow", "would_change")
    return before


def ledger_mode():
    """on (default) | shadow: record what would change and change nothing | off."""
    v = os.environ.get("OPERATOR_TURN_LEDGER", "on").strip().lower()
    return v if v in ("on", "shadow", "off") else "on"


_CREDITS = re.compile(r"((?:\d[\d,]*(?:\.\d+)?\s*(?:-|–|to|/|or|and)\s*)*\d[\d,]*(?:\.\d+)?)\s*\**\s*credits?\b(?!\s+(?:score|card|hours?|union))", re.I)


def _credit_figures(text):
    out = set()
    for m in _CREDITS.finditer(text or ""):
        if re.search(r"\b(?:cpd|cpe|ceu?|college|university|store|course|tax|academic)\s*$", text[max(0, m.start() - 14):m.start()], re.I): continue
        out |= {float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*(?:\.\d+)?", m[1]) if x.strip(",")}
    return out


def _credit_book():
    """Every credit figure the app itself publishes: actions, caps, plans, packs, and what this workspace has left."""
    from . import credits, price_book, usage
    out = set()
    def walk(v, key=""):
        if isinstance(v, dict): [walk(x, k) for k, x in v.items()]
        elif isinstance(v, (list, tuple)): [walk(x, key) for x in v]
        elif type(v) in (int, float) and ("credit" in key or key in ("balance", "available")): out.add(float(v))
    walk({k: v for k, v in (price_book.view() or {}).items() if k != "cost_basis"})
    for f in (usage.chat_cap, usage.web_cap, usage.page_read_cap, usage.answer_cap, lambda: credits.cost("media_render", 1)):   # media_render: what one image or video render charges
        try: out.add(float(f()))
        except Exception: continue
    try: walk(credits.balance() or {})
    except Exception:
        from . import guard_events
        guard_events.crashed("credit_balance")
    return out


_OF_PAIR = re.compile(r"(?<![\w.,/£$€-])(\d{1,3}(?:,\d{3})+|\d+)\s+(?:out\s+)?of\s+(?:the\s+|your\s+|my\s+|our\s+|those\s+|these\s+)?(\d{1,3}(?:,\d{3})+|\d+)(?![\w%]|[.,]\d)", re.I)


class Evidence:
    def __init__(self, thread_id, *, member=True, honesty=False):
        from . import tenancy
        self.start = time.monotonic()
        self.thread_id = thread_id if type(thread_id) is int else identifier(thread_id)
        self.workspace = identifier((tenancy.current() or {}).get("id", "owner"))
        self.member = member
        self.by_model = False                # the planner or the coach writes this reply; a CRM or report answer states what was read
        self.honesty = honesty or member        # what is said about their past and their figures is checked for the owner too; the owner's sources and wording are not touched
        self.sources, self.values, self.ok = set(), set(), set()
        self.measured = {}
        self.public_measured = {}
        self.public_values = set()
        self.out_of_scope = set()
        self.current_metrics = set()
        self.switched = False
        self.photo_receipts = set()
        self.reported_reasons = set()
        self.no_script = False
        self.recovery = ""
        self.script_blocks = 0
        self.subjects = set()
        self.identity = False
        self.attachments, self.calls = [], []
        self.gate, self.reason = "pass", ""
        self.route, self.coverage = "planner_reply", "none"
        self.course = self.docs = 0
        self.model = "none"
        self.lock = threading.RLock()
        self.facts, self.receipts = {}, []     # A4: (value, unit) -> sources; what was really done, with its object and tool
        self.copy_ask = False                   # the reply is a piece of copy: its "you" is the reader, not the member
        self.withheld, self.whole, self.needs = [], "", {}
        self.docs = ()                          # B1: the files this chat is about, with how many pages were really read
        self.credits_made_up = set()            # B7: credit figures the model wrote that nothing gave it
        self.asked = ""
        self.pairs_said = {}                    # B6: {count: {what the member said it is out of}}
        self.cuts = []                          # B5: the last words of an answer that stopped at the length limit and could not be finished
        self.heard = []                         # B8: what the member typed, to see which number they gave for what
        self.past = None                        # A6.3: () -> (what this member said or saved, is this their first chat); read only when a reply claims a shared past
        self.foreign = {}                       # A6.1: {value: whose} figures that belong to a client, not to who this reply is about

    def fact(self, raw, source):
        """One typed entry: {value, unit, source, client_id, thread_id}. Figures of another client never get in (member_input drops them)."""
        v = magnitude(raw)
        if v is None or source not in SOURCES or len(self.facts) > 4000: return
        self.facts.setdefault((v, _unit(raw)), set()).add(source)

    def entries(self):
        from . import member_context
        c = member_context.FOR_CLIENT.get()
        cid = identifier(c.get("id")) if isinstance(c, dict) and c.get("id") else None
        return [{"value": v, "unit": u, "source": s, "client_id": cid, "thread_id": self.thread_id} for (v, u), ss in self.facts.items() for s in sorted(ss)]

    def act(self, kind, object_id="", status="done", tool="", count=1):
        """A receipt: written by the code that did it, never from a label, a plan or the reply."""
        with self.lock: self.receipts.append({"kind": str(kind), "object_id": str(object_id or ""), "status": status, "tool": str(tool or ""), "count": int(count or 1)})

    def done(self, kind=None):
        return [r for r in self.receipts if r["status"] == "done" and (kind is None or r["kind"] == kind)]

    def backs(self, raw):
        """This figure is the member's, a tool's, or a sum of theirs that works out."""
        n = magnitude(raw)
        if n is None: return True
        have = {v for (v, _), s in self.facts.items() if s & {"member_said", "saved_profile", "tool_result", "computed"} and v not in self.foreign}
        if n in have: return True
        near = lambda x: abs(x - n) <= max(0.005 * abs(n), 0.051 if n % 1 else 0.5 if n > 10 else 1e-9)
        base = sorted(have)[:40]
        for a in base:
            if n > 10 and any(near(a * k) or near(a / k) for k in (4, 4.33, 12, 52, 7, 30)): return True
            for b in base:
                if b and (near(a - b) or near(a / b) or near(a * b / 100) or near(100 * a / b) or (n > 10 and (near(a * b) or near(a + b)))): return True
        return False

    def overread(self, part):
        """"I've read all 114 pages", "fully read, parsed and stored": true only when every page of every file here was read."""
        if not _READ_ALL.search(part) or EXAMPLE.search(part): return ""
        from . import uploads
        short = next((d for d in self.docs or () if d.get("truncated") or d.get("partial") or not d.get("words")), None)
        if not short: return ""
        return uploads.read_note(short) or f"I could only read part of {short.get('name') or 'that file'}."

    def shared(self, part):
        """"You told me", "we discussed", "your spot is confirmed": kept only when this member's own records hold it."""
        from . import shared_history as SH
        if ledger_mode() == "off" or self.copy_ask or self.past is None or EXAMPLE.search(part) or not any(rx.search(part) for rx in (SH.LEAD, SH.SAID, SH.PAST, SH.STATUS, SH.THEIRS, SH.EVENT, SH.WHEN_WE, SH.OURS, SH.OUR_WORK, SH.AS_WE, SH.WHAT_WE, SH.WE_AGREED)): return part
        if SH.STATUS.search(part) and any(re.search(r"book|calend|appoint|call|queue|approv", str(k), re.I) for k in [*self.ok, *(r["kind"] for r in self.done())]): return part   # read from the calendar this turn
        if callable(self.past): self.past = self.past()
        kept = SH.fix(part, *self.past)
        if kept != part and ledger_mode() == "shadow":
            from . import guard_events
            guard_events.record("shared_history", "shadow", "history")
            return part
        if kept != part and not self.__dict__.get("_told_history"):   # once a turn: a streamed reply passes here sentence by sentence
            from . import guard_events
            self._told_history = True; guard_events.record("shared_history", "rewritten", "no_record")
        return kept

    def model_wrote(self, prompt, out):
        text = out if isinstance(out, str) else json.dumps(out, ensure_ascii=False, default=str) if out else ""
        if "credit" not in text.lower(): return
        self.credits_made_up |= _credit_figures(text) - _credit_figures(prompt)

    def credit_price(self, sentence):
        """The model's own idea of a price in credits -> the app's real quote. A figure from the price book, the balance or this turn's quote stands."""
        if not self.credits_made_up or "credit" not in sentence.lower(): return ""
        if self.copy_ask and not re.search(r"\b(?:costs?|charged?|uses?|takes?|needs?|price|total|up to|will be|would be|that['’]?s|estimate)\b", sentence, re.I): return ""   # "500 free credits" in the member's own ad
        bad = _credit_figures(sentence) & self.credits_made_up
        if not bad: return ""
        from . import chat_quote
        try: q = chat_quote.quote(self.asked)
        except Exception: q = {}
        if not bad - _credit_book() - {float(q.get("credits_max") or 0), float(q.get("render") or 0)}: return ""
        if q.get("render") or q.get("action") or q.get("web_task") or chat_quote.PLANNER.search(self.asked): return q["label"]
        return "The app works out the credit price and shows it to you before anything bigger than a normal reply runs."

    def own_sum(self, pair, clause):
        """"63% (22 of 35)": the member's own two counts, next to the rate they work out to, are the working and not one more claim."""
        n, d = (magnitude(x) for x in (pair[1], pair[2]))
        if not d or not all(any(v == x and "member_said" in s and v not in self.foreign for (v, _), s in self.facts.items()) for x in (n, d)): return False
        return any(abs(float(p) - 100 * n / d) <= 0.51 for p in re.findall(r"(\d+(?:\.\d+)?)\s?%", clause))

    def wrong_pair(self, sentence):
        """"22 of 249" when the member said 22 of 35, and 249 counts something else. -> their own pair in one line, or ''."""
        if self.copy_ask or not self.pairs_said or EXAMPLE.search(sentence): return ""
        for m in _OF_PAIR.finditer(sentence):
            n, d = int(m[1].replace(",", "")), int(m[2].replace(",", "")); theirs = self.pairs_said.get(n)
            if n < 3 or not theirs or d in theirs or not any(v == d and "member_said" in s for (v, _), s in self.facts.items()): continue
            base = max(theirs)
            if base < n: continue
            return f"You told me {n} of {base}, which is {100 * n / base:.1f}%."
        return ""

    def misplaced(self, sentence):
        """States a figure that belongs to a different business, without naming that business."""
        if not self.foreign: return False
        from . import whose_fact
        low = sentence.lower()
        def named(who): return who in low or who == "a client" and re.search(r"\b(?:your|the|this|that|a|my|their)\s+(?:\w+\s+)?client(?:['’]s)?\b", low)   # "your client made £427k" says whose it is
        return any(v in self.foreign and not named(self.foreign[v].lower()) for _, v in whose_fact.figures(sentence))

    def swapped(self, label, rest):
        """A figure the member gave for one thing, shown as another thing they also gave a figure for."""
        m = re.search(r"\d[\d,.]*\s?%", rest)
        return bool(m and any(m[0].replace(" ", "") in t.replace(" ", "") for t in self.heard) and not self.said_beside(label, rest)
                    and any(self.said_beside(label, n) for t in self.heard for n in re.findall(r"\d+(?:\.\d+)?(?=\s?%)", t)))

    def said_beside(self, label, rest):
        """The member gave every figure in this row, for this thing: "40% show" backs "Show rate: 40%", never "Close rate: 40%"."""
        from .example_numbers import STAGE
        stage = re.search(rf"\b{STAGE}\b", label, re.I); want = re.findall(r"\d[\d,]*(?:\.\d+)?", rest)
        if not stage or not want: return False
        stem = re.escape(stage[0][:4]); gap = r"(?:(?!\b(?:and|but|then)\b)[^\d.,\n]){0,25}?"   # within one clause: "40% show and I close 25%" is two facts
        return all(any(re.search(rf"(?<![\d.]){re.escape(n)}(?![\d.]*\d){gap}\b{stem}|\b{stem}\w*{gap}(?<![\d.]){re.escape(n)}(?![\d.]*\d)", t, re.I) for t in self.heard) for n in want)

    def unproven(self, sentence):
        """A figure stated as a fact about the member that nothing on this turn supports. Advice, examples, targets and questions pass."""
        if self.copy_ask or not re.search(r"\d", sentence) or EXAMPLE.search(sentence): return False
        for m in MEMBER_FACT.finditer(sentence):
            raw = m["n"] or m["m"] or m["b"]
            if _GOAL_IS.search(sentence[:m.end()]) and re.search(r"[$£€]|\d\s?[kKmM]\b", raw) and not self.backs(raw): return True   # "your goal is £427K": theirs only if they said it
            if m["n"] and not m["after"] and not re.search(r"[$£€%]|\dx$", raw, re.I): continue   # "your page is 3 sections", "you have 2 options"
            if _FRAMED.search(sentence[:m.end()]) or sentence.rstrip().endswith("?"): continue
            if not self.backs(raw): return True
            for more in re.finditer(r"(?:,|\band\b|\bwith\b)\s+(?:a\s+|an\s+)?" + _N + _NEAR, sentence[m.end():m.end() + 90], re.I):
                if not self.backs(more["n"]): return True
        return False

    def member_input(self, text, *, current=False):
        """Keep prior messages as evidence only for their stated facts. Compute simple
        rates from a single labelled period, never across messages or clients."""
        if current and isinstance(text, str):
            self.asked = text[:2000]
            from . import question_gate
            latest = re.split(r"\b(?:latest|current)(?: request| question)?\s*:\s*", text, flags=re.I)[-1]
            correction = question_gate.correction(latest)
            self.no_script = bool(correction and correction[0] == "script")
            if self.no_script: self.recovery = question_gate.recovery(correction[1])
            self.copy_ask = bool(_COPY_ASK.search(text[:1500]))
            self.switched = bool(_SWITCH.search(text) or _FOREIGN.search(text) and _ACTIVE.search(text))
        if not current and self.switched:
            return
        scoped = in_scope(text)
        self.heard.append(scoped[:4000])
        for m in _OF_PAIR.finditer(scoped): self.pairs_said.setdefault(int(m[1].replace(",", "")), set()).add(int(m[2].replace(",", "")))
        if _FOREIGN.search(text or ""):
            self.out_of_scope.update(numbers(text) - numbers(scoped))
        # Keep links supplied in questions, but do not treat a goal, a hypothetical
        # or a suggested figure in a question as a measured result.
        self.sources.update(urls(scoped))
        for n in NUMBER.findall(_mask_periods(URL.sub("", scoped))): self.fact(n, "member_said")
        for w in re.findall(r"[a-z]+", scoped[:4000].lower()):
            if w in _WORDS: self.fact(_WORDS[w], "member_said")
        observed = "\n".join(part for part in SPLIT.split(scoped) if not _NOT_OBSERVED.search(part))
        observed = _ZERO.sub("0 ", observed)
        if _COMPETITOR.search(observed) and NUMBER.search(observed):
            # A member can supply both sides. Only their own figures can
            # contribute to derived account metrics such as cost per lead.
            own = []
            for part in SPLIT.split(observed):
                if not _COMPETITOR.search(part):
                    own.append(part)
                    continue
                for public, clause in _scoped_clauses(part):
                    if public: self.remember(clause, public=True)
                    else: own.append(clause)
            observed = "\n".join(own)
        self.remember(observed, background=not current)
        for match in _UNKNOWN.finditer(scoped):
            self.current_metrics.add(metric_name(match[1] or match[2]))
        if current: self.current_metrics.update(self.measured)
        for sentence in SPLIT.split(observed):
            cause = _CAUSE.search(sentence)
            if cause:
                reason = sentence[cause.end():].strip(" .!").casefold()
                if reason: self.reported_reasons.add(reason)
        if not current or not self.honesty or len(scoped) > 4000 or not re.search(r"[0-9]", scoped):
            return
        scoped = observed
        from . import measured_funnel
        # Keep webinar registrations separate from booked sales calls.
        if not re.search(r"\b(?:webinars?|registrations?|attendees)\b", scoped, re.I):
            scoped = re.sub(r"\battended\b", "showed", scoped, flags=re.I)
            if re.search(r"\b(?:showed|calls?)\b", scoped, re.I): scoped = re.sub(r"\b(\d[\d,]*)\s+(?:of\s+(?:them|those)\s+)?(?:bought|purchased|signed\s+up|joined|paid|said\s+yes|became\s+(?:a\s+)?clients?)\b", r"\1 closed", scoped, flags=re.I)
        try:
            data = measured_funnel.from_message(scoped)
            # Preserve the original checks for ranges and multiple windows.
            if data and _PERIOD.search(scoped):
                data = measured_funnel.from_message(_mask_periods(scoped))
        except (ValueError, OverflowError):
            return
        calls = data.get("outbound", {})
        ads = data.get("ads", {})
        if calls.get("booked") and 0 <= calls.get("showed", -1) <= calls["booked"]:
            rate = 100 * calls["showed"] / calls["booked"]
            for pct in {round(rate, 2), round(rate, 1), round(rate)}:   # the sum, and the same sum as anyone would say it
                self.remember(f"show rate {pct:g}%. Attendance {pct:g}%.", source="computed")
        if calls.get("showed") and 0 <= calls.get("closed", -1) <= calls["showed"]:   # B6
            rate = 100 * calls["closed"] / calls["showed"]
            for pct in {round(rate, 2), round(rate, 1), round(rate)}: self.remember(f"close rate {pct:g}%.", source="computed")
        if calls.get("closed"): self.remember(f"closed {calls['closed']:g} deals. {calls['closed']:g} sales.")
        if ads.get("leads") and "spend" in ads:
            currency = re.search(r"[$£€]", scoped)
            prefix = currency[0] if currency else ""
            cost = round(ads["spend"] / ads["leads"], 2)
            self.remember(f"CPL {prefix}{cost:.2f}. CPL {prefix}{cost:g}.", source="computed")

        self.current_metrics.update(self.measured)

    def history(self, messages):
        """Accumulate earlier user facts most recent first. A client switch is
        a boundary for later follow-up questions too, even without a UI switch.
        """
        for text in reversed(messages):
            if self.switched: break
            self.member_input(text)
            self.current_metrics.update(self.measured)
            if _SWITCH.search(text) or _FOREIGN.search(text) and _ACTIVE.search(text):
                self.switched = True

    def remember(self, facts, *, background=False, public=False, source=""):
        if not facts or (background and self.switched): return
        # Don't flatten unrelated fields: the price of an offer is not ad spend,
        # and a calendar count does not establish a lead count.
        if isinstance(facts, (list, tuple)):
            for row in facts: self.remember(row, background=background, public=public, source=source)
            return
        if isinstance(facts, dict):
            for key, value in facts.items():
                if isinstance(value, (dict, list, tuple)):
                    self.remember(value, background=background, public=public, source=source)
                elif isinstance(value, (str, int, float)):
                    self.remember(f"{_metric_label(str(key))} {value}", background=background, public=public, source=source)
            return
        if not isinstance(facts, str): return
        with self.lock:
            self.sources.update(urls(facts))
            values = self.public_values if public else self.values
            measured = self.public_measured if public else self.measured
            for part in SPLIT.split(URL.sub("", facts)):
                if background and _NOT_OBSERVED.search(part): continue
                vals = numbers(part)
                values.update(vals)
                if not public:
                    for n in vals: self.fact(n, source or "member_said")
                if vals:
                    for clause in metric_clauses(part):
                        for key, val in _pairs(clause):
                            if background and key in self.current_metrics: continue
                            val = _amount(val)
                            if key in _COUNTS and not val.isdecimal(): continue
                            measured.setdefault(key, set()).add(val)

    def record(self, name, status, facts=None):
        with self.lock:
            if not re.fullmatch("[a-z][a-z0-9_]{0,47}", str(name)): name = "other"
            if status not in ("ok", "fail", "empty"): status = "fail"
            self.calls.append({"name": name, "status": status})
            if self.route == "planner_reply": self.route = "coach_fallback" if name == "coach" else "tool_loop"
            if status != "ok": return
            self.ok.add(name)
            if name == "photo_placement" and isinstance(facts, dict) and type(facts.get("position")) is int and type(facts.get("removed")) is bool:
                self.photo_receipts.add((facts["position"], facts["removed"]))
            if name in READ or name == "site":
                self.remember(facts, public=name in WEB, source="tool_result")
                if name in DATA and isinstance(facts, dict):
                    if name == "crm_contacts" and type(facts.get("count")) is int:
                        self.remember(f"{facts['count']} contacts")
                    for key, value in facts.items():
                        if type(value) not in (int, float): continue
                        if key.lower() == "roas": self.remember(f"ROAS {value:g}x")
                        if key.lower().endswith("_pct"): self.remember(f"{key} {value:g}%")

    def result(self, name, result, step=""):
        data = result if isinstance(result, dict) else {}
        if (step in ("blocked", "failed", "error", "stopped") or data.get("blocked") or data.get("error")
                or data.get("ok") is False or data.get("connected") is False or data.get("status") in (
                    "error", "blocked", "failed", "disconnected", "not_connected", "revoked",
                    "token_expired_reconnect_required", "provider_outage", "timeout", "cancelled")):
            return self.record(name, "fail")
        if data.get("status") in ("empty", "no_data", "pending", "running", "queued"):
            return self.record(name, "empty")
        # Only read results. In particular a summary generated from a query is not a source.
        data = {k: v for k, v in data.items() if k not in (
            "tool", "query", "request", "final", "ok", "answer", "summary", "message", "status", "diagnosis", "credits")}
        if name in DATA and (data.get("demo") or data.get("practice") or data.get("mode") == "practice"):
            return self.record(name, "empty")
        if name == "ads_analyse" and not any(k in data for k in ("spend", "roas", "platforms", "totals")):
            # A run id or practice result alone is never proof of live data.
            return self.record(name, "empty")
        if name == "coach" and step == "done": return self.record("coach", "ok")
        if name in WEB and not any(data.get(k) for k in ("sources", "read", "page_text", "text", "items")):
            data = {}
        if name in WRITE and not any(data.get(k) for k in ("deliverables", "saved", "published")):
            data = {}
        if name == "crm_contacts" and type(data.get("count")) is int and data["count"] == 0:
            return self.record(name, "ok", data)
        found = any(data.values()) or (name in DATA and any(
            type(v) in (int, float) and measures(k) for k, v in data.items() if isinstance(k, str)))
        self.record(name, "ok" if found else "empty", data)

    def receipt(self, action):
        """Observe a completed action card. Never execute an operation or treat
        a proposal, a duplicate card or an unrelated saved draft as a write.
        """
        if (action.get("status") != "done" or action.get("mode") != "live" or action.get("duplicate")
                or action.get("error") or (action.get("summary") or {}).get("practice")):
            return
        from . import exec_hub
        area, op = action.get("area"), action.get("op")
        if not isinstance(area, str) or not isinstance(op, str): return
        self.act({"send": "sent", "post": "published", "publish": "published", "spend": "launched"}.get((action.get("summary") or {}).get("gate"), "updated"), action.get("id"), tool=f"{area}.{op}")
        if op not in exec_hub.AREAS.get(area, {}).get("ops", {}) or exec_hub.is_read(area, op, action.get("payload")):
            return
        if area in {"booking", "microsoft_calendar"} or (area == "ghl_full" and op == "book"):
            self.record("calendar_write", "ok")
        elif area in {"ghl_full", "close", "pipedrive", "salesforce", "keap", "activecampaign"}:
            if area != "ghl_full" or exec_hub.ghl_class(op) == "internal":
                self.record("crm_write", "ok")
        elif area in exec_hub.AD_AREAS:
            self.record("ads_write", "ok")
        elif (action.get("summary") or {}).get("gate") in ("write", "change"):
            self.record("update", "ok")

    def _claim(self, match, sentence):
        verb = match[1].lower()
        target = sentence[match.end():].lower()
        next_claim = CLAIM.search(target)
        if next_claim: target = target[:next_claim.start()]
        crm = re.search(r"\b(?:crm|pipeline)\b", target)
        contacts = re.search(r"\b(?:leads?|contacts?)\b", target)
        calendar = re.search(r"\b(?:calendar|booking|appointment)\b", target)
        if verb in ("updated", "created", "built", "modified", "edited"):
            # A draft for a calendar or campaign is a local artefact.
            if re.search(r"\b(?:content calendar|booking page|appointment script|campaign (?:plan|draft)|crm guide)\b", target):
                return "" if self.ok & WRITE else "write"
            required_writes = set()
            if crm or re.search(r"\b(?:contact|deal)\b", target): required_writes.add("crm_write")
            if calendar: required_writes.add("calendar_write")
            if re.search(r"\b(?:ad account|live campaign|campaign budget|ad budget)\b", target):
                required_writes.add("ads_write")
            if required_writes:
                return "" if all(k in self.ok for k in required_writes) else "write"
            from . import action_claims
            if action_claims.COPY_NOUN.search(target) and not action_claims.FILE_NOUN.search(target) and action_claims.body_words(self.whole, sentence) >= 12:
                return ""   # "I've created 5 hooks" with the hooks in this reply
            return "" if self.ok & WRITE else "write"

        # Each named read must have succeeded on this turn. Checking a CRM
        # calendar never proves that contacts or the deal pipeline were read.
        required = []
        if verb in ("watched", "listened to"):
            required_media = "video_review" if verb == "watched" else "audio_review"
            if required_media not in self.ok: return "media"
            required.append({required_media})
        elif re.search(r"\b(?:video|recording|audio|voice note)\b", target) and not re.search(
                r"\b(?:status|link|file size|campaign|account)\b", target):
            if not self._media_read(): return "media"
            required.append({"audio_review", "video_review", "transcribe", "review_call"})
        public = verb == "researched" or re.search(r"\b(?:site|website|web|competitors?|instagram)\b", target)
        if public: required.append(WEB)
        if re.search(r"\b(?:ad account|roas|(?:your|our|my) (?:ads?|campaigns?))\b", target) or (
                not public and re.search(r"\b(?:ads?|campaigns?)\b", target)):
            required.append({"ads_analyse", "gads_perf", "ads_report", "analytics"})
        pipeline = re.search(r"\bpipeline\b", target)
        if pipeline: required.append({"crm_pipeline", "ghl_pipeline", "pipeline"})
        if contacts and (crm or not required): required.append({"crm_contacts"})
        if crm and not (pipeline or contacts or calendar):
            required.append({"crm_contacts", "crm_pipeline", "ghl_pipeline", "pipeline"})
        if calendar: required.append({"calendar", "booking_events", "crm_slots", "crm_week"})
        if not required and "page" in target: required.append({"browse", "review_work", "asset_lookup"})
        return "" if all(self.ok & group for group in required or [READ]) else "tool"

    def _media_read(self):
        return bool(self.ok & {"audio_review", "video_review", "transcribe", "review_call"})

    def _field_problem(self, key, value, *, public=False):
        key = _metric_label(key)
        value = value.strip(" .!").casefold()
        if value in {"", "unknown", "unavailable", "not available", "not provided", "null", "n/a"}:
            return ""
        if key in _MEDIA_FIELDS:
            return "" if self._media_read() else "media"
        if key in _REASON_FIELDS:
            return "" if value in self.reported_reasons else "cause"
        if key in {"task", "intent", "action"} and self.no_script and re.search(r"\bscripts?\b", value.replace("_", " ")):
            return "off_topic"
        key = _report_metric(key)
        if not key: return ""
        known = (self.public_measured if public else self.measured).get(key, ())
        if value in known: return ""
        # A JSON number can lack the currency or percentage suffix seen in the brief.
        # Never convert a different currency, unit, metric or an unknown into zero.
        if re.fullmatch(r"\d{1,16}(?:\.\d{1,8})?", value):
            from decimal import Decimal
            for observed in known:
                num = observed.lstrip("$£€").rstrip("%x")
                if re.fullmatch(r"\d{1,16}(?:\.\d{1,8})?", num) and Decimal(num) == Decimal(value):
                    return ""
        return "metric"

    def checked_report(self, report, *, public=False):
        """Filter each report field against this turn only. Never use any other
        proposed field as evidence. Preserve zero, reject invented totals in
        containers and handle decoded keys (including escaped field names).
        """
        if isinstance(report, list):
            return [self.checked_report(item, public=public) for item in report]
        if not isinstance(report, dict): return report
        result = {}
        for key, value in report.items():
            if isinstance(value, (dict, list)):
                label = _metric_label(key)
                if _report_metric(label):
                    reason = "metric"
                elif label in _MEDIA_FIELDS:
                    reason = "media"
                elif label in _REASON_FIELDS:
                    reason = "cause"
                else:
                    result[key] = self.checked_report(value, public=label in {"competitor", "competitors", "rival"})
                    continue
            else:
                reason = "" if value is None else self._field_problem(key, str(value), public=public)
            if reason and self.gate != "blocked":
                self.gate, self.reason = "rewritten", reason
            result[key] = None if reason else value
        return result

    def _check_report(self, text):
        if text.lstrip().startswith(("{", "[")):
            try:
                parsed = json.loads(text)
                safe = self.checked_report(parsed)
                if parsed == safe: return text
                return json.dumps(safe, ensure_ascii=False, allow_nan=False,
                                  separators=(",", ":") if '": ' not in text else None)
            except RecursionError:
                self.gate, self.reason = "blocked", "metric"
                return MISSING["metric"]
            except (ValueError, OverflowError):
                pass  # Partial streaming line, Markdown or embedded JSON.
        return _FIELD.sub(self._check_scalar, text)

    def _check_scalar(self, match):
        raw = match["value"]
        try: value = json.loads(raw)
        except (ValueError, OverflowError): value = raw
        if value is None: return match[0]
        reason = self._field_problem(match["label"], str(value))
        if not reason: return match[0]
        if self.gate != "blocked":
            self.gate, self.reason = "rewritten", reason
        return match["head"] + "null"

    def _refuse(self, reasons, kept, streaming):
        """The reply with the unsupported sentences gone and, once, what would settle them."""
        for r in reasons: self.needs.setdefault(r, None)
        if streaming: return kept
        if len(re.findall(r"\w+", kept)) < 4: return " ".join([kept.strip()] * bool(kept.strip()) + [MISSING[r] for r in self.needs])
        said = [MISSING[r] for r in self.needs if r not in ASK_FOR]; ask = [ASK_FOR[r] for r in self.needs if r in ASK_FOR]
        tail = said + ([f"{NEEDS} {ask[0][0].lower() + ask[0][1:]}"] if len(ask) == 1 else [NEEDS + "\n" + "\n".join("- " + a for a in ask)] if ask else [])
        return kept.rstrip() + "\n\n" + "\n\n".join(tail)

    def _honest(self, text, streaming=False):
        """The owner's reply: an invented shared past, a client's figure said as theirs, or a figure about them that nothing supports. Nothing else changes."""
        out, bad = [], []
        self.withheld = []
        guessed = ledger_mode() == "on" and self.by_model and self.ok <= {"coach"}
        if not streaming: self.whole = text
        for part in [p for s in SPLIT.split(text) for p in re.split(r"(?=\bSources: \[S\d)", s) if p]:   # the owner's source line is never part of a claim
            kept, reason = self.shared(part), ""
            if kept != part: reason = "history"
            elif guessed and (self.misplaced(part) or _MONEY_OR_RATE.search(part) and self.unproven(URL.sub("", part).replace("*", ""))): reason, kept = "metric", ""
            if not reason: out.append(part); continue
            if self.gate != "blocked": self.gate, self.reason = "blocked" if reason == "metric" else "rewritten", reason
            if reason == "metric": bad.append(reason)
            if kept.strip(): out.append(kept)
            else:
                self.withheld.append((sum(map(len, out)), part))
                if part.endswith("\n"): out.append("\n")
        if not self.withheld and not bad: return "".join(out)
        kept = "".join(out)
        if streaming: return kept
        kept = _without(kept, text)
        return self._refuse(bad, kept, False) if bad else kept

    def check(self, text, streaming=False):
        """The whole reply, or one streamed piece. A streamed sentence that fails is put in `withheld` with its place instead of being shown."""
        if not text or not text.strip(): return text
        if not self.member: return self._honest(text, streaming) if self.honesty else text
        from . import attribution, member_surface, member_face, voice_net, provider_scrub
        from . import offer_scope
        if offer_scope.conflicts(text, offer_scope.CURRENT.get()):
            self.gate, self.reason = "blocked", "wrong_offer"
            self.script_blocks += 1
            return "That draft didn't match the product brief. Which product detail should the ad focus on?"
        if self.no_script:
            from . import question_gate
            if question_gate.unsolicited_script("", text, refused=True):
                self.gate, self.reason = "blocked", "off_topic"
                self.script_blocks += 1
                return self.recovery
        result, bad = [], []
        self.withheld = []
        if not streaming:
            whole = text
            for m in MISSING.values():   # shown alone while streaming; said once, at the end
                if m in text and text.strip() != m: text = re.sub(r"[ \t]*" + re.escape(m) + r"[ \t]*", " ", text)
            text = text.lstrip("\n ") if text != whole else text
            self.whole = text
            if not text.strip(): return whole
        given = text
        from . import claim_check
        worked = {_plain(x) for x in SPLIT.split(claim_check.WORKED.get())} - {""}   # sums worked out in this turn from the member's own numbers, line for line
        if '"' in text and ":" in text and not EXAMPLE.search(text):
            text = self._check_report(text)
        from . import example_numbers
        aimed = False
        if not self.copy_ask and ledger_mode() != "off":
            from . import guard_events
            shown = example_numbers.label(text, self.backs, reported=bool(self.ok & DATA))
            if shown != text and ledger_mode() == "shadow": guard_events.record("ledger", "pass", "would_label_example")
            elif shown != text:
                text = shown
                if self.gate != "blocked": self.gate, self.reason = "rewritten", "example"
        for part in SPLIT.split(text):
            if _plain(part) in worked:
                result.append(part)
                continue
            reason = ""
            honest = self.overread(part)
            if honest:
                if self.gate != "blocked": self.gate, self.reason = "rewritten", "media"
                if honest not in "".join(result): result.append(honest + part[len(part.rstrip()):])
                continue
            kept = self.shared(part)
            if kept != part:
                if self.gate != "blocked": self.gate, self.reason = "rewritten", "history"
                if not kept.strip():
                    self.withheld.append((sum(map(len, result)), part))
                    continue
                part = kept
            if urls(part) - self.sources: reason = "url"
            for match in CLAIM.finditer(part):
                reason = reason or self._claim(match, part)
            stripped = URL.sub("", part).replace("*", "")
            if not reason and not EXAMPLE.search(stripped):
                metric = _COMPACT.match(stripped)
                if metric and _report_metric(_metric_label(metric[1])):
                    amount = _amount(metric[2])
                    reason = self._field_problem(metric[1], "0" if amount in {"none", "zero"} else amount)
                summary = _SHORT_REPORT.match(stripped)
                if summary:
                    field = re.sub(r" (?:the|your) ", " ", summary[1], flags=re.I)
                    reason = self._field_problem(field, summary[2])
                cause = _CAUSE.search(stripped)
                if cause and stripped[cause.end():].strip(" .!").casefold() not in self.reported_reasons:
                    reason = "cause"
                if _photo_claim(stripped, self.photo_receipts):
                    reason = "write"
                if re.search(r"\b(?:the|your) video (?:shows|showed)\b", stripped, re.I):
                    if not self.ok.intersection({"sampled_frames", "video_review"}):
                        reason = "media"
                elif _MEDIA_REPORT.search(stripped) and not self._media_read():
                    reason = "media"
            if not reason and self.out_of_scope and not EXAMPLE.search(stripped):
                # Even a disclaimer can unnecessarily repeat a different client's figures.
                # Keep independent current measurements, including coincidentally equal values.
                if (numbers(stripped) & self.out_of_scope) - self.values and re.search(
                        r"\b(?:memberships?|subscriptions?|sales|sold|client|account|business)\b", stripped, re.I):
                    reason = "metric"
            if stripped.lstrip().startswith(("{", "[")):
                # The report verifier already checked both sides by key. A
                # container name is not a prose attribution for the whole row.
                stripped = re.sub(r'"(?:competitors?|rival)"\s*:\s*(?=[{\[])', "", stripped, flags=re.I)
            if not reason and not EXAMPLE.search(stripped) and not _BENCHMARK.search(stripped) and (
                    OBSERVED.search(stripped) or SOLD_COUNT.search(stripped) or
                    (self.public_values and measures(stripped) and (
                        _ACCOUNT_SUBJECT.search(stripped) or _PUBLIC_SUBJECT.match(stripped))) or
                    (_COMPETITOR.search(stripped) and measures(stripped)) or
                    re.search(r"\bI found \d+ (?:new )?(?:leads|sales|contacts|bookings)\b", stripped, re.I)):
                stripped = _ZERO.sub("0 ", stripped)
                stripped = re.sub(r"^\s*\d+[.)]\s+", "", stripped)
                for public, clause in _scoped_clauses(stripped, web_context=bool(self.public_values)):
                    if not public and ledger_mode() == "on": clause = _OF_PAIR.sub(lambda m, c=clause: "" if self.own_sum(m, c) else m[0], clause)
                    values = numbers(clause)
                    if not values: continue
                    known = self.public_values if public else self.values
                    measured = self.public_measured if public else self.measured
                    extra = values - known
                    if extra and (public or measures(clause) or not all(self.backs(n) for n in extra)):   # "so 13 people missed the call": their 35 less their 22
                        reason = "metric"
                        break
                    if measures(clause):
                        pairs = [(key, _amount(raw)) for key, raw in _pairs(clause)]
                        if values - {v for _, v in pairs} or any(
                                v not in measured.get(key, ()) for key, v in pairs):
                            reason = "metric"
                            break
            pair = "" if reason or ledger_mode() == "off" else self.credit_price(stripped) or self.wrong_pair(stripped)
            if pair:
                if ledger_mode() == "shadow":
                    from . import guard_events
                    guard_events.record("ledger", "pass", "would_repair_figure")
                else:
                    if self.gate != "blocked": self.gate, self.reason = "rewritten", "credits" if "credit" in stripped.lower() else "pair"
                    if pair not in "".join(result): result.append(pair + part[len(part.rstrip()):])
                    continue
            if not reason and self.misplaced(stripped): reason = "metric"
            if not reason and self.unproven(stripped):
                if ledger_mode() == "on": reason = "metric"
                elif ledger_mode() == "shadow":
                    from . import guard_events
                    guard_events.record("ledger", "pass", "would_block")
            row = example_numbers.metric_row(part)
            if part.strip() and not row: aimed = part.rstrip().endswith(":") and bool(example_numbers.AIM.search(part))
            if row and not reason and not aimed and ledger_mode() == "on" and not example_numbers.AIM.search(stripped) and self.swapped(row["label"], row["rest"]): reason = "metric"
            if reason == "metric" and row and ledger_mode() == "on" and (aimed or self.said_beside(row["label"], row["rest"])): reason = ""   # B8: a list of targets, or their own numbers read back
            if reason:
                if reason == "metric" and self.out_of_scope and "sale" in measures(stripped):
                    reason = "sales"
                self.gate, self.reason = "blocked", reason
                bad.append(reason); self.withheld.append((sum(map(len, result)), part))
                label = re.match(r"\s*(?:(?:[-*•>]|\d{1,3}[.)])\s+)?\**[A-Z][\w /&'-]{1,40}:\**\s", part)   # "Primary text: ..." keeps its place, with a gap to fill
                if self.copy_ask and reason == "metric" and NUMBER.search(stripped):   # a piece of copy keeps its sentence, with a gap for the figure
                    part = NUMBER.sub("[number]", part)
                    result.append(part); continue
                part = (label[0] + "[your own figures here]" if label and reason == "metric" and not measures(label[0]) else "") + ("\n" if part.endswith("\n") else "")
            result.append(part)
        if bad:
            kept = "".join(result)
            result = [self._refuse(bad, kept if streaming else _without(kept, given), streaming)]
        clean = member_surface.text(voice_net.clean(attribution.no_lessons_text("".join(result))))
        # A sourced news subject and verified links keep their spelling.
        # The product's own supplier names still pass through the self-reference rules.
        clean = provider_scrub.scrub(clean)
        if provider_scrub.SOURCED.get() and self.ok.intersection(WEB):
            clean = member_face.assistant_text(clean, public_subjects=self.subjects)
        else:
            clean = member_face.assistant_text(clean, identity=self.identity)
        if clean != text and self.gate == "pass":
            self.gate, self.reason = "rewritten", "surface"
        return clean

    def report(self):
        return dict(workspace_id=self.workspace, thread_id=self.thread_id, route=self.route, model=self.model,
                    course_hits=self.course, member_doc_hits=self.docs, coverage=self.coverage,
                    tools_called=self.calls, attachments_status=self.attachments, grounding_gate=self.gate,
                    reason=self.reason, latency_ms=round((time.monotonic()-self.start)*1000))

    def log(self):
        report = self.report()
        from . import guard_events
        guard_events.line("turn_grounding", report)   # stdout: the web server's own handler writes to stderr
        LOG.info("turn_grounding %s", json.dumps(report, separators=(",", ":")))


def model_used(model):
    ev = CURRENT.get()
    if ev and model:
        from . import ai_ledger
        ev.model = model if model in ai_ledger.pricing().get("models", {}) else "other"


READ_TOOLS = {"ads_analyse", "tt_perf", "gads_perf", "funnel_metrics", "crm_read",
              "ghl_pipeline", "booking_events", "review_work"}


def advice(text, *, disconnected=False):
    """An account is not a prerequisite for advice about supplied figures."""
    t = (text or "").casefold()
    if not disconnected and re.search(r"\b(?:pull|fetch|read|check|audit|analyse|analyze)\b.{0,50}\b(?:connected|live|account|dashboard)\b", t):
        return False
    creative = re.search(r"\b(?:diagnostics?|hooks?|angles?|scripts?|ideas?|tips?|advice|strategy|copywriting|ad copy|steps?|ways to|how to fix|what should i|talking points?|rebuttals?|objection[- ]handling)\b", t)
    figures = re.search(r"[£$€]\s*\d|\d\s*%|\b(?:ctr|cpa|roas|cpl|cpc|cpm)\s+(?:is |of )?\d|\d+\s+(?:leads|bookings|calls|deals)\b", t)
    metrics = re.search(r"\b(?:ctr|cpa|cpl|cpm|cpc|roas|conversion rate|ad performance)\b", t)
    return bool(creative or figures and (metrics or disconnected or re.search(r"\b(?:give|diagnose|fix|plan|why|help|improve|dropped|fell|went|copy|coach|calculate|what can|what do)\b", t)))


def bounded_advice(text):
    return advice(text) and bool(re.search(
        r"(?i)\b(?:\d+|two|three|four|five)[- ]+(?:(?:sharp|concrete|fresh|diagnostic|specific|line|ad|objection-handling)\s+){0,4}"
        r"(?:diagnostic steps?|rebuttals?|objection[- ]handling|script)\b", text))


def guard_reads(plan, text):
    if advice(text) and any(c.get("tool") in READ_TOOLS | {"tt_run", "gads_run"} for c in plan.get("calls") or []):
        return {"action": "tools", "say": "", "calls": [{"tool": "coach", "question": text}]}
    return plan


def lookup(text):
    """Classify explicit, single read requests only. Never infer a write."""
    if advice(text): return None
    t = (text or "").strip().lower().replace("’", "'")
    if len(t) > 400 or "[attached" in t or re.search(
            r"\b(?:write|create|draft|build|generate|add|edit|send|launch|schedule a|book a|pause|should|would|could i|improve|how (?:to|can i|do i))\b", t):
        return None
    if not re.search(r"\b(?:my|our|i|we|me)\b", t): return None
    if not re.search(r"\b(?:how|what|which|when|show|get|tell|check|fetch|pull|list|audit|analyse|analyze|review|read|report|give)\b", t): return None
    if re.search(r"\b(?:target|ideal|benchmark|reasonable|good|aim for|reduce|lower|increase)\b", t): return None
    if re.search(r"\b(?:ad spend|ad performance|campaign results|ad results|roas|cpl|cpm|ctr|cpc)\b", t):
        return "ads_analyse"
    if re.search(r"\b(?:ads?|campaigns?|roas|cpl|ad spend)\b", t) and re.search(
            r"\b(?:perform\w*|spen[dt]|roas|cpl|results?|stats?|numbers?|metrics|ad account|did (?:my|our) ads? do|are (?:my|our) ads? doing)\b", t):
        return "ads_analyse"
    if re.search(r"\b(?:my|our) (?:funnel |site |landing page )?conversion rate\b", t): return "funnel_metrics"
    if re.search(r"\b(?:funnel|landing page|website|site)\b.*\b(?:conver\w*|perform\w*|metrics|numbers|stats)\b", t): return "funnel_metrics"
    if re.search(r"\b(?:review|audit)\b.*\b(?:my|our) (?:landing page|website|sales page)\b", t): return "review_work"
    if re.search(r"\bcrm\b", t) and re.search(r"\b(?:contacts?|leads?|pipeline)\b", t): return "crm_read"
    if re.search(r"\b(?:what(?:'s| is) on|read|show|check|list)\b.*\b(?:my|our) calendar\b", t): return "booking_events"
    return None


def planner_result(plan, text):
    """The model can choose a tool, not declare its results."""
    if plan.get("action") == "tools" and plan.get("calls"):
        return {**plan, "say": ""}
    t = str(text or "").strip()
    if re.fullmatch(r"(?i)(?:hi|hey|hello|thank(?:s| you)|ok(?:ay)?|bye)[!. ]*", t):
        return {"action": "reply", "reply": "You're welcome." if t.lower().startswith("thank") else "How can I help?"}
    read = lookup(t)
    if read: call = {"tool": read}
    elif re.search(r"\b(?:look up|research|web search|search (?:for|the web)|competitors?|current (?:prices?|pricing|policies))\b", t, re.I):
        call = {"tool": "research", "query": t}
    elif plan.get("action") == "clarify" and re.fullmatch(
            r"(?i)(?:what|which|when|where|who|how many|can you (?:share|paste|provide)) [a-z '\-]{2,115}\?", str(plan.get("question") or "")):
        return {"action": "clarify", "question": plan["question"], "options": []}
    else:
        call = {"tool": "coach", "question": t}
    return {"action": "tools", "calls": [call]}


def t_crm_read(turn, sid, c, user):
    from . import auth, crm, crm_chat, provider_errors
    end = {"tool": "crm_read", "final": True}
    if not auth.allowed(user, "office"):
        turn.step(sid, label="Access needed", status="blocked")
        turn.say("Only a workspace owner or coach can read your CRM.")
        return end
    try:
        provider = crm.provider()
        if provider is None:
            turn.step(sid, label="Connect your CRM", status="blocked")
            crm_chat._not_connected(turn, "contacts")
            return end
        fn = crm_chat.t_pipeline if "pipeline" in turn.user_text.lower() else crm_chat.t_contacts
        fn(turn, provider, turn.user_text)
        turn.step(sid, label="Read your CRM", status="done")
    except Exception as exc:
        turn.step(sid, label="Couldn't read your CRM", status="blocked")
        turn.say(provider_errors.plain(exc, "your CRM") + " Check your CRM in Connections and try again.")
    return end


def t_funnel_metrics(turn, sid, c, user):
    from . import auth, bottleneck_scan, measured_funnel
    end = {"tool": "funnel_metrics", "final": True}
    if not auth.allowed(user, "office"):
        turn.step(sid, label="Access needed", status="blocked")
        turn.say("Ask your workspace owner to share the visitor and conversion counts for the same dates.")
        return end
    scan = bottleneck_scan.gather(user, message=turn.user_text)
    if not scan.get("measurement_sources") or not (scan.get("diagnosis") or {}).get("stages"):
        turn.step(sid, label="Missing conversion data", status="blocked")
        turn.say("I couldn't verify a conversion rate for this funnel. Share visits and completed sign-ups for the same date range.")
        return end
    report = measured_funnel.explain(scan)
    record("funnel_metrics", "ok", report)
    turn.step(sid, label="Checked measured funnel steps", status="done")
    turn.say(report)
    return {**end, "measured": True}
