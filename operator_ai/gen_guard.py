"""Addendum 1 to the t985u sweep (live generator failures, 7 Dec 2026): one deterministic guard for what a generator hands a member.

What went out live and must never go out again:
  - a VSL script with an invented backstory ("I charged dentists and ecommerce skincare brands for my help")       -> backstory()
  - other niches leaking in from proof or examples (dentists in a gym owner's script)                              -> foreign_niches()
  - an email review rewrite with a figure the source never had ("the same 5-10 new members trickle in")            -> new_numbers()
    and invented peers ("guys in your exact spot")                                                                 -> invented_peers()
  - "$3000", the price in 4 of 5 emails, body text above "Hi,", the same phrase in every email                     -> fmt_money(), email_*()
  - internal words in member copy ("built these from the package spine angles")                                    -> internal_terms()
  - talk about spend that does not exist ("that's where I put the bulk of the spend")                              -> spend_claims()

Every check is a pure function over text: no model call, no network. problems() names what is wrong in plain words (used to ask the
writer for one corrected draft); clean() is the backstop that makes the text safe whatever the writer did: an invented history becomes a
clearly marked [placeholder], anything else that is invented or internal is removed sentence by sentence.
`known` is everything the member really told us: this request, their saved profile and their saved facts."""
from __future__ import annotations
import re

STORY_SLOT = "[Your story: how you came to do this work, in your own words]"
PROOF_SLOT = "[Your proof: a real client result, with their permission]"
_SENT = re.compile(r"(?<=[.!?])\s+(?=[\"'“‘(\[]?[A-Z0-9£$€])")
_WORD = re.compile(r"[a-z0-9£$€']+")


def _sentences(line): return [s for s in _SENT.split(line) if s]
_LEAD = re.compile(r"^\s*(?:[-*>]\s+|\d+[.)]\s+)?(?:\*\*[^*\n]{1,40}:\*\*\s*)?")


def _all(text):
    """Every sentence of a draft, line by line (a heading is never glued to the line under it)."""
    out = []
    for line in str(text or "").replace("’", "'").split("\n"):
        if not line.strip() or line.lstrip().startswith(("#", "```")): continue
        out += [s.strip() for s in _sentences(_LEAD.sub("", line.replace("|", " "), count=1)) if s.strip()]
    return out
def _flat(v):
    if isinstance(v, dict): return " ".join(_flat(x) for x in v.values())
    if isinstance(v, (list, tuple, set, frozenset)): return " ".join(_flat(x) for x in v)
    return str(v) if isinstance(v, (str, int, float)) else ""


def known_text(*parts):
    """One lower-case blob of everything the member gave us (request, profile dict, memory lines...)."""
    return " ".join(_flat(p) for p in parts if p).replace("’", "'").lower()


def _told(sentence, known, run=4):
    """The member said this themselves: a run of 4+ of the sentence's words is in their own text."""
    if not known: return False
    w = _WORD.findall(sentence.lower().replace("’", "'")); m = " " + " ".join(_WORD.findall(known)) + " "
    return len(w) >= run and any(" " + " ".join(w[i:i + run]) + " " in m for i in range(len(w) - run + 1))


def _map_sentences(text, fn):
    """fn(sentence) -> replacement sentence, or None to drop it. Headings, tables' structure, code fences and blank lines are kept.
    A bullet or 'Label:' lead-in stays on the line. A line whose sentences all go is dropped."""
    if not text or not isinstance(text, str): return text
    out, fence = [], False
    for line in text.split("\n"):
        if line.strip().startswith("```"): fence = not fence; out.append(line); continue
        if fence or not line.strip() or line.lstrip().startswith("#"): out.append(line); continue
        lead = re.match(r"^\s*(?:[-*>]\s+|\d+[.)]\s+)?(?:\*\*[^*\n]{1,40}:\*\*\s*)?", line).group(0)
        body = line[len(lead):]
        if line.lstrip().startswith("|"):
            cells = line.split("|")
            out.append("|".join(c if not c.strip() else (" " + (" ".join(x for x in (fn(s) for s in _sentences(c.strip())) if x) or "") + " ") for c in cells)); continue
        keep = [x for x in (fn(s) for s in _sentences(body)) if x]
        if not keep:
            if lead.strip() and re.search(r":\*\*\s*$", lead): out.append(lead.rstrip())   # 'Label:' with nothing true left under it
            continue
        out.append(lead + " ".join(keep))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out))


