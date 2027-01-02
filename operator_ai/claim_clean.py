"""A claim that can't be made is rewritten out of the sentence. The reader never sees a "[claim removed: ...]" token or the hole it leaves
("Add a dedicated section with. Keep it above the final CTA.").

- cut(s, a, b): the sentence without s[a:b], and without the little words left hanging in front of it;
- drop(text, rx): every claim `rx` matches is taken out, a sentence that is nothing without it goes, a question or a "no guarantee" line stays;
- strip(text): the last pass for any marker another layer left in saved text, a download or a reply.
No model call."""
import re

MARK = re.compile(r"\[\s*(?:result\s+)?claim\s+removed\b[^\]\n]*\]|\[\s*(?:rewrite|cut)\s*:[^\]\n]*\]", re.I)
_SENT = re.compile(r"(?<=[.!?])\s+(?=\S)")

def _sentences(text):
    from .quoted_text import sentences
    return sentences(text, _SENT)

_LEAD = re.compile(r"^\s*(?:#{1,6}\s+|>\s*|[-*•]\s+|\d{1,2}[.)]\s+)*(?:\*\*[^*\n]{1,60}:?\*\*:?\s*)?")
_HANG = re.compile(r"(?:[,;:–—-]\s*|\b(?:with|for|of|and|or|plus|including|offering|to|at|by|as|from|about|a|an|the|our|your|my|their|any|some|is|are|was|be|that|you|will|can|you'll|we'll|completely|totally|fully|full|100%|money[- ]back|risk[- ]free|iron-?clad|no[- ]questions[- ]asked|\d+[- ]day)\s+)+$", re.I)
_ALONE = re.compile(r"(?:^|\s)(?:they|you|we|he|she|it|i)\s*$", re.I)
_DOING = re.compile(r"(?:make|get|lose|drop|shed|earn|add|double|triple)\b", re.I)
_NOT_A_CLAIM = re.compile(r"\b(?:no|not|never|without|don'?t|doesn'?t|can'?t|cannot|won'?t|isn'?t|aren'?t|nobody|avoid|remove|cut|drop|delete|replace|instead\s+of|swap)\b[^.!?\n]{0,40}$", re.I)
_VERB = re.compile(r"\b(?:is|are|was|be|have|has|get|gets|do|does|can|will|we|you|it|they|this|that|here|add|keep|put|use|move|make|show|say|book|call|write|start|try|see|learn|train|build|send|ask|give|take|turn|change|explain|lead|open|name|list|swap|test|join|click|\w+ing|\w+ed)\b", re.I)


# a claim that was the verb of its sentence ("their businesses [lost weight] and being present ..."): without it the rest has no verb
_ACT = re.compile(r"^\W*(?:(?:will|can|could|has|have|had|to|['’]ll|['’]ve)\s+)*(?:\w+ly\s+)?(?:los(?:e|es|ing|t)|drop\w*|shed\w*|burn\w*|gain\w*|gets?|getting|got|makes?|making|made|earn\w*|add(?:s|ed|ing)?|doubl\w+|tripl\w+|hits?|hitting|"
                  r"reach\w*|grew|grow\w*|generat\w+|bring\w*|brought|clos(?:e|es|ed|ing)|land\w*|transform\w*|melt\w*|achiev\w+|replac\w+|went|scal(?:e|es|ed|ing)|saw|see[sn]?)\b", re.I)
BASE = (r"(?:get|be|feel|keep|stay|build|make|have|do|go|see|find|take|start|stop|grow|hit|reach|win|earn|gain|drop|shed|lose|look|live|sleep|eat|train|move|run|work|enjoy|show|play|become|save|spend|give|bring|turn|"
        r"stick|finally|never|still)")
_TAKES_BASE = re.compile(r"\b(?:to|can|will|could|let(?:s)?\s+\w+|help(?:s|ed|ing)?\s+(?:[\w'’-]+\s+){0,5}[\w'’-]+)\s*$|\b\w+['’]ll\s*$", re.I)
_CLAUSE = re.compile(r"^(?:I|we|you|they|he|she|it|this|that|there|nothing|nobody|no\s+one|never|don['’]?t|do\s+not|the|your|our|my)\b", re.I)


