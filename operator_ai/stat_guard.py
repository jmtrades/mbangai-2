"""t980u (live hunt): a content calendar hook said "predictable 85% retention rates inside our coaching programme": a result figure the member never gave.
A percentage for a business result (retention, show rate, close rate, conversion, success, completion, satisfaction) is kept only when the member typed that number
in the request; otherwise it becomes a fill-in the member completes with their real figure. Nothing is invented, nothing else changes."""
import re

RESULT_PCT = re.compile(r"\b(\d{1,3}(?:\.\d+)?)\s?%(\s+(?:client\s+|member\s+|customer\s+)?(?:retention|renewal|show[- ]?up|show\s+rate|close\s+rate|conversion|success|completion|satisfaction|attendance)(?:\s+rates?)?)", re.I)


def fix(md, request=""):
    req = str(request or "")
    def one(m):
        if re.search(r"(?<![\d.])" + re.escape(m.group(1)) + r"\s?%", req): return m.group(0)
        w = re.sub(r"\s+rates?$", "", m.group(2).strip(), flags=re.I)
        return f"[your real {w} rate]"
    return RESULT_PCT.sub(one, str(md or ""))


_SLOT_LINE = re.compile(r"(?m)^([ \t]*_\(add [^)\n]{1,80}\)_)[ \t]*\n(?=[^\n])")


def slot_spacing(md):
    """A fill-in slot that sits alone on its line gets a blank line after it, so it never renders glued to the sentence below
    ("(add name) If you're a gym owner…")."""
    return _SLOT_LINE.sub(r"\1\n\n", str(md or ""))


_STRAY = re.compile(r"(?m)^([^_\n]*[A-Za-z0-9.!?)])_[ \t]*$")


def stray_marks(md):
    """A single italic mark left dangling at the end of a plain line ("Walkthrough Test Co_") is removed."""
    return _STRAY.sub(r"\1", str(md or ""))


_OPEN_SLOT = re.compile(r"(?m)^(_\((?:add|your|a real)[^\n_]*\))[ \t]*$")


def close_slots(md):
    """A fill-in slot line opened with "_(" but missing its closing "_" (a model retyping a draft drops it) gets the mark back,
    so it never shows as a literal underscore."""
    return _OPEN_SLOT.sub(r"\1_", str(md or ""))


_SLOT_ONLY = re.compile(r"^_\(add [^\n]*\)_\s*$")
_NUM = re.compile(r"^\s*(\d+)\.\s+\S")
_NUM_SLOT = re.compile(r"^(\s*)(\d+)\.\s*_\(add [^\n]*\)_\s*$")
DISCOVERY_FILL = ("What have you already tried to fix this, and what happened?",
                  "What would reaching that goal change for you in the next 90 days?",
                  "What happens if nothing changes over the next six months?",
                  "Who else would be part of a decision like this?")


def limit_slots(md, keep=2):
    """A call script keeps at most `keep` fill-in slot lines, and a slot never stands in for a numbered question: the gap gets a plain
    discovery question (and the numbering stays unbroken). Slots beyond `keep` are dropped."""
    lines = str(md or "").split("\n"); used = [q for q in DISCOVERY_FILL if q in md]; pool = [q for q in DISCOVERY_FILL if q not in used]
    def nxt(): return pool.pop(0) if pool else None
    def prev_num(i):
        j = i - 1
        while j >= 0 and not lines[j].strip(): j -= 1
        m = _NUM.match(lines[j]) if j >= 0 else None
        return int(m.group(1)) if m else None
    def next_num(i):
        j = i + 1
        while j < len(lines) and not lines[j].strip(): j += 1
        m = _NUM.match(lines[j]) if j < len(lines) else None
        return int(m.group(1)) if m else None
    for i, l in enumerate(lines):
        m = _NUM_SLOT.match(l)
        if m and (q := nxt()): lines[i] = f"{m.group(1)}{m.group(2)}. {q}"
        elif _SLOT_ONLY.match(l):
            a, b = prev_num(i), next_num(i)
            if a is not None and b == a + 2 and (q := nxt()): lines[i] = f"{a + 1}. {q}"
    out, n = [], 0
    for l in lines:
        if _SLOT_ONLY.match(l):
            n += 1
            if n > keep: continue
        out.append(l)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out))


_Q_STOP = set("""what how many much each every your you yours do does did have has had is are was were the a an and or to of in on for with this that it they them so
about currently right now get got getting been be at from by like really ever tell me us walk through typical when where who which would could should can will if then
there their our we i my just also yet quite bit lot into out up down more most any some""".split())
_QNUM = re.compile(r"^(\s*)(\d+)\.\s+(.*\S)\s*$")


def _qwords(q):
    out = set()
    for w in re.findall(r"[a-z0-9']+", q.lower()):
        w = w.replace("'", "")
        if w in _Q_STOP or len(w) < 3 and not w.isdigit(): continue
        out.add(re.sub(r"(?:ing|ed|es|s)$", "", w) if len(w) > 4 else w)
    return out


def similar_questions(a, b):
    """Simple similarity on content words (stop words and endings dropped). Near-identical = three shared words and half of the shorter
    question's words, or two shared and three quarters, or two shared words under the same opening four words ("what have you already")."""
    x, y = _qwords(a), _qwords(b)
    if not x or not y: return False
    shared = len(x & y); frac = shared / min(len(x), len(y))
    lead = lambda q: re.findall(r"[a-z0-9']+", q.lower())[:4]
    return (shared >= 3 and frac >= 0.5) or (shared >= 2 and frac >= 0.75) or (shared >= 2 and lead(a) == lead(b) and len(lead(a)) == 4)


def dedupe_questions(md):
    """In a numbered list of questions, a later question that is near-identical to an earlier one is dropped. Numbers after a drop shift down
    by the number dropped (a list that restarts at 1, or is split by a slot line, keeps its own numbering)."""
    lines = str(md or "").split("\n"); out = []; i = 0
    while i < len(lines):
        if not _QNUM.match(lines[i]): out.append(lines[i]); i += 1; continue
        j = i; run = []   # one numbered list: numbered lines, blank lines between them allowed
        while j < len(lines) and (_QNUM.match(lines[j]) or (not lines[j].strip() and j + 1 < len(lines) and _QNUM.match(lines[j + 1]))):
            if _QNUM.match(lines[j]): run.append(lines[j])
            j += 1
        items = [_QNUM.match(r) for r in run]
        if sum(1 for m in items if m.group(3).rstrip().endswith("?")) * 2 < len(items): out.extend(lines[i:j]); i = j; continue
        kept, dropped = [], 0
        for m in items:
            q = m.group(3)
            if q.rstrip().endswith("?") and any(k.rstrip().endswith("?") and similar_questions(k, q) for k in kept): dropped += 1; continue
            kept.append(q); out.append(f"{m.group(1)}{max(1, int(m.group(2)) - dropped)}. {q}")
        i = j
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out))