# ------------------------------------------------------------------------------------------------ invented backstory
_YEARS = r"(?:\d+|a|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|thirty|several|many|a few|a couple of)\+?"
HISTORY = re.compile(
    r"\b(?:I|we)(?:'ve| have|'d| had)?\s+(?:also\s+|already\s+|personally\s+|previously\s+|once\s+)?"
    r"(?:charged|worked with(?!\s+you\b)|worked for|worked in|worked as|helped|coached|consulted|trained|mentored|advised|served|audited|managed (?!to\b)|"
    r"built (?:and sold|up|funnels|campaigns|ads|websites|businesses|a business|an agency|my agency|my business)|ran(?!\s+(?:a\s+|the\s+|some\s+)?(?:survey|surveys|test|tests|numbers|poll|polls)\b)|scaled(?!\s+back\b)|grew|sold(?!\s+out\b)|"
    r"started (?:out|my career|in|as|this|my|with)|began (?:my career|in|as)|founded|"
    # PR2 review: 'launched' is a history only when it founded something ('launched my agency in 2019'); ads, a campaign or a page
    # launched for the member ('We've launched three ads for you') is this week's work, not a backstory
    r"launched(?=\s+(?:(?:my|our)\s+(?:own\s+)?(?:business|agency|company|brand|startup|practice|consultancy|coaching)|(?:a|an|my|our|the)\s+(?:new\s+)?(?:business|agency|company|brand|startup|consultancy)\b)|\s+(?:out\s+)?(?:in|back in)\s+(?:19|20)\d\d\b)|"
    r"left my|quit my|"
    r"spent (?:the (?:last|past) |over |more than |nearly |almost )?" + _YEARS + r" (?:years?|months?|decades?)|"
    r"been (?:doing|running|coaching|helping|in (?:this|the) (?:business|industry|game|space)|working)|"
    r"used to (?:work|run|be|charge|sell|coach|own|manage))\b"
    r"|\bmy (?:clients?|customers?|students?|past clients?|first clients?|background|career|experience|track record) "
    r"(?:have|has|had|went|got|get|include[sd]?|range[sd]?|are|were|was|is|pay|paid|come|came)\b"
    r"|\b(?:after|over|for|with) (?:the (?:last|past) |over |more than |nearly |almost )?" + _YEARS + r" (?:years?|decades?)(?: of| in| as| working| running| coaching| helping|,)"
    r"|\bin my (?:\d+ |" + _YEARS + r" )?(?:years?|time|career|experience) (?:of|in|as|working|running|coaching|helping)\b"
    r"|\b(?:I|we)(?:'m| am|'re| are) (?:a|an|the) (?:former|ex-|certified|qualified|licensed|award[- ]winning|best[- ]selling)\b"
    r"|\b(?:I|we) (?:was|were) (?:a|an|the) [a-z-]+(?: [a-z-]+)? (?:for|at|in|before|until|when)\b", re.I)
_ADVICE = re.compile(r"\b(?:avoid|never|don't|do not|instead of|e\.g\.|for example|such as)\b|\blines? like\b|\[(?:your|proof)\b", re.I)
_OFFER_HELP = re.compile(   # PR2 review: a promise of help to come ('I'll show you how we helped gyms like yours') is an offer, not a claimed history
    r"\b(?:I|we)(?:'ll| will|'m going to| am going to| are going to|'re going to| can| could)\s+(?:\w+\s+){0,3}?(?:show|walk|explain|tell|share)\b", re.I)


def backstory(text, known=""):
    """Sentences that give the member a professional history (clients, niches, years, past jobs, results) they never told us."""
    out = []
    for s in _all(text):
        m = HISTORY.search(s)
        if m and not _told(s, known) and not _ADVICE.search(s[:m.start()]) and not _OFFER_HELP.search(s[:m.start()]): out.append(s.strip())
    return out


