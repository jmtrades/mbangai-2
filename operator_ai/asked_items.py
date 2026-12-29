""""What are the top 2 things I should focus on this week?" gets two things, as a list. No model call here: the coach asks its writer once more
for the full set (agents/coach.py), and when that still falls short the answer's own advice is set out as the items they asked for. Nothing is
added that the answer did not say, and an item is never repeated to reach the number."""
import re

_N = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
_W = r"(?:things?|priorit(?:y|ies)|focus(?:es)?(?:\s+areas?)?|areas?|steps?|actions?|tips?|reasons?|mistakes?|changes?|fixes|ideas?|ways?|moves?|levers?|tasks?|wins?|problems?|bottlenecks?)"
_ASK = re.compile(rf"\b(?:the|my|your|give me|tell me|name|list|what|which|top|best|biggest|main|first|next|with|are)\b[^.!?\n]{{0,24}}?\b(\d{{1,2}}|{'|'.join(_N)})\s+(?:(?:top|main|best|biggest|key|most|important|quick|simple|specific|concrete|different|distinct|practical|high[- ]impact|focus)\s+){{0,3}}({_W})\b"
                  r"(?!\s+(?:I|we)(?:['’]ve|\s+have)?\s+(?:already\s+)?(?:did|tried|done|do\b))", re.I)
_QUESTION = re.compile(r"\?|\b(?:give|tell|name|list|show|suggest|recommend|need|want|pick)\b", re.I)
_ITEM = re.compile(r"^\s{0,3}(?:\*\*)?(?:\d{1,2}[.)]|[-*•])(?:\*\*)?\s+(\S.*)$")
_VERB = (r"(?:add|ask|audit|block|book|build|call|change|charge|check|chase|choose|clean|close|collect|create|cut|define|do|double|drop|email|fill|find|finish|fix|focus|follow|get|give|go|improve|increase|keep|launch|lead|lift|list|lock|make|map|measure|message|move|"
         r"nail|offer|open|package|pick|plan|post|price|pull|push|put|qualify|raise|reach|record|reduce|refine|remove|review|reply|rewrite|run|schedule|sell|send|set|sharpen|ship|show|speak|spend|start|stop|talk|test|tighten|track|turn|update|use|work|write)")
_LEADIN = re.compile(r"^(?:(?:for|over|during)\s+(?:this|the)\s+(?:week|month)|this week|today|tomorrow|first|second|third|then|next|also|after that|finally|and|so|now)\s*[,:]?\s+", re.I)
_ADVICE = re.compile(rf"^(?:(?:you\s+(?:should|need to|want to|have to)|focus on|your (?:first|second|next|main|other)\s+(?:focus|priority|job|move|thing)\s+is(?:\s+to)?)\s+|{_VERB}\b)", re.I)
_FRAME = re.compile(r"^(?:\*\*)?(?:your move today|do this today|your next step|first move|let['’]s go|listen|look)\b", re.I)


def asked(text):
    """(how many, the word) when the message asks for a number of things to do or know, else None. Copy to write is completeness's job."""
    t = str(text or "")
    if not _QUESTION.search(t): return None
    for m in _ASK.finditer(t):
        n = _N.get(m[1].lower()) or int(m[1])
        if 2 <= n <= 10: return n, m[2].lower()
    return None


def _key(s):
    return set(w for w in re.findall(r"[a-z]{4,}", str(s).lower()) if w not in {"this", "that", "your", "with", "week", "then", "them", "they", "have", "from", "into", "every", "more"})


def _distinct(items):
    out = []
    for x in items:
        k = _key(x)
        if any(k and len(k & _key(o)) >= 0.7 * min(len(k), len(_key(o)) or 1) for o in out): continue
        out.append(x)
    return out


def have(text):
    """The most distinct items in any one list of the answer."""
    best, cur, gap = [], [], 0
    for line in str(text or "").split("\n") + ["", "", "end"]:
        m = _ITEM.match(line)
        if m: cur.append(m[1]); gap = 0
        elif line.strip() and not line.startswith(("  ", "\t")):
            gap += 1
            if gap > 1 or line == "end":   # one plain paragraph between two numbered items is that item's own detail
                got = _distinct(cur); best = max(best, got, key=len); cur, gap = [], 0
    return best


