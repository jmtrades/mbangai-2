"""MASTER_FINAL A16: reviewer output only flags what is IN the submitted text, carries no verbal tics or [placeholders], and its rewrites
go through the same claim/story/hygiene pass as every other member output (output_guard). No model call."""
import re

TIC = re.compile(r"(?:(?<=[.!?:])|^)[ \t]*\b(?:Right|Make sense|You know|See|Got it|Okay|OK)\?(?=\s|$)[ \t]*", re.M)
# an accusation that the draft USES a tactic (advice to add a real deadline is not an accusation)
_ACCUSE = {
    "scarcity": re.compile(r"\b(?:false|fake|manufactured|artificial|pressure|invented)\s+(?:scarcity|urgency|deadline)|"
                           r"\b(?:uses?|has|relies on|leans on|contains?|includes?|adds?|with)\b[^.!?\n]{0,40}\b(?:scarcity|urgency|countdown)", re.I),
    "guarantee": re.compile(r"\b(?:uses?|has|makes?|contains?|includes?|promises?|relies on|false|blanket)\b[^.!?\n]{0,30}\bguarantee", re.I),
    "income": re.compile(r"\b(?:uses?|has|makes?|contains?|includes?)\b[^.!?\n]{0,30}\b(?:income|earnings) claims?", re.I),
    "testimonial": re.compile(r"\b(?:fake|invented|unverified|made-up)\s+(?:testimonials?|reviews?|social proof|case stud(?:y|ies))", re.I),
}
_CUES = {
    "scarcity": re.compile(r"\bonly \d+\b|\b(?:spots?|places?|seats?) (?:left|remaining)\b|\blimited\b|\blast chance\b|\bclos(?:es|ing)\b|"
                           r"\bdeadline\b|\bends? (?:tonight|today|soon|friday|midnight)\b|\bhurry\b|\brunning out\b|\bcountdown\b|\bexpir|\bbefore (?:midnight|it'?s gone)\b|\bfew (?:spots|places)\b", re.I),
    "guarantee": re.compile(r"\bguarantee", re.I),
    "income": re.compile(r"[$£€]\s?\d|\b\d+\s?k\b|\bper (?:month|year)\b|\b/mo\b|\bsix[- ]figure|\b7[- ]figure", re.I),
    "testimonial": re.compile(r"\btestimonial|\bsaid\b|\breview|\bcase stud|\"[^\"]{10,}\"\s*[-–—]", re.I),
}
_SENT = re.compile(r"(?<=[.!?])\s+")
_PH = re.compile(r"\[\s*(insert|add|your|booking|calendar|book(?:ing)?\s*link|link|cta|url|name|result|mechanism|testimonial)\b([^\]\n]{0,100})\]", re.I)


def _norm(s):
    return re.sub(r"[^a-z0-9£$€% ]+", "", re.sub(r"\s+", " ", str(s or "").lower().replace("’", "'"))).strip()


def absent_tactics(sentence, asset):
    return [k for k, rx in _ACCUSE.items() if rx.search(sentence or "") and not _CUES[k].search(asset or "")]


def clean_finding(text, asset):
    """Drop sentences that accuse the draft of a tactic it doesn't contain; strip verbal tics."""
    if not text or not isinstance(text, str): return text
    keep = [s for s in _SENT.split(TIC.sub(" ", text)) if s.strip() and not absent_tactics(s, asset)]
    return re.sub(r"[ \t]{2,}", " ", " ".join(keep)).strip()


def quote_present(quote, asset):
    q = _norm(quote)
    return not q or q in _norm(asset)