# ------------------------------------------------------------------------------------------------ other niches
# Families: when the member's own text names anything in a family, the whole family is theirs.
NICHES = {
    "dental": r"dentists?|dental|orthodont\w+|hygienists?",
    "health": r"chiropract\w+|physio\w*|osteopath\w*|podiatr\w+|optician\w*|optometr\w+|pharmac\w+|veterinar\w+|vet (?:practices?|clinics?)|doctors?|surgeons?|clinics?|med[- ]?spas?|medspas?|aesthetics? clinics?",
    "therapy": r"therapists?|counsellors?|counselors?|psycholog\w+|hypnotherap\w+",
    "fitness": r"gyms?|gym owners?|personal trainers?|fitness|crossfit|yoga|pilates|nutritionists?|dietiti?ans?",
    "beauty": r"skincare|skin[- ]care|beauty (?:salons?|brands?|businesses|therapists?|clinics?)|salons?|barbers?|hairdress\w+|nail (?:bars?|techs?)|"
              r"lash (?:techs?|artists?|extensions?)|cosmetics?|make-?up artists?",
    "ecommerce": r"e-?commerce|ecom\b|shopify|dropshipp\w+|amazon sellers?|online stores?|dtc brands?|d2c brands?",
    "trades": r"plumbers?|plumbing|electricians?|roofers?|roofing|hvac|house ?builders?|building contractors?|landscap(?:ers?|ing)|carpenters?|joiners?|decorators?|"
              r"cleaning compan\w+|cleaners?|pest control|locksmiths?|tradespeople|tradesmen",
    "property": r"realtors?|real[- ]estate|estate agents?|letting agents?|mortgage brokers?|property (?:investors?|developers?|managers?)|landlords?",
    "legal_finance": r"lawyers?|attorneys?|solicitors?|law firms?|accountants?|bookkeepers?|financial advis\w+|insurance (?:agents?|brokers?)",
    "food": r"restaurants?|caf[eé]s?|coffee shops?|bakers?|bakery|caterers?|food trucks?|takeaways?",
    "software": r"saas|software compan\w+|app developers?|tech start-?ups?|start-?up founders?",
    "auto": r"car dealerships?|car dealers?|(?:car|auto) mechanics?|car detailers?",
    "creative": r"photographers?|videographers?|wedding planners?|florists?|interior designers?|architects?|graphic designers?",
    "education": r"tutors?|course creators?|driving instructors?|music teachers?|language schools?",
    "pets": r"dog trainers?|dog groomers?|groomers?|dog walkers?|kennels?|catter(?:y|ies)",
    "recruitment": r"recruiters?|recruitment agenc\w+|staffing agenc\w+",
    "solar": r"solar (?:installers?|compan\w+|panels?)",
    "agency": r"marketing agenc\w+|agency owners?|smma|web designers?|seo agenc\w+|freelancers?",
}
_NICHE_RX = {k: re.compile(r"(?<![\w-])(?:" + v + r")(?![\w-])", re.I) for k, v in NICHES.items()}


_CMP_BEFORE = re.compile(r"\b(?:not|isn'?t|aren'?t|never|unlike|no)\s+(?:a\s+|an\s+|the\s+|your\s+|some\s+)?$", re.I)
_AUTHORITY = re.compile(r"^\s*(?:recommend|say|agree|suggest|advise|love|trust)\b", re.I)
_CMP_LIKE = re.compile(r"\b(?:like|as)\s+(?:a\s+|an\s+|the\s+|some\s+)?$", re.I)

def _mention_only(s, m):
    """PR2 review: an industry named only as a comparison ('your gym is not a clinic', 'stop running your gym like a software company',
    'doctors recommend ...') is not another niche the copy is written for."""
    before = s[:m.start()]
    return bool(_CMP_BEFORE.search(before) or _CMP_LIKE.search(before) or _AUTHORITY.search(s[m.end():]))


def _foreign_all(s, known):
    out = []
    for fam, rx in _NICHE_RX.items():
        if rx.search(known or ""): continue
        for m in rx.finditer(s):
            if not _mention_only(s, m): out.append((fam, m.group(0))); break
    return out


def _foreign_in(s, known):
    hits = _foreign_all(s, known)
    return hits[0] if hits else None


def foreign_niches(text, known=""):
    """[(family, word, sentence)] for every industry named in the text that the member never named (nor anything in its family)."""
    out = []
    for s in _all(text):
        for fam, w in _foreign_all(s, known): out.append((fam, w, s.strip()))
    return out


# ------------------------------------------------------------------------------------------------ numbers the source never had
_NW = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15,
       "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90, "hundred": 100, "thousand": 1000, "dozen": 12}
_DIGITS = re.compile(r"(?<![\w#/])(\d[\d,]*(?:\.\d+)?)(\s?k\b)?", re.I)
_NUMWORD = re.compile(r"\b(" + "|".join(_NW) + r")s?\b(?=(?:\s+(?:to|or|-)\s+\w+)?\s+(?:new\s+|more\s+|extra\s+|paying\s+)?[a-z]+)", re.I)
_LIST_NO = re.compile(r"(?m)^\s*\d+[.)]\s|\b(?:email|step|option|version|variant|line|ad|subject|day)\s+#?\d+\b|\b\d+(?:st|nd|rd|th)\b", re.I)


def _nums(text, words=True):
    t = _LIST_NO.sub(" ", str(text or ""))
    out = set()
    for m in _DIGITS.finditer(t):
        v = m.group(1).replace(",", "").rstrip(".")
        try: f = float(v) * (1000 if m.group(2) else 1)
        except ValueError: continue
        out.add(f"{f:g}")
    if words:
        for m in _NUMWORD.finditer(t): out.add(f"{float(_NW[m.group(1).lower()]):g}")
    return out


def new_numbers(text, source):
    """Numbers (digits, or number words in front of a noun) in the text that are nowhere in the source."""
    have = _nums(source, words=False) | {f"{float(v):g}" for w, v in _NW.items() if re.search(r"\b" + w + r"s?\b", str(source or ""), re.I)}
    return sorted(_nums(text) - have, key=float)


def drop_new_numbers(text, source):
    """Drop each sentence that carries a number the source never had (a rewrite may not add figures)."""
    if not text or not new_numbers(text, source): return text
    return _map_sentences(text, lambda s: None if new_numbers(s, source) else s)