def _cap(s, like): return s[:1].upper() + s[1:] if like[:1].isupper() else s


def _hole(s, before, gone, after):
    """The sentence put right when a removed claim was its verb, "" when it can't be, None when nothing is missing."""
    if (gone == "\x01" and re.search(r"\b(?:is|are|was|were|costs?|starts? at|priced at|pay|charge[sd]?|from|for|with|of|at|to)\s*$", before, re.I)
            and re.match(r"\s*(?:per\b|/|a (?:day|week|month|year)\b|(?:each|every|in|for|within|over|by|billed)\b)", after, re.I)):
        # A missing amount can't be inferred from the billing frequency.
        return ""
    if not _ACT.match(gone) or not re.search(r"\w", after): return None
    joined = re.match(r"\s*,?\s*(?:and|or|but)\s+(?P<rest>.*)", after, re.S | re.I)
    if joined:
        rest = joined["rest"]; stands = bool(_CLAUSE.match(rest) and _VERB.search(re.sub(r"^\S+\s*", "", rest) or " "))
        if not re.search(r"\w", before): return _cap(rest, s) if stands or re.match(rf"{BASE}\b", rest, re.I) else ""
        if stands: return _cap(rest, s)
        if re.match(rf"{BASE}\b", rest, re.I) and _TAKES_BASE.search(before): return before.rstrip() + " " + rest
        return ""
    if re.match(r"\s*[.!?,;:)\"'”’–—]", after) or not re.search(r"\w", before): return None
    if re.search(r"\bhelp(?:s|ed|ing)?\s+(?:[\w'’-]+\s+){0,5}[\w'’-]+\s*$", before, re.I): return None   # "I help busy dads in 12 weeks" still reads
    later = re.search(r"(?:[,;]\s*(?:but|and|so|yet)|\bbut)\s+(?:never|don['’]?t|do\s+not|always|you\s+must)\s+(?!\w+ed\b).*", after, re.S | re.I)
    return _cap(re.sub(r"^[,;\s]+", "", later[0]), s) if later else ""   # "[made $40k] in 30 days, but never contact people who opted out": the rule outlives the claim


def cut(s, a, b):
    """The sentence without s[a:b]. A claim used as an adjective ("a guaranteed system") just loses the word; one at the end of the
    sentence ("a section with a guarantee.") takes the words that were only there to introduce it."""
    # A match ending in /mo must never peel the prefix off /month.
    if b < len(s) and s[b].isalpha() and s[b-1:b].isalpha():
        b += len(re.match(r"\w*", s[b:])[0])
        if re.search(r"[£€$]", s[a:b]): return ""
    before, after = s[:a], s[b:]
    if re.search(r"(?i)\b(?:drop|lose|shed|gain|earn|make|get)\b", s[a:b]):
        tail = re.match(r"(?i)\s*(?:/\s*)?in \d+ (?:days?|weeks?|months?)\b[^.!?\n]*", after)
        if tail:
            before, after = before.rstrip(" /"), after[tail.end():]
    if re.match(r"\s*\d", s[a:b]):
        before = re.sub(r"\d+\s*[-–—]\s*$", "", before)
    mended = _hole(s, before, s[a:b], after)
    if mended is not None: return re.sub(r"[ \t]{2,}", " ", mended).strip()
    if re.search(r"\b(?:an?|the|our|your|my|this|their)\s*$", before, re.I): after = re.sub(r"^\s*(?:,\s*)?(?:and|or|but)\s+", " ", after)   # "a [guaranteed] and simple plan"
    if re.search(r"\b(?:an?|the|our|your|my|this|their)\s+[\w-]+,\s*$", before, re.I) and re.match(r"\s*\w", after): before = before.rstrip().rstrip(",") + " "   # "a simple, [proven] system"
    ends = not after.strip(" \"'”’)") or re.match(r"[\s\"'”’)]*[.,;:!?)]", after)
    if ends:
        before = _HANG.sub("", before)
        if _ALONE.search(before) and re.search(r"\w", after): before = ""   # "tell them they will ..., but never message X" keeps only the second half
        if not re.search(r"\w", before): after = re.sub(r"^[\s,;:.!?–—-]+(?:(?:but|and|so)\s+)?", "", after)
    elif re.search(r"\ba\s+$", before, re.I) and re.match(r"\s*[aeiou]", after, re.I): before = re.sub(r"a(\s+)$", r"an\1", before)
    elif re.search(r"\ban\s+$", before, re.I) and re.match(r"\s*[^aeiou\s]", after, re.I): before = re.sub(r"n(\s+)$", r"\1", before)
    out = re.sub(r"[ \t]{2,}", " ", before.rstrip() + (" " if not re.match(r"\s*[.,;:!?)]", after) else "") + after.lstrip())
    out = re.sub(r"\s+([.,;:!?])(?!\w)", r"\1", out).strip()
    out = re.sub(r"([,;:])\s*([.!?])", r"\2", out)
    if s[:1].isupper() and out[:1].islower(): out = out[0].upper() + out[1:]
    return out


