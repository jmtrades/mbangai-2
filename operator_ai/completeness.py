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
UNFINISHED = "_" + CUT_MARK + " the end is missing. Ask me to \"continue it\" and I'll finish it._"
NOTHING_CAME = "The part I was about to write didn't come through, so there's nothing here to use yet. Say \"try again\" and I'll write it."
INCOMPLETE_CLOSE = "Because it isn't complete, you were charged half for this one."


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


def _seen(md):
    seen = {}
    for line in (md or "").split("\n"):
        m = _NUM_ITEM.match(line)
        if m: seen.setdefault(m.group(1).lower(), set()).add(int(m.group(2)))
    return seen


def missing(md, want=None):
    """Numbered items with gaps. want=(n, kind) (from requested()) checks exactly that kind against exactly n; without it, only the kinds
    the text itself promises ("7-story") count, else the one kind with the most numbered items (fix-all P0-4: a 'Day 2' inside a story
    sequence never yields a second, contradictory list)."""
    if not md or not isinstance(md, str): return []
    seen = _seen(md)
    if want:
        n, kind = want; have = seen.get(kind, set())
        return [f"{kind.title()} {k}" for k in range(1, n + 1) if k not in have]
    if len(seen) > 1:
        promised = {_singular(p.group(2)) for p in _PROMISE.finditer(md)} & set(seen)
        keep = promised or {max(seen, key=lambda k: (len(seen[k]), -min(seen[k])))}
        seen = {k: v for k, v in seen.items() if k in keep}
    out = []
    for kind, nums in seen.items():
        if not nums: continue
        top = max(nums)
        for p in _PROMISE.finditer(md):
            if _singular(p.group(2)) == kind and 1 < int(p.group(1)) <= 30: top = max(top, int(p.group(1)))
        out += [f"{kind.title()} {k}" for k in range(1, top + 1) if k not in nums and (k > min(nums) or min(nums) <= 2)]
    return out


_ITEM_KINDS = ("story", "step", "email", "day", "slide", "post", "hook", "part", "video", "message", "week", "ad")
_REQ = re.compile(r"\b(\d{1,2})[- ](" + _KINDS + r")\b(?:\s+(?:instagram\s+|ig\s+|email\s+|nurture\s+|follow[- ]up\s+)?(" + _KINDS + r")\b)?", re.I)


def requested(text):
    """'a 7-part story sequence' -> (7, 'story'); '10 hooks' -> (10, 'hook'); '5 emails' -> (5, 'email'); no explicit count -> None."""
    for m in _REQ.finditer(text or ""):
        n = int(m.group(1)); kind = _singular(m.group(2))
        if kind == "part" and m.group(3) and _singular(m.group(3)) in _ITEM_KINDS: kind = _singular(m.group(3))
        if kind in ("day", "week") and not re.match(r"\s*(?:\w+\s+)?(?:plan|challenge|sequence|series|calendar|schedule|content)\b", text[m.end():], re.I): continue   # 'my 12-week programme' is not an ask for 12 parts
        if kind in ("day", "week") and re.search(r"\b(?:my|our|your|their|his|her)\s+$", text[max(0, m.start() - 8):m.start()], re.I): continue
        if kind in _ITEM_KINDS and 2 <= n <= 30: return n, kind
    return None


def lock_line(want, first=None):
    """The prompt line that fixes the part kind to the request (Story 1..7, never Day 1..7). addendum c87a9f85 P0-4: first=4 on a
    7-part ask -> the first call writes Story 1..4 only (complete, never cut short); continuation calls write the rest."""
    if not want: return ""
    n, kind = want; k = kind.title()
    if first and n > first:
        return (f"The request asks for exactly {n} {kind}s. In THIS reply write only {kind}s 1 to {first}, complete, each as its own section headed "
                f"'{k} 1: ...' to '{k} {first}: ...', in order, with no other numbering (never Day/Week/Part labels instead). {k}s {first + 1} to {n} "
                f"are written next, so don't summarise or squeeze them in. ")
    return (f"The request asks for exactly {n} {kind}{'s' if n != 1 else ''}: write all {n}, each as its own section headed '{k} 1: ...' to "
            f"'{k} {n}: ...', in order, with no other numbering (never Day/Week/Part labels instead). ")