# ------------------------------------------------------------------------------------------------ invented peers / "guys"
PEERS = re.compile(r"\b(?:guys|people|folks|owners|clients|coaches|founders|others|someone|everyone|anyone|those)\s+(?:just\s+|exactly\s+)?"
                   r"(?:in|at)\s+(?:your|the)\s+(?:exact\s+|same\s+|very\s+)*(?:spot|shoes|position|situation|place|boat|stage)\b"
                   r"|\b(?:in|at) your exact (?:spot|position|situation|stage)\b"
                   r"|\b(?:most|many|all|some) of (?:my|our) (?:clients|customers|members|students)\b|\beveryone (?:I|we) work with\b"
                   r"|\b(?:other|most) (?:\w+ ){0,2}(?:owners|coaches|clients|founders) (?:I|we) (?:know|work with|speak to|talk to)\b", re.I)
_GUYS = re.compile(r"\b(you )?guys\b", re.I)


def invented_peers(text, source=""):
    return [s for s in _all(text) if PEERS.search(s) and not _told(s, known_text(source))]


def drop_invented_peers(text, source=""):
    """A rewrite never brings in other people 'in your exact spot' the source didn't mention, and never says 'guys' unless the source did."""
    if not text or not isinstance(text, str): return text
    k = known_text(source)
    t = _map_sentences(text, lambda s: None if (PEERS.search(s) and not _told(s, k)) else s) if PEERS.search(text) else text
    if _GUYS.search(t) and not _GUYS.search(str(source or "")):
        t = _GUYS.sub(lambda m: m.group(1).strip() if m.group(1) else ("People" if m.group(0)[:1].isupper() else "people"), t)
    return t


# ------------------------------------------------------------------------------------------------ internal words
INTERNAL = re.compile(
    r"\b(?:package|campaign|webinar|ad|agreed)\s+spine\b|\bspine(?:'s)?\s+angles?\b|\b(?:from|off|on|in|per|to) the spine\b|\bthe spine (?:above|below|says|gave|sets|i|we)\b"
    r"|\bMEMBER MEMORY\b|\bTHEIR BUSINESS\b|\bPLAYBOOK EXCERPTS?\b|\bREAL DATA TO USE\b|\bSOURCES block\b|\bthe (?:system )?prompt\b|\bJSON\b"
    r"|\b(?:image_prompt|creative_brief|primary_text|on_screen|ad_package|next_steps|best_practice|ctx_line|_qa)\b"
    r"|\brules draft\b|\btemplate fallback\b|\bcopy gate\b|\bas (?:instructed|requested in the brief)\b|\bper (?:the|my|your) instructions\b"
    r"|\b(?:the|this|my) (?:brief|spec) (?:says|said|asks|asked|gave|gives|told)\b", re.I)


def internal_terms(text):
    return sorted({m.group(0) for m in INTERNAL.finditer(str(text or ""))})


# ------------------------------------------------------------------------------------------------ spend that does not exist
SPEND = re.compile(
    r"\b(?:I|we)(?:'ve| have|'m| am|'re| are|'d| had)?\s+(?:already\s+|just\s+|also\s+)?(?:put(?!\s+together\b)|putting(?!\s+together\b)|spent|spending|allocated|allocating|weighted|weighting|"
    r"pushed|pushing|moved|moving|shifted|shifting|scaled(?!\s+back\b)|scaling(?!\s+back\b)|doubled|cut|paused|killed|turned (?:on|off))\b[^.!?\n]{0,70}"
    r"\b(?:spend|ad spend|budgets?(?!\s+(?:ideas?|plans?|planning|templates?|spreadsheets?|tips?))|ad sets?|campaigns?|ads?|money)\b"
    r"|\bthat(?:'s| is) where (?:I|we|the|most of the|the bulk of the|the rest of the)\b[^.!?\n]{0,40}\b(?:spend|budget|money)\b"
    r"|\b(?:the )?(?:bulk|most|majority|rest|half) of (?:the|your|our|my) (?:spend|budget) (?:is|went|goes|sits|has gone|is going)\b"
    r"|\b(?:is|are|was|were) (?:already |currently |now )?(?:getting|pulling|converting at|performing|winning|outperforming|running at)\b[^.!?\n]{0,50}"
    r"\b(?:cpl|cpa|cpm|ctr|roas|clicks?|leads?|cost per (?:lead|click|result)|in the account|so far)\b"
    r"|\bbased on (?:the|your|last week's|this week's) (?:results|numbers|data|performance|spend) (?:so far|in the account|from the account)\b", re.I)


def spend_claims(text):
    """Sentences that talk about ad spend, a running campaign or its results as if one existed."""
    return [s for s in _all(text) if SPEND.search(s)]


