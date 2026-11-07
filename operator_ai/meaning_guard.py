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

Streaming: deltas are NOT individually guarded (a half-sentence has no clause to check); the final publish is. Callers that stream
collect the text and run preserve_final on the completed answer before it is saved or shown as final.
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
KINDS = [("negation", re.compile(_NEG, re.I)), ("opt_out", re.compile(_OPT, re.I)), ("condition", re.compile(_COND, re.I)), ("warning", re.compile(_WARN, re.I)),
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

HARD = {"negation", "opt_out", "number", "budget", "retention", "warning", "attribution"}   # a lost one of these is a meaning loss; a bare condition word ('after' -> 'afterwards') is not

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
_EXTEND = re.compile(r"[\d,.]*\s?[kKmM]?(?:\s*(?:/|per|a|an)\s*(?:month|mo|year|yr|week|wk|day))?")
_CLAUSE_BREAK = re.compile(r"[;:]|,?\s+\b(?:unless|if|but|and|when|whenever|until|except|because|so|while|after|before|only)\b", re.I)   # a bare comma is not a break: 'only 3 spots left, closes tonight' is one urgency line; a semicolon is
_DISCUSSED = re.compile(r"\b(?:never|don'?t|do\s+not|avoid|stop|not|no|without|drop|remove|cut|delete|replace|swap|instead\s+of|banned|forbidden|can'?t|cannot|mustn'?t|shouldn'?t)\b[^.!?\n]{0,50}$|[\"'“‘][^\"'”’\n]{0,60}$", re.I)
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
        ph = GUAR_PH if f["rule"] == "guarantee" else INCOME_PH if ("income" in f["rule"] or "promise" in f["rule"] or "result" in f["rule"]) else CLAIM_PH
        spans.append((f["at"], f["at"] + len(f["match"]), ph))
    for m in mbang.OUTCOME.finditer(s):
        if not mbang.NEG.search(s[:m.start()]): spans.append((m.start(), m.end(), OUTCOME_PH))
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
    if not merged: return s, False
    out, last = [], 0
    for a, b, p in merged:
        out.append(s[last:a])
        if mode != "soften": out.append(p)
        last = b
    out.append(s[last:])
    t = re.sub(r"\s+([.!?,;])", r"\1", re.sub(r"[ \t]{2,}", " ", "".join(out))).strip()
    if mode == "soften": t = _tidy(re.sub(r"^\W+", "", t))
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

def _best_line(o_line, t_lines, used):
    """Index of the transformed line most like the original line (token overlap >= 0.4 of the smaller set), or None."""
    ot = _content(o_line)
    if not ot: return None
    best, score = None, 0.0
    for i, tl in enumerate(t_lines):
        if tl.strip().startswith("#") or tl.strip().startswith("```") or not tl.strip(): continue
        tt = _content(tl)
        if not tt: continue
        sc = len(ot & tt) / min(len(ot), len(tt))
        if sc > score or (sc == score and best in used and i not in used): score, best = sc, i
    return best if score >= 0.4 else None

# ---------------------------------------------------------------- preserve
def preserve(original, transformed, *, hold=True, rescrub=None):
    """See the module docstring. hold=True: a banned fragment in a restored sentence becomes its placeholder; hold="soften": it is removed
    with no bracket (chat replies); hold=False: restored verbatim (owner views). Returns (text, report);
    report = {"restored": [...], "held": bool, "missing": [...], "dropped_deceptive": [...]}."""
    report = {"restored": [], "held": False, "missing": [], "dropped_deceptive": []}
    original, transformed = original or "", transformed or ""
    units = _units(original)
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
            if not replaced: sents.append(R)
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

def _renumber(lines):
    """A restored numbered item must not leave the list 1, 2, 2: top-level '1. / 2) ' items are renumbered in order; a paragraph ends the list."""
    out, n = [], 0
    for l in lines:
        m = re.match(r"^(\s*)(\d{1,2})([.)])(\s+)", l)
        if m and not m.group(1): n += 1; l = f"{n}{m.group(3)}{m.group(4)}" + l[m.end():]
        elif l.strip() and not l.startswith((" ", "	")): n = 0
        out.append(l)
    return out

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
    return preserve(original, transformed, **kw)[0]