def placeholders(text, profile=None):
    """[Insert a real result here] / [Booking Link] -> the member's real link from the profile, or a marked 'Add:' slot (Needs your input)."""
    if not text or not isinstance(text, str): return text
    prof = profile or {}
    link = next((str(prof[k]).strip() for k in ("booking_link", "booking_url", "calendar_link", "calendar_url") if prof.get(k)), "")
    def rep(m):
        head, rest = m.group(1).lower(), (m.group(2) or "").strip(" :-")
        whole = (head + " " + rest).lower()
        if re.search(r"book|calendar|link|url|cta", whole):
            return link or "your booking link"   # retest 29b01706 #4: plain words, never a visible slot
        what = re.sub(r"^(?:insert|add)\s+", "", (head + " " + rest).strip(), flags=re.I)
        what = re.sub(r"\s+here$", "", what, flags=re.I).strip() or "the real detail"
        return f"_(add {what[0].lower() + what[1:]})_"
    return _PH.sub(rep, text)


_SCENE = re.compile(r"^\W*(?:you(?:'ve| have)?(?: already)?|you're|maybe you)\s+(?:\w+\s+){0,2}?(?:tried|spent|been|grind|ground|come home|came home|"
                    r"wake|woke|sat|watched|bought|paid|felt|struggled|juggle|drag|dragged|fall|fell|crash|crashed|quit|stopped|started|binge|skip|skipped)\b", re.I)
SCENE_SLOT = "_(add your client's real situation, in their words)_"
_STOP = {"that", "this", "with", "your", "you've", "have", "from", "into", "they", "them", "then", "than", "just", "what", "when", "were", "been", "after"}


def _words(s):   # crude stems (first 5 letters) so "training" matches "train", "meetings" matches "meeting"
    return {w[:5] for w in re.findall(r"[a-z']{4,}", (s or "").lower()) if w not in _STOP}


def scenarios(text, asset):
    """A15/A16: a rewrite may not invent the reader's backstory ("You've tried quick apps and weekend bursts", "you grind through
    meetings, come home wrecked"). A second-person experience sentence stays only when its specifics come from the member's draft;
    otherwise it is dropped (retest 29b01706 #4: no visible "_(add your client's real situation)_" slot in its place)."""
    if not text: return text
    have = _words(asset); out = []
    for line in text.split("\n"):
        new = []
        for s in _SENT.split(line):
            w = _words(s) - {"tried", "spent", "felt", "come", "home", "came"}
            if _SCENE.match(s) and w and len(w & have) < 0.6 * len(w):
                continue
            new.append(s)
        out.append(" ".join(x for x in new if x.strip()) if new or not line.strip() else "")
    return "\n".join(out)


# retest 29b01706 #4: a reviewer may not give the member's client a life they never described ("between a full-time job and the kids'
# activities"). Each pattern is a kind of personal situation; it may appear only when the member's draft or saved profile has it.
_SITUATIONS = (
    (re.compile(r"\bfull[- ]time (?:jobs?|work|roles?)\b|\bday jobs?\b|\b9[- ]?(?:to|-)[- ]?5s?\b|\bnine[- ]to[- ]five\b|\boffice jobs?\b|\bnight shifts?\b|"
                r"\bshift work\b|\blong hours\b|\bcommut\w*|\byour boss\b|\b(?:back-to-back|endless) meetings\b|\bdemanding (?:job|career)\b", re.I),
     re.compile(r"\bjobs?\b|full[- ]time|day job|9[- ]?(?:to|-)[- ]?5|nine[- ]to[- ]five|\bshifts?\b|commut|\boffice\b|\bcareer|\bemploy|corporate|"
                r"\bmeetings?\b|\bboss\b|long hours", re.I)),
    (re.compile(r"\bkids?\b|\bkids['’]|\bchildren(?:['’]s)?\b|\bschool[- ]runs?\b|\btoddlers?\b|\bteenagers?\b|\bnewborns?\b|\bbab(?:y|ies)\b|\bbedtimes?\b|"
                r"\bnapp(?:y|ies)\b|\bfootball practice\b|\bswimming lessons\b", re.I),
     re.compile(r"\bkids?\b|\bchild|\bschool|\bsons?\b|\bdaughters?\b|\bbab(?:y|ies)\b|\btoddler|\bteen", re.I)),
    (re.compile(r"\b(?:wife|husband|spouse|girlfriend|boyfriend|fianc[ée]e?)s?\b", re.I),
     re.compile(r"\b(?:wife|husband|spouse|girlfriend|boyfriend|fianc|married|partner|couple)", re.I)),
    (re.compile(r"\bmortgages?\b|\bdebts?\b|\boverdraft\b|\bredundan\w*|\blaid off\b|\bdivorc\w*|\bpaycheck\b|\bpay ?day\b", re.I),
     re.compile(r"\bmortgage|\bdebt|\boverdraft|\bredundan|\blaid off\b|\bdivorc|\bpaycheck|\bpay ?day", re.I)),
    (re.compile(r"\bback pain\b|\binjur(?:y|ies|ed)\b|\bbad knees?\b|\bdiabet\w*|\bmenopaus\w*|\bpregnan\w*|\bsurgery\b|\bburn(?:ed|t)? ?out\b", re.I),
     re.compile(r"\bback pain\b|\binjur|\bknees?\b|\bdiabet|\bmenopaus|\bpregnan|\bsurgery\b|\bburn(?:ed|t)? ?out\b", re.I)),
)