# ------------------------------------------------------------------------------------------------ a dropped word mid-sentence
# "your $3,000 offer that adds for gym owners stuck below 40 per month": a verb that needs an object, followed straight by a preposition.
_GAP = re.compile(r"\b(?:that|which|to|and|it|this|we|i|you|they) (?:adds?|brings?|gives?|delivers?|books?|fills?|lands?|generates?|wins?|creates?|"
                  r"builds?|sends?|makes?|puts?)\s+(?:for|to|of|by|from|than|at|per|across)\s+(?!you\b|it\b|them\b|me\b|us\b)", re.I)
_GAP_OK = re.compile(r"\b(?:gets? to|takes? to|helps? to|turns? to|adds? to|sends? to|gives? to|brings? to|makes? for|shows? up|builds? to|lands? at|books? at|"
                     r"gets? by|takes? from|turns? from|builds? from|wins? at|takes? (?:at|per))\b", re.I)


def broken_sentences(text):
    """Sentences with a word plainly missing (the shapes copy_gate.broken_line knows, plus a verb with no object)."""
    out = []
    for s in _all(text):
        g = _GAP.search(s)
        if g and not _GAP_OK.search(g.group(0)): out.append(s)
    return out


# ------------------------------------------------------------------------------------------------ money
_BARE_MONEY = re.compile(r"((?:US|A|C|NZ)?[£$€]\s?)(\d{4,})(?!\d|,\d)(\.\d{1,2})?(?!\s?k\b)")


def fmt_money(text):
    """'$3000' -> '$3,000' (and '£12500.50' -> '£12,500.50'). Amounts already written with commas, and '3k', are left alone."""
    if not text or not isinstance(text, str): return text
    return _BARE_MONEY.sub(lambda m: f"{m.group(1)}{int(m.group(2)):,}{m.group(3) or ''}", text)


def _money(text):
    out = set()
    for m in re.finditer(r"[£$€]\s?(\d[\d,]*(?:\.\d+)?)(\s?k\b)?", str(text or ""), re.I):
        try: out.add(f"{float(m.group(1).replace(',', '')) * (1000 if m.group(2) else 1):g}")
        except ValueError: pass
    return out


# ------------------------------------------------------------------------------------------------ email sequences
_EMAIL_HEAD = re.compile(r"(?mi)^#{1,4}\s*(?:email|e-mail|message)\s*#?\s*\d+\b.*$")
_META = re.compile(r"^\s*(?:[-*]\s+)?\*{0,2}(?:subject(?: line)?|preview(?: text)?|pre-?header|send(?: day| time| on)?|day|timing|when|goal|purpose|cta|call to action|p\.?s\.?)\b\*{0,2}\s*[:\-]", re.I)
_GREET = re.compile(r"^\s*(?:hi|hey|hello|dear|morning|good (?:morning|afternoon|evening))\b[^.!?\n]{0,40}[,!:]?\s*$", re.I)
_STOP = set("a an and or but the of for to in on at by with from your you their them they our we us i my me it its is are was were be been being this that these those "
            "have has had do does did not no so if then than as up out about into over just very more most can will would should could what when how who why all any "
            "here there one get gets got make makes need needs want wants".split())


def email_split(md):
    """-> (preamble, [(heading, body)]) for a sequence written as '## Email 1 ...' sections; ([whole], []) when it isn't one."""
    hs = list(_EMAIL_HEAD.finditer(md or ""))
    if len(hs) < 2: return md or "", []
    parts = [(h.group(0), (md[h.end():hs[i + 1].start()] if i + 1 < len(hs) else md[h.end():])) for i, h in enumerate(hs)]
    return md[:hs[0].start()], parts


def _join(pre, parts): return pre + "".join(h + b for h, b in parts)


def email_structure_problems(md):
    """Emails where body text sits above the greeting."""
    out = []
    for h, b in email_split(md)[1]:
        seen_body = False
        for ln in b.split("\n"):
            if not ln.strip() or _META.match(ln) or re.fullmatch(r"\s*[-*_]{3,}\s*", ln): continue
            if _GREET.match(ln):
                if seen_body: out.append(re.sub(r"^#+\s*", "", h).strip())
                break
            seen_body = True
    return out


def email_fix_structure(md):
    """The greeting is the first line of each email's body: subject / preview lines, then 'Hi ...,', then the body."""
    pre, parts = email_split(md)
    if not parts: return md
    fixed = []
    for h, b in parts:
        lines = b.split("\n"); gi = None; first_body = None
        for i, ln in enumerate(lines):
            if not ln.strip() or _META.match(ln) or re.fullmatch(r"\s*[-*_]{3,}\s*", ln): continue
            if _GREET.match(ln): gi = i; break
            if first_body is None: first_body = i
        if gi is not None and first_body is not None:
            g = lines.pop(gi)
            while gi < len(lines) and gi > 0 and not lines[gi].strip() and not lines[gi - 1].strip(): lines.pop(gi)   # no double blank where it was
            lines[first_body:first_body] = [g, ""]
        fixed.append((h, "\n".join(lines)))
    return _join(pre, fixed)


