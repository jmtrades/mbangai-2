"""meaning_guard (Package 03): a stylistic or source-pointer clean-up must never delete meaning.

Member-facing text passes through several transforms that DROP whole lines or sentences (claim/promise/proof/outcome scrubs,
promise-example filters, pointer removal). The historical RED: "Review follow-up, as explained in your SOP, but never contact
people who opted out." was published as "Review follow-up." The source pointer went, and the opt-out rule went with it.

This module is the publisher-side check that runs AFTER a transform and compares the result with what went in:

  protected(text)            -> the clauses that carry meaning a clean-up must keep: negations / opt-outs, conditions, warnings and
                                risk terms, numbers with units / currency / percentages / durations, budgets, retention and consent
                                rules, speaker attributions ("the client said", "Rep:").
  preserve(original, transformed, *, hold=True, rescrub=None) -> (text, report)
                                every protected clause of `original` that was DELETED from `transformed` is put back. A sentence the
                                scrubbers rewrote in place is compared on its protected clauses, not its words: it counts as kept while
                                it still carries every hard protected term (negation, opt-out, number, budget, retention, warning,
                                attribution) that sat outside a banned fragment; a lost bare condition word ('after' -> 'afterwards')
                                or a lost banned fragment (fake urgency, time-to-result, fake £ target) is the scrubber's intended
                                rewrite. Only an outright deletion, or a cut that removed such a term, is restored: the sentence (or table
                                cell) that carried it is restored with ONLY bare source pointers removed ("[S3]", "as explained in your
                                SOP", "per the lesson", "the course says", "see module 3"). When that sentence also carries a genuinely
                                banned fragment (income promise, guarantee, invented proof or outcome claim) and hold=True, the clause
                                stays and the banned fragment becomes a placeholder in the existing convention ("[rewrite: no income
                                claim]"); report["held"] is then True. A sentence that teaches a deceptive tactic is never restored
                                (report["dropped_deceptive"]). `rescrub` is the caller's own non-dropping clean-up (names, persona,
                                tidy); it is re-applied to a restored sentence as long as the clause survives it.
                                The result never carries fewer protected clauses than the original (report["missing"] lists any that
                                could not be kept, which is only ever the deceptive ones).
  strip_pointers(text)       -> the pointer removal on its own (used by the coach for the default source-free member answer).
  preserve_final(original, transformed, **kw) -> text only: run ONCE on the completed text.

Streaming (StreamGuard below): a delta is never shown raw. Text is buffered to the next SEGMENT boundary (paragraph, line, or sentence end
outside lists / tables / code), and only the guarded segment (transform -> preserve -> member constraints) is emitted. Segment boundaries
depend only on the text, never on how it was chunked, so guard_text(whole) == concatenation of the streamed output, whatever the token
splits ("do" + " not", "$1," + "500", "un" + "less"). A clause is therefore never shown before the scrub that could have cut it has run.
Member constraints (opt-outs / limits the member saved in memory) are protected too: honour() replaces an output sentence that
recommends what the member ruled out with a note that repeats their rule, so the opt-out survives every planner, stream and publisher.
Code blocks (``` fences) and headings (# ...) are never changed or inserted into.
Deterministic: the same inputs give the same output, and preserve_final(o, preserve_final(o, t)) == preserve_final(o, t).
"""
import re

# ---------------------------------------------------------------- source pointers
_SRC = r"(?:SOPs?|lessons?|modules?|courses?|trainings?|materials?|playbooks?|programmes?|programs?|notes?|videos?|breakdowns?|classes|sessions?|guides?|handbooks?|units?|chapters?|sections?|transcripts?)"
_SRC_SAYS = r"(?:SOPs?|lessons?|modules?|courses?|trainings?|materials?|playbooks?|programmes?|programs?|videos?|breakdowns?|transcripts?)"
_VERB = r"(?:says?|said|teach(?:es)?|taught|tells?\s+(?:you|us)|recommends?|covers?|explains?|shows?|states?|puts?\s+it|calls?\s+(?:this|it)|makes?\s+(?:this|it)\s+clear)"
REF = re.compile(r"[ \t]*\[(?:[SE]\d{1,2})(?:\s*[,;]\s*[SE]\d{1,2})*\]")
POINTERS = [
    re.compile(r",?\s*\b(?:as|like|just\s+as)\s+(?:the|your|this|that|our|my|his)\s+(?:[\w-]+\s+){0,2}?" + _SRC_SAYS + r"\s+" + _VERB + r"\b,?", re.I),
    re.compile(r"\s*\((?:see|cf\.?|ref\.?|from|source:?)?\s*(?:the\s+|your\s+)?" + _SRC + r"\s*[\w#.:-]{0,12}\s*\)", re.I),
    re.compile(r",?\s*\b(?:as|like|just\s+as)\s+(?:(?:it'?s|it\s+is|it\s+was|is|was|we|I|you)\s+)?(?:explained|described|covered|taught|shown|set\s+out|laid\s+out|noted|outlined|mentioned|discussed|detailed|walked\s+through)\s+(?:in|by|on|during)\s+(?:your|the|this|that|our|my|his|her)?\s*(?:[\w-]+\s+){0,2}?" + _SRC + r"(?:\s+\d+)?\b", re.I),
    re.compile(r",?\s*\b(?:per|according\s+to|in\s+line\s+with|as\s+per)\s+(?:your|the|this|that|our|my|his)?\s*(?:[\w-]+\s+){0,2}?" + _SRC + r"(?:\s+\d+)?\b", re.I),
    re.compile(r"\b(?:the|your|this|that|our|his)\s+(?:[\w-]+\s+){0,2}?" + _SRC_SAYS + r"(?:\s+\d+)?\s+" + _VERB + r"\s*(?:that\s+|:\s*)?", re.I),
    re.compile(r",?\s*\b(?:see|cf\.?)\s+(?:the\s+)?" + _SRC + r"\s*[\w#.-]{0,12}(?:\s+for\s+(?:more|details|the\s+full\s+[\w-]+))?", re.I),
    re.compile(r",?\s*\bin\s+(?:the\s+)?(?:lesson|module|SOP|video|unit|chapter|section)\s+\d+\b,?", re.I),
]

def _tidy(s):
    s = re.sub(r"\s+,", ",", s)
    s = re.sub(r",(\s*,)+", ",", s)
    s = re.sub(r"\(\s*\)", "", s)
    s = re.sub(r"\s+([.!?;:])", r"\1", s)
    s = re.sub(r"^\s*[,;:]\s*", "", s)
    s = re.sub(r"[ \t]{2,}", " ", s).strip()
    return re.sub(r"(^|[.!?]\s+)([a-z])", lambda m: m.group(1) + m.group(2).upper(), s)

def strip_pointers(text):
    """Remove bare source pointers ([S3], 'as explained in your SOP', 'per the lesson', 'the course says', 'see module 3') and nothing else.
    Line structure, code blocks and headings are kept as they are."""
    out, code = [], False
    for line in (text or "").split("\n"):
        if line.strip().startswith("```"): code = not code; out.append(line); continue
        if code or line.lstrip().startswith("#"): out.append(line); continue
        lead = _LEAD.match(line).group(0); body = line[len(lead):]
        body = REF.sub("", body)
        for rx in POINTERS: body = rx.sub("", body)
        out.append(lead + _tidy(body) if body.strip() else (lead.rstrip() if lead.strip() else ""))
    return tidy_numbering("\n".join(out))