def short(text, question):
    """True when the answer holds fewer items than the question asked for."""
    n = asked(question)
    return bool(n and text and len(have(text)) < n[0])


def complete(text, question):
    """`text` with the advice it already gives set out as the N items asked for. Unchanged when it has them, or does not give that many."""
    n = asked(question)
    if not n or not isinstance(text, str) or "```" in text or len(have(text)) >= n[0]: return text
    lines, found = text.split("\n"), []
    for i, line in enumerate(lines):
        body = re.sub(r"^\s*(?:(?:\d{1,2}[.)]|[-*•])\s+)", "", line)
        if not body.strip() or body.lstrip().startswith(("#", "_", ">", "|")) or _FRAME.match(body.strip()): continue
        for s in re.split(r"(?<=[.!?])\s+", body.strip()):
            core = _LEADIN.sub("", s.strip())
            if _ADVICE.match(core) and 3 <= len(core.split()) <= 45 and not core.endswith("?") and not _FRAME.match(core): found.append((i, s, core[:1].upper() + core[1:]))
    keep = _distinct([c for _, _, c in found])
    if len(keep) < n[0]: return text
    keep = keep[:n[0]]; picked = [f for f in found if f[2] in keep][:n[0]]
    first, out = picked[0][0], []
    taken = {}
    for i, s, _ in picked: taken.setdefault(i, []).append(s)
    for i, line in enumerate(lines):
        left = line
        for s in taken.get(i, ()): left = left.replace(s, "", 1)
        left = re.sub(r"[ \t]{2,}", " ", left).strip() if i in taken else line
        if i in taken and not re.search(r"\w", re.sub(r"^\s*\d{1,2}[.)]", "", left)): left = None
        if left is not None: out.append(left)
        if i == first:
            if out and out[-1].strip(): out.append("")
            out += [f"{k}. {c}" for k, c in enumerate(keep, 1)] + [""]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


def ask_again(question):
    n = asked(question)
    return f"\nTHEY ASKED FOR {n[0]} {n[1].upper()}. Answer every part of the question, and give exactly {n[0]} different ones as a numbered list, one or two sentences each. Same rules otherwise." if n else ""


_BULLET_REQUEST = re.compile(
    rf"\b(\d{{1,2}}|one|{'|'.join(_N)})[ ‑-]+bullet"
    r"(?:[ ‑-]+point)?[ ‑-]+(?:summary|recap|list)\b"
    rf"|\bin\s+(\d{{1,2}}|one|{'|'.join(_N)})\s+bullet(?:[ -]point)?s?\b", re.I,
)
_BULLET_HEADING = re.compile(r"^(?:#{1,6}\s*)?(?:\*\*)?(?:\d+[ -]bullet[ -])?(?:recap|summary|list)\b.{0,55}?(?::|\*\*|$)", re.I)
_PREFIX = re.compile(r"^(?:[-*•–]|\(?\d{1,2}[.)])\s+")


def requested_bullets(text, question):
    """Format the requested recap without converting its pitch or inventing missing points."""
    request = _BULLET_REQUEST.search(question or "")
    if not request or "```" in text:
        return text
    word = (request[1] or request[2]).lower()
    count = int(word) if word.isdigit() else _N.get(word, 1)
    lines = text.split("\n")
    heading = next((i for i, line in enumerate(lines) if _BULLET_HEADING.match(line.strip())), None)
    start = heading + 1 if heading is not None else 0
    indices = [i for i in range(start, len(lines)) if lines[i].strip() and not lines[i].startswith("_")]
    if not count or not indices:
        return text
    # Prefer a complete, already marked list over the last N lines. Status
    # messages and other prose can follow a structured tool response.
    marked = [i for i in indices if _PREFIX.match(lines[i].strip())]
    if len(marked) == count and indices.index(marked[-1]) - indices.index(marked[0]) == count - 1:
        indices = marked
    elif heading is None:
        if len(indices) == count and re.search(r"\bpitch\b", question, re.I) and not _PREFIX.match(lines[indices[0]]):
            return text
        indices = indices[-count:]
    else:
        indices = indices[:count]
    if len(indices) < count:
        return text
    for i in indices:
        lines[i] = "- " + _PREFIX.sub("", lines[i].strip())
    return "\n".join(lines)