def email_price_count(md, price=""):
    """How many emails name the price (the given price, or any amount of money when no price is given)."""
    want = _money(fmt_money(str(price or "")))
    return sum(1 for _h, b in email_split(md)[1] if (_money(b) & want if want else _money(b)))


def email_cap_price(md, price="", cap=2):
    """The price is named in at most `cap` emails: the last ones that name it (the offer and the close). In the earlier emails the
    sentence that names it is removed."""
    pre, parts = email_split(md)
    if not parts: return md
    want = _money(fmt_money(str(price or "")))
    hit = lambda t: bool(_money(t) & want) if want else bool(_money(t))
    idx = [i for i, (_h, b) in enumerate(parts) if hit(b)]
    if len(idx) <= cap: return md
    def has_body(b):
        return any(ln.strip() and not _META.match(ln) and not _GREET.match(ln) and not re.fullmatch(r"\s*[-*_]{3,}\s*", ln) for ln in b.split("\n"))
    for i in idx[:-cap]:
        h, b = parts[i]
        kept = []
        for ln in b.split("\n"):
            if not hit(ln): kept.append(ln); continue
            lead = re.match(r"^\s*(?:[-*>]\s+|\d+[.)]\s+)?(?:\*\*[^*\n]{1,40}:\*\*\s*)?", ln).group(0)
            rest = " ".join(s for s in _sentences(ln[len(lead):]) if not hit(s))
            if rest.strip(): kept.append(lead + rest)
            elif _META.match(ln):   # v5 P0-8: "Stuck at £10k with X?" lost only the amount and shipped as "Stuck at with X?"
                from . import clean_text as _ct
                m = re.match(r"\s*(?:[-*]\s+)?\**[A-Za-z ]{3,20}:\**\s*", ln); lab = m.group(0) if m else ""
                left = _ct.without_amount(ln[len(lab):])
                kept.append((lab + left) if left else _neutral_price(ln, want))
        nb = re.sub(r"\n{3,}", "\n\n", "\n".join(kept))
        if has_body(b) and not has_body(nb):
            # PR2 review: never ship an email that is only a greeting, and still keep the cap: if taking the price sentence out would empty
            # the email, only the price itself is taken out of it ('Only $3,000 for the whole thing.' -> 'Only for the whole thing.' is
            # tidied to 'Only the whole thing.'? no: to 'Only.'). If even that leaves nothing, the email keeps its words.
            # PR2 review: never ship an email that is only a greeting, and still keep the cap: if taking the price sentence out would empty
            # the email, only the price itself becomes plain words ('Only $3,000 for the whole thing.' -> 'Only this price for the whole thing.').
            nb2 = "\n".join(_neutral_price(ln, want) if hit(ln) else ln for ln in b.split("\n"))
            nb = nb2 if not hit(nb2) else b
        parts[i] = (h, nb)
    return _join(pre, parts)


_PRICE_RX = re.compile(r"(?:(?:US|A|C|NZ)?[£$€]\s?\d[\d,]*(?:\.\d+)?(?:\s?k\b)?|\b\d[\d,]*(?:\.\d+)?\s?(?:dollars|pounds|euros|USD|GBP|EUR)\b)", re.I)


def _neutral_price(text, want):
    """Replace the price (the given amount, or any amount) with plain words, keeping the sentence grammatical:
    'Only $3,000 for the whole thing.' -> 'Only this price for the whole thing.'; 'The price is $3,000 today.' -> 'The price is the same
    today.'; 'It is $3,000.' -> 'It is this price.'"""
    def rep(m):
        if want and not (_money(m.group(0)) & want): return m.group(0)
        before = text[:m.start()]
        return "the same" if re.search(r"\b(?:price|cost|investment|fee)\s+(?:is|was|of|:)?\s*$", before, re.I) else "this price"
    return _PRICE_RX.sub(rep, text)


def _email_has_body(b):
    return any(ln.strip() and not _META.match(ln) and not _GREET.match(ln) and not re.fullmatch(r"\s*[-*_]{3,}\s*", ln) for ln in b.split("\n"))