def _flat(v):
    if isinstance(v, dict): return " ".join(_flat(x) for x in v.values())
    if isinstance(v, (list, tuple, set)): return " ".join(_flat(x) for x in v)
    return str(v) if isinstance(v, (str, int, float)) else ""


def known_text(asset, profile=None):
    """Everything the member actually told us: their draft plus every saved profile value."""
    return f"{asset or ''}\n{_flat(profile or {})}"


def invented_situations(sentence, known):
    return [i for i, (rx, have) in enumerate(_SITUATIONS) if rx.search(sentence or "") and not have.search(known or "")]


def drop_invented(text, known):
    """Drop each sentence that gives the client a situation (job, children, partner, money trouble, health) the member never gave."""
    if not text or not isinstance(text, str): return text
    out = []
    for line in text.split("\n"):
        keep = [s for s in _SENT.split(line) if not invented_situations(s, known)]
        if line.strip() and not any(s.strip() for s in keep): continue
        out.append(" ".join(keep))
    return "\n".join(out)


_NAME_PH = re.compile(r"(\b(?:hi|hey|hello|dear|morning|evening)\b[ \t]*)?(?:\[\s*(?:first[ _-]?name|name|prospect(?:'s)?[ _-]?name|client(?:'s)?[ _-]?name|lead(?:'s)?[ _-]?name|their name)\s*\]|"
                      r"\{\{?\s*(?:first_?name|name)\s*\}?\})", re.I)
_ANY_PH = re.compile(r"\[(?!\s*E\d+(?:\s*,\s*E\d+)*\s*\])(?![^\]\n]*\]\()\s*[A-Za-z][^\]\n]{0,100}\]|_\(add [^)]*\)_")


# Square-bracket name merge fields only: '{first_name}' / '{{first_name}}' are real send-time templates (goal_engine, growth_systems
# sequences, CRM merge tags) that the sender fills per recipient, so they are left alone here.
_NAME_BRACKET = re.compile(r"(\b(?:hi|hey|hello|dear|morning|evening)\b[ \t]*)?\[\s*(?:first[ _-]?name|name|prospect(?:'s)?[ _-]?name|client(?:'s)?[ _-]?name|lead(?:'s)?[ _-]?name|their name)\s*\]", re.I)


