"""The last look at anything a person reads (v5 P0-7 / P0-8): no internal marker, no fixed footer with a word missing, and no sentence
with a hole where a guard took an amount or a claim out. It only rewords or removes. It never puts back what a guard removed."""
import re

FOOTER = "Drafted by MBang AI from your profile and what you asked for."
IDENTITY = "I'm MBang AI, an AI assistant for your business."   # voice_style.PROGRAMME_DISCLOSURE
PRINCIPLES = "proven direct-response principles"
AMOUNT = r"[£$€]\s?\d[\d,]*(?:\.\d+)?(?:\s?(?:k|m|million|thousand)\b)?(?:\s*(?:/|\bper\b|\ba\b|\bevery\b)\s*(?:month|mo|year|yr|week|wk|day)\b)?"
NUM_COMMA = r",(?!\d{3}(?!\d))"   # a comma that separates things, never the one inside 4,500
_SENT = re.compile(r"(?<=[.!?])\s+(?=[\"'\u201c(\[A-Z0-9£$€*_])")
_LEAD = re.compile(r"\s*(?:>\s*)*(?:(?:[-*\u2022]|\d{1,3}[.)])\s+)?(?:\*\*[^*\n]{1,60}\*\*:?\s*|(?:[A-Z][\w /&'-]{0,30}):\s+)?")
_FENCE = re.compile(r"^\s*```")

# ------------------------------------------------------------------ markers a guard leaves for another guard
_CLAIM_MARK = re.compile(r"\[\s*(?:rewrite\b|cut:)[^\]\n]*(?:\]|$)", re.I)
_FILL_MARK = re.compile(r"\[\s*(?:slot:|add proof\b)[^\]\n]*(?:\]|$)", re.I)
_ANY_MARK = re.compile(r"\[\s*(?:rewrite\b|cut:|slot:|add proof\b)", re.I)
_KEEP_CLAUSE = re.compile(r"(?:but\s+|and\s+)?(never|do not|don['\u2019]t|only if|unless|not suitable|not for)\b", re.I)
_OPEN = re.compile(r"\[[^\]\n]*$")


def _without_marker(s):
    """One sentence with a marker in it: the safety clause that stands on its own is kept, otherwise the sentence goes."""
    if not _CLAIM_MARK.search(s):
        t = re.sub(r"[ \t]{2,}", " ", _FILL_MARK.sub("", s)).strip()
        return "" if len(re.findall(r"\w+", t)) < 3 or re.search(r"\b(?:a|an|the|of|at|for|with|from|by|to|and|or)\s*[.,;:!?]*$", t, re.I) else re.sub(r"\s+([.,;:!?])(?!\w)", r"\1", t)
    # A stand-alone cut before a separator is not part of the next clause.
    tail = re.sub(r"^\s*(?:\[\s*(?:rewrite\b|cut:)[^\]\n]*\]\s*)+;+\s*", "", s, flags=re.I)
    if tail != s and not _ANY_MARK.search(tail):
        return tail
    lone = re.match(r"\s*(?:\[\s*(?:rewrite\b|cut:)[^\]\n]*\]\s*)+(?=[A-Z\"'\u201c])", s, re.I)
    if lone and s[lone.end():lone.end() + 1].isupper() and not _ANY_MARK.search(s[lone.end():]): return s[lone.end():]   # the marker stood in for a whole sentence; this one is intact
    keep = [p.strip() for p in re.split(NUM_COMMA + r"\s*|;\s*", s) if p.strip() and not _CLAIM_MARK.search(p) and _KEEP_CLAUSE.match(p.strip())]
    if not keep: return ""
    t = re.sub(r"^(?:but|and)\s+", "", ", ".join(keep), flags=re.I).rstrip(" .") + "."
    return t[:1].upper() + t[1:]


def _markers(line):
    if "[" not in line: return line
    if _ANY_MARK.search(line):
        if line.lstrip().startswith("|"):
            return "|".join((" - " if _ANY_MARK.search(c) else c) for c in line.split("|"))
        lead = _LEAD.match(line).group(0)
        if _ANY_MARK.search(lead): lead = ""
        kept = [x for x in (_without_marker(s) if _ANY_MARK.search(s) else s for s in _SENT.split(line[len(lead):])) if x.strip()]
        line = lead + " ".join(kept) if kept else None
        if line is None: return None
    if _OPEN.search(line) and line.count("[") > line.count("]"):   # a placeholder cut off mid-way: the sentence that carries it goes
        lead = _LEAD.match(line).group(0); lead = "" if "[" in lead else lead
        kept = [s for s in _SENT.split(line[len(lead):]) if s.count("[") <= s.count("]")]
        return lead + " ".join(kept) if kept else None
    return line


