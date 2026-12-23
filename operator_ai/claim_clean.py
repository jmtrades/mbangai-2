"""A claim that can't be made is rewritten out of the sentence. The reader never sees a "[claim removed: ...]" token or the hole it leaves
("Add a dedicated section with. Keep it above the final CTA.").

- cut(s, a, b): the sentence without s[a:b], and without the little words left hanging in front of it;
- drop(text, rx): every claim `rx` matches is taken out, a sentence that is nothing without it goes, a question or a "no guarantee" line stays;
- strip(text): the last pass for any marker another layer left in saved text, a download or a reply.
No model call."""
import re

MARK = re.compile(r"\[\s*(?:result\s+)?claim\s+removed\b[^\]\n]*\]|\[\s*(?:rewrite|cut)\s*:[^\]\n]*\]", re.I)
_SENT = re.compile(r"(?<=[.!?])\s+(?=\S)")
_LEAD = re.compile(r"^\s*(?:#{1,6}\s+|>\s*|[-*•]\s+|\d{1,2}[.)]\s+)*(?:\*\*[^*\n]{1,60}:?\*\*:?\s*)?")
_HANG = re.compile(r"(?:[,;:–—-]\s*|\b(?:with|for|of|and|or|plus|including|offering|to|at|by|as|from|about|a|an|the|our|your|my|their|any|some|is|are|was|be|that|you|will|can|you'll|we'll|completely|totally|fully|full|100%|money[- ]back|risk[- ]free|iron-?clad|no[- ]questions[- ]asked|\d+[- ]day)\s+)+$", re.I)
_ALONE = re.compile(r"(?:^|\s)(?:they|you|we|he|she|it|i)\s*$", re.I)
_DOING = re.compile(r"(?:make|get|lose|drop|shed|earn|add|double|triple)\b", re.I)
_NOT_A_CLAIM = re.compile(r"\b(?:no|not|never|without|don'?t|doesn'?t|can'?t|cannot|won'?t|isn'?t|aren'?t|nobody|avoid|remove|cut|drop|delete|replace|instead\s+of|swap)\b[^.!?\n]{0,40}$", re.I)
_VERB = re.compile(r"\b(?:is|are|was|be|have|has|get|gets|do|does|can|will|we|you|it|they|this|that|here|add|keep|put|use|move|make|show|say|book|call|write|start|try|see|learn|train|build|send|ask|give|take|turn|change|explain|lead|open|name|list|swap|test|join|click|\w+ing|\w+ed)\b", re.I)


def cut(s, a, b):
    """The sentence without s[a:b]. A claim used as an adjective ("a guaranteed system") just loses the word; one at the end of the
    sentence ("a section with a guarantee.") takes the words that were only there to introduce it."""
    before, after = s[:a], s[b:]
    ends = not after.strip(" \"'”’)") or re.match(r"[\s\"'”’)]*[.,;:!?)]", after)
    if ends:
        before = _HANG.sub("", before)
        if _ALONE.search(before) and re.search(r"\w", after): before = ""   # "tell them they will ..., but never message X" keeps only the second half
        if not re.search(r"\w", before): after = re.sub(r"^[\s,;:.!?–—-]+(?:(?:but|and|so)\s+)?", "", after)
    elif re.search(r"\ba\s+$", before, re.I) and re.match(r"\s*[aeiou]", after, re.I): before = re.sub(r"a(\s+)$", r"an\1", before)
    elif re.search(r"\ban\s+$", before, re.I) and re.match(r"\s*[^aeiou\s]", after, re.I): before = re.sub(r"n(\s+)$", r"\1", before)
    out = re.sub(r"[ \t]{2,}", " ", before.rstrip() + (" " if not re.match(r"\s*[.,;:!?)]", after) else "") + after.lstrip())
    out = re.sub(r"\s+([.,;:!?])", r"\1", out).strip()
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
                if rx.search(c): cells[i] = " " + (" ".join(x for x in (_rewrite(s, rx, claims) for s in _SENT.split(c.strip())) if x) or "-") + " "
            out.append("|".join(cells)); continue
        lead = _LEAD.match(line).group(0); body = line[len(lead):]
        if rx.search(lead): lead, body = "", line
        keep = [x for x in (_rewrite(s, rx, claims) for s in _SENT.split(body)) if x]
        if keep: out.append(lead + " ".join(keep))
        elif lead.lstrip().startswith("#") and body.rstrip().endswith("?"): out.append(lead + "What can I expect?")   # an FAQ heading keeps its answer
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out))


def drop(text, rx):
    return _lines(text, rx, True) if text and rx.search(text) else text


def shown(text):
    """strip() for text on its way to a screen. The owner's own working copy keeps its "[cut: ...]" / "[rewrite: ...]" fill-ins to act on
    (every download and every member view is clean of them)."""
    if not isinstance(text, str) or "[" not in text or not MARK.search(text): return text
    try:
        from . import tenancy
        member = tenancy.is_client()
    except Exception: member = True
    if member: return strip(text)
    return _lines(re.sub(MARK.pattern.split("|")[0], "\x01", text, flags=re.I), re.compile("\x01"), False)


def strip(text):
    if not isinstance(text, str) or "[" not in text or not MARK.search(text): return text
    return _lines(MARK.sub("\x01", text), re.compile("\x01"), False)