def whole(s, was=""):
    """Enough left to stand as a line of its own?"""
    w = re.findall(r"[A-Za-z][\w'’-]*", s or "")
    return (len(w) >= 2 and bool(_VERB.search(s)) or len(w) >= 3 and len(s) >= 0.5 * len(was or s * 9)) and not re.search(r"\b(?:with|for|of|and|or|a|an|the|our|your|to|is|are)\s*[.,;:!?]*$", s, re.I)


def _rewrite(sentence, rx, claims):
    """One sentence without its claims, or "" when nothing worth saying is left."""
    out, hit, pos = sentence, False, 0
    while True:
        m = rx.search(out, pos)
        if not m: break
        if claims and (out.rstrip().rstrip("\"'”’*_").endswith("?") or _NOT_A_CLAIM.search(out[:m.start()])): pos = m.end(); continue
        if not claims and out.rstrip().rstrip("\"'”’*_").endswith("?"): return ""   # "Is this [claim removed]?" says nothing: the question goes
        if claims and _DOING.match(m.group(0)) and re.match(r"\s*\w", out[m.end():]): return ""   # "You'll get rich with this" is all claim
        tail = re.match(r"\s*,\s*", out[m.end():]) if not re.search(r"\w", out[:m.start()]) else None
        n = cut(out, m.start(), m.end() + (tail.end() if tail else 0)); hit = True
        if len(n) >= len(out): break
        out, pos = n, min(pos, len(n))
    return out if not hit or whole(out, sentence) else ""


def _lines(text, rx, claims):
    out, fence = [], False
    for line in text.split("\n"):
        if line.strip().startswith("```"): fence = not fence
        if fence or not rx.search(line): out.append(line); continue
        if line.lstrip().startswith("|"):
            cells = line.split("|")
            for i, c in enumerate(cells):
                if rx.search(c): cells[i] = " " + (" ".join(x for x in (_rewrite(s, rx, claims) for s in _sentences(c.strip())) if x) or "-") + " "
            out.append("|".join(cells)); continue
        lead = _LEAD.match(line).group(0); body = line[len(lead):]
        if rx.search(lead): lead, body = "", line
        keep = [x for x in (_rewrite(s, rx, claims) for s in _sentences(body)) if x]
        if keep: out.append(lead + " ".join(keep))
        elif lead.lstrip().startswith("#") and body.rstrip().endswith("?"): out.append(lead + "What can I expect?")   # an FAQ heading keeps its answer
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out))


def drop(text, rx):
    return _lines(text, rx, True) if text and rx.search(text) else text


def strip(text):
    if not isinstance(text, str) or "[" not in text or not MARK.search(text): return text
    return _lines(MARK.sub("\x01", text), re.compile("\x01"), False)