# ------------------------------------------------------------------ fixed lines and brand words, reworded whole
_WHOLE = (
    (re.compile(r"Drafted by (?:MBang )?AI from your profile and the(?: course playbook)?\."), FOOTER),
    (re.compile(r"\b(built|based|grounded|founded)\s+(on|in)\s+(?:(?:the|our|this)\s+)?(?:programme library|course materials|lessons|programme['\u2019]s (?:method|frameworks)|course playbook|guidance)\b(?!\s+(?:from|of|for|on|in|you|we|below|above)\b)", re.I), r"\1 \2 " + PRINCIPLES),
    (re.compile(r"\b(?:the|a|this|our|your)\s+course playbook\b", re.I), "the approach"),
)
_VERBS = {"is": "are", "has": "have", "was": "were", "does": "do"}
_TEAM_VERB = re.compile(r"\bour team\s+((?:also|always|then|now|only|usually|will\s+)?\s*)(is|has|was|does|(?:help|work|handle|run|build|review|call|get|need|want|know|make|take|manage|offer|provide|use|reply|replie|send|answer|respond|check|follow|deliver|create|love|believe|see|look|set|give|write|plan|test|keep)s)\b", re.I)
_TEAM_AFTER = re.compile(r"\b(with|from|by|for|to|about|of|at|on|via|through|behind|between|meet|join|ask|call|email|contact|message|tell|let|give|show|help|see|trust|have|book)\s+our team\b(?!['\u2019]s)", re.I)


def our_team(t):
    """'our team' in the member's voice: 'with us', 'we help', 'our'. Never 'with we' or 'we is'."""
    if not re.search(r"\bour team\b", t or "", re.I): return t
    cap = lambda m, w: w[:1].upper() + w[1:] if m.group(0)[:1].isupper() else w
    t = re.sub(r"\bour team['\u2019]s\b", lambda m: cap(m, "our"), t, flags=re.I)
    t = _TEAM_AFTER.sub(lambda m: m.group(1) + " us", t)
    def verb(m):
        v = m.group(2).lower(); v = _VERBS.get(v) or ("reply" if v == "replies" else v[:-1])
        return cap(m, "we ") + m.group(1) + v
    t = _TEAM_VERB.sub(verb, t)
    t = re.sub(r"\b(and|or) our team(?=\s*(?:[.,!?;:)]|$))", r"\1 us", t, flags=re.I | re.M)
    return re.sub(r"\bour team\b", lambda m: cap(m, "we"), t, flags=re.I)


# ------------------------------------------------------------------ holes: what is left when an amount or a claim was cut out
_MONEY_WORD = r"(?:revenue|sales|profit|cash|income|bookings|fees|new business)"
_FIX = (
    (re.compile(r"\b(stuck|sitting|plateaued|capped|stalled|hovering)\s+at\s+(with|in|and|or|but|for|while|because)\b", re.I), r"\1 at the same level \2"),
    (re.compile(r"\b(a|one)\s+flat\s+(per|for\s+(?:each|every))\b", re.I), r"\1 flat fee \2"),
    (re.compile(r"\b((?:deliver|generate|produce|drive|earn|add|collect)(?:s|es|ed|ing)?)\s+in\s+(" + _MONEY_WORD + r")\b", re.I),
     lambda m: m.group(0) if re.search(r"\d|\b(?:how much|what|amount)\b", m.string[max(0, m.start() - 60):m.start()], re.I) else f"{m.group(1)} {m.group(2)}"),
    (re.compile(r"\b(divid(?:e|es|ed|ing)\b[^.,;\n]{1,60}?\bby)\s+(and|then|to)\b", re.I), r"\1 your price \2"),
    (re.compile(r"\bHow\s+works\b"), "How it works"), (re.compile(r"\bhow\s+works\b(?=\s*[.:?!\n]|\s*$)"), "how it works"),
    (re.compile(r"\bwith we\b", re.I), "with us"), (re.compile(r"\b(from|by|to|about|for)\s+we(?=\s*(?:[.,!?;:]|$))", re.I), r"\1 us"),
    (re.compile(r"\((?:your|the)\s+(?:webhook\s+)?URL\)", re.I), "your own web address"),
)
_HOLE = re.compile(
    r"\b(?:priced\s+at|at\s+(?:only|just)|for\s+(?:only|just)|a\s+total\s+of|the\s+price\s+of|more\s+than|less\s+than)\s+(?:and|or|but|per)\b|\bup\s+to\s+per\b|\bcosts\s+(?:only\s+|just\s+)?per\s+(?:day|week|month|year|person|lead|click|head|seat)\b(?=\s*(?:[.,!?;:]|$))"
    r"|\b(?:the|an|your|our|my)\s*[.!?;](?=\s|$|[\"'\u201d*_])|\b(?:a|the|an|of|at|for|with|from|by|to|and|or)[ \t]+[.!?;,](?=\s|$)"
    r"|\bflat\s+(?:and|with|to|or)\b|\bfrom\s+to\b(?!\s*(?:do|be)\b)", re.I)