def lock_kind(md, want):
    """The model drifted to another label ('Day 1'..'Day 7' for a 7-story ask): relabel that numbering as the requested kind."""
    if not md or not want: return md
    n, kind = want; seen = _seen(md)
    if seen.get(kind) or not seen: return md
    other = max(seen, key=lambda k: len(seen[k]))
    if len(seen[other]) < 2 or max(seen[other]) > n: return md
    def fix(line):
        m = _NUM_ITEM.match(line)
        if not m or m.group(1).lower() != other: return line
        w = m.group(1); k = kind.title() if w[:1].isupper() else kind
        return line[:m.start(1)] + (k.upper() if w.isupper() else k) + line[m.end(1):]
    return "\n".join(fix(l) for l in md.split("\n"))


_PART_HEAD = re.compile(r"^\s{0,3}(#{1,6})\s")


def insert_parts(md, add, kind):
    """Put continuation parts right after the last part of that kind (before the next section of the same or a higher level)."""
    if not add or not add.strip(): return md
    lines = md.split("\n"); last = None; lvl = 2
    for i, l in enumerate(lines):
        m = _NUM_ITEM.match(l)
        if m and m.group(1).lower() == kind:
            last = i; h = _PART_HEAD.match(l); lvl = len(h.group(1)) if h else 7
    if last is None: return md.rstrip() + "\n\n" + add.strip() + "\n"
    j = len(lines)
    for i in range(last + 1, len(lines)):
        h = _PART_HEAD.match(lines[i])
        if (h and len(h.group(1)) <= lvl and not _NUM_ITEM.match(lines[i])) or re.match(r"^\s*-{3,}\s*$", lines[i]): j = i; break
    return "\n".join(lines[:j]).rstrip() + "\n\n" + add.strip() + "\n\n" + "\n".join(lines[j:]).lstrip("\n")


def part_count(md):
    """How many numbered parts the piece has (the dominant kind), for the preview line."""
    seen = _seen(md)
    return len(max(seen.values(), key=len)) if seen else 0


_DANGLING = re.compile(r"^\s*(?:[-*]\s+)?[^()\n]{0,60}\):\s*$")


def hygiene(md):
    """Drop dangling fragments: a line that is only the tail of a broken clause ('soft belly):'), never a heading or a full label."""
    if not md or not isinstance(md, str): return md
    out = [l for l in md.split("\n") if not (_DANGLING.match(l) and not _HEADING.match(l))]
    return "\n".join(out) if len(out) != md.count("\n") + 1 else md


_OL = re.compile(r"^(\s*)(\d{1,3})([.)])(\s+)")
_JOINTS = ((re.compile(r"\bto\s+(?:and|or)\s+(?!(?:I|we|you|they|he|she|it)\b)"), "to "),                       # "who want to and get strong" (a removed verb phrase)
           (re.compile(r"\b(and|or)\s+(?:and|or)\b"), r"\1"),                    # "want and and grow"
           (re.compile(r"[ \t]+([,.;:!?])(?=\s|$)"), r"\1"))                    # "clarity , then proof ."


# A verb phrase cut out of the middle of a sentence leaves an infinitive with nothing after it ("who want to of fat", "helps you to
# in 12 weeks"). Nothing can put the missing words back, so the sentence that carries one goes.
_BROKEN_JOINT = re.compile(
    r"\b(?:want|wants|wanted|need|needs|needed|trying|tries|tried|looking|ready|hoping|hopes?|able|helps? you|helping you)\s+to\s+"
    r"(?:of|in|on|at|for|with|without|by|from|than|per|within)\b(?![ \t]+course\b)", re.I)
# "you and get back in shape", "their businesses and being present": the verb in front of the "and" was cut out (item 6, live t=97)
_BASE = r"(?:get|be|feel|keep|stay|build|make|have|do|go|see|find|take|start|stop|grow|hit|reach|win|earn|gain|drop|shed|lose|become)"
_BROKEN_AND = re.compile(rf"(?<!\bbetween\s)(?<!\bboth\s)\b(?:I|you|we|they|he|she|who)\s+(?:and|or)\s+{_BASE}\b|\b(?:their|your|our|my|his|her)\s+[\w-]+\s+and\s+(?:being|having|getting|feeling|staying|becoming|keeping)\b", re.I)
_SENT_END = re.compile(r"(?<=[.!?])\s+")

def _sentences(text):
    from .quoted_text import sentences
    return sentences(text, _SENT_END)