def no_merge_fields(text):
    """P0-7 (fix-all 81b79317): the merge-field part of deslot for queued drafts: a '[First Name]' greeting reads 'Hi there', any
    other bracketed name merge field is removed. Other fill-ins the member completes on purpose ([Booking Link], [PROOF: ...]) stay."""
    if not text or not isinstance(text, str): return text
    text = re.sub(r"(?i)\{\{?(?:name|date|booking_link)\}?\}|\[(?:first step|top objection|your method in 3 lines|to set)\]", "", text)
    text = re.sub(r"(?im)^[ \t]*(?:your business|our team)[ \t]*$", "", text)
    if not _NAME_BRACKET.search(text): return text
    t = _NAME_BRACKET.sub(lambda m: (m.group(1) + "there") if m.group(1) else "", text)
    t = re.sub(r"(?<=\S)[ \t]{2,}(?=\S)", " ", t)
    return re.sub(r"[ \t]+([,.!?])", r"\1", t)


def deslot(text):
    """No visible placeholder in member output: a [First Name] greeting reads 'there' (else the token goes), and a sentence still
    carrying a slot ('_(add ...)_', '[Insert ...]', '[your story here ...]') is dropped rather than shown."""
    if not text or not isinstance(text, str): return text
    t = _NAME_PH.sub(lambda m: (m.group(1) + "there") if m.group(1) else "", text)
    t = re.sub(r"[ \t]+([,.!?])", r"\1", t)
    out = []
    for line in t.split("\n"):
        if not _ANY_PH.search(line): out.append(line); continue
        keep = [s for s in _SENT.split(line) if not _ANY_PH.search(s)]
        if not any(re.search(r"[A-Za-z]{2}", s) for s in keep): continue
        out.append(re.sub(r"[ \t]{2,}", " ", " ".join(keep)).rstrip())
    return "\n".join(out).strip()


_NW = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11,
       "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_WORDS_AMT = re.compile(r"\b((?:(?:" + "|".join(_NW) + r"|hundred|thousand|and)[\s-]+)*(?:" + "|".join(_NW) + r"|hundred|thousand))\s+"
                        r"(pounds?|dollars?|euros?|quid|bucks)\b", re.I)
_SYM_AMT = re.compile(r"(US\$|A\$|C\$|NZ\$|[£$€])\s?(\d[\d,]*(?:\.\d+)?)(\s?[kK]\b)?")


def _words_value(w):
    total, cur = 0, 0
    for t in re.split(r"[\s-]+", w.lower()):
        if t in _NW: cur += _NW[t]
        elif t == "hundred": cur = (cur or 1) * 100
        elif t == "thousand": total += (cur or 1) * 1000; cur = 0
    return total + cur


def keep_currency(text, source):
    """A17: a rewrite never converts or translates the member's currency: '$2,000' stays '$2,000' (not '£2,000', not 'two thousand
    pounds'). Only amounts the member wrote with a symbol are restored; nothing else is touched."""
    if not text or not source: return text
    mine = {}
    for m in _SYM_AMT.finditer(source):
        v = float(m.group(2).replace(",", "")) * (1000 if m.group(3) else 1)
        mine.setdefault(v, m.group(0).strip())
    if not mine: return text
    def words(m):
        v = _words_value(m.group(1)); return mine.get(float(v), m.group(0))
    def sym(m):
        v = float(m.group(2).replace(",", "")) * (1000 if m.group(3) else 1)
        own = mine.get(v)
        return own if own and not own.startswith(m.group(1)) else m.group(0)
    return _SYM_AMT.sub(sym, _WORDS_AMT.sub(words, text))