_ENTITY = re.compile(r"&(?:#\d{1,7}|#x[0-9a-f]{1,6}|[a-z][a-z0-9]{1,31});", re.I)


def decode(text):
    """A5: "Terms &amp; Conditions" as a person reads it. The semicolon is required, so a link's "&copy=2" is left alone. Twice, because pages
    are often encoded twice. Used where text comes in (page, PDF, Word file) and where a reply or a slide goes out; HTML escapes when it renders."""
    if not isinstance(text, str) or "&" not in text: return text
    import html
    for _ in range(2): text = _ENTITY.sub(lambda m: html.unescape(m[0]), text)
    return text.replace("\u00a0", " ")


def decode_reply(text):
    """The same for a reply, leaving fenced code as it was written."""
    if not isinstance(text, str) or "&" not in text: return text
    return "".join(p if i % 2 else decode(p) for i, p in enumerate(re.split(r"(```.*?(?:```|$))", text, flags=re.S)))


_key = lambda m: re.sub(r"\s+", " ", m.group(0).lower()).strip()


def holes(text):
    """The holes in a piece of text, as short lower-case strings."""
    from . import completeness
    out = set(completeness.broken_joints(text))
    for rx in [r for r, _ in _FIX] + [_HOLE]: out |= {_key(m) for m in rx.finditer(text or "")}
    return out


def _holes(line, had):
    for rx, rep in _FIX:
        if not ({_key(m) for m in rx.finditer(line)} & had): line = rx.sub(rep, line)
    bad = lambda s: {_key(m) for m in _HOLE.finditer(s)} - had
    if line.lstrip().startswith("|") or not bad(line): return line
    lead = _LEAD.match(line).group(0)
    kept = [s for s in _SENT.split(line[len(lead):]) if not bad(s)]
    return lead + " ".join(kept) if kept else None


def without_amount(s):
    """A sentence with its money amounts taken out and the grammar closed up, or '' when nothing sensible is left."""
    a = AMOUNT
    s = re.sub(rf"\b(divid(?:e|es|ed|ing)\b[^.,;\n]{{1,60}}?\bby)\s+{a}", r"\1 your price", s, flags=re.I)
    s = re.sub(rf"\b(stuck|sitting|plateaued|capped|stalled|hovering)\s+at\s+{a}", r"\1 at the same level", s, flags=re.I)
    s = re.sub(rf"{a}\s+in\s+(?={_MONEY_WORD}\b)", "", s, flags=re.I)
    s = re.sub(rf"\s*\b(?:for|at|from|of|only|just|costs?|is|priced\s+at)(?:\s+(?:only|just|a|a\s+flat|the\s+flat|around|about))*\s+{a}(?:\s+(?:per|each|a)\s+[a-z]+)?", "", s, flags=re.I)
    s = re.sub(rf"\s*{a}", "", s)
    s = re.sub(r"[ \t]{2,}", " ", re.sub(r"\s+([.,;:!?])(?!\w)", r"\1", s)).strip()
    return "" if holes(s) or len(re.findall(r"\w+", s)) < 2 else s


def without_refs(text):
    """Remove internal references and their empty grammatical containers."""
    if not text or "[" not in text: return text
    refs = r"(?:[ \t]*\[(?:S|E)\d+\](?!\())+"
    def line(s):
        if not re.search(refs, s, re.I): return s
        s = re.sub(r"(?i)[ \t]+\b(?:on|in|for|at|to|from|with|by)" + refs + r"(?=[ \t]*(?:[.,;:!?]|$))", "", s)
        s = re.sub(refs, "", s, flags=re.I)
        return None if re.fullmatch(r"\s*(?:\d+[.)]|[-*])\s*[.]?\s*", s) else s
    return "\n".join(clean for s in text.split("\n") if (clean := line(s)) is not None)


def finish(text, original=""):
    """text with no markers, no broken fixed line and no holes. A list that lost an item is renumbered. Code is left alone."""
    if not text or not isinstance(text, str): return text
    had = holes(original) if original else set()
    out, code, dropped = [], False, False
    for line in text.split("\n"):
        if _FENCE.match(line): code = not code; out.append(line); continue
        if code or not line.strip(): out.append(line); continue
        new = line
        if IDENTITY in new: out.append(new); continue   # the approved identity line keeps its exact words
        for rx, rep in _WHOLE: new = rx.sub(rep, new)
        new = _markers(new)
        if new is not None: new = _holes(new, had)
        if new is None or (new != line and not re.search(r"\w", new)): dropped = True; continue
        out.append(new)
    t = "\n".join(out)
    if dropped:
        from .meaning_guard import tidy_numbering
        t = re.sub(r"\n{3,}", "\n\n", tidy_numbering(t))
        try:
            from . import completeness
            t = completeness.drop_emptied_labels(t, text)
        except Exception: pass
    return t