def broken_joints(text):
    """The broken joints in a piece of text (lower-cased, whitespace-normalised)."""
    return {re.sub(r"\s+", " ", m.group(0).lower()).strip() for rx in (_BROKEN_JOINT, _BROKEN_AND) for m in rx.finditer(text or "")}


def drop_broken(text, original=""):
    """Remove each sentence that carries a broken joint the original did not have: the mark a mid-sentence deletion leaves. A label or
    time code in front of the sentence ('**Hook 1:**', '[45-55s]') is kept only when something still follows it. Code is left alone."""
    if not text or not isinstance(text, str) or not (_BROKEN_JOINT.search(text) or _BROKEN_AND.search(text)): return text
    had = broken_joints(original)
    out, code, changed = [], False, False
    for line in text.split("\n"):
        if line.strip().startswith("```"): code = not code; out.append(line); continue
        if code or not (broken_joints(line) - had): out.append(line); continue
        lead = re.match(r"\s*(?:(?:[-*>]|\d{1,3}[.)])\s+)?(?:\[[^\]\n]{1,24}\]\s*)?(?:\*\*[^*\n]{1,60}\*\*:?\s*|[A-Z][\w /]{1,30}:\s+)?", line).group(0)
        keep = [s for s in _sentences(line[len(lead):]) if s.strip() and not (broken_joints(s) - had)]
        changed = True
        if keep: out.append(lead + " ".join(keep))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)) if changed else text


_LABEL_ONLY = re.compile(r"^\s*(?:(?:[-*>]|\d{1,3}[.)])\s+)?(?:\[\d{1,3}\s*[-–]\s*\d{1,3}s\]|\*\*[^*\n]{1,60}:?\*\*:?|\[\d{1,3}\s*[-–]\s*\d{1,3}s\]\s*[A-Z][A-Z /]{1,24}:)\s*$")


_LABEL_START = re.compile(r"^\s*(?:(?:[-*>]|\d{1,3}[.)])\s+)?(?:\*\*[^*\n]{1,60}:\*\*|\*\*[^*\n]{1,60}\*\*:)\s+\S")   # the next labelled item, with its own body


def drop_emptied_labels(text, original):
    """A scrub that removed the whole body of a labelled line leaves the bare label ('**Hook 2:**', '[15-30s]'). A label that stood
    alone in the original is the writer's own heading and stays; one that had words after it and now has none goes."""
    if not text or not isinstance(text, str) or not original: return text
    lines = text.split("\n")
    if not any(_LABEL_ONLY.match(l) for l in lines): return text
    own = {l.strip() for l in original.split("\n") if _LABEL_ONLY.match(l)}
    nxt, j = [None] * len(lines), None
    for i in range(len(lines) - 1, -1, -1):
        nxt[i] = j
        if lines[i].strip(): j = i
    def bare(i):
        if not _LABEL_ONLY.match(lines[i]) or lines[i].strip() in own: return False
        n = nxt[i]   # a label whose body sits on the next line ('**Hook 2:**' then the hook) is not empty
        return n is None or bool(_LABEL_ONLY.match(lines[n]) or _HEADING.match(lines[n]) or _LABEL_START.match(lines[n])) or n > i + 1
    keep = [l for i, l in enumerate(lines) if not bare(i)]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(keep)).strip() if len(keep) != len(lines) else text


def _commas(line):
    from . import copy_repair
    return copy_repair.commas(line)


def repair(md):
    """C-19: what a removed claim leaves behind, put right: an ordered list that starts at 1 and skips (1, 3, 4) is renumbered, and
    empty joints ("to and", "and and", " ,") are closed. Deliberate numbering (not starting at 1, or already consecutive) and code
    blocks are left alone."""
    if not md or not isinstance(md, str): return md
    lines = md.split("\n"); code = False; runs, cur = [], []
    for i, line in enumerate(lines):
        if line.strip().startswith("```"):
            code = not code
            if cur: runs.append(cur); cur = []
            continue
        if code: continue
        line = re.sub(r"\[(\d{1,3}\s*[-–]\s*\d{1,3}s)(?![\w\]])", r"[\1]", line)
        lines[i] = re.sub(r"\bwant to of fat\b", "want to lose fat", line, flags=re.I)
        m = _OL.match(line)
        if m:
            if cur and len(m.group(1)) != len(_OL.match(lines[cur[-1]]).group(1)): runs.append(cur); cur = []
            cur.append(i)
        elif line.strip() and not line.startswith((" ", "\t")):
            if cur: runs.append(cur); cur = []
    if cur: runs.append(cur)
    for run in runs:
        nums = [int(_OL.match(lines[i]).group(2)) for i in run]
        if len(nums) < 2 or nums[0] != 1 or nums == list(range(1, len(nums) + 1)): continue
        if any(b <= a for a, b in zip(nums, nums[1:])): continue
        for k, i in enumerate(run, 1):
            lines[i] = _OL.sub(lambda m, k=k: f"{m.group(1)}{k}{m.group(3)}{m.group(4)}", lines[i], count=1)
    out, code = [], False
    for line in lines:
        if line.strip().startswith("```"): code = not code
        if not code and not line.strip().startswith("```"):
            for rx, rep in _JOINTS: line = rx.sub(rep, line)
            line = _commas(line)   # v5 P1-7: "who've, gotten" -> "who've gotten"
        out.append(line)
    return "\n".join(out)


