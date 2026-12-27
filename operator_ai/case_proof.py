"""Item 15, live t=110: no made-up case studies. Results written in number words ("went from six to eighteen k in ninety days") count like the
same result in digits, a saved client is never proof for somebody else's offer, and a request for case studies that nobody has given us is
answered plainly while the rest of the job is still done. No model is called."""
import re
from contextvars import ContextVar

from . import claim_clean

OTHERS = ContextVar("case_proof_other_clients", default=())   # saved clients this message does not name: they stay out of the copy

# ---------------------------------------------------------------- the ask
PROOF = r"(?:testimonials?|reviews?\s+from|client\s+quotes?|case\s+stud(?:y|ies)|success\s+stor(?:y|ies)|(?:client|customer|student)\s+(?:results?|wins?|stories|transformations?)|(?:real|actual)\s+results)"
_PIECE = r"(?:ads?|ad\s+pack|adverts?|emails?|posts?|(?:landing|sales|web|booking)?\s*page|website|funnel|vsl|webinar|scripts?|deck|slides|sequence|captions?|proposal|newsletter|carousel|copy|letter|reel|dms?|hooks?|offer)"
_MAKE = r"(?:write|make|create|draft|generate|give|build|design|produce|come\s+up\s+with|need|want|put\s+together|do)"
_WITH = re.compile(rf"\b{_MAKE}\b[^.?!\n]{{0,60}}?\b{_PIECE}\b.{{0,200}}?\b(?:include|including|add|adding|with|using|use|featuring|feature|put\s+in|insert|showing|show|contains?|containing|plus|and)\b[^.?!\n]{{0,60}}?\b{PROOF}\b", re.I | re.S)
_CASES = re.compile(r"\b(?:write|make|create|draft|generate|give|invent|produce|come\s+up\s+with|need|add|include|put\s+in|insert)\b[^.?!\n]{0,60}\b(?:case\s+studies|success\s+stories|(?:client|customer|student)\s+(?:results|wins|transformations))\b", re.I)
_SUPPLIED = re.compile(r"[\"\u201c][^\"\u201d]{15,}[\"\u201d]|\b(?:below|attached|paste[d]?|here(?:['\u2019]s|\s+(?:is|are))|as\s+follows|from\s+(?:my|the|our)\s+(?:notes?|text|quotes?|file|doc\w*|profile|memory)|saved\s+(?:case|results?|testimonials?))\b"
                       r"|:\s*\S.{30,}|(?:[\u00a3$\u20ac]\s?\d|\d[\d,.]*\s?(?:%|k\b|lbs?\b|kg\b|stone\b))", re.I | re.S)
_OTHER_JOB = re.compile(r"\b(?:request|ask(?:ing)?|collect|gather|template|questions?|survey|section|block|slot|space|placeholder|widget|where\s+to|how\s+(?:to|do|can|should)|ways?\s+to|what|why|should|without|no|don['\u2019]?t|remove|delete|review|check|rate)\b", re.I)


# Match within a single clause. Removing the whole sentence would also
# hide an affirmative instruction after a comma or a conjunction.
_PROOF_MODIFIER = r"(?:any|fake|real|client|customer|made[- ]up|specific|fictional|invented|fabricated|unverified)"
_NEG_PROOF = re.compile(
    r"\b(?:(?:do not|don['’]?t|never)\s+(?:ever\s+)?(?:invent|make up|fabricate|include|add|use|write)|"
    r"(?:without|avoid)(?:\s+(?:inventing|making up|fabricating|including|adding|using))?|no)"
    rf"(?:\s+{_PROOF_MODIFIER})*\s+"
    r"(?:case stud(?:y|ies)|testimonials?|reviews?|results?|stats?|stories|quotes?|numbers?)\b", re.I)


def proof_request(ask):
    return _NEG_PROOF.sub("", ask or "")


def supplied(ask):
    """The member gave the proof itself: a quote, their figures, their notes."""
    return bool(_SUPPLIED.search(ask or ""))


def asks_inside(ask):
    """A piece of work that should also carry case studies: the piece is made, without invented ones."""
    ask = proof_request(ask)
    return bool(_WITH.search(ask or "")) and not supplied(ask) and not re.search(r"\b(?:section|block|slot|space|placeholder|widget|template|without|no)\b", ask or "", re.I)