def clean_rewrite(text, asset, profile=None):
    """A reviewer fix / rewrite: no tics, no [placeholders], no invented stories, scenarios, results, guarantees or scarcity
    (the member's own draft counts as their words, so lines they wrote are kept)."""
    if not text or not isinstance(text, str): return text
    from . import claim_check
    known = known_text(asset,profile)
    text = keep_currency(text, asset)  # restore supplied amounts before checking word-number claims
    parts = re.split(r"(?<=[.!?])\s+|\n", text)
    text = "\n".join(p for p in parts if p.casefold() in known.casefold() or not re.search(
        r"(?i)\b(?:I (?:installed|added|went from|started|grew|scaled)|now book(?:ing)?)\b.*\b(?:calls?|bookings?|leads?|sales|clients?|revenue)\b", p))
    text = claim_check.generated(placeholders(text, profile),known,profile)
    t = keep_currency(scenarios(placeholders(TIC.sub(" ", text), profile), asset), asset)
    try:
        from . import output_guard
        t = output_guard.guard(t, profile, member_text=asset or "")[0]
    except Exception:
        pass
    t = deslot(drop_invented(t, known_text(asset, profile)))   # retest 29b01706 #4: no invented client life, no visible slot
    try:   # addendum 1 (t985u) item 3: no invented peers ("guys in your exact spot")
        from . import gen_guard
        t = gen_guard.drop_invented_peers(t, known_text(asset, profile))
    except Exception:
        pass
    return re.sub(r"[ \t]{2,}", " ", t).strip()


def clean_copy(text, asset, profile=None):
    """Addendum 1 (t985u) item 3: replacement copy (a rewrite, an 'after' line) goes through clean_rewrite AND may not carry a number
    the member's draft or profile never had. Live: an email review rewrite said "the same 5-10 new members trickle in every month";
    the email had no such figure. The sentence with the new figure is removed."""
    t = clean_rewrite(text, asset, profile)
    if not t or not isinstance(t, str): return t
    try:
        from . import gen_guard
        t = gen_guard.drop_new_numbers(t, (asset or "") + " " + _flat(profile or {}))
    except Exception:
        pass
    t = re.sub(r"(?i)(?<!^)[ \t]+(?=(?:Hook|Primary text|Burned-in captions|Headline|CTA):)", "\n", t)
    lines = []
    for line in t.splitlines():
        line = line.strip()
        for left,right in (("“","”"),("‘","’"),('"','"'),("'","'")):
            if line.count(left) != line.count(right) or (left == right and line.count(left)%2):
                line = re.sub(r"(?<!\w)" + re.escape(left) + "|" + re.escape(right) + r"(?!\w)", "",line)
        if line.strip() and not re.fullmatch(r"(?i)(?:Hook|Primary text|Burned-in captions|Headline|CTA):", line.strip()):
            lines.append(line.strip())
    return "\n".join(lines)


# addendum c87a9f85 E-09: a review quoted "I'm the workspace owner from E2E Test Coaching Co", a line that was in neither the Loom nor the
# chat. A finding may quote only the asset itself (the fetched transcript / the pasted or uploaded text); workspace identity is never content.
_QUOTED = re.compile(r"[\"“”‘’']([^\"“”‘’\n]{12,240})[\"“”‘’']")
_IDENTITY = re.compile(r"\bworkspace owner\b|\bI'?m the (?:workspace|account) (?:owner|admin)\b|\byour (?:workspace|account) (?:name|profile)\b", re.I)

def invented_quotes(sentence, asset):
    """Quoted spans (3+ words) in a sentence that are not in the asset."""
    return [q for q in _QUOTED.findall(sentence or "") if len(q.split()) >= 3 and not quote_present(q, asset)]

def drop_invented_quotes(text, asset):
    if not text or not isinstance(text, str): return text
    out = []
    for line in text.split("\n"):
        keep = [s for s in _SENT.split(line) if not invented_quotes(s, asset) and not (_IDENTITY.search(s) and not _IDENTITY.search(asset or ""))]
        if line.strip() and not any(s.strip() for s in keep): continue
        out.append(" ".join(keep))
    return "\n".join(out)

def _finding(text, asset, profile=None):
    """A finding (issue, summary, verdict, next move): only what is in the draft, no invented client situation, no visible slot,
    no quote the draft doesn't contain (E-09)."""
    return deslot(drop_invented(drop_invented_quotes(clean_finding(text, asset), asset), known_text(asset, profile)))