_MARK_LINE = re.compile(r"(?m)^[^\n]*(?:" + re.escape(CUT_MARK) + r"|This isn't complete yet\. Ask me to|you were charged half for this one)[^\n]*\n?")


def strip_marks(md):
    """Remove any cut-short notice (and the half-charge close) already in the text, so the notice is computed once and never stacks."""
    if not md or not isinstance(md, str): return md
    t = _MARK_LINE.sub("", md)
    return re.sub(r"\n{3,}", "\n\n", t).rstrip() + ("\n" if md.endswith("\n") and t.strip() else "")


def has_notice(text):
    return bool(text) and CUT_MARK in text


def close(text):
    """The chat reply for a shown build whose saved deliverable is incomplete: exactly one notice (the first is kept) + the half-charge line."""
    seen = [False]
    def keep(line):
        if CUT_MARK not in line: return True
        if seen[0]: return False
        seen[0] = True; return True
    t = "\n".join(l for l in (text or "").split("\n") if keep(l))
    t = _MARK_LINE.sub(lambda m: m.group(0) if CUT_MARK in m.group(0) else "", t)
    return re.sub(r"\n{3,}", "\n\n", t).rstrip() + "\n\n" + INCOMPLETE_CLOSE


def notice_parts(text):
    """The parts the (single) notice in the text names: '... Story 5, Story 6 and Story 7 are missing ...' -> ['Story 5', 'Story 6', 'Story 7']."""
    m = re.search(re.escape(CUT_MARK) + r"\s+(.+?)\s+(?:is|are) missing", text or "")
    return re.findall(r"[A-Z][a-z]+ \d{1,2}", m.group(1)) if m else []


def _put_note(md, n):
    """The notice goes above the AI footer (so the footer still closes the piece)."""
    m = re.search(r"\n+(?:-{3,}\s*\n+)?_(?:AI-generated|Drafted by AI)[^\n]*_?\s*$", md)
    if m: return md[:m.start()].rstrip() + "\n\n" + n + "\n" + md[m.start():]
    return md.rstrip() + "\n\n" + n


def finalize(md, request=""):
    """fix-all P0-4: the ONE completeness pass, on the canonical deliverable markdown before it is saved. -> (md, missing). Old notices are
    stripped first; at most one notice is added, naming exactly what is missing; the result is stored as deliverables.meta.missing."""
    if not md or not isinstance(md, str): return md, []
    want = requested(request)
    t = hygiene(strip_marks(md))
    if want: t = lock_kind(t, want)
    t2, _ = tidy(t)
    miss = missing(t2, want) if want and _seen(t2).get(want[1]) else missing(t2)
    if not miss: return t, []
    t, _ = tidy(_SAVED.sub("", t).rstrip())
    return _put_note(t, note(miss)), miss


def note(miss):
    what = miss[0] if len(miss) == 1 else ", ".join(miss[:-1]) + " and " + miss[-1]
    return CUT_NOTE.format(what=what, verb="is" if len(miss) == 1 else "are")


def honest(md):
    """-> (md, miss). Empty sections dropped; when items are missing, any 'the full ... is saved' line goes and ONE cut-short note is added
    (an existing notice is replaced, never stacked)."""
    if not md or not isinstance(md, str): return md, []
    md = hygiene(strip_marks(md))
    t, _ = tidy(_SAVED.sub("", md).rstrip())
    miss = missing(t)
    if not miss:
        t2, n = tidy(md)          # complete: keep the original wording (incl. a true "saved" line), only empty sections go
        return t2, []
    return t + "\n\n" + note(miss), miss


