"""What a removed claim leaves behind in the middle of a sentence. "Their businesses lost weight and being present" without "lost weight" is not a
sentence, and neither is "I help guys like you and get back in shape". Either the rest still reads as one sentence once the joining word goes too,
or the whole sentence goes. The member's own odd wording is never touched: only what differs from the text before the checks is looked at.
No model call."""
import re

_BASE = ("lose drop shed burn melt get see deliver kill end ditch beat transform be look have keep make take build train eat feel start stop stay fit work run win earn grow book sell "
         "close add give show help save spend move live sleep use find bring turn put go come become reach hit double triple gain cut fix change learn play join follow need want").split()
_PAST = ("lost dropped shed burned burnt melted got saw seen delivered killed ended ditched beat transformed was were looked had kept made took built trained ate felt started stopped "
         "stayed worked ran won earned grew booked sold closed added gave showed helped saved spent moved lived slept used found brought turned put went came became reached hit doubled "
         "tripled gained cut fixed changed learned played joined followed").split()
_S = {w + ("es" if re.search(r"(?:sh|ch|x|ss|o)$", w) else "s") for w in _BASE} | {"has", "is", "carries", "tries"}
_ING = re.compile(r"^(?!thing|bring|king|ring|string|evening|morning|during|nothing|something|anything|everything)\w{2,}ing$")
_AND = re.compile(r"^\s*,?\s*(?:and|or|but)\s+", re.I)
_AND_END = re.compile(r"[\s,]*\b(?:and|or|but)\s*$", re.I)
_PREP_END = re.compile(r"\b(?:with|for|of|by|from|in|at|on|to|into|about|the|a|an|your|their|our|my)\s*$", re.I)
_PREP_START = re.compile(r"^\s*(?:with|for|of|by|from|in|at|on|to|into|about|and|or|but|that|which|who|without|so|because|when|if|while|than|per|within)\b", re.I)
_SENT = re.compile(r"(?<=[.!?])\s+(?=\S)")
_LEAD = re.compile(r"^\s*(?:#{1,6}\s+|>\s*|[-*\u2022]\s+|\d{1,2}[.)]\s+)*(?:\[[^\]\n]{1,24}\]\s*)?(?:\*\*[^*\n]{1,60}:?\*\*:?\s*|DM\s*\d{1,2}\s*:\s*)?")
_WORD = re.compile(r"[\w'\u2019]+|[^\w\s]")


def form(word):
    w = (word or "").lower()
    if w in _BASE and w not in _PAST: return "base"
    if w in _PAST: return "past"
    if w in _S: return "s"
    return "ing" if _ING.match(w) else ""


def _first(s):
    m = re.search(r"[A-Za-z][\w'\u2019]*", s or ""); return m[0] if m else ""


def around(before, gone, after):
    """(before, after) to join once `gone` is out of the middle of a sentence, or None when nothing readable is left."""
    if not re.search(r"\w", before) or not re.search(r"\w", after): return before, after   # an end of the sentence, not its middle
    if re.match(r"\s*[;:.!?)]", after): return before, after
    f = form(re.sub(r"^(?:always|consistently|quickly|finally|really|actually|already|just)\s+", "", gone.strip(), flags=re.I).split(" ")[0]) if gone.strip() else ""
    if not f: return None if _PREP_END.search(before) and _PREP_START.match(after) else (before, after)
    nxt = _AND.match(after)
    if nxt:
        rest = after[nxt.end():]
        if _AND_END.search(before): return before, " " + rest
        return (before, " " + rest) if form(_first(rest)) == f or (f == "past" and _first(rest).lower() in ("cut", "put", "hit", "beat", "shed")) else None
    if _AND_END.search(before): return _AND_END.sub("", before), after
    return None


def doubled(text, original=""):
    """"a simple, simple system" -> "a simple system", when the doubled word wasn't in the text before the checks."""
    def one(m): return m[0] if re.search(re.escape(m[0]), original or "", re.I) else m[1]
    return re.sub(r"\b([A-Za-z]{4,}),?[ \t]+\1\b", one, text or "", flags=re.I)


def _gaps(new, old):
    """[(before, gone, after)] for each run of words of `old` missing from `new`; None when `new` isn't `old` with words taken out."""
    import difflib
    a, b = _WORD.findall(old), _WORD.findall(new)
    ops = difflib.SequenceMatcher(None, [x.lower() for x in a], [x.lower() for x in b], autojunk=False).get_opcodes()
    if sum(i2 - i1 for t, i1, i2, _j, _k in ops if t == "equal") < 0.6 * len(b): return None
    return [(" ".join(b[:j1]), " ".join(a[i1:i2]), " ".join(b[j1:])) for t, i1, i2, j1, _j2 in ops if t == "delete" and any(c.isalpha() for c in "".join(a[i1:i2]))]