def clean_review(out, asset, profile=None):
    """In place over a reviewer result: criteria issues/quotes/fixes, summary, top fixes, rewrite and the deep review."""
    for c in out.get("criteria") or []:
        if c.get("quote") and not quote_present(c["quote"], asset):
            c["quote"] = ""; c["issue"] = _finding(c.get("issue"), asset, profile)   # the quoted span isn't in the draft: the finding goes
            c["issue"] = c["issue"] or "No specific line in your draft was found for this point."
        else:
            c["issue"] = _finding(c.get("issue"), asset, profile)
        c["fix"] = clean_rewrite(c.get("fix"), asset, profile)
    out["summary"] = _finding(out.get("summary"), asset, profile)
    out["top_fixes"] = [x for x in (clean_rewrite(drop_invented_quotes(clean_finding(str(f), asset), asset) if not re.search(r"\b(?:replace|change|swap|instead|rewrite|try|say)\b", str(f), re.I) else clean_finding(str(f), asset), asset, profile)
                                    for f in out.get("top_fixes") or []) if x]
    if out.get("rewrite"): out["rewrite"] = clean_copy(out["rewrite"], asset, profile)
    d = out.get("deep")
    if isinstance(d, dict):
        if d.get("verdict"): d["verdict"] = _finding(str(d["verdict"]), asset, profile)
        if d.get("rewrite"): d["rewrite"] = clean_copy(str(d["rewrite"]), asset, profile)
        fx = []
        for f in d.get("fixes") or []:
            if not isinstance(f, dict): continue
            if f.get("before") and not quote_present(f["before"], asset): continue   # a fix for a line that isn't in the draft
            if f.get("why"): f["why"] = _finding(str(f["why"]), asset, profile)
            if f.get("title") and absent_tactics(str(f["title"]), asset): continue
            if f.get("after"): f["after"] = clean_copy(str(f["after"]), asset, profile)
            if "after" in f and not str(f.get("after") or "").strip(): continue   # nothing true left to suggest
            fx.append(f)
        if "fixes" in d: d["fixes"] = fx
        if d.get("next_moves"): d["next_moves"] = [x for x in (_finding(str(x), asset, profile) for x in d["next_moves"]) if x]
    return out


def member_is_rep(text, source):
    """t988u live: the member reviewing their call ran it. 'your closer's script' -> 'your script', 'your closer' -> 'you', unless the
    member said someone else (a closer, setter or rep of theirs) was on the call."""
    t = text or ""
    if re.search(r"\b(?:my|our)\s+(?:closer|setter|rep|sales ?(?:rep|person|guy|girl)|salesman|team)s?\b|\b(?:closer|setter|rep)'s call\b", source or "", re.I): return t
    t = re.sub(r"\byour (?:closer|setter|sales rep|rep)'s\b", "your", t, flags=re.I)
    t = re.sub(r"\b(Y|y)our (?:closer|setter|sales rep|rep)\b(?=\s+(?:said|asked|jumped|went|pitched|skipped|missed|never|didn't|did|needs|should|has|had|was|is)\b)", lambda m: m.group(1) + "ou", t)
    return t


def no_pivot(text, source):
    """t985u/t988u: a review of a call, page, ad or email never drifts into webinar / VSL advice the member didn't ask about.
    Sentences that bring one in are dropped (the rest of the review stays)."""
    t = text or ""
    for word in ("webinar", "vsl"):
        if not re.search(r"\b" + word + r"s?\b", t, re.I) or re.search(r"\b" + word + r"s?\b|video sales letter" if word == "vsl" else r"\b" + word + r"s?\b", source or "", re.I): continue
        parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])", t)
        kept = [p for p in parts if not re.search(r"\b" + word + r"s?\b", p, re.I)]
        if kept and len(" ".join(kept)) > 0.3 * len(t): t = " ".join(kept)
    return t