_EMPTY_ITEM = re.compile(r"(?m)^[ \t]*(?:[-*•]|\d{1,2}[.)])[ \t]*\n?(?=^|\Z)")
_INLINE_EMPTY = re.compile(r"(?m)(?:^|(?<=[.!?:] ))(\d{1,2})\.\s+\d{1,2}\.(?=\s)")
_NUM_LINE = re.compile(r"^(\s*)(\d{1,2})([.)])(\s+)")


def tidy_numbering(text):
    """t936u: a list item whose only content was a source pointer left '3.' on its own line, or '3. 4. Add risk reversal' inline.
    Empty items go and the numbers that follow close up; nothing else changes. Code blocks are left alone."""
    if not isinstance(text, str) or not text or not re.search(r"\d[.)]", text): return text
    if "```" in text: return text
    t = _EMPTY_ITEM.sub("", text)
    t = _INLINE_EMPTY.sub(lambda m: m.group(1) + ".", t)
    out, want = [], None
    for line in t.split("\n"):
        m = _NUM_LINE.match(line)
        if m:
            n = int(m.group(2))
            if want is None: want = n
            if n != want: line = f"{m.group(1)}{want}{m.group(3)}{m.group(4)}" + line[m.end():]
            want += 1
        elif line.strip() and not line.startswith((" ", "\t")): want = None
        out.append(line)
    return "\n".join(out)

# ---------------------------------------------------------------- protected clauses
_LEAD = re.compile(r"^\s*(?:(?:[-*•>]|\d{1,2}[.)])\s+)?")
_SENT = re.compile(r"(?<=[.!?])\s+(?=[A-Z\[\"'(£$€\d])")
_NEG = r"\b(?:never|not|no|none|nothing|nobody|neither|nor|without|cannot|except|excluding|stop|avoid|refuse\w*|forbid\w*|prohibit\w*|banned|must|mandatory|required?|always|only)\b"
_OPT = r"\b(?:opt(?:ed|s)?[- ]?out|opt(?:ed|s)?[- ]?in|unsubscrib\w+|do\s+not\s+contact|dnc|blocked|withdr\w+\s+consent|asked\s+not\s+to)\b"
_COND = r"\b(?:if|unless|when|whenever|until|till|once|as\s+long\s+as|provided|providing|in\s+case|otherwise|before|after)\b"
_WARN = r"\b(?:warning|caution|careful|beware|risk\w*|danger\w*|illegal|unlawful|against\s+(?:the\s+)?(?:rules|policy|policies|law|terms)|penalt\w+|fine[sd]?|compliance|compliant|gdpr|consent\w*|permission|permitted|liable|liability|sensitive|legal|lawful|asa|cap\s+code)\b"
_NUM = (r"[£$€]\s?\d[\d,.]*\s?[kKmM]?\b|\b\d[\d,.]*\s?(?:%|percent|per\s+cent)|\b\d[\d,.]*\s?[kK]\b"
        r"|\b\d+(?:\.\d+)?(?:\s*[-–]\s*\d+(?:\.\d+)?)?\s*(?:days?|weeks?|months?|years?|hours?|hrs?|minutes?|mins?|seconds?|secs?|x|times|calls?|leads?|clients?|patients?|people|seats?|spots?|emails?|messages?|texts?|touches|follow[- ]?ups?|posts?|ads?|pounds|dollars|euros|per\s+\w+|a\s+(?:day|week|month))\b"
        r"|\b\d{1,3}(?:,\d{3})+\b|\b\d{2,}(?:\.\d+)?\b|\b\d\.\d+\b")
_BUDGET = r"\b(?:budgets?|spend(?:ing)?|capped|caps?|max(?:imum)?|minimum|at\s+most|no\s+more\s+than|at\s+least|up\s+to|limits?|limited|ceiling|per\s+day|daily|per\s+month|monthly|weekly|per\s+week)\b"
_RETAIN = r"\b(?:retain\w*|retention|keep\s+(?:it|them|records?|data|the\s+\w+)\s+(?:for|until)|delete\w*|erase\w*|purge\w*|privacy|data\s+protection|unsubscribe\s+link|archive\w*|refund\w*|cancel\w*)\b"
_ATTR = (r"\b(?:the\s+)?(?:client|customer|prospect|rep|lead|member|owner|coach|caller|buyer|student|they|he|she|team)\s+(?:said|says|told\s+(?:me|us|you)|asked|wrote|replied|mentioned|insisted|confirmed|declined|agreed|refused)\b"
         r"|^\s*(?:client|customer|rep|prospect|lead|owner|coach|caller|setter|closer|buyer|student|team)\s*:")
# A restricting condition ('unless they consent', 'only if', 'as long as') is HARD: losing it changes who/when the advice applies to.
# A bare 'if / when / after' stays a soft condition (PLAIN_TERMS rewrites 'after the structure' -> 'afterwards' on purpose).
_STRICT = r"\b(?:unless|provided\s+(?:that|they|you)|providing|as\s+long\s+as|so\s+long\s+as|on\s+condition|only\s+(?:if|when|after|once))\b"
KINDS = [("negation", re.compile(_NEG, re.I)), ("opt_out", re.compile(_OPT, re.I)), ("strict_condition", re.compile(_STRICT, re.I)), ("condition", re.compile(_COND, re.I)), ("warning", re.compile(_WARN, re.I)),
         ("number", re.compile(_NUM, re.I)), ("budget", re.compile(_BUDGET, re.I)), ("retention", re.compile(_RETAIN, re.I)), ("attribution", re.compile(_ATTR, re.I | re.M))]
_CONTR = [("won't", "will not"), ("can't", "cannot"), ("shan't", "shall not"), ("n't", " not"), ("'ll", " will"), ("'re", " are"), ("'ve", " have"), ("'d", " would"), ("'m", " am"),
          ("it's", "it is"), ("that's", "that is"), ("there's", "there is"), ("here's", "here is"), ("what's", "what is"), ("let's", "let us")]
_STOP = {"the", "a", "an", "and", "or", "to", "of", "in", "on", "at", "for", "with", "by", "is", "are", "be", "it", "this", "that", "your", "you", "them", "they", "their", "our", "we", "i", "as", "so", "then"}