def _broken(new, old):
    for before, gone, after in _gaps(new, old) or []:
        if not (_AND.match(after) or (_PREP_END.search(before) and _PREP_START.match(after))): continue
        if around(before, gone, after) is None: return True
    return False


def sentences(text, original):
    """`text` without the sentences a removal broke. Unchanged sentences, code and tables are left alone."""
    if not text or not original or text == original: return text
    text = doubled(text, original)
    flat = " ".join(original.split())
    olds = [s.strip() for line in original.split("\n") for s in _SENT.split(line[len(_LEAD.match(line)[0]):]) if s.strip()]
    out, code, changed = [], False, False
    for line in text.split("\n"):
        if line.lstrip().startswith("```"): code = not code
        if code or not line.strip() or line.lstrip().startswith(("|", "```")): out.append(line); continue
        lead = _LEAD.match(line)[0]; keep = []
        for s in _SENT.split(line[len(lead):]):
            if s.strip() and " ".join(s.split()) not in flat:
                words = set(re.findall(r"\w+", s.lower()))
                was = max(olds, key=lambda o: len(words & set(re.findall(r"\w+", o.lower()))) - 0.01 * len(o.split()), default="")
                if was and _broken(s, was): changed = True; continue
            keep.append(s)
        if keep: out.append(lead + " ".join(keep))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)) if changed else text


# ---- a track record nobody gave ("consistently gets them 20lbs lighter", "gets them results")
_THEM = r"(?:them|you|people|(?:my|our|busy|most|all)\s+(?:\w+\s+)?(?:clients|dads|mums|men|women|members|guys)|clients|dads|mums|guys|members)"
_BODY = r"(?:(?:up\s+to\s+|over\s+|about\s+)?\d[\d.,]*\s*(?:-\s*\d+\s*)?(?:lbs?|pounds?|kgs?|kilos?|stone|inches)\s+(?:lighter|leaner|down|slimmer)|(?:real\s+|great\s+|proven\s+|consistent\s+|amazing\s+)?results|(?:lighter|leaner|fitter|stronger|slimmer))"
TRACK = re.compile(rf"\b(?:(?:has|have)\s+)?(?:(?:consistently|reliably|always|routinely|regularly|repeatedly)\s+)?(?:gets?|got|gotten|getting|makes?|made|leaves?|brings?|brought|delivers?|delivered)\s+(?:{_THEM}\s+)?(?:consistently\s+)?{_BODY}"
                   rf"(?:\s+(?:in|within)\s+(?:just\s+)?\d+\s+\w+)?|\b(?:consistently|reliably|routinely|repeatedly)\s+(?:helps?|gets?|takes?)\s+{_THEM}\s+[^.,;!?\n]{{2,40}}", re.I)
_GIVEN = re.compile(r"\b(?:my|our|the)\s+(?:\w+\s+){0,3}?(?:clients?|dads|members|customers|students)\s+(?:have\s+|has\s+|all\s+|usually\s+|typically\s+)*(?:lost|lose|got|get|dropped|hit|made|saw|gained)\b|\b(?:i|we)(?:'ve|\u2019ve| have)?\s+helped\s+\d|\bon\s+average\b|\btestimonials?\b|\bcase\s+stud", re.I)


def no_invented_proof(text, supplied=""):
    """Written copy without a result nobody has told us about. The claim goes as a whole; what can't stand without it goes too."""
    if not text or not TRACK.search(text) or _GIVEN.search(supplied or ""): return text
    out, code = [], False
    for line in text.split("\n"):
        if line.lstrip().startswith("```"): code = not code
        if code or not TRACK.search(line): out.append(line); continue
        lead = _LEAD.match(line)[0]; keep = [x for x in (_claimless(s, supplied) for s in _SENT.split(line[len(lead):])) if x]
        if keep: out.append(lead + " ".join(keep))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out))


