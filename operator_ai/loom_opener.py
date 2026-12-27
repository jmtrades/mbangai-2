"""v5 P1-3: a short first-touch Loom is reviewed as an opener, never as a full 5 to 15 minute pitch.

- is_opener(text, ask):  the member called it an opener, gave a length of two minutes or less, or pasted under two minutes of words
- RUBRIC:                what an opener is judged on
- plain(text):           review wording with no method names, tool names or internal words (every kind of review)
- tidy(text, known):     for an opener: no demand for a longer video, and no detail about the prospect that nobody supplied"""
import re

LABEL = "Loom opener (first touch)"
RUBRIC = {"label": LABEL, "criteria": [
    {"key": "hook", "label": "First line is about this prospect, not about you", "w": 25, "docs": [], "q": "opening line about the prospect their business"},
    {"key": "relevance", "label": "Says why you're getting in touch with them in particular", "w": 20, "docs": [], "q": "relevant reason for reaching out personalised"},
    {"key": "one_idea", "label": "One idea, said simply", "w": 20, "docs": [], "q": "one idea explained simply"},
    {"key": "cta", "label": "One small, clear ask", "w": 15, "docs": [], "q": "one clear ask low friction"},
    {"key": "short", "label": "Short: roughly 30 to 90 seconds", "w": 10, "docs": [], "q": "short video message seconds"},
    {"key": "honesty", "label": "No unearned result claims", "w": 10, "docs": [], "q": "client results claim ethical"}]}
RULES = ("\nThis is a SHORT first-touch video opener (30 to 90 seconds), not a full pitch. Never ask for a longer video, a second section, a diagram or a tool. "
         "Judge only the opening line, why it is relevant to them, the one idea and the one ask. In any rewrite use only facts about the prospect that are in the asset: "
         "never invent something you saw, a post, a reel, a treatment, a service or a detail of their business. With no such fact, write a neutral line.")
NEUTRAL = "I recorded this because I had one idea for your business."

_CALLED = re.compile(r"\b(?:opener|opening|intro(?:duction)?|first[- ](?:touch|message|video)|ice[- ]?breaker)\b", re.I)
_SECS = re.compile(r"\b(\d{1,3})\s*[- ]?\s*(?:s|secs?|seconds?)\b", re.I)
_MINS = re.compile(r"\b(1|one|2|two|a)\s*[- ]?\s*min(?:ute)?s?\b", re.I)
_FULL = re.compile(r"\b(?:full|whole|complete|entire|long)\b[^.\n]{0,20}\b(?:pitch|video|loom)\b|\b(?:[3-9]|1\d|three|four|five|ten|fifteen)\s*[- ]?\s*min(?:ute)?s?\b", re.I)


def is_opener(text, ask=""):
    ask = ask or ""; head = ask[:240] if len(ask.split()) > 60 else ask
    if _FULL.search(head): return False
    s = _SECS.search(head)
    if _CALLED.search(head) or (s and int(s[1]) <= 120) or _MINS.search(head): return True
    return 0 < len((text or "").split()) <= 300


_PLAIN = (
    (re.compile(r"\b(?:an?|the|your|our|their)?\s*(?:simple\s+)?(?:venus\s+)?fly\s?trap\s+(?:diagram|visual|chart|map)s?(?:\s+(?:or|and|in|on|using|with)\s+(?:an?\s+)?lucid\s?charts?)?", re.I), " a simple visual of the strategy"),
    (re.compile(r"\b(?:an?\s+|the\s+)?lucid\s?charts?(?:\s+(?:diagram|chart|board|map))?\b", re.I), "a simple visual of the strategy"),
    (re.compile(r"\b(?:venus\s+)?fly\s?trap(?:\s+(?:strategy|funnel|ads?(?:\s+strategy)?))?\b", re.I), "ad strategy"),
    (re.compile(r"\bcuban\s+link(?:\s+(?:strategy|method))?\b", re.I), "warm introduction"),
    (re.compile(r"\bSOP\s+(?=(?:rules?|range|guide|advice|standard|says)\b)"), ""),
    (re.compile(r"\bSOPs\b"), "guides"), (re.compile(r"\bSOP\b"), "guide"),
    (re.compile(r"\b(show|use|add|include|draw)\s+a simple visual of the strategy\s+(?:or|and)\s+a simple visual of the strategy", re.I), r"\1 a simple visual of the strategy"))