def email_drop_repeats(md, known=""):
    """PR2 review (item 4): a phrase that turns up in most emails is removed, not only flagged. The first email that uses it keeps it; in
    the later emails it goes, with its clause ('You want a predictable result.') when the phrase is the clause's content. A sentence that
    would be left as a fragment, or an email that would be left with only a greeting, stays as it was."""
    pre, parts = email_split(md)
    if len(parts) < 3: return md
    reps = email_repeats(md, known=known)
    if not reps: return md
    for ph in reps:
        words = ph.split()
        rx = re.compile(r"\b" + r"[\s,]+".join(re.escape(w) for w in words) + r"\b", re.I)
        seen = False
        for i, (h, b) in enumerate(parts):
            if not rx.search(b): continue
            if not seen: seen = True; continue
            out = []
            for ln in b.split("\n"):
                if not rx.search(ln) or _META.match(ln):
                    if _META.match(ln) and rx.search(ln): ln = rx.sub("", ln).rstrip(" :-,")
                    out.append(ln); continue
                lead = re.match(r"^\s*(?:[-*>]\s+|\d+[.)]\s+)?(?:\*\*[^*\n]{1,40}:\*\*\s*)?", ln).group(0)
                kept = []
                for sent in _sentences(ln[len(lead):]):
                    if not rx.search(sent): kept.append(sent); continue
                    clauses = re.split(r"(?<=[,;:])\s+", sent)
                    rest = [c for c in clauses if not rx.search(c)]
                    if len(clauses) > 1 and rest:
                        ns = " ".join(rest).strip()
                        ns = re.sub(r"[,;:]\s*([.!?])$", r"\1", ns)
                        if ns[-1:] not in ".!?" and sent[-1:] in ".!?": ns += sent[-1]
                        if len(_WORD.findall(rx.sub("", ns))) >= 2 or len(clauses) == len(rest): kept.append(ns)
                        continue
                    ns = rx.sub("", sent)
                    ns = re.sub(r"\s+([,.!?;:])", r"\1", ns).strip()
                    if len([w for w in _WORD.findall(ns) if w not in _STOP]) >= 2: kept.append(ns)
                if kept: out.append(lead + " ".join(kept))
            nb = re.sub(r"\n{3,}", "\n\n", "\n".join(out))
            if _email_has_body(b) and not _email_has_body(nb): nb = b
            parts[i] = (h, nb)
    return _join(pre, parts)




def email_repeats(md, min_share=0.6, n=3, known=""):
    """Content phrases (3 words, or 2 content words) that turn up in most of the emails: the sequence reads as the same email again."""
    parts = email_split(md)[1]
    if len(parts) < 3: return []
    need = max(3, int(len(parts) * min_share + 0.999)); count = {}
    for _h, b in parts:
        grams = set()
        for s in _all("\n".join(ln for ln in b.split("\n") if not _META.match(ln) and not _GREET.match(ln))):
            w = [x for x in _WORD.findall(re.sub(r"\[[^\]]*\]|\{[^}]*\}", " ", s.lower())) if not re.search(r"[\d£$€]", x)]
            for k in (n, 2):
                for i in range(len(w) - k + 1):
                    g = w[i:i + k]
                    if sum(1 for x in g if x not in _STOP and len(x) > 2) >= 2 and g[0] not in _STOP and g[-1] not in _STOP: grams.add(" ".join(g))
        for g in grams: count[g] = count.get(g, 0) + 1
    own = " " + " ".join(_WORD.findall(str(known or "").lower())) + " "   # their offer and audience are meant to come up every time
    hot = sorted((g for g, c in count.items() if c >= need and " " + g + " " not in own), key=lambda g: (-len(g.split()), g))
    out = []
    for g in hot:   # the longest phrase stands for the shorter ones inside it
        if not any(g in o for o in out): out.append(g)
    return out[:6]


# ------------------------------------------------------------------------------------------------ the one check and the one backstop
def problems(text, known="", kind="", price="", campaign=False):
    """Plain-word problems with a generated draft (empty when it is clean)."""
    out = []
    bs = backstory(text, known)
    if bs: out.append("It invents the member's history, clients or results (" + "; ".join(f"'{s[:90]}'" for s in bs[:3]) + "). Use only the facts given; where one is missing write a [placeholder].")
    fn = foreign_niches(text, known)
    if fn: out.append("It names industries the member never mentioned (" + ", ".join(sorted({w.lower() for _f, w, _s in fn}))[:160] + "). Write only about their own audience.")
    it = internal_terms(text)
    if it: out.append("It uses internal working terms (" + ", ".join(it)[:160] + "). Never mention how the copy was put together.")
    if not campaign:
        sc = spend_claims(text)
        if sc: out.append("It talks about ad spend or results that do not exist (" + "; ".join(f"'{s[:90]}'" for s in sc[:2]) + "). No campaign has run.")
    br = broken_sentences(text)
    if br: out.append("A sentence has a word missing (" + "; ".join(f"'{s[:90]}'" for s in br[:2]) + ").")
    if fmt_money(text) != text: out.append("Write amounts of money with thousands separators ($3,000, never $3000).")
    if kind == "email":
        n = email_price_count(text, price)
        if n > 2: out.append(f"The price is named in {n} emails. Name it in at most two (the offer email and the last one).")
        es = email_structure_problems(text)
        if es: out.append("Body text sits above the greeting in " + ", ".join(es[:5]) + ". Each email is: subject, preview, the greeting line, then the body.")
        rp = email_repeats(text, known=known)
        if rp: out.append("The same wording is in most of the emails (" + "; ".join(f"'{p}'" for p in rp[:4]) + "). Say it differently each time.")
    return out