def _norm(s):
    s = (s or "").lower().replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    for a, b in _CONTR: s = s.replace(a, b)
    s = REF.sub("", s)
    for rx in POINTERS: s = rx.sub("", s)
    s = re.sub(r"(?<=\d)[,.](?=\d)", "", s)
    s = re.sub(r"([£$€])\s?(?=\d)", r"\1 ", s)
    s = re.sub(r"\[[^\]\n]{0,120}\]", " [] ", s)   # a placeholder is one token
    s = re.sub(r"[^\w£$€%\[\]]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()

def _tokens(s): return set(_norm(s).split())
def _content(s): return {t for t in _tokens(s) if t not in _STOP and t != "[]"}

HARD = {"negation", "opt_out", "strict_condition", "number", "budget", "retention", "warning", "attribution"}   # a lost one of these is a meaning loss; a bare condition word ('after' -> 'afterwards') is not

def _triggers(clause, sentence=None):
    """(kinds, trigger tokens, required tokens) for one clause. `required` = the HARD trigger tokens that lie outside any banned fragment of
    the carrying sentence: those are what a rewritten-in-place sentence must still carry. A clause whose only protected terms sit inside
    a banned fragment (the number in 'lose 10kg in 8 weeks', the £75 in a fake target) has nothing a clean-up must keep."""
    kinds, toks, req = [], set(), set()
    sentence = sentence or clause
    off = sentence.find(clause) if clause in sentence else 0
    clause = re.sub(r"\[[^\]\n]{0,160}\]", lambda m: " " * len(m.group(0)), clause)   # an existing fill-in is not a clause to keep
    try: banned = _spans(sentence, exclusion=True)
    except Exception: banned = []
    for kind, rx in KINDS:
        for m in rx.finditer(clause):
            kinds.append(kind); toks |= _tokens(m.group(0))
            a = off + m.start()
            if kind in HARD and not any(x <= a < y for x, y, _p in banned): req |= _tokens(m.group(0))
    return kinds, toks, req

def _units(text):
    """Protected units of a text: dicts with line index, the carrying sentence/cell, the clause, kinds, trigger tokens. Code and headings skipped."""
    units, code = [], False
    for li, line in enumerate((text or "").split("\n")):
        if line.strip().startswith("```"): code = not code; continue
        if code or line.lstrip().startswith("#") or not line.strip(): continue
        if line.lstrip().startswith("|"):
            for ci, cell in enumerate(line.split("|")):
                if not cell.strip() or re.fullmatch(r"\s*:?-{2,}:?\s*", cell): continue
                for cl in re.split(r";\s+", cell.strip()):
                    kinds, toks, req = _triggers(cl, cell.strip())
                    if kinds: units.append({"line": li, "sentence": cell.strip(), "clause": cl.strip(), "kinds": kinds, "triggers": toks, "required": req, "cell": ci, "table": True})
            continue
        body = line[len(_LEAD.match(line).group(0)):]
        for sent in _SENT.split(body):
            if not sent.strip(): continue
            for cl in re.split(r";\s+|\s+—\s+|\s+-\s+", sent):
                kinds, toks, req = _triggers(cl, sent)
                if kinds: units.append({"line": li, "sentence": sent.strip(), "clause": cl.strip(), "kinds": kinds, "triggers": toks, "required": req, "table": False})
    return units

def protected(text):
    """The clauses of `text` a clean-up must keep (deduplicated, in order of appearance)."""
    return list(dict.fromkeys(u["clause"] for u in _units(text)))

# ---------------------------------------------------------------- banned fragments (hold, never delete)
INCOME_PH, GUAR_PH, CLAIM_PH, OUTCOME_PH, PROOF_PH, URGENCY_PH = "[rewrite: no income claim]", "[rewrite: no guarantee]", "[rewrite: no unverified claim]", "[rewrite: no outcome claim]", "[add proof: a real, verifiable number]", "[rewrite: no false urgency]"
# Continuation of an amount: more digits (a comma/point only BETWEEN digits), an optional k/m suffix, an optional unit
# ("1,500", "2.5k", "per month", "/mo"). It never consumes trailing punctuation or a bare space before an unrelated word.
_EXTEND = re.compile(r"(?:[.,]?\d+)*(?:\s?[kKmM]\b)?(?:\s*(?:/|per|a|an)\s*(?:month|mo|year|yr|week|wk|day)\b)?")
_CLAUSE_BREAK = re.compile(r"[;:]|,?\s+\b(?:unless|if|but|and|when|whenever|until|except|because|so|while|after|before|only)\b", re.I)   # a bare comma is not a break: 'only 3 spots left, closes tonight' is one urgency line; a semicolon is
_DISCUSSED = re.compile(r"\b(?:never|don'?t|do\s+not|avoid|stop|not|no|without|drop|remove|cut|delete|replace|swap|instead\s+of|banned|forbidden|can'?t|cannot|mustn'?t|shouldn'?t)\b[^.!?\n]{0,50}$|(?<![A-Za-z])[\"'“‘][^\"'”’\n]{0,60}$", re.I)   # an apostrophe inside a word ("you'll") is not a quote
def _discussed(s, start): return bool(_DISCUSSED.search(s[max(0, start - 70):start]))

def _spans(s, exclusion=False):
    """Banned fragments of a sentence as merged (start, end, placeholder) spans. Coaching ABOUT a banned phrase ('never write guaranteed')
    is left alone. exclusion=True adds the publisher's in-place rewrites (time-to-result promises, fake £ targets, fake wiring, payback
    lines, testimonial lines): a protected term inside one of those is the scrubber's business, not a meaning loss."""
    global HOLDABLE
    from . import mbang, guardrails
    if HOLDABLE is None: HOLDABLE = _holdable()
    spans = []
    if exclusion:
        for m in mbang._TIMEBOX.finditer(s): spans.append((m.start(), m.end(), OUTCOME_PH))
        try:
            from . import agent as _ag
            for rx in (_ag.FAKE_TARGET, _ag.FAKE_TARGET2, _ag.FAKE_WIRE, _ag.FAKE_DELIVER, _ag.PAYBACK, _ag.TESTI):
                for m in rx.finditer(s): spans.append((m.start(), m.end(), CLAIM_PH))
        except Exception: pass
    for rx in (mbang.INCOME, mbang.PROMISE):
        for m in rx.finditer(s):
            end = m.end() + _EXTEND.match(s, m.end()).end() - m.end() if _EXTEND.match(s, m.end()) else m.end()
            spans.append((m.start(), end, GUAR_PH if "guarant" in m.group(0).lower() else INCOME_PH))
    for f in guardrails.scan(s):
        if f["group"] != "claims": continue
        if f["rule"] == "performance claim":
            from . import claim_check
            if guardrails.measured_ratio(f["match"], claim_check.WORKED.get()):
                continue
        ph = GUAR_PH if f["rule"] == "guarantee" else INCOME_PH if ("income" in f["rule"] or "promise" in f["rule"] or "result" in f["rule"]) else CLAIM_PH
        spans.append((f["at"], f["at"] + len(f["match"]), ph))
    for m in mbang.OUTCOME.finditer(s):
        if not mbang.NEG.search(s[:m.start()]) and not mbang._own_offer(s, m.start(), m.end()): spans.append((m.start(), m.end(), OUTCOME_PH))
    for m in mbang.PROOFLINE.finditer(s): spans.append((m.start(), m.end(), PROOF_PH))
    def _short(a, b):   # a scarcity match runs to the end of the sentence: stop it at the first clause break so 'unless they have paid' survives
        m = _CLAUSE_BREAK.search(s, a, b)
        return (a, m.start()) if m and m.start() > a else (a, b)
    for rx in (mbang.URGE, mbang.LASTCH, mbang.GONE):   # invented scarcity ('only 3 spots left, closes tonight'): its number is not a fact to keep
        for m in rx.finditer(s):
            if m.group(0).strip(): spans.append((*_short(m.start() + (len(m.group(0)) - len(m.group(0).lstrip())), m.end()), URGENCY_PH))
    for f in guardrails.deception_flags(s):   # blanket guarantee / income figure / fake scarcity: held; a real deceptive tactic is never restored (see _deceptive)
        if f["rule"] in HOLDABLE: spans.append((*_short(f["at"], f["at"] + len(f["match"])), HOLDABLE[f["rule"]]))
    def _ext(a, b, p):   # a claim regex often stops at the first digit or mid-word ('a mo'): take the whole amount, period and word with it
        m = _EXTEND.match(s, b); b = m.end() if m else b
        if b < len(s) and b > 0 and s[b - 1].isalnum() and s[b].isalnum(): b += re.match(r"\w*", s[b:]).end()
        while b > a and s[b - 1].isspace(): b -= 1
        if a > 0 and s[a].isdigit() and s[a - 1] in "$£€": a -= 1   # the amount's own currency sign goes with it: no bare "$" is left in front of the next word
        return (a, b, p)
    spans = sorted((_ext(a, b, p) for a, b, p in spans if exclusion or not _discussed(s, a)), key=lambda x: (x[0], -x[1]))
    merged = []   # overlapping matches ('our clients have made' + 'made £100k') become ONE placeholder
    for a, b, p in spans:
        if merged and a <= merged[-1][1]: merged[-1][1] = max(merged[-1][1], b)
        else: merged.append([a, b, p])
    return [tuple(x) for x in merged]

def _hold(s, mode=True):
    """mode=True: each banned fragment becomes its placeholder ("[rewrite: no income claim]"); mode="soften": the fragment is removed
    cleanly with no bracket (chat replies never show a fill-in). Returns (text, held)."""
    merged = _spans(s)
    if merged:
        from .member_data_guard import image_spans
        quotes = image_spans(s)
        merged = [(a,b,p) for a,b,p in merged if not any(q["start"] <= a and b <= q["end"] for q in quotes)]
    if not merged: return s, False
    if mode == "soften":   # v6 P0-4: the words that only introduced the claim go with it ("a section with a guarantee." -> "a section.")
        from . import claim_clean
        if re.search(r"\?[\"'”’*_)]*\s*$", s): return s, False   # "Is this guaranteed?" asks, it doesn't claim
        t = s
        for a, b, _p in reversed(merged): t = claim_clean.cut(t, a, b)
        return _tidy(re.sub(r"^\W+", "", t)), True
    out, last = [], 0
    for a, b, p in merged:
        out.append(s[last:a]); out.append(p)
        last = b
    out.append(s[last:])
    t = re.sub(r"\s+([.!?,;])", r"\1", re.sub(r"[ \t]{2,}", " ", "".join(out))).strip()
    return t, True

def _holdable():
    from . import guardrails as g
    return {g.T_INCOME: INCOME_PH, g.T_GUAR: GUAR_PH, g.T_SCARCE: URGENCY_PH}
HOLDABLE = None
def _deceptive(s):
    """The deceptive tactic a sentence teaches (planted questions, made-up names, fake testimonials, invented credentials, bought followers,
    safety rules), or None. A guarantee, income figure or false-urgency line is NOT in this set: those are held with a placeholder."""
    global HOLDABLE
    try:
        from . import guardrails
        if HOLDABLE is None: HOLDABLE = _holdable()
        for f in guardrails.deception_flags(s):
            if f["rule"] not in HOLDABLE: return f["rule"]
    except Exception:
        return None
    return None

# ---------------------------------------------------------------- presence
def _present(unit, forms, t_norm, t_sents):
    """A unit is present when (a) one of its forms (clause / pointer-stripped / held / softened) is a normalised substring of the text;
    (b) it has no `required` term (its protected words all sat inside a banned fragment the scrubber may rewrite or drop); or (c) a
    sentence of the text sharing at least half its content words still carries every required term (a rewrite in place keeps its
    protected clauses, whatever else changed), or carries a [placeholder] plus every non-numeric required term (an explicit hold).
    Only an outright deletion, or a cut that took a required clause with it, counts as missing."""
    for f in forms:
        if f and f in t_norm: return True
    req = unit.get("required", set())
    if not req: return True
    content = _content(unit["clause"]) or {"\x00"}
    words = {t for t in req if not re.match(r"^[£$€]?\d", t) and t not in ("£", "$", "€")}
    for toks in t_sents:
        if not toks: continue
        share = len(content & toks) / len(content)
        if req <= toks and share >= 0.5: return True
        if "[]" in toks and words <= toks and share >= 0.5: return True
    return False

def _forms(unit):
    s, c = unit["sentence"], unit["clause"]
    fs = [_norm(c), _norm(strip_pointers(c)), _norm(strip_pointers(s))]
    for mode in (True, "soften"):
        hs, _h = _hold(strip_pointers(s), mode); fs.append(_norm(hs))
        hc, _h = _hold(strip_pointers(c), mode); fs.append(_norm(hc))
    return [f for f in fs if f]

def _sent_tokens(text):
    out = []
    for line in (text or "").split("\n"):
        if line.lstrip().startswith("|"):
            out.extend(_tokens(c) for c in line.split("|") if c.strip())
            out.append(_tokens(line))
        else:
            body = line[len(_LEAD.match(line).group(0)):]
            out.extend(_tokens(s) for s in _SENT.split(body) if s.strip())
            out.append(_tokens(body))
    return out

_LABEL = re.compile(r"^\s*(?:[-*]\s+|\d{1,2}[.)]\s+)?\*\*([^*\n]{1,40}?):?\*\*:?")
def _label(line):
    m = _LABEL.match(line or "")
    return m.group(1).strip().lower() if m else None

def _best_line(o_line, t_lines, used):
    """Index of the transformed line most like the original line (token overlap >= 0.4 of the smaller set), or None."""
    ot = _content(o_line)
    if not ot: return None
    best, score = None, 0.0
    olab = _label(o_line)
    for i, tl in enumerate(t_lines):
        if tl.strip().startswith("#") or tl.strip().startswith("```") or not tl.strip(): continue
        tlab = _label(tl)
        if olab and tlab and olab != tlab: continue   # '**Primary text:**' never lands inside the '**Hook:**' line
        tt = _content(tl)
        if not tt: continue
        sc = len(ot & tt) / min(len(ot), len(tt))
        if sc > score or (sc == score and best in used and i not in used): score, best = sc, i
    return best if score >= 0.4 else None

# ---------------------------------------------------------------- preserve
def preserve(original, transformed, *, hold=True, rescrub=None, only=None, verify_restored=False):
    """See the module docstring. hold=True: a banned fragment in a restored sentence becomes its placeholder; hold="soften": it is removed
    with no bracket (chat replies); hold=False: restored verbatim (owner views). Returns (text, report);
    report = {"restored": [...], "held": bool, "missing": [...], "dropped_deceptive": [...]}."""
    report = {"restored": [], "held": False, "missing": [], "dropped_deceptive": []}
    original, transformed = original or "", transformed or ""
    units = _units(original)
    if only is not None: units = [u for u in units if only(u)]   # a publisher with its own deliberate deletions restores only these units
    if not units or original == transformed: return transformed, report
    o_lines, out = original.split("\n"), (transformed.split("\n") if transformed.strip() else [])
    t_norm, t_sents = _norm(transformed), _sent_tokens(transformed)
    missing = [u for u in units if not _present(u, _forms(u), t_norm, t_sents)]
    if not missing: return transformed, report
    mapping, used = {}, set()   # original line -> transformed line
    for li, ol in enumerate(o_lines):
        if not ol.strip() or ol.lstrip().startswith(("#", "```")): continue
        b = _best_line(ol, out, used)
        if b is not None: mapping[li] = b; used.add(b)
    done, numbered = set(), False
    for u in missing:
        key = (u["line"], u.get("cell"), u["sentence"])
        if key in done: continue
        done.add(key)
        S = u["sentence"]
        tactic = _deceptive(S)
        if tactic: report["dropped_deceptive"].append(S); continue
        R = strip_pointers(S)
        if hold:
            R, h = _hold(R, hold)
            if h: report["held"] = True
        if verify_restored and R:
            from . import claim_check, output_guard
            # Assess the intact sentence before a partial deletion leaves an orphan number.
            if claim_check._STORY3.search(S) and claim_check.RESULT in output_guard.guard(S)[1]:
                R = " ".join(part for part in re.split(r"(?:,(?!\d{3}(?!\d))|;)\s*(?:but\s+)?", S, flags=re.I)
                             if re.match(r"(?:never|do not|don't|only if|unless|not suitable|not for)\b", part, re.I))
                if not R:
                    continue
        if verify_restored and R and hold == "soften":
            # Check only the candidate, after removing deceptive language.
            # An independent opt-out clause survives a rejected claim.
            clean, _, removed = output_guard.guard(R)
            # A banned fragment cut out of the middle can leave a sentence with a hole in it ("who want to of fat"): never restored.
            from . import clean_text as _ct
            if removed or not clean.strip() or (_ct.holes(clean) - _ct.holes(S)):
                clean = " ".join(part for part in re.split(r"(?:(?:,(?!\d{3}(?!\d))|;)\s*(?:but\s+)?|\s+but\s+)", R, flags=re.I)
                                 if re.match(r"(?:never|do not|don't|only if|unless)\b",part,re.I)
                                 and output_guard.guard(part)[0] == part)
            R = clean.strip()
            if not R:
                continue
        if rescrub:
            try:
                R2 = (rescrub(R) or "").strip()
                if R2 and R2 != R and _present(u, _forms(u), _norm(R2), _sent_tokens(R2)): R = R2
            except Exception:
                pass
        if not R: continue
        li = u["line"]; o_line = o_lines[li]; lead = _LEAD.match(o_line).group(0)
        ti = mapping.get(li)
        if u.get("table"):
            if ti is not None and out[ti].lstrip().startswith("|"):
                cells = out[ti].split("|"); ci = u["cell"]
                if ci < len(cells): cells[ci] = f" {R} "
                else: cells.insert(-1 if cells and not cells[-1].strip() else len(cells), f" {R} ")
                out[ti] = "|".join(cells)
            else:
                pos = _insert_pos(li, mapping, out)
                out.insert(pos, o_line if not hold else _hold(strip_pointers(o_line), hold)[0]); _shift(mapping, pos)
            report["restored"].append(R); continue
        if ti is not None:
            tlead = _LEAD.match(out[ti]).group(0); body = out[ti][len(tlead):]
            sents = [s for s in _SENT.split(body) if s.strip()]
            rt = _tokens(R); replaced = False
            for k, T in enumerate(sents):   # the cut-down sentence ("Review follow-up.") is replaced by its restored form, not doubled
                tt = _tokens(T)
                if tt and len(tt - rt) <= max(1, len(tt) // 4): sents[k] = R; replaced = True; break
            if not replaced: sents.insert(_slot(u, o_line, sents), R)   # back where it stood in the original line, not tacked on the end
            out[ti] = tlead + " ".join(x.strip() for x in sents)
        else:
            pos = _insert_pos(li, mapping, out)
            out.insert(pos, lead + R); _shift(mapping, pos); mapping[li] = pos
            numbered = numbered or bool(re.match(r"\s*\d{1,2}[.)]\s", lead))
        report["restored"].append(R)
    if numbered: out = _renumber(out)
    result = "\n".join(out)
    r_norm, r_sents = _norm(result), _sent_tokens(result)
    report["missing"] = list(dict.fromkeys(u["clause"] for u in units if not _present(u, _forms(u), r_norm, r_sents) and u["sentence"] not in report["dropped_deceptive"]))
    return result, report

def _slot(u, o_line, sents):
    """Index in the transformed line's sentences at which restored sentence u goes: before the first kept sentence that came after it
    in the original line (sentence order is meaning: 'Hi X, ... reply STOP to opt out. Talk soon.')."""
    try:
        body = o_line[len(_LEAD.match(o_line).group(0)):]
        orig = [x for x in _SENT.split(body) if x.strip()]
        k = next((i for i, x in enumerate(orig) if x.strip() == u["sentence"]), None)
        if k is None: return len(sents)
        for j, T in enumerate(sents):
            tt = _content(T)
            if not tt: continue
            best = max(range(len(orig)), key=lambda i: len(tt & _content(orig[i])))
            if len(tt & _content(orig[best])) and best > k: return j
    except Exception:
        pass
    return len(sents)

def _renumber(lines):
    """A restored numbered item must not leave the list 1, 2, 2: top-level '1. / 2) ' items are renumbered in order; a paragraph ends the list."""
    from . import list_numbers   # evening 15 Dec, item 4: one rule; a line of explanation between items does not restart the count
    return list_numbers.renumber(lines)

def _insert_pos(li, mapping, out):
    prev = [mapping[k] for k in mapping if k < li]
    if prev: return max(prev) + 1
    nxt = [mapping[k] for k in mapping if k > li]
    return min(nxt) if nxt else len(out)

def _shift(mapping, pos):
    for k, v in list(mapping.items()):
        if v >= pos: mapping[k] = v + 1

def preserve_final(original, transformed, **kw):
    """Text-only form for publishers: run once on the COMPLETED text (streamed deltas are not guarded one by one). Idempotent."""
    return preserve(original, transformed, verify_restored=True, **kw)[0]


# ================================================================ streaming guard (Package 03, incremental)
_ABBR = re.compile(r"(?:\b(?:mr|mrs|ms|dr|st|vs|etc|e\.g|i\.e|approx|no|fig|jr|sr|inc|ltd|co|vol|pp)|(?<![\w.])[A-Za-z])$", re.I)
_LISTISH = re.compile(r"^\s*(?:\d{1,2}[.)]\s|[-*•+]\s|\|)")
_LIST_PREFIX = re.compile(r"^\s*(?:\d{1,2}[.)]?|[-*•+])$")
_SENT_NEXT = re.compile(r"[A-Z\[\"'(£$€\d“‘*_]")

def _fence_lines(text):
    return sum(1 for l in (text or "").split("\n") if l.lstrip().startswith("```"))

def _next_cut(buf, fence=False):
    """End (exclusive) of the FIRST complete segment of `buf`, or None while that is not yet decidable. A boundary is a whitespace run:
    a blank line; a line break (unless both lines are items of the same list / table); or a sentence end inside an ordinary prose line.
    Every decision needs the first character after the run, and the first undecided candidate stops the search, so a boundary found in a
    prefix is the same boundary in every continuation: the segmentation never depends on how the text was chunked."""
    for m in re.finditer(r"\s+", buf):
        a, b = m.start(), m.end()
        if a == 0: continue
        if b >= len(buf): return None   # what follows the gap decides it: wait for it
        if (fence + _fence_lines(buf[:a])) % 2: continue   # inside a code block: only the line break after its closing fence ends it
        nl = m.group(0).count("\n")
        prev = buf[:a].rsplit("\n", 1)[-1]
        if nl >= 2: return b
        if nl == 1:
            nxt = buf[b:].split("\n", 1)[0]
            if _LIST_PREFIX.match(nxt) and "\n" not in buf[b:] and len(nxt) < 4: return None   # '1' or '-' could still become a list marker
            if _LISTISH.match(prev) and _LISTISH.match(buf[b:]): continue   # a list / table stays one segment (renumbering, cell restore)
            return b
        cur = buf[:b].rsplit("\n", 1)[-1]
        if _LISTISH.match(cur) or cur.lstrip().startswith(("#", ">")): continue   # sentence cuts only inside prose lines
        head = prev.rstrip("\"'”’)]*_")
        if not head or head[-1] not in ".!?": continue
        if head.endswith("..") and not head.endswith("..."): continue
        if head[-1] == "." and _ABBR.search(head[:-1]): continue
        if not _SENT_NEXT.match(buf[b]): continue
        from .quoted_text import opening
        if opening(prev) is not None: continue
        return b
    return None

def segments(text, fence=False):
    """The segmentation StreamGuard applies, for a whole text: a list of segment strings that concatenate back to `text`."""
    out, buf = [], text or ""
    while buf:
        c = _next_cut(buf, fence)
        if c is None: out.append(buf); break
        seg, buf = buf[:c], buf[c:]
        out.append(seg); fence = bool((fence + _fence_lines(seg)) % 2)
    return out

def _split_ws(seg):
    core = seg.strip()
    if not core: return seg, "", ""
    i = seg.find(core)
    return seg[:i], core, seg[i + len(core):]

class StreamGuard:
    """Incremental meaning guard for one streamed answer. feed(piece) -> the guarded text that may be shown now ('' while a segment is
    incomplete); flush() -> the rest. Per segment: transform (the caller's whole clean-up: scrubs, rewrites, planner fix-ups) ->
    preserve() against the RAW segment (every protected clause the transform dropped or altered comes back) -> honour() against the
    member's saved constraints. facts: text whose protected clauses must be in the final answer (a wrap-up's 'FACTS YOU MUST KEEP',
    the same on a retry or regeneration); any the stream no longer carries is added at flush. The concatenation of everything emitted
    equals self.out and equals guard_text(raw, same arguments), whatever the chunking."""
    def __init__(self, transform=None, *, hold="soften", rescrub=None, constraints=None, facts=None):
        self.transform = transform or (lambda s: s)
        self.hold, self.rescrub = hold, (rescrub if rescrub is not None else self.transform)
        self.constraints = [c for c in (constraints or []) if c]
        self.facts = facts or ""
        self.buf = self.raw = self.out = ""
        self.fence = False
        self.restored, self.honoured, self.added = [], [], []

    def _guard(self, seg):
        lead, core, trail = _split_ws(seg)
        if not core: return seg if self.out else ""   # whitespace after the last segment; never a leading gap
        try: t = self.transform(core)
        except Exception:
            from . import guard_events
            guard_events.crashed("stream_clean"); t = core
        t, rep = preserve(core, t or "", hold=self.hold, rescrub=self.rescrub)
        self.restored += rep.get("restored") or []
        t, hits = honour(t, self.constraints); self.honoured += hits
        g = (t or "").strip()
        if not g:   # the line break after a removed sentence stays, so what follows starts on its own line
            gap = "".join(re.findall(r"\n", trail or ""))[:2]
            return gap if gap and self.out and not self.out.endswith("\n") else ""
        return (lead if self.out else "") + g + trail

    def _emit(self, seg):
        g = self._guard(seg)
        self.fence = bool((self.fence + _fence_lines(seg)) % 2)
        self.out += g
        return g

    def feed(self, piece):
        if not piece: return ""
        self.buf += piece; self.raw += piece
        out = []
        while True:
            c = _next_cut(self.buf, self.fence)
            if c is None: break
            seg, self.buf = self.buf[:c], self.buf[c:]
            out.append(self._emit(seg))
        return "".join(out)

    def flush(self):
        """End of this answer: guard what is left, then add back any required fact the text no longer carries."""
        seg, self.buf = self.buf, ""
        s = self._emit(seg) if seg else ""
        miss = missing_facts(self.facts, self.out)
        if miss:
            add = ("\n\n" if self.out.strip() else "") + " ".join(miss)
            self.added += miss; self.out += add; s += add
        return s

def guard_text(text, transform=None, **kw):
    """Non-streaming form of StreamGuard: exactly the text a stream of `text` (any chunking) shows."""
    g = StreamGuard(transform, **kw)
    return g.feed(text or "") + g.flush()

_FACT_KINDS = {"negation", "opt_out", "strict_condition", "budget", "retention", "warning"}
_MONEYISH = re.compile(r"[£$€]\s?\d|\d\s?(?:%|percent)", re.I)
def missing_facts(facts, text):
    """Sentences of `facts` carrying a protected restriction (negation, opt-out, strict condition, budget, retention, warning, or a money /
    percentage figure) that `text` no longer carries; pointer-stripped and softened, in order. Plain counts are not forced back."""
    if not facts or not str(facts).strip(): return []
    units = [u for u in _units(facts) if u.get("required") and (set(u["kinds"]) & _FACT_KINDS or _MONEYISH.search(u["clause"]))]
    if not units: return []
    t_norm, t_sents = _norm(text), _sent_tokens(text)
    out = []
    for u in units:
        if _present(u, _forms(u), t_norm, t_sents) or _deceptive(u["sentence"]): continue
        s = _hold(strip_pointers(u["sentence"]), "soften")[0].strip()
        if s and s not in out: out.append(s if s[-1] in ".!?" else s + ".")
    return out

# ---------------------------------------------------------------- member constraints (memory opt-outs / limits)
_CNEG = re.compile(r"\b(?:never|don'?t|do\s+not|doesn'?t|does\s+not|no|not|stop|avoid|hate|dislike|without|exclude|refuse|opt(?:ed|s)?[- ]?out|unsubscrib\w*|asked\s+not\s+to)\b", re.I)
_CAP = re.compile(r"\b(?:max(?:imum)?|at\s+most|no\s+more\s+than|cap(?:ped)?(?:\s+at)?|limit(?:ed)?(?:\s+to)?|budget|up\s+to|ceiling)\b", re.I)
_MONEY_PER = re.compile(r"([£$€])\s?(\d[\d,]*(?:\.\d+)?)\s?(k)?\s*(?:/|per|a|an|each)\s*(day|week|month|year)\b", re.I)
_CSTOP = _STOP | {"never", "dont", "don't", "do", "does", "doesn't", "not", "no", "stop", "avoid", "hate", "dislike", "want", "like", "use", "using", "please",
                  "ever", "always", "me", "my", "we", "us", "our", "any", "anyone", "anything", "will", "would", "should", "can", "again", "ok", "okay",
                  "ask", "asked", "prefer", "without", "exclude", "refuse", "who", "which", "have", "has", "had", "been", "being", "was", "were", "am",
                  "from", "into", "about", "just", "only", "also", "more", "than", "all", "every", "wants", "need", "needs", "make", "get", "people",
                  "anybody", "everyone", "thing", "things", "way", "time", "times"}
_SYNC = {"texting": "sms", "texts": "sms", "sms": "sms", "smses": "sms", "whatsapps": "whatsapp", "emails": "email", "emailing": "email", "e-mail": "email",
         "calls": "call", "calling": "call", "phoning": "call", "phone": "call", "leads": "lead", "clients": "client", "customers": "client",
         "dms": "dm", "messaging": "message", "messages": "message", "ads": "ad", "adverts": "ad", "advert": "ad", "discounts": "discount", "discounting": "discount"}
def _stem(w):
    w = w.lower().replace("’", "'")
    if w in _SYNC: return _SYNC[w]
    if len(w) > 5 and w.endswith("ing"): w = w[:-3]
    elif len(w) > 4 and w.endswith("s") and not w.endswith("ss"): w = w[:-1]
    return _SYNC.get(w, w)
_CSTOP_STEMS = {_stem(x) for x in _CSTOP}
def _cwords(s):
    s = re.sub(r"\btext\s+messages?\b", "sms", s or "", flags=re.I)
    return {_stem(w) for w in re.findall(r"[A-Za-z][A-Za-z'’-]+|\d+(?:pm|am)\b", s) if w.lower() not in _CSTOP and len(w) > 1} - _CSTOP_STEMS

_TONE_RULE = re.compile(r"^\s*(?:my|your|our|the)?\s*(?:tone(?:\s+of\s+voice)?|voice|brand\s+voice|writing\s+style|style)\b", re.I)
def is_tone_rule(text):
    """A15: 'Your tone: Direct, friendly, no hype' shapes HOW a step is written; it can never block a structural step."""
    return bool(_TONE_RULE.match(text or ""))

# addendum c87a9f85 E-02: a profile field about the AUDIENCE ("What they want to avoid: another failed diet", "Their pain: ...") is buyer
# language for copy, never the member's own opt-out. Only first-person / business rules ("I don't do cold calls", "never text leads",
# "max £50/day") are constraints.
_AUDIENCE_FIELD = re.compile(r"^\s*(?:what\s+(?:they|your\s+(?:clients?|customers?|buyers?|audience))\s+(?:want\s+to\s+avoid|fear|hate|struggle\s+with|are\s+(?:tired|sick)\s+of)|"
                             r"(?:their|the\s+(?:buyer|client|customer|audience)'?s?|audience|buyer|ideal\s+client|avatar)\s+(?:pain(?:\s+points?)?|problems?|fears?|objections?|frustrations?)|"
                             r"what(?:'s|\s+is)?\s+(?:feels?\s+)?(?:stuck|broken|not\s+working|holding\s+(?:me|us|you)\s+back)|(?:my|our|your|the)?\s*(?:biggest\s+|main\s+|current\s+)?(?:bottleneck|challenge|struggle|stuck\s+point|sticking\s+point)|"   # live 300: the saved "What feels stuck: people register but don't show up" was honoured as a rule in 14 answers
                             r"pain(?:\s+points?)?|main\s+(?:pain|problem|objection)|problem\s+(?:they|you)\s+solve|who\s+(?:it'?s|they\s+are)\s+for|"
                             r"what\s+feels\s+stuck|bottleneck|(?:biggest|main|current)\s+(?:challenge|bottleneck|struggle)|where\s+(?:i'?m|we'?re|you'?re)\s+stuck)\s*[:\-–]", re.I)   # QA batch 1 wording kept too
_SOFT_NEG = re.compile(r"\b(?:avoid|hate|dislike|without)\b", re.I)
_FIRST_PERSON = re.compile(r"\b(?:i|i'?m|i'?ve|we|we'?re|my|our|me|us)\b|^\s*(?:never|don'?t|do\s+not|stop|no|avoid|without)\b", re.I)

def is_audience_line(text):
    return bool(_AUDIENCE_FIELD.match(text or ""))

# live 300 (b03ed11a): "What feels stuck: People register for the webinar but don't show up" was read as the member's own opt-out, and
# "Left out on purpose ..." replaced a step in 14 unrelated answers. A negation whose subject is somebody else (people, leads, clients,
# they) describes what happens; only the member's own "I don't / never / no ..." rules something out.
_THIRD_NEG = re.compile(r"\b(?:people|they|leads?|clients?|prospects?|customers?|registrants?|attendees?|buyers?|students?|followers?|viewers?|subscribers?|"
                        r"nobody|no\s+one|most|some|many)\s+(?:[\w']+\s+){0,6}?(?:never|don'?t|do\s+not|doesn'?t|does\s+not|won'?t|can'?t|cannot|aren'?t|isn'?t|not)\b", re.I)


def describes_others(text):
    """True when every negation in the line belongs to a third party ("people register but don't show up")."""
    t = text or ""
    return bool(_THIRD_NEG.search(t)) and not _CNEG.search(_THIRD_NEG.sub(" ", t))


def is_constraint(text):
    """A saved memory line that limits what may be suggested: an opt-out / negation ('never text leads', 'I don't do cold calls') or a
    money cap ('max ad budget £50/day'). Tone/style rules are not constraints (A15); audience/pain profile lines are not either (E-02)."""
    t = (text or "").strip()
    if not t or t.endswith("?") or is_tone_rule(t) or is_audience_line(t): return False
    if describes_others(t): return bool(_CAP.search(t) and _MONEY_PER.search(t))
    if _CNEG.search(t) and not _FIRST_PERSON.search(t) and not _CNEG.search(_SOFT_NEG.sub("", t)): return bool(_CAP.search(t) and _MONEY_PER.search(t))
    if _CNEG.search(t) and _cwords(t): return True
    return bool(_CAP.search(t) and _MONEY_PER.search(t))

def _per_day(m):
    v = float(m.group(2).replace(",", "")) * (1000 if m.group(3) else 1)
    return v / {"day": 1, "week": 7, "month": 30, "year": 365}[m.group(4).lower()], m.group(1)

HONOUR_LEAD = "Left out on purpose:"
# live 300 (b03ed11a): the note itself must never be in a member's answer. In a chat turn (and a member build) the step that breaks
# the rule is left out with no note; honour() still reports the hit, so the rule is kept and logged exactly as before.
import contextvars as _cv
QUIET = _cv.ContextVar("meaning_guard_quiet_notes", default=False)
_NOTE = re.compile(r"(?:(?:(?<=\s)|^)\d{1,2}[.)]\s+)?" + re.escape(HONOUR_LEAD) + r"[^\n\"]*\"[^\"\n]*\"\.?")


def drop_notes(text):
    """Remove any 'Left out on purpose: ... your saved rule "..."' note (and a list number left with nothing after it)."""
    if not text or HONOUR_LEAD not in text: return text
    out = []
    for line in text.split("\n"):
        if HONOUR_LEAD not in line: out.append(line); continue
        lead = _LEAD.match(line).group(0)
        body = re.sub(r"[ \t]{2,}", " ", _NOTE.sub("", line[len(lead):])).strip()
        if body: out.append(lead + body)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out))