def asks_only(ask):
    """Nothing but case studies, success stories or client wins, with none given."""
    a = proof_request(ask)
    return bool(_CASES.search(a)) and not _WITH.search(a) and not supplied(a) and not _OTHER_JOB.search(a) and not re.search(r"\b(?:my|our)\s+client\s+[A-Z]|\b(?:about|from|for)\s+(?-i:[A-Z][a-z]+)", a)


NOTE = ("I left the client case studies out: no real client results are saved for this offer, and I won't make any up. Send me a real one with the client's permission and I'll work it in, "
        "or I can write a short message asking a client for theirs, or leave a clearly marked space for it.")


def note(text, ask, profile=None):
    if not text or not asks_inside(ask) or "no real client results are saved" in text or re.search(r"\bI won['\u2019]t (?:write|make|invent)\b", text): return text
    if any(str((profile or {}).get(k) or "").strip() for k in ("proof", "testimonials", "case_studies")): return text
    return text.rstrip() + "\n\n" + NOTE


# ---------------------------------------------------------------- results in number words
_ONES = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())}
_TENS = {w: 10 * i for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
_W = r"\b(?:" + "|".join([*_ONES, *_TENS, "hundred", "thousand", "point"]) + r")\b"
_SEQ = rf"{_W}(?:[\s-]+{_W}){{0,5}}"
_ANY = rf"(?:{_SEQ}|[\u00a3$\u20ac]?\s?\d[\d,.]*)"
_K = r"(?:\s*(?:k|grand|thousand|figures|pounds|quid|dollars|euros)\b)"
_EVERY = r"(?:\s+(?:(?:every|each|a|per)\s+(?:single\s+)?(?:month|week|year)|consistently|monthly|weekly))"
_IN = rf"(?:\s+(?:in|within|inside|over|after)\s+(?:just\s+|only\s+)?(?:{_SEQ}|\d+|a|a\s+few)\s+(?:days?|weeks?|months?|years?))"
_FROM = re.compile(rf"\bfrom\s+(?:about\s+|around\s+)?(?P<a>{_ANY}){_K}?{_EVERY}?\s+(?:up\s+)?to\s+(?:about\s+|around\s+|over\s+)?(?P<b>{_ANY})(?P<k>{_K})?(?P<e>{_EVERY})?(?P<t>{_IN})?", re.I)
_HIT = re.compile(rf"\b(?:hits?|hitting|reach(?:es|ed|ing)?|(?:broke|broken|breaking|breaks)\s+through\s+to|(?:is|are|was|were|now)\s+(?:now\s+)?(?:at|on|doing|making)|mak(?:es|ing)|made|do(?:es|ing)|did|earn(?:s|ed|ing)|clear(?:s|ed|ing)|bank(?:s|ed|ing)|clos(?:es|ed|ing)|"
                  rf"cross(?:es|ed|ing)|brought\s+in|brings\s+in|pulled\s+in|pulls\s+in|generat(?:es|ed|ing)|and)\s+(?:about\s+|around\s+|over\s+|nearly\s+|a\s+)?(?P<b>{_SEQ})(?P<k>{_K})?(?P<e>{_EVERY})?(?P<t>{_IN})?", re.I)
_SUBJECT = re.compile(r"\b(?:clients?|students?|members?|mentees?|customers?|coach(?:es)?|trainers?|owners?|founders?|agenc(?:y|ies)|businesses|people|guys?|dads?|mums?|moms?|men|women|he|she|they|one|another|others|everyone)\b", re.I)
_OPEN = re.compile(r"\b(?:want|wants|wanted|aim\w*|goal|target|plan\w*|how\s+to|if\s+you|imagine|could|would|might|never|don['\u2019]?t|do\s+not|avoid|instead\s+of|example|for\s+instance|need(?:s|ed)?\s+to|trying|hoping|let['\u2019]?s\s+say|say\s+you)\b", re.I)


def value(words):
    """'eighteen' -> 18, 'four two' -> 4.2, 'twenty two' -> 22, 'twenty one four' -> 21.4, 'eighteen seven' -> 18.7, '18' -> 18."""
    w = re.findall(r"[a-z]+", str(words).lower()); d = re.search(r"\d[\d,]*(?:\.\d+)?", str(words))
    if d: return float(d[0].replace(",", ""))
    if "thousand" in w: w = w[:w.index("thousand")]
    whole, part, i = 0, "", 0
    if i < len(w) and w[i] in _TENS:
        whole = _TENS[w[i]]; i += 1
        if i < len(w) and 0 < _ONES.get(w[i], 99) < 10: whole += _ONES[w[i]]; i += 1
    elif i < len(w) and w[i] in _ONES: whole = _ONES[w[i]]; i += 1
    if i < len(w) and w[i] == "hundred": whole = (whole or 1) * 100; i += 1
    if i < len(w) and w[i] == "point": i += 1
    while i < len(w) and w[i] in _ONES: part += str(_ONES[w[i]]); i += 1
    return float(f"{whole}.{part}") if part else float(whole)


def _known(ask): return {float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*(?:\.\d+)?", ask or "")} | {value(x) for x in re.findall(_SEQ, ask or "", re.I)}


def _money(m, two): return bool(m["k"] or m["e"] or m["t"] and two)


def _claimed(s, known):
    """The sentence states a result somebody got, in words, that the member never gave."""
    if s.rstrip(" \"'\u201d\u2019)*_").endswith("?"): return False
    for m in _FROM.finditer(s):
        if not (re.match(r"[a-z]", m["a"], re.I) or re.match(r"[a-z]", m["b"], re.I)): continue
        if _OPEN.search(s[:m.start()]) or not (_money(m, True) or _SUBJECT.search(s) and " " in m["b"].strip()): continue
        if not (_SUBJECT.search(s[:m.start()]) or m["t"]): continue
        if not {value(m["a"]), value(m["b"])} <= known: return True
    for m in _HIT.finditer(s):
        two = " " in re.sub(r"-", " ", m["b"].strip())
        if m[0].lower().startswith("and") and not re.search(r"\b(?:hit|went|gone|from)\b", s[:m.start()], re.I): continue
        if _money(m, two) and _SUBJECT.search(s[:m.start()]) and not _OPEN.search(s[:m.start()]) and value(m["b"]) not in known: return True
    return False


_AS_PROOF = re.compile(r"\bconfirmed\s+(?:demo\s+)?client\s+(?:numbers|figures|results|story|stories)\b|\bdemo\s+client\s+(?:numbers|figures|results)\b", re.I)


_STORY_PROOF = re.compile(r"\b(?:use|include|cite|add|feature)\s+(?:the\s+)?(?P<subject>[\w &’'-]{2,90}?)\s+(?:story|case study|testimonial)\s+as\s+(?:the\s+)?(?:proof|evidence)\b", re.I)


def _invented(sentence, ask):
    match = _STORY_PROOF.search(sentence)
    return bool(match and match["subject"].casefold() not in (ask or "").casefold())


def drop(text, ask=""):
    others = [n for n in OTHERS.get() if n]
    named = re.compile(r"(?<!\w)(?:" + "|".join(sorted((re.escape(n) for n in others), key=len, reverse=True)) + r")(?!\w)", re.I) if others else None
    if not text or not (named and named.search(text) or re.search(_W, text, re.I) or _AS_PROOF.search(text) or _STORY_PROOF.search(text)): return text
    known, out, fence = _known(ask), [], False
    for line in text.split("\n"):
        if line.strip().startswith("```"): fence = not fence
        if fence or not line.strip(): out.append(line); continue
        lead = claim_clean._LEAD.match(line)[0]; body = line[len(lead):]
        if named and named.search(lead): lead, body = "", line
        parts = claim_clean._SENT.split(body)
        keep = [s for s in parts if not (named and named.search(s) or others and _AS_PROOF.search(s) or _claimed(s, known) or _invented(s, ask))]
        if len(keep) == len(parts): out.append(line); continue
        if any(re.search(r"\w", s) for s in keep): out.append(lead + " ".join(keep))
    return "\n".join(out)


def start(user, text, said=()):
    """Which saved clients must stay out of this turn's copy: all of them, except one the member names for this job."""
    OTHERS.set(())
    from . import client_memory, member_context, memory_facts
    if not user or member_context.FOR_CLIENT.get() or not re.search(r"\b(?:write|draft|build|create|make|design|generate|script|rewrite|give)\b", text or "", re.I): return
    names = [c[0] for c in memory_facts.clients(user).values()] + [c["name"] for c in client_memory.list_clients(user)]
    asked = " \n ".join([text or "", *[x for x in said if not re.match(r"^\W*remember\b", x or "", re.I) and not memory_facts.intent(x, user)]]).lower()
    OTHERS.set(tuple(dict.fromkeys(x for n in names for x in (n, memory_facts.canon(n)) if len(x) > 3 and memory_facts.canon(n) not in asked)))
