"""v5 P1-1: "Rewrite ONLY Hook 2 to be punchier" changes that one item and gives the whole set back with everything else as it was.

- asked(text):      the item they named -> {"kind", "n"} or None
- items(text, kind): the labelled items in a reply or a saved piece, whatever way the label is written
- find():           the most recent reply or saved piece in the chat that holds items of that kind
- handle(turn):     the chat turn; False when the message isn't this, so nothing else changes"""
import json
import logging
import re

_log = logging.getLogger("operator_ai.item_edit")

_NUMS = "one two three four five six seven eight nine ten eleven twelve".split()
_ORD = "first second third fourth fifth sixth seventh eighth ninth tenth".split()
_CLASSIC = ("hook", "option", "version", "idea", "line")                                             # always meant a piece of the last reply
_KINDS = _CLASSIC + ("email", "slide", "subject line", "subject", "headline", "ad", "post", "caption", "variation")
_K = r"(?:" + "|".join(k.replace(" ", r"\s+") for k in sorted(_KINDS, key=len, reverse=True)) + r")"
_N = r"(?:\d{1,2}|" + "|".join(_NUMS) + r")"
_VERB = r"(?:re-?write|edit|shorten|revise|change|tighten|improve|fix|redo|punch\s+up|sharpen|lengthen|simplify|make)"
_LEAD = r"^\s*(?:(?:please|now|ok(?:ay)?|great|thanks|can you|could you|would you|i want you to|just|only)[\s,.!]+){0,4}"
_ASK = re.compile(_LEAD + _VERB + r"\s+(?:just\s+|only\s+)?(?:the\s+|my\s+)?(?:(?P<k>" + _K + r")\s*(?:number\s+|no\.?\s*)?#?\s*(?P<n>" + _N + r")|(?P<o>"
                  + "|".join(_ORD) + r"|\d{1,2}(?:st|nd|rd|th))\s+(?P<k2>" + _K + r"))\b(?P<after>[^\n]*)", re.I)
_CONVERT = re.compile(r"^\s*(?:into\s+|to\s+)?an?\s+(?!(?:bit|little|lot|touch|more|less|shorter|longer|stronger|question|statement)\b)", re.I)   # "make post 2 a carousel" is a new piece
_LABEL = re.compile(r"^(?P<lead>[ \t]*(?:>\s*)?(?:[-*\u2022]\s+)?(?:\d{1,2}[.)]\s+)?#{0,6}\s*[*_]{0,3})(?P<k>" + _K + r")\s*(?:number\s+)?#?\s*(?P<n>" + _N
                    + r")\b(?P<sep>[*_]{0,3}(?:\s*_\(changed\)_)?\s*(?:\([^)\n]{1,60}\)\s*)?[:.)\-\u2013\u2014|]?[*_]{0,3}[ \t]*)(?P<rest>[^\n]*)$", re.I)
_NUMBER_FIRST = re.compile(r"^(?P<lead>[ \t]*(?:>\s*)?#{0,6}\s*[*_]{0,3})(?P<n>\d{1,2})[.)]\s*[*_]{0,3}(?P<k>" + _K + r")\b(?P<sep>[*_]{0,3}(?:\s*_\(changed\)_)?\s*[:.)\-\u2013\u2014|]?[*_]{0,3}[ \t]*)(?P<rest>[^\n]*)$", re.I)
_LIST = re.compile(r"^(?P<lead>[ \t]*[*_]{0,2})(?P<n>\d{1,2})(?P<sep>[.)][*_]{0,2}[ \t]+)(?P<rest>[^\n]+)$")
_STOP = re.compile(r"^\s*(?:#{1,6}\s|---+\s*$|\*\*\*+\s*$|\W*(?:next steps?|critique|sources|want me|let me know|would you like|tell me|nothing has been|pick |which (?:one|of))\b)", re.I)
MARK = " _(changed)_"
_SHORT = ("hook", "option", "idea", "line", "subject", "headline", "caption")
_BAD = re.compile(r"\[[^\]\n]{2,}\]|\{[\w_]+\}|\bas an ai\b|\bhere(?:'s| is) (?:the|your|a)\b", re.I)


def _num(s):
    s = (s or "").lower()
    if s in _NUMS: return _NUMS.index(s) + 1
    if s in _ORD: return _ORD.index(s) + 1
    m = re.match(r"\d+", s); return int(m[0]) if m else 0


def _kind(s):
    s = re.sub(r"\s+", " ", (s or "").lower()); return "subject" if s == "subject line" else s