def clean(text, known="", kind="", price="", campaign=False):
    """The backstop: whatever the writer did, what goes to the member has no invented history (a marked placeholder instead), no other
    industry, no internal term, no spend that never happened, properly written money and, for a sequence, a correct email layout with
    the price in at most two emails."""
    if not text or not isinstance(text, str): return text
    t = text
    state = {"slot": False}
    def fix(s):
        s2 = s.replace("’", "'")
        m = HISTORY.search(s2)
        if m and not _told(s2, known) and not _ADVICE.search(s2[:m.start()]) and not _OFFER_HELP.search(s2[:m.start()]):
            if state["slot"]: return None
            state["slot"] = True; return STORY_SLOT
        if STORY_SLOT in s: state["slot"] = True; return s
        if INTERNAL.search(s): return None
        if not campaign and SPEND.search(s2): return None
        if _foreign_in(s, known or ""): return None
        g = _GAP.search(s)
        if g and not _GAP_OK.search(g.group(0)): return None
        return s
    if (HISTORY.search(t.replace("’", "'")) or INTERNAL.search(t) or SPEND.search(t.replace("’", "'")) or _GAP.search(t)
            or any(_foreign_in(x, known or "") for x in _all(t))):
        out = []
        for para in t.split("\n\n"):   # one story placeholder per paragraph, not one per sentence
            state["slot"] = False; out.append(_map_sentences(para, fix))
        t = "\n\n".join(p for p in out if p is not None)
    t = fmt_money(t)
    from . import provider_scrub as _ps   # Junior's standing rule: no model / provider names, no lesson citations in member copy
    try:   # the member's own brief counts as their own words: a provider or author they named themselves stays
        from . import member_data_guard as _mdg
        spans = tuple(_mdg.current() or ()) + ((known,) if known else ())
    except Exception: spans = (known,) if known else None
    t = _ps.scrub(t, spans)
    if kind == "email": t = email_drop_repeats(email_cap_price(email_fix_structure(t), price), known)
    return re.sub(r"\n{3,}", "\n\n", t).strip()


# ------------------------------------------------------------------------------------------------ notes around a package (summary, next steps)
def clean_notes(v, campaign=False):
    """What sits around generated copy (a package summary, best practice, next steps, a test plan): no internal working term, no talk of
    spend or results that never happened, no sentence with a word missing, money written properly. Strings, and lists/dicts of them."""
    if isinstance(v, list): return [x for x in (clean_notes(x, campaign) for x in v) if x not in ("", None)]
    if isinstance(v, dict): return {k: clean_notes(x, campaign) for k, x in v.items()}
    if not isinstance(v, str) or not v.strip(): return v
    def fix(s):
        s2 = s.replace("’", "'")
        if INTERNAL.search(s) or (not campaign and SPEND.search(s2)): return None
        g = _GAP.search(s)
        return None if (g and not _GAP_OK.search(g.group(0))) else s
    t = _map_sentences(v, fix) if (INTERNAL.search(v) or SPEND.search(v.replace("’", "'")) or _GAP.search(v)) else v
    return fmt_money(t).strip()


AD_BODY = ("primary_text", "description", "caption", "vo")
AD_LINE = ("hook", "headline", "on_screen", "on_screen_text")


def ad_text_problems(ad):
    """Problems in one ad's own words that the copy gate's hook/headline check does not see: a sentence with a word missing anywhere in
    the ad, an internal working term, spend that never happened, money written without separators."""
    ad = ad if isinstance(ad, dict) else {}
    out = []
    for k in AD_LINE + AD_BODY:
        t = str(ad.get(k) or "")
        if not t.strip(): continue
        name = k.replace("_", " ")
        for s in broken_sentences(t)[:1]: out.append(f"The {name} has a word missing: '{s[:90]}'")
        it = internal_terms(t)
        if it: out.append(f"The {name} uses internal working terms ({', '.join(it)[:80]})")
        for s in spend_claims(t)[:1]: out.append(f"The {name} talks about ad spend or results that do not exist: '{s[:90]}'")
        if fmt_money(t) != t: out.append(f"The {name} writes money without separators (write $3,000)")
    return out


def clean_ad(ad):
    """One finished ad with its body fields made safe (clean_notes) and money formatted everywhere. A one-line field (hook, headline) is
    never cut to nothing: it keeps its words and the problem stays listed by the copy gate."""
    if not isinstance(ad, dict): return ad
    out = dict(ad)
    for k in AD_BODY:
        if isinstance(out.get(k), str) and out[k].strip(): out[k] = clean_notes(out[k]) or out[k]
    for k in AD_LINE:
        if isinstance(out.get(k), str): out[k] = fmt_money(out[k])
    return out