# NEW-57: the note names a left-out step by the KIND of thing the member's rule is about, never by the step's own words, figures or
# channel phrase (quoting the step put the forbidden instruction straight back into the reply). Keys are _cwords stems, in order.
STEP_LABELS = {"sms": "an SMS step", "whatsapp": "a WhatsApp step", "email": "an email step", "call": "a call step", "dm": "a DM step",
               "message": "a message step", "ad": "an ad step", "discount": "a discount step"}
def _over_cap(s, c):
    cap = _MONEY_PER.search(c) if _CAP.search(c) else None
    if not cap: return False
    lim, cur = _per_day(cap)
    return any(cu == cur and v > lim * 1.0001 for v, cu in (_per_day(m) for m in _MONEY_PER.finditer(s)))
def _rule_obj(c):
    """What a negated rule rules out. v4 N-8: only what follows the negation counts. "Who you help: busy dads over 40, not athletes"
    rules out athletes; a sentence about busy dads over 40 is the rule followed, not broken."""
    neg = _CNEG.search(c)
    if not neg: return set()
    return _cwords(re.split(r"[.;\n]", c[neg.end():], maxsplit=1)[0]) or _cwords(c)
def _conflicts(sentence, c):
    """Does an output sentence recommend what constraint `c` rules out? A negated sentence never conflicts (it already agrees)."""
    s = (sentence or "").strip()
    if not s or s.startswith(HONOUR_LEAD) or _CNEG.search(s): return False
    if _over_cap(s, c): return True
    obj = _rule_obj(c)
    if not obj: return False
    need = 1 if len(obj) == 1 else max(2, -(-len(obj) * 6 // 10))
    return len(obj & _cwords(s)) >= need
def step_label(sentence, c):
    """A neutral name for a step left out under rule `c`: built from the rule alone, so nothing of the step is repeated."""
    if _over_cap((sentence or "").strip(), c): return "a budget above your cap"
    obj = _rule_obj(c)
    return next((label for stem, label in STEP_LABELS.items() if stem in obj), "one step")

# R9 (real-model review of b789e869): "never send without approval" / "nothing goes out until I've signed it off" is how the product
# already works, and every draft agrees with it. Read as a content rule it ruled out the words 'send' and 'approval', so any sentence
# such as "I'll send it to your approval queue" was replaced by "Left out on purpose ... your saved rule" in an unrelated answer.
_APPROVAL_RULE = re.compile(r"\b(?:without|unless|until|before|pending|subject to)\b[^.;\n]{0,40}\b(?:approv\w+|ok(?:ay)?(?:ed|'d)?|sign(?:ed|ing|s)?[- ]?off|permission|consent|say[- ]so|go[- ]ahead|"
                            r"asking(?:\s+me)?|checking(?:\s+with\s+me)?|i(?:'ve| have)?\s+(?:seen|checked|read|reviewed)\b)|\bask\s+me\s+(?:first|before)\b|\bwait(?:s|ing)?\s+for\s+my\b|"
                            r"\b(?:drafts?|approval)\s+only\b|\bonly\s+(?:with|after|on)\s+my\s+(?:approval|ok(?:ay)?|sign[- ]?off)\b", re.I)
def is_approval_rule(c):
    """True for a rule that only says sends / posts / spend wait for the member's approval. Never a reason to leave a step out."""
    return bool(_APPROVAL_RULE.search(c or ""))

def honour(text, constraints):
    """(text, hits): every sentence (or list item / table row) that recommends something the member ruled out is replaced with a note
    repeating their own rule, so a member opt-out / limit is never contradicted. Code blocks and headings are left alone."""
    cs = [c.strip() for c in (constraints or []) if c and str(c).strip() and not is_tone_rule(str(c)) and not is_approval_rule(str(c))]
    if not cs or not text: return text, []
    hits, out, code = [], [], False
    quiet = QUIET.get()
    for line in text.split("\n"):
        if line.strip().startswith("```"): code = not code; out.append(line); continue
        if code or line.lstrip().startswith("#") or not line.strip(): out.append(line); continue
        lead = _LEAD.match(line).group(0); body = line[len(lead):]
        sents = [body] if line.lstrip().startswith("|") else _SENT.split(body)
        new, changed = [], False
        for s in sents:
            c = next((c for c in cs if _conflicts(s, c)), None)
            if not c: new.append(s); continue
            changed = True; hits.append({"sentence": s.strip(), "constraint": c})
            if quiet: continue   # live 300: no note in a member's answer; the step is simply not there
            note = f"{HONOUR_LEAD} {step_label(s, c)} goes against your saved rule \"{c.rstrip('.')}\"."   # NEW-57: a label, never the step's words
            if note not in new: new.append(note)
        if changed and quiet and not any(x.strip() for x in new): continue   # the whole line was the left-out step
        if changed and quiet:   # an inline list number whose step was left out goes with it ("1. Email them. 2. 3. Call them.")
            kept = " ".join(x.strip() for x in new if x.strip())
            kept = re.sub(r"(?:(?<=\s)|^)\d{1,2}[.)]\s+(?=\d{1,2}[.)]\s)", "", kept)
            kept = re.sub(r"\s+\d{1,2}[.)]\s*$", "", kept)
            if kept.strip(): out.append(lead + kept)
            continue
        out.append(lead + " ".join(x.strip() for x in new if x.strip()) if changed else line)
    return (drop_notes("\n".join(out)) if quiet else "\n".join(out)), hits

def title_guard(original, short):
    """capmap.public_name: a shortened member-facing title keeps every hard protected term (negation, opt-out, strict condition, number) of
    the original's own words (a trailing ' — source label' and source pointers excluded). If the short form lost one, the pointer-stripped
    original wording is returned instead of the cut."""
    base = re.sub(r"\s+—\s+.*$", "", original or "")
    base = _tidy(strip_pointers(re.sub(r"\s*\([^)]*\)\s*$", "", base)))
    need = set()
    for u in _units(base): need |= u.get("required") or set()
    if not need or need <= _tokens(short): return short
    return base