def asked(text):
    t = (text or "").strip()
    if not t or len(t) > 1500 or t.startswith("/") or "[Attached " in t: return None
    m = _ASK.match(t)
    if not m or _CONVERT.match(m["after"] or ""): return None
    n = _num(m["n"] or m["o"])
    if not n or re.match(r"\s*(?:,|and|&|or)\s*(?:\w+\s+)?" + _N + r"\b", m["after"] or "", re.I): return None   # "hooks 2 and 3": more than one item
    return {"kind": _kind(m["k"] or m["k2"]), "n": n}


def _spans(lines, starts, kind):
    """[(n, first line, end line, match)] with each item's own lines, never the notes after the last one."""
    out = []
    for i, (at, n, m) in enumerate(starts):
        end = starts[i + 1][0] if i + 1 < len(starts) else len(lines)
        own = bool(m["rest"].strip()); short = kind in _SHORT; stop = end
        for j in range(at + 1, end):
            if _STOP.match(lines[j]) or (not lines[j].strip() and own and short) or (not lines[j].strip() and short and any(x.strip() for x in lines[at + 1:j])):
                stop = j; break
        while stop > at + 1 and not lines[stop - 1].strip(): stop -= 1
        out.append((n, at, stop, m))
    return out


def items(text, kind):
    """Items labelled with this kind; else, for the general words, a plain numbered list."""
    lines = (text or "").split("\n"); starts = []
    for i, ln in enumerate(lines):
        for rx in (_LABEL, _NUMBER_FIRST):
            m = rx.match(ln)
            if m and _kind(m["k"]) == kind: starts.append((i, _num(m["n"]), m)); break
    if not starts and kind in _CLASSIC + ("headline", "subject", "caption", "variation"):
        for i, ln in enumerate(lines):
            m = _LIST.match(ln)
            if not m: continue
            if starts and int(m["n"]) != starts[-1][1] + 1:
                if len(starts) > 1: break
                starts = []
            if int(m["n"]) == (starts[-1][1] + 1 if starts else 1): starts.append((i, int(m["n"]), m))
        if len(starts) < 2: starts = []
    seen, uniq = set(), []
    for s in starts:   # a table of contents and then the pieces: the later, fuller one is the item
        if s[1] in seen: uniq = [x for x in uniq if x[1] != s[1]]
        seen.add(s[1]); uniq.append(s)
    return _spans(lines, uniq, kind)


def find(history, kind, load=None):
    """-> {"text", "items", "doc"} from the newest assistant message (its words, then its saved pieces) that holds this kind, or None."""
    for h in reversed(history or []):
        if h.get("role") != "assistant": continue
        got = items(h.get("text"), kind)
        if got: return {"text": h["text"], "items": got, "doc": None}
        for card in reversed(h.get("deliverables") or []):
            try: doc = load(card.get("id")) if load else None
            except Exception: doc = None
            if not doc or (doc.get("meta") or {}).get("deck") or kind == "slide": continue   # a designed deck has its own editor
            got = items(doc.get("markdown"), kind)
            if got: return {"text": doc["markdown"], "items": got, "doc": doc}
    return None


def body(text, item):
    n, at, end, m = item; lines = text.split("\n")
    return "\n".join([m["rest"], *lines[at + 1:end]]).replace(MARK.strip(), "").strip()


def put(text, item, new, mark=True):
    """The same text with this item's words replaced; every other line is untouched."""
    n, at, end, m = item; lines = text.split("\n"); new = new.strip()
    head = lines[at][:m.start("rest")].replace(MARK, "").replace(MARK.strip(), "").rstrip()
    first, _, more = new.partition("\n")
    if m["rest"].strip():
        got = [head + " " + first + (MARK if mark else "")] + (more.split("\n") if more else [])
    else:
        got = [head + (MARK if mark else ""), *([""] if at + 1 < end and not lines[at + 1].strip() else []), *new.split("\n")]
    return "\n".join(lines[:at] + got + lines[end:])


def the_set(text, its):
    """The items alone, without the reply's intro and closing lines."""
    lines = text.split("\n"); return "\n".join(lines[its[0][1]:its[-1][2]]).strip()


_SYSTEM = """You edit one item from a set a business owner already has. Return JSON {"text": "..."} with ONLY the new words of that one item.
Do what they ask to that item and nothing else. Keep its meaning, its language, its layout (Subject and body for an email) and every fact in it.
Do not write its label or number, do not add other items, notes, options or an explanation.
Never add a number, price, name, result, guarantee or deadline that isn't in the item, the set or the request. No brackets and no placeholders."""