def _claimless(s, supplied):
    from . import claim_clean
    if s.rstrip(" \"'\u201d\u2019*_").endswith("?"): return s   # "Want a plan that gets you leaner?" asks
    while True:
        m = TRACK.search(s)
        if not m or " ".join(m[0].lower().split()) in " ".join((supplied or "").lower().split()): return s
        if re.search(r"\b(?:no|not|never|without|don['\u2019]t|doesn['\u2019]t|won['\u2019]t|can['\u2019]t|cannot|promise)\b[^.!?\n]{0,30}$", s[:m.start()], re.I): return s
        before, after = s[:m.start()], s[m.end():]
        rel = re.search(r"[\s,]*\b(?:that|which|who|and|to|so\s+(?:it|we|i))\s*$", before, re.I)
        if rel and not re.search(r"\w", after):
            left = (before[:rel.start()].rstrip(" ,") + (re.search(r"[.!][\"'\u201d\u2019*_]*\s*$", after) or [""])[0]).strip()
            return left if claim_clean.whole(left, s) and len(left.split()) >= 4 else ""
        if not re.search(r"\w", after): return ""   # "My system consistently gets them 20lbs lighter": all claim
        both = around(before, m[0], after)
        if both is None or not re.search(r"\w", before): return ""
        s = re.sub(r"\s+([.,;:!?])", r"\1", re.sub(r"\s{2,}", " ", both[0].rstrip() + " " + both[1].lstrip()))


# ---- several messages in one reply
_DM = re.compile(r"(?<![\w*])(\*\*)?(DM|Message|Email)\s*#?(\d{1,2})(\s*\([^)\n]{1,40}\))?\s*(\*\*)?\s*:(\*\*)?", re.I)


def dm_lines(text):
    """"DM 1: ... DM 2: ... DM 3: ..." run together -> each message on its own line. A sentence joined to the next one gets its space back."""
    if not text: return text
    marks = list(_DM.finditer(text))
    if len(marks) < 2 or len({m[3] for m in marks}) < 2: return text
    out, pos = [], 0
    for m in marks:
        start = m.start(); gap = text[pos:start]
        if "\n" not in gap[len(gap.rstrip()):] and gap.strip() and re.search(r"[.!?:)\"\u201d'\u2019*\w]\s*$", gap) and (out or m[3] == "1"):
            gap = gap.rstrip() + "\n\n"
        out.append(gap); pos = start
    text = "".join(out) + text[pos:]
    first = _DM.search(text).start()
    body = re.sub(r"(?<=[a-z]{2}[.!?])(?=[A-Z][a-z']*\s)", " ", text[first:])
    return text[:first] + body


# v7 item 10: "£3,200/month retainer90-Day 15-New-Patients Guarantee" is two items of a list the writer ran together
_JOIN = re.compile(r"(?<=[a-z]{3})(?=\d{1,4}-[A-Z][a-z])|(?<=[a-z0-9.!?%)\]])(?=(?:\*\*)?[A-Z][a-z]+(?:[ /&-][\w'\u2019&/-]+){0,5}(?:\*\*)?:(?:\*\*)?\s)|(?<=[a-z]{3})(?=[A-Z][a-z]{2})")
_MARK = re.compile(r"^(\s*(?:[-*\u2022]\s+|\d{1,3}[.)]\s+)?)")


def list_lines(text, source=""):
    """Two list items on one line go back on their own lines. A name written that way ("ClickFunnels", "YouTube") stays: a plain
    lower-to-upper join is split only when the file has both halves apart from each other."""
    if not isinstance(text, str) or not text or "```" in text: return text
    flat = re.sub(r"[ \t]+", " ", source or ""); out = []
    for line in text.split("\n"):
        if "|" in line: out.append(line); continue
        parts, start = [], 0
        for m in _JOIN.finditer(line):
            at = m.start()
            left = re.search(r"\S*$", line[:at])[0]; right = re.match(r"\S*", line[at:])[0]
            if not left or left + right in flat or re.search(r"https?:|www\.|@|/s/", left + right): continue
            plain = right[:1].isalpha() and not re.match(r"[^:\n]{1,60}:(?:\*\*)?\s", line[at:])
            word = re.search(r"[A-Za-z]+$", left)
            if plain and not (word and re.search(rf"\b{re.escape(word[0])}[ .,;:]*(?:\n|$)", flat) and re.search(rf"(?m)^\W*{re.escape(right.strip('.,;:!?*'))}\b", flat)): continue
            parts.append(line[start:at]); start = at
        if not parts: out.append(line); continue
        parts.append(line[start:]); mark = _MARK.match(line)[1]
        number = re.match(r"(\s*)(\d{1,3})([.)]\s+)", mark)
        for i, p in enumerate(parts):
            p = p.strip() if i else p.rstrip()
            if number: p = p if not i else f"{number[1]}- {p}"
            elif mark.strip(): p = p if not i else mark + p
            else: p = f"- {p.strip()}"
            out.append(p)
    return "\n".join(out)
