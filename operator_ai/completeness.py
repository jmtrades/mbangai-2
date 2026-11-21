"""MASTER_FINAL A15: an output that was cut short never claims "the full ... is saved", and empty structured sections are never shown.

tidy(md)     -> (md, dropped): headings with no body and empty "Label:" items are removed (never rendered empty).
missing(md)  -> ["Story 4", "Story 7"]: numbered sequences with gaps, or fewer items than the text itself promises ("7-story").
honest(md)   -> md with any "the full ... is saved" claim replaced by a plain cut-short note when something is missing.
No model call; pure text."""
import re

_HEADING = re.compile(r"^\s{0,3}(#{1,6})\s+\S")
_BOLD_HEAD = re.compile(r"^\s*\*\*[^*\n]{2,80}\*\*:?\s*$")
_EMPTY_LABEL = re.compile(r"^\s*(?:[-*]\s+)?(?:\*\*)?[A-Z][^:\n]{1,60}?(?:\*\*)?:(?:\*\*)?\s*$")
_KINDS = r"story|stories|step|steps|email|emails|day|days|slide|slides|post|posts|hook|hooks|part|parts|video|videos|message|messages|week|weeks|ad|ads"
_NUM_ITEM = re.compile(r"^\s*(?:#{1,6}\s+|[-*]\s+)?(?:\*\*)?(story|step|email|day|slide|post|hook|part|video|message|week|ad)\s+(\d{1,2})\b", re.I)
_PROMISE = re.compile(r"\b(\d{1,2})[- ](" + _KINDS + r")\b(?![- ]\d)", re.I)
_SAVED = re.compile(r"_?That's the start; the full [^\n]*? is saved\._?|[^.\n]*\b[Tt]he full [^.\n]{0,80} is saved\.?"
                    r"|[^.\n]*\b(?:[Ii]t'?s|[Ii]t is|[Tt]his is|[Ii]'ve|I have|[Aa]ll)\s+(?:been\s+)?saved\b[^.\n]*\.?"   # retest 29b01706: "It's saved in your deliverables"
                    r"|[^.\n]*\bsaved (?:in|to) your deliverables\b[^.\n]*\.?")
CUT_MARK = "This was cut short:"
CUT_NOTE = "_" + CUT_MARK + " {what} {verb} missing. Ask me to \"continue it\" and I'll finish it._"
INCOMPLETE_CLOSE = "This isn't complete yet. Ask me to \"continue it\" and I'll finish the missing part; you were charged half for this one."


def is_cut(text):
    """True when the text carries the cut-short note or a numbered sequence with gaps (A15)."""
    return bool(text) and (CUT_MARK in text or bool(missing(text)))


def _level(line):
    m = _HEADING.match(line)
    if m: return len(m.group(1))
    if _BOLD_HEAD.match(line): return 7
    return 0


def _is_empty_label(line):
    return bool(_EMPTY_LABEL.match(line)) and not _HEADING.match(line) and not line.strip().startswith("|")


def tidy(md):
    """Drop headings whose section has no body (next non-blank line is a heading of the same or a higher level, or the end) and
    'Label:' items with nothing under them. Code blocks are left alone."""
    if not md or not isinstance(md, str): return md, 0
    lines = md.split("\n"); keep = [True] * len(lines); code = False; dropped = 0
    nxt = [None] * len(lines); j = None
    for i in range(len(lines) - 1, -1, -1):
        nxt[i] = j
        if lines[i].strip(): j = i
    for i, line in enumerate(lines):
        if line.strip().startswith("```"): code = not code; continue
        if code or not line.strip(): continue
        lv = _level(line); n = nxt[i]
        if lv:
            if n is None or (_level(lines[n]) and _level(lines[n]) <= lv):
                keep[i] = False; dropped += 1
        elif _is_empty_label(line):
            if n is None or _level(lines[n]) or _is_empty_label(lines[n]) or _NUM_ITEM.match(lines[n]):
                keep[i] = False; dropped += 1
    if not dropped: return md, 0
    out = "\n".join(l for l, k in zip(lines, keep) if k)
    return re.sub(r"\n{3,}", "\n\n", out).strip() + ("\n" if md.endswith("\n") else ""), dropped


def _singular(w):
    w = w.lower()
    return w[:-3] + "y" if w.endswith("ies") else (w[:-1] if w.endswith("s") else w)


def missing(md):
    if not md or not isinstance(md, str): return []
    seen = {}
    for line in md.split("\n"):
        m = _NUM_ITEM.match(line)
        if m: seen.setdefault(m.group(1).lower(), set()).add(int(m.group(2)))
    out = []
    for kind, nums in seen.items():
        if not nums: continue
        top = max(nums)
        for p in _PROMISE.finditer(md):
            if _singular(p.group(2)) == kind and 1 < int(p.group(1)) <= 30: top = max(top, int(p.group(1)))
        out += [f"{kind.title()} {k}" for k in range(1, top + 1) if k not in nums and (k > min(nums) or min(nums) <= 2)]
    return out


def note(miss):
    what = miss[0] if len(miss) == 1 else ", ".join(miss[:-1]) + " and " + miss[-1]
    return CUT_NOTE.format(what=what, verb="is" if len(miss) == 1 else "are")


def honest(md):
    """-> (md, miss). Empty sections dropped; when items are missing, any 'the full ... is saved' line goes and the cut-short note is added."""
    if not md or not isinstance(md, str): return md, []
    t, _ = tidy(_SAVED.sub("", md).rstrip())
    miss = missing(t)
    if not miss:
        t2, n = tidy(md)          # complete: keep the original wording (incl. a true "saved" line), only empty sections go
        return t2, []
    if miss:
        n = note(miss)
        if n not in t: t = t + "\n\n" + n
    return t, miss