def _usable(new, old, kind, evidence):
    if not isinstance(new, str) or not new.strip() or _BAD.search(new) and not _BAD.search(old): return False
    if new.strip() == old.strip() or len(new) > max(600, 3 * len(old)): return False
    if items(new, kind): return False
    known = set(re.findall(r"\d[\d,.]*", evidence.replace(",", "")))
    return all(x.rstrip(".") in {k.rstrip(".") for k in known} for x in re.findall(r"\d[\d.]*", new.replace(",", "")))


def write(ask, old, whole, kind):
    from . import guardrails, llm, member_method
    if not (llm.available() or llm._proxied()): return ""
    for attempt in (1, 2):
        try:
            d, _ = member_method.writer_chat((), _SYSTEM, json.dumps({"request": ask[:1200], "item": old[:4000], "the_whole_set": whole[:6000]}, ensure_ascii=False),
                                             json_mode=True, max_tokens=1400, temperature=0.5)
        except (llm.LLMError, ValueError, TypeError) as e:
            _log.warning("item edit attempt %d: %s", attempt, type(e).__name__); continue
        new = d.get("text") if isinstance(d, dict) else None
        if isinstance(new, str):
            new = re.sub(r"^\s*[*_#]*\s*" + _K + r"\s*#?\s*" + _N + r"\s*[*_]*\s*[:.\-\u2013\u2014]\s*[*_]*\s*", "", new.strip(), flags=re.I).strip()
            new = guardrails.redact_deceptive(new)[0].strip()
        if _usable(new, old, kind, " ".join((ask, whole))): return new
        _log.warning("item edit attempt %d: unusable draft", attempt)
    return ""


def _plural(kind, n):
    w = "subject line" if kind == "subject" else kind
    return f"{n} {w}{'' if n == 1 else 's'}"


def handle(turn, user):
    raw = (getattr(turn, "raw_text", "") or getattr(turn, "user_text", "") or "").strip()
    if getattr(turn, "att_kinds", None) or getattr(turn, "edit_job", None): return False
    a = asked(raw)
    if not a: return False
    from . import agent, mbang, request_scope
    kind, n = a["kind"], a["n"]
    if kind == "email" and request_scope.purpose(raw) == "sequence edit": return False   # a saved sequence has its own editor
    owner = agent._ownf(user)
    history = [] if getattr(turn, "discard_context", False) else agent._prior_turns(turn.tid, 60)
    got = find(history, kind, lambda did: mbang.deliverable(did, owner))
    label = ("Subject line" if kind == "subject" else kind.capitalize()) + f" {n}"
    if not got:
        if kind not in _CLASSIC: return False   # "rewrite slide 3" with no slides in the chat belongs to the other editors
        turn.emit({"t": "plan", "how": "answer", "tools": ["answer"]})
        turn.say(f"I can't find a {label} in this chat. Paste the line you want changed and I'll rewrite just that.", pace=False)
        return True
    its = got["items"]; item = next((x for x in its if x[0] == n), None)
    turn.emit({"t": "plan", "how": "answer", "tools": ["answer"]})
    if not item:
        there = "is" if len(its) == 1 else "are"
        turn.say(f"There {there} {_plural(kind, len(its))} in that set, so there's no {label}. Which one should I change?", pace=False)
        return True
    old = body(got["text"], item)
    turn.step("item", status="running", label=f"Rewriting {label}", tool="answer")
    new = write(raw, old, the_set(got["text"], its), kind)
    if not new:
        turn.step("item", status="blocked", label=f"{label} is unchanged", tool="answer")
        turn.say(f"I couldn't rewrite {label} just now, so nothing has changed. Please send the same request again in a minute.", pace=False)
        return True
    shown = put(got["text"], item, new)
    doc = got["doc"]
    if doc:
        ver = mbang._next_version(doc, owner); meta = {k: v for k, v in (doc.get("meta") or {}).items() if k not in ("deck", "ad_package", "ads")}
        meta.update(root=mbang._root_of(doc), parent=doc["id"], version=ver, mode="edit", instruction=raw[:400], ai=True, change_summary=f"{label} rewritten")
        did = mbang.save(user["username"], doc["skill"], mbang._vtitle(doc["title"], ver), doc.get("request") or raw, put(got["text"], item, new, mark=False),
                         doc.get("sources") or [], meta, None, bool(user.get("demo")))
        card = agent._dl(did, owner); turn.deliverables.append(card); turn.emit({"t": "deliverable", **card})
    turn.step("item", status="done", label=f"Rewrote {label}", tool="answer")
    others = len(its) - 1
    rest = "It's the only one in the set." if not others else "The other one is exactly as it was." if others == 1 else f"The other {others} are exactly as they were."
    saved = " I saved it as a new version and kept the original." if doc else ""
    turn.say(f"I changed {label} only. {rest}{saved}\n\n" + the_set(shown, items(shown, kind)), pace=False)
    return True