# ---- B5: the last look at a chat reply. A cut answer says so, "here it is:" is never the end, and three ads are not called five.
_LEAD_IN = re.compile(r"^(?P<said>.*[.!?]\s+)?\W*(?:[^\n.!?]{0,120}\b)?(?:here(?:['’]s| is| are| it is| they are| you go| we go)|below (?:is|are)|as follows|see below)\b[^\n.!?]{0,90}:\W*$", re.I)
_CLOSER = re.compile(r"^\W*(?:want|let me know|shall|should i|do you|would you|say|tell me|happy to|ready|if you|hope|reply|which one|any)\b[^\n:]{0,220}$", re.I)
_N = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "twelve": 12, "fifteen": 15, "twenty": 20}
_PIECES = r"ads?|hooks?|emails?|headlines?|captions?|posts?|openers?|subject lines?|scripts?|texts?|dms?|messages?|reels?|stories|taglines?"
_ASKED_N = re.compile(rf"\b(?:write|give|make|create|draft|generate|send|do|need|want)\b[^.!?\n]{{0,30}}?\b(\d{{1,2}}|{'|'.join(_N)})\s+(?:[\w'’-]+\s+){{0,3}}?({_PIECES})\b(?!\s+(?:sequence|series|a|an|per|each|every)\b)", re.I)
_TOP = re.compile(r"^(?:\*\*|#{1,6}\s+)?(\d{1,2})[.)]\s*\S")
_OWNS_UP = re.compile(r"\b(?:only|couldn['’]?t|could not|the other|the rest|instead of|left out|missing|more if you|bara|endast|kun|vain|resten|loput)\b", re.I)


def _written(text, kind):
    """How many of a kind the reply holds, or None when it can't be counted for sure: "Ad 1 .. Ad 3", or one numbered list and no other."""
    have = _seen(text).get(kind)
    if have: return len(have)
    nums = [int(m[1]) for m in map(_TOP.match, text.split("\n")) if m]
    return len(nums) if len(nums) >= 2 and nums == list(range(1, len(nums) + 1)) else None


def whole_reply(text, asked="", shown=False, cuts=()):
    """-> (text, reason). shown: this turn also put a card or a saved piece on screen, so the words needn't hold the piece themselves.
    cuts: the last words of answers that stopped at the length limit and could not be finished."""
    if not isinstance(text, str) or not text.strip() or "```" in text: return text, ""
    if not shown:
        lines = [i for i, l in enumerate(text.split("\n")) if l.strip()]; rows = text.split("\n")
        for k, i in enumerate(lines):
            m = _LEAD_IN.match(rows[i])
            if not m: continue
            after = [rows[j] for j in lines[k + 1:]]
            if after and not (len(after) == 1 and _CLOSER.match(after[0])): continue
            before = "\n".join(rows[:i] + [m["said"] or ""]).rstrip()
            return (before + "\n\n" if before else "") + NOTHING_CAME, "nothing_after" if len(before.split()) < 25 else "last_part_empty"
    if CUT_MARK in text: return text, ""
    end = text.rstrip()[-400:]
    if any(c and c in end for c in cuts): return text.rstrip() + "\n\n" + UNFINISHED, "cut"
    from . import translate, write_ask
    nordic = None if shown or _ASKED_N.search(asked or "") else write_ask.asked_count(asked)
    if nordic and not _OWNS_UP.search(text):   # "skriv 3 annonsrubriker": the note is in the language the body is in now (an English draft is translated whole, later)
        want, word, kind = nordic; have = _written(text, kind)
        if have and 2 <= want <= 30 and have < want:
            line = write_ask.FEWER.get(translate.detect(text)) or "You asked for {want} and this has {have}. Say the word and I'll write the rest ({left})."
            return text.rstrip() + "\n\n" + line.format(want=want, word=word, have=have, left=want - have), "fewer_than_asked"
    m = None if shown else _ASKED_N.search(asked or "")
    if m and not _OWNS_UP.search(text):
        want = _N.get(m[1].lower()) or int(m[1]); word = m[2].lower(); have = _written(text, _singular(word))
        if have and 2 <= want <= 30 and have < want:
            left = want - have
            return text.rstrip() + f"\n\nYou asked for {want} {word} and this has {have}. Say \"write the other {left}\" and I'll add {'it' if left == 1 else 'them'}.", "fewer_than_asked"
    return text, ""