def plain(text):
    if not isinstance(text, str) or not text: return text
    out = text
    for rx, rep in _PLAIN: out = rx.sub(rep, out)
    return text if out == text else re.sub(r"(?<=\S) {2,}", " ", out).strip(" ") if not text.startswith(" ") else re.sub(r"(?<=\S) {2,}", " ", out)


_LONGER = re.compile(r"\b(?:5|five)\s*(?:-|\u2013|to|or)\s*(?:15|10|fifteen|ten|more)\b|\b(?:[3-9]|1\d)\s*\+\s*min|\b(?:at least|over|more than|minimum of|up to)\s+(?:[3-9]|1\d|three|four|five|ten|fifteen)\s+min|\b(?:[3-9]|1\d)\s*(?:-|\u2013|to)\s*\d+\s*min"
                     r"|\b(?:expand|extend|lengthen|stretch)\b[^.\n]{0,50}\b(?:min(?:ute)?s?|longer|video|loom|pitch)\b|\btoo short\b|\bmake it longer\b", re.I)
_SAW = re.compile(r"\b(?:i|we)(?:'ve|\u2019ve| have| just| was| were|'m|\u2019m| am)?\s*(?:just\s+|really\s+|recently\s+)?(?:saw|seen|noticed|watched|watching|loved|love|came across|spotted|read|checked out|looked (?:at|through)|looking at|"
                  r"found|scrolled|stumbled)\b|\byour\s+(?:latest|recent|new|newest|last)\s+\w+|\bcongrat", re.I)
_COMMON = set("""a an and are as at be been but by can could did do does for from had has have here hey hi hello how i if in into is it its just like looks me my new of on one only or our out
over quick really recent recently saw see seen so some something that the their them there they this to today up us video was we were what when which who why will with would you your yours name
noticed watched loved love came across spotted read checked looked looking found latest last newest business page website site instagram idea ideas thought made make great good i've we've you're
record recorded recording short minute second seconds minutes send sent more get getting want help could""".split())


def _words(t): return {w.strip("'\u2019") for w in re.findall(r"[a-z][a-z'\u2019]+", (t or "").lower())}


def invented(sentence, known):
    """True when the line claims to have seen something about the prospect that nobody supplied."""
    if not _SAW.search(sentence): return False
    new = {w for w in _words(sentence) - _COMMON if len(w) > 3}
    have = _words(known); stems = {w[:5] for w in have}
    return any(w not in have and w[:5] not in stems for w in new)


def tidy(text, known):
    """An opener's review text: sentences that ask for a longer video go, and an invented detail becomes one neutral line."""
    if not isinstance(text, str) or not text.strip(): return text
    out, used = [], NEUTRAL in text
    for line in text.split("\n"):
        kept = []
        for s in re.split(r"(?<=[.!?])(?=\s)", line):
            if _LONGER.search(s): continue
            if invented(s, known):
                if not used: kept.append((" " if s[:1] == " " else "") + ("\u201c" if s.count("\u201c") else '"' if s.count('"') else "") + NEUTRAL + ("\u201d" if s.count("\u201c") else '"' if s.count('"') else "")); used = True
                continue
            kept.append(s)
        if kept or not line.strip(): out.append("".join(kept).strip() if len(kept) != len(re.split(r"(?<=[.!?])(?=\s)", line)) else "".join(kept))
    return "\n".join(out).strip()


def clean(obj, known=None):
    """plain() on every string of a review part; tidy() too when `known` (the asset and the ask) is given. Quotes of the asset are left alone."""
    if isinstance(obj, str): return tidy(plain(obj), known) if known is not None else plain(obj)
    if isinstance(obj, list): return [y for y in (clean(x, known) for x in obj) if y != ""]
    if isinstance(obj, dict): return {k: v if k in ("quote", "before", "sources", "refs", "key", "status", "cites", "match") else clean(v, known) for k, v in obj.items()}
    return obj
