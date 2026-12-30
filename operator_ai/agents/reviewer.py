"""Work Reviewer: scored audit of a student asset against the course's own rules, with exact fixes and citations."""
from .. import mbang_method as _mm
import contextvars, re
from .. import llm, tools, guardrails
from ..rubrics import RUBRICS, AI_WORDS, detect
from ..runtime import Run

CTA_VERB = r"(?:book|click|tap|apply|register|sign up|call (?:us|me|now|our)|dm|message|reply|watch|grab|join|schedule|comment|visit|download|get (?:started|your|the)|claim|reserve|text|fill (?:out|in)|follow us|submit|contact us|let me know)"
CTA_START = re.compile(r"^\s*(?:(?:so|just|now|then|also|go ahead and|simply)[, ]+)?" + CTA_VERB + r"\b", re.I)
CTA_INLINE = re.compile(r"\b(?:link (?:below|in (?:the )?bio)|book a (?:call|slot|time)|dm me|reply (?:with|yes|y)\b|comment ['\"]?\w+['\"]? below)", re.I)

def review_ctx(ctx_line):
    """The profile part of the member context only: drop 'also remember' (facts saved from other chats, reviews and uploads)
    and the worked funnel maths, so a review never quotes an offer or price from somewhere else."""
    t = str(ctx_line or "")
    t = re.split(r";\s*also remember \(told to the assistant\):", t)[0]
    t = re.sub(r";\s*their worked funnel maths[^;]*", "", t)
    return t.strip("; ")


def cta_asks(text):
    """Deterministic CTA check: find the sentences that actually ASK the reader to do something (imperative directives, or
    'link below' / 'book a call' / 'dm me' style asks) and count the distinct asks inside them ('Click X, or DM me, or book Y' = 3).
    A verb used descriptively ('We call every new enquiry') is not an ask."""
    sents = [x.strip() for x in re.split(r"(?<=[.!?])\s+|\n+", text) if x.strip()]
    found = []
    for i, snt in enumerate(sents):
        if not (CTA_START.search(snt) or CTA_INLINE.search(snt)): continue
        segs = [g for g in re.split(r",?\s+\bor\b\s+|;\s*|,\s+(?=" + CTA_VERB + r"\b)", snt, flags=re.I) if g.strip()]
        asks = [g for g in segs if CTA_START.search(g) or CTA_INLINE.search(g)] or [snt]
        found.append({"sentence": snt[:160], "position": i, "asks": [re.sub(r"\W+", " ", a.lower()).strip() for a in asks]})
    total = len({a for f in found for a in f["asks"]})   # the same ask repeated (e.g. a VSL's closing line said 3 times) counts once
    last = bool(found) and found[-1]["position"] >= len(sents) - 2
    return {"cta_sentences": [f["sentence"] for f in found], "cta_asks": total, "cta_in_close": last}

FLOOR_KINDS = {"ad", "funnel_page", "email"}   # where the rubric's CTA rule is exactly "one clear CTA" (VSL/Loom CTAs must also be "book a call": left to the model)
def calibrate(crit, h, kind="ad"):
    """Mechanically checkable rules override the model's score where the check is unambiguous (labelled in the issue text)."""
    for c in crit:
        if c["key"] != "cta": continue
        n, close = h.get("cta_asks", 0), h.get("cta_in_close")
        if n == 0 and c["score"] > 3:
            c["score"] = 3; c["issue"] = ("Rule check: no call to action found. " + c["issue"]).strip()
        elif n >= 2 and c["score"] > 4:
            c["score"] = 4; c["issue"] = (f"Rule check: {n} different asks; the rule is one clear call to action. " + c["issue"]).strip()
        elif n == 1 and close and c["score"] < 7 and kind in FLOOR_KINDS:
            c["score"] = 7; c["issue"] = (f"Rule check: exactly one call to action, in the close (\"{h['cta_sentences'][0][:80]}\"). "
                                          "Keep it; sharpen the wording if the fix below helps.")
            c["quote"] = h["cta_sentences"][0]   # G17: the rule check's own evidence
    return crit

# G17: a criterion passes only on evidence quoted from the work itself. No evidence = "not shown": not a pass, not in the score.
PASS_AT = 7
ABSENCE_KEYS = {"honesty", "language"}   # "nothing bad in it" rules: the whole text, checked with no flagged line, is the evidence
NOT_SHOWN = "Not shown: nothing in the work shows this, so it isn't counted as a pass or in the score."
SHORT_MSG = ("There isn't enough here to review. Paste the full ad, page copy or script (at least 15 words), or a link to the page or "
             "video. Nothing was scored and no credits were used.")
NOTHING_MSG = ("I couldn't find anything in this to check against the rules, so there's no score. Paste the full ad, page copy or script. "
               "No credits were used.")

def quoted(quote, text):
    """True when the quote really is in the reviewed text (an ellipsis may join two exact pieces)."""
    from ..review_guard import quote_present
    q = str(quote or "").strip().strip("\"'“”‘’").strip()
    parts = [p.strip(" ,.;:") for p in re.split(r"\.\.\.|…", q) if len(p.strip(" ,.;:")) >= 4]
    return bool(parts) and all(quote_present(p, text) for p in parts)

NOT_APPLICABLE = "Not applicable: this rule doesn't apply to this kind of {what}, so it isn't counted as a pass or in the score."

# P1-1 (fix-all 81b79317, R6): per-asset-type applicability. A rule that can't apply to what was handed in (an application-form rule on a
# page with no form) is "Not applicable": not a pass, not a fail, not in the score. -> True when the rule applies.
_FORM = re.compile(r"\b(?:form|apply|application|questions?|fill (?:in|out)|enter your|your (?:e-?mail|name|phone)|e-?mail address|opt[- ]?in|sign up|register)\b", re.I)
APPLIES = {
    ("funnel_page", "form"): lambda text, h: bool(_FORM.search(text)),
}

# P1-1: a FAIL needs evidence too: a quoted offending line, or one of these defined absence / measurement checks on the whole text.
# Each returns (evidence sentence, offending line or "") when the check proves the failure, else None.
_PROOF = re.compile(r"\b(?:testimonials?|reviews?|case stud(?:y|ies)|clients? (?:said|say|got|went)|results?|rated|stars?|featured in|as seen|"
                    r"trusted by|helped \d|\d+ (?:clients|students|members|people))\b|[\"“][^\"”]{12,}[\"”]", re.I)
_QUALIFY = re.compile(r"\b(?:(?:this|it) is (?:not |n'?t )?for|(?:is|isn'?t) for you|for you if|not for you|who (?:this|it)'?s? (?:is )?(?:not )?for|"
                      r"only (?:for|if)|if you(?:'re| are) not)\b", re.I)
_OBJECTION = re.compile(r"\b(?:even if|what if|you might (?:be )?(?:think|wonder)|worried|objection|too (?:expensive|busy|old)|no time|"
                        r"(?:don'?t|do not) have (?:the )?(?:time|money)|i know what you'?re thinking)\b", re.I)
_FOLLOW = re.compile(r"\b(?:follow[- ]?up|check in|bump|circle back|if i don'?t hear|in a few days|next week)\b", re.I)


def _cta_absence(text, h):
    n = h.get("cta_asks", 0)
    if n == 0: return f"Checked all {h.get('words', 0)} words: no call to action found.", ""
    if n >= 2: return f"Rule check: {n} different asks found; the rule is one clear call to action.", (h.get("cta_sentences") or [""])[0]
    return None


def _first_line(text, h):
    fl = str(h.get("first_line") or "").strip()
    return (f"The opening line checked: \"{fl[:120]}\".", fl) if fl and quoted(fl, text) else None


def _missing(rx, what):
    return lambda text, h: None if rx.search(text) else (f"Checked all {h.get('words', 0)} words: no {what} found.", "")


ABSENCE_FAIL = {
    "cta": _cta_absence, "ask": _cta_absence,
    "hook": _first_line, "headline": _first_line, "opener": _first_line, "open": _first_line,
    "proof": _missing(_PROOF, "proof (testimonial, review, case study or result)"),
    "qualify": _missing(_QUALIFY, "line saying who it's for or not for"),
    "objections": _missing(_OBJECTION, "objection being answered"),
    "followup": _missing(_FOLLOW, "follow-up step"),
    "language": lambda text, h: (f"AI-sounding words found: {', '.join(h['ai_words'][:5])}.", "") if h.get("ai_words") else None,
    "honesty": lambda text, h: (f"Flagged: {'; '.join(h['guardrail_flags'][:3])}.", "") if h.get("guardrail_flags") else None,
    "short": lambda text, h: (f"About {round(h.get('words', 0) / 2.5)} seconds spoken; keep an opener to 30 to 90.", "") if h.get("words", 0) > 240 else None,
    # an ad's "specific and believable" rule fails on the same flagged claims (blanket guarantee, invented results)
    "specificity": lambda text, h: (f"Not believable as written: {'; '.join(h['guardrail_flags'][:3])}.", "") if h.get("guardrail_flags") else None,
    "length": lambda text, h: (f"About {h.get('est_minutes_spoken', 0)} minutes spoken; the range is 5-15.", "")
        if not 5 <= float(h.get("est_minutes_spoken") or 0) <= 15 else None,
}

KIND_NOUN = {"ad": "ad", "funnel_page": "page", "vsl": "VSL or webinar script", "dm_script": "DM script", "loom_transcript": "video", "loom_opener": "opener", "sales_call": "call", "email": "email"}


def assess(crit, text, h, kind=None):
    """Each criterion gets status pass / fail / not_assessable. not_assessable is shown as "Not shown" (nothing in the work shows it) or
    "Not applicable" (the rule doesn't apply to this asset type); both are left out of the score. A pass needs a quote from the work
    (or a clean whole-text check for "nothing bad" rules); a FAIL needs a quoted offending line or a defined absence check
    (ABSENCE_FAIL), otherwise it is "Not shown" too (P1-1). A quote that isn't in the work is dropped."""
    for c in crit:
        has = quoted(c.get("quote"), text)
        if c.get("quote") and not has: c["quote"] = ""
        c.pop("shown_as", None)
        rule = APPLIES.get((kind, c["key"]))
        if rule is not None and not rule(text, h):
            c["status"] = "not_assessable"; c["shown_as"] = "Not applicable"
            c["issue"] = NOT_APPLICABLE.format(what=KIND_NOUN.get(kind, "work")); continue
        if c.get("status") == "not_assessable": pass   # the rules-only fallback had nothing to check this with
        elif c["score"] >= PASS_AT:
            clean = c["key"] in ABSENCE_KEYS and not h.get("guardrail_flags") and not (c["key"] == "language" and h.get("ai_words"))
            if has: c["status"] = "pass"
            elif clean:
                c["status"] = "pass"; c["evidence"] = f"Checked all {h.get('words', 0)} words: nothing of this kind found."
            else: c["status"] = "not_assessable"
        elif has: c["status"] = "fail"
        else:
            chk = ABSENCE_FAIL.get(c["key"])
            got = chk(text, h) if chk else None
            if got:
                c["status"] = "fail"; c["evidence"] = got[0]
                if got[1] and quoted(got[1], text): c["quote"] = got[1]
            else: c["status"] = "not_assessable"
        if c["status"] == "not_assessable": c["issue"] = NOT_SHOWN; c["shown_as"] = "Not shown"
    return crit


# P1-1: the verdict is written AFTER assess(), from the final statuses. Model sentences that call a passed (or not-shown) rule a failure,
# or that state a CTA count cta_asks() doesn't, are dropped.
TOPIC = {"hook": r"hook|opening line|first line|opener|opening", "headline": r"headline", "opener": r"opener|opening",
         "open": r"open(?:s|ing)? on|their (?:page|site|ads)", "avatar": r"avatar|ideal (?:client|buyer)|target (?:audience|buyer)|pain points?",
         "structure": r"structure|process|flow|\bbody\b|builds? belief", "mechanism": r"mechanism|process|method",
         "cta": r"\bctas?\b|calls? to action|call-to-action", "ask": r"\bctas?\b|calls? to action|\bask\b",
         "specificity": r"specific|vague|generic|believab", "language": r"ai[- ]sounding|robotic|jargon|buzzword|sounds? (?:like )?ai",
         "awareness": r"awareness|sophistication", "offer": r"\boffer\b|stack", "proof": r"proof|testimonial",
         "credibility": r"credib|authority", "objections": r"objection", "qualify": r"who (?:it|this)'?s? (?:is )?(?:not )?for|qualif",
         "friction": r"friction", "form": r"\bform\b|application", "duediligence": r"due[- ]diligence|what happens next",
         "personal": r"personali[sz]", "earn": r"earns? the call", "followup": r"follow[- ]?up", "strategy": r"strategy",
         "visual": r"diagram|visual", "length": r"too long|too short|length", "honesty": r"fabricat|fake|scarcity|invented"}
_NEG = re.compile(r"\b(?:skips?|skipped|missing|miss(?:es)?|lacks?|lacking|no|without|never|fails?|failing|doesn'?t|does not|isn'?t|weak|"
                  r"vague|generic|unclear|buried|too many|confus\w*|absent|needs?|should)\b", re.I)
_NUMW = {"no": 0, "zero": 0, "one": 1, "a single": 1, "single": 1, "two": 2, "three": 3, "four": 4, "five": 5, "multiple": 2, "several": 2,
         "many": 2, "competing": 2, "too many": 2}
_CTA_N = re.compile(r"\b(\d+|no|zero|one|a single|single|two|three|four|five|multiple|several|too many|many|competing)\s+(?:different\s+|separate\s+|"
                    r"competing\s+|clear\s+)?(?:ctas?|calls? to action|asks)\b", re.I)


def _sentences(t):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", str(t or "").strip()) if s.strip()]


def _contradicts(s, crit, h):
    low = s.lower()
    n = int(h.get("cta_asks", 0) or 0)
    for m in _CTA_N.finditer(low):
        w = m.group(1); said = int(w) if w.isdigit() else _NUMW.get(w, -1)
        if said != n and not (said >= 2 and n >= 2): return True
    if not _NEG.search(low): return False
    for c in crit:
        if c.get("status") == "fail": continue
        rx = TOPIC.get(c["key"])
        if rx and re.search(rx, low): return True
    return False


def verdict_lines(crit, h, kind=None):
    """The status line every review verdict opens with: from the final statuses and cta_asks(), so it can't disagree with the list."""
    n = counts(crit); noun = KIND_NOUN.get(kind, "work")
    out = [f"Passes {n['pass']} of {n['assessed']} rules checked from the {noun}" + (f"; {n['fail']} to fix." if n["fail"] else ".")]
    fails = [c["label"] for c in crit if c.get("status") == "fail"]
    if fails: out.append(("To fix: " if len(fails) <= 4 else "To fix first: ") + "; ".join(fails[:4]) + (f" (and {len(fails) - 4} more below)." if len(fails) > 4 else "."))
    ns = [c["label"] for c in crit if c.get("status") == "not_assessable" and c.get("shown_as") != "Not applicable"]
    na = [c["label"] for c in crit if c.get("shown_as") == "Not applicable"]
    if ns: out.append(f"Not shown in this {noun} (left out of the score): " + "; ".join(ns[:4]) + ".")
    if na: out.append(f"Not applicable to this {noun}: " + "; ".join(na[:3]) + ".")
    if any(c["key"] in ("cta", "ask") for c in crit):
        k = int(h.get("cta_asks", 0) or 0)
        out.append("It has no call to action." if k == 0 else "It has one call to action." if k == 1 else f"It has {k} different calls to action.")
    return " ".join(out)


def consistent(text, crit, h):
    """Model-written verdict text with every sentence that contradicts the final statuses or the CTA count removed."""
    return " ".join(s for s in _sentences(text) if not _contradicts(s, crit, h))


# P1-2 (fix-all 81b79317, R15): a fetched page that shares nothing with the member's profile (offer, niche, brand) is not taken for
# their own funnel.
_STOP = set("this that with from your have will what when where which their them they then than into about just more most some such only also "
            "here there were been being does doing make made very much many each other over under after before because while these those "
            "page site website online people help helps business coaching service services offer offers program programme".split())


def _cwords(t):
    return {w.rstrip("s") for w in re.findall(r"[a-z][a-z'-]{3,}", str(t or "").lower()) if w not in _STOP and w.rstrip("s") not in _STOP}


def not_your_funnel(text, prof):
    """-> the page's topic when the page shares no content word with the member's offer, niche or brand, else None (also None when
    the profile has nothing to compare)."""
    prof = prof if isinstance(prof, dict) else {}
    mine = _cwords(" ".join(str(prof.get(k) or "") for k in ("offer", "niche", "business_name", "brand", "avatar", "result", "mechanism")))
    if not mine: return None
    if mine & _cwords(text): return None
    first = next((ln.strip() for ln in str(text or "").splitlines() if ln.strip()), "")
    if first and len(first.split()) <= 10: return first.strip(" .:-")[:80]
    from collections import Counter
    top = [w for w, _ in Counter(w.rstrip("s") for w in re.findall(r"[a-z][a-z'-]{3,}", str(text).lower()) if w not in _STOP).most_common(3)]
    return ", ".join(top) or "something else"


NOT_YOURS = "This page doesn't look like your funnel (it's about {topic}). Reviewed as-is."

def counts(crit):
    """One list, every count: "N of M pass", "K to fix" and "J not shown" can never disagree."""
    n = {"pass": 0, "fail": 0, "not_assessable": 0}
    for c in crit: n[c.get("status") if c.get("status") in n else "fail"] += 1
    na = sum(1 for c in crit if c.get("shown_as") == "Not applicable")
    return {**n, "total": len(crit), "assessed": n["pass"] + n["fail"], **({"not_applicable": na} if na else {})}

def weighted(crit):
    """Score over the assessed criteria only; None (withheld) when fewer than half of them could be assessed."""
    got = [c for c in crit if c.get("status") in ("pass", "fail")]
    able = [c for c in crit if c.get("shown_as") != "Not applicable"]   # P1-1: a rule that doesn't apply isn't one the work failed to show
    if not got or 2 * len(got) < len(able): return None
    return round(sum(c["score"] * c["weight"] for c in got) / max(1, sum(c["weight"] for c in got)) * 10)

def _not_reviewed(r, msg, why):
    """Nothing to score: no score, no rewrite, the pending charge voided (G16/G18)."""
    from .. import fallback as _fb
    _fb.void_charge(); _fb.void_reason(f"Work review: {why}")
    return r.finish({"answer": msg, "unfetchable": why == "link not opened", "not_reviewed": True, "score": None, "blocked": None, "type": "none",
                     "type_label": "Not reviewed", "mode": "not_reviewed", "criteria": [], "summary": msg, "top_fixes": [], "rewrite": "", "deep": None,
                     "checks": {"words": 0, "guardrail_flags": []}, "evidence": [], "line_fixes": [], "cost_credits": 0, "no_charge": why,
                     "counts": counts([])})

def heuristics(text, kind):
    t = text.strip(); low = t.lower(); words = t.split()
    first = re.split(r"[.!?\n]", t, maxsplit=1)[0]
    ctas = re.findall(r"\b(book|click|apply|register|sign up|call|dm me|reply|watch|grab|join|schedule)\b", low)
    return {"words": len(words), "first_line_words": len(first.split()), "first_line": first[:160],
            "cta_verbs": sorted(set(ctas)), "cta_count": len(ctas), "questions": t.count("?"),
            "you_vs_we": f"{len(re.findall(r'\\byou(r)?\\b', low))}:{len(re.findall(r'\\b(we|our|i|my)\\b', low))}",
            "ai_words": [w for w in AI_WORDS if w in low], "has_numbers": bool(re.search(r"\d", t)),
            "est_minutes_spoken": round(len(words) / 150, 1), "guardrail_flags": [f["rule"] + ": " + f["match"] for f in guardrails.scan(t)], **cta_asks(t)}

def fallback_score(c, h, kind):
    """Rough rule checks used only when the AI is unavailable. Clearly labelled as heuristic."""
    k = c["key"]; s, why = 5, "Heuristic only (AI unavailable): check manually against the cited rule."
    if k == "hook": s, why = (7, "First line is short and punchy.") if h["first_line_words"] <= 14 else (4, f"First line is {h['first_line_words']} words; the rule is to hook the in-market buyer immediately.")
    if k == "cta": s, why = (8, "One clear call to action.") if h["cta_asks"] == 1 else (3, "No call to action found.") if not h["cta_asks"] else (4, f"{h['cta_asks']} different asks; pick one.")
    if k == "language": s, why = (8, "No AI-sounding words found.") if not h["ai_words"] else (4, f"AI-sounding words: {h['ai_words']}")
    if k in ("honesty", "proof", "specificity") and h["guardrail_flags"]: s, why = 3, f"Guardrail flags: {h['guardrail_flags']}"
    if k == "length" and kind == "loom_transcript": s, why = (8, "Length in range.") if 5 <= h["est_minutes_spoken"] <= 15 else (4, f"About {h['est_minutes_spoken']} minutes spoken; a full video pitch usually runs 5 to 15.")
    if k == "short": s, why = (8, "Short enough for a first message.") if h["words"] <= 240 else (4, f"About {round(h['words'] / 2.5)} seconds spoken; keep an opener to 30 to 90 seconds.")
    return s, why

ASK = contextvars.ContextVar("reviewer_ask", default="")   # v5 P1-3: the member's own request ("critique my 30-second Loom opener")
COACH_KIND = {"dm_script": "dm", "loom_transcript": "cold_video_pitch"}

@_mm.applies(kind='review', text=0, kind_arg='kind')
def run(text, kind="auto", student=None, _started=None, source=None):
    _kw = {"funnel_page": "funnel page", "vsl": "VSL", "dm_script": "DM script", "loom_transcript": "Loom transcript", "loom_opener": "Loom opener", "auto": "copy"}   # QA audit 8 Dec: the run title is read on member screens, so no raw key
    r = Run("reviewer", f"Review ({_kw.get(kind) or str(kind or 'copy').replace('_', ' ')}): {text[:60]}", {"kind": kind, "chars": len(text), "student": student}, subject=student or "")
    if _started: _started(r.id)
    from .. import review_input as _ri
    if _ri.URL.search(text or "") and _ri.words(_ri.URL.sub(" ", text)) < _ri.MIN_WORDS:
        # retest 29b01706 #4 (G16/G17): a link with nothing fetched behind it is never scored, rewritten or charged
        msg = _ri.VIDEO_MSG if any(_ri.is_video(x) for x in _ri.URL.findall(text)) else _ri.PAGE_MSG
        return _not_reviewed(r, msg, "link not opened")
    if _ri.words(text) < _ri.MIN_WORDS:   # G16/G18: under 15 real words there is nothing to score: ask for the work, charge nothing
        return _not_reviewed(r, SHORT_MSG, "too little to review")
    # Older traces used "Load the course rubric". runtime.member_step still translates that label.
    r.plan(["Identify asset type", "Load the review criteria for that type", "Run rule checks (length, hook, CTA, AI words, compliance)",
            "Check the basis for each rule", "Score each criterion and suggest fixes", "Check the evidence and calculate the score"])
    if kind == "auto" or kind not in RUBRICS:
        kind = r.tool("detect_asset_type", {"chars": len(text)}, lambda: detect(text), plan_idx=0)
    else:
        r.tool("detect_asset_type", {"given": kind}, lambda: kind, plan_idx=0)
    from .. import loom_opener as _lo   # v5 P1-3
    if kind == "loom_transcript" and _lo.is_opener(text, ASK.get()): kind = "loom_opener"
    opener = kind == "loom_opener"; known = text + "\n" + ASK.get() if opener else None
    rub = RUBRICS[kind]
    r.tool("load_rubric", {"type": kind}, lambda: [f"{c['label']} (weight {c['w']})" for c in rub["criteria"]], plan_idx=1)
    h = r.tool("rule_checks", {"words": len(text.split())}, lambda: heuristics(text, kind), plan_idx=2)
    ev_all, crit_ev = [], {}
    def gather():
        n = 1
        for c in rub["criteria"]:
            res = tools.search([c["q"]], k=2, doc_ids=set(c["docs"]) or None) if c["docs"] else []
            if len(res) < 2: res += [x for x in tools.search([c["q"] + " " + rub["label"]], k=3) if x["chunk"].id not in {y["chunk"].id for y in res}][: 2 - len(res)]
            ev = tools.evidence_from(res, prefix="E", start=n); n += len(ev)
            if not ev:   # P8 #4: a programme member's own workspace has no course KB; check the point against the programme's lessons/SOPs
                ev = programme_evidence(c["q"] + " " + rub["label"], n, seen); n += len(ev)
            crit_ev[c["key"]] = [e["ref"] for e in ev]; ev_all.extend(ev)
        return {k: v for k, v in crit_ev.items()}
    seen = set()
    r.tool("search_corpus_per_rule", {"rules": len(rub["criteria"])}, gather, plan_idx=3)
    crit_out, summary, top_fixes, rewrite = [], "", [], ""
    # the full "what to change" pass (verdict, before/after lines, full rewrite, the move) runs in parallel with the rubric scoring
    from concurrent.futures import ThreadPoolExecutor
    from .. import deep_review, mbang
    from ..full_build import _ctx_runner
    try: ctx_line = mbang._context(student) if student else ""
    except Exception: ctx_line = ""
    outside = _ri.OUTSIDE.get()   # v6 P0-4: another business's page is judged for that business; the member's profile stays out of it
    from .. import member_context
    if outside or member_context.FOR_CLIENT.get(): ctx_line = ""
    ctx_line = review_ctx(ctx_line)   # t988u live: only the reviewed work and the member's profile; never facts remembered from other reviews or uploads
    if opener: ctx_line = (ctx_line or "") + _lo.RULES
    _ex = ThreadPoolExecutor(1); deep_f = _ex.submit(_ctx_runner(), deep_review.work, text, rub["label"], ev_all, ctx_line); _ex.shutdown(wait=False)
    try:
        sysmsg = tools.persona() + (
            "\nYou are the Work Reviewer. Audit the student's asset ONLY against the rubric criteria, using the review rules. For a full video pitch, use 5-15 minutes throughout. "
            "Judge it as the thing it is: never steer it towards a webinar, VSL or other funnel type the asset doesn't mention. "
            "For each criterion: score 0-10, quote the weak part of the asset, give an EXACT fix (rewritten line(s) the student can paste), and put references only in refs. "
            "If the evidence doesn't actually support a criterion, say 'limited evidence here' and score conservatively. Never invent first-person testimonials, outcome stories, results, numbers or prices absent from the asset; a fix must never imply proof the student didn't supply: leave that claim out (no [placeholders], no [First Name]). "
            "Never give the reader or the student's client a situation the asset doesn't state (a job, children, a partner, money trouble, health, a backstory): use only the asset's own words. Be strict: generic hooks ('business owner who wants growth') score 4 or below. "
            "no pricing or fee wording in fixes. Return JSON: {\"criteria\":[{\"key\":..,\"score\":0-10,\"issue\":..,\"quote\":..,\"fix\":..,\"refs\":[\"E1\"]}],"
            "\"summary\":\"2-3 sentences\",\"top_fixes\":[\"3 most important fixes, each with [E#]\"],\"rewrite\":\"improved version of the first 1-3 lines/hook\"}" + (_lo.RULES if opener else ""))
        if outside: sysmsg += _ri.OUTSIDE_NOTE.format(site=outside)
        rubtxt = "\n".join(f"- {c['key']}: {c['label']} (evidence: {', '.join(crit_ev[c['key']])})" for c in rub["criteria"])
        out, secs = r.tool("llm.score_asset", {"criteria": len(rub["criteria"]), "evidence": len(ev_all)}, lambda: llm.chat(
            sysmsg, f"ASSET TYPE: {rub['label']}\nRULE CHECKS: {h}\n\nRUBRIC:\n{rubtxt}\n\nEVIDENCE:\n{tools.fmt_evidence(ev_all, 700)}\n\nASSET:\n\"\"\"\n{text}\n\"\"\"",
            json_mode=True, max_tokens=2500), plan_idx=4, summarize=lambda o: {"criteria_scored": len(o[0].get("criteria", [])), "seconds": o[1]})
        r.llm_used.append("score")
        by = {c.get("key"): c for c in out.get("criteria", []) if isinstance(c, dict)}
        for c in rub["criteria"]:
            o = by.get(c["key"], {})
            crit_out.append({"key": c["key"], "label": c["label"], "weight": c["w"], "score": max(0, min(10, int(o.get("score", 5) or 0))),
                             "issue": o.get("issue", ""), "quote": o.get("quote", ""), "fix": o.get("fix", ""), "refs": [x for x in o.get("refs", []) if isinstance(x, str)],
                             **({} if o else {"status": "not_assessable"})})   # G17: a criterion the model skipped was never assessed
        summary, top_fixes, rewrite = out.get("summary", ""), out.get("top_fixes", []), out.get("rewrite", "")
        mode = "ai"
    except llm.LLMError:
        mode = "heuristic"
        for c in rub["criteria"]:
            s, why = fallback_score(c, h, kind)
            q = h["first_line"] if c["key"] == "hook" else (h["cta_sentences"] or [""])[0] if c["key"] == "cta" else ""   # G17: the rule check's evidence
            crit_out.append({"key": c["key"], "label": c["label"], "weight": c["w"], "score": s, "issue": why, "quote": q, "fix": "Rework this part against the rule it was checked on.", "refs": crit_ev[c["key"]][:1],
                             **({"status": "not_assessable"} if why.startswith("Heuristic only") else {})})
        summary = "Quick rule check only: the full review could not run this time. Treat the scores as a rough first pass, then ask for the review again."
    crit_out = r.tool("rule_calibration", {"cta_asks": h["cta_asks"]}, lambda: calibrate(crit_out, h, kind), summarize=lambda o: [(c["key"], c["score"]) for c in o if c["key"] == "cta"]) if mode == "ai" else crit_out
    crit_out = r.tool("evidence_check", {"criteria": len(crit_out)}, lambda: assess(crit_out, text, h, kind), summarize=lambda o: counts(o))
    if not counts(crit_out)["assessed"]:   # G17/G18: nothing in the work could be checked: no score, nothing delivered, nothing charged
        return _not_reviewed(r, NOTHING_MSG, "nothing in it could be checked")
    def verify():
        bad = []
        valid = {e["ref"] for e in ev_all}
        for c in crit_out:
            bad += [x for x in c["refs"] if x not in valid]; c["refs"] = [x for x in c["refs"] if x in valid]
            c["fix"], _, b = tools.verify_citations(c["fix"], ev_all); bad += b
            c["issue"], _, b = tools.verify_citations(c["issue"], ev_all); bad += b
        tf = []
        for f in top_fixes:
            ff, _, b = tools.verify_citations(str(f), ev_all); tf.append(ff); bad += b
        total = weighted(crit_out)   # G17: assessed criteria only; withheld (None) when under half could be assessed
        return total, tf, bad
    total, top_fixes, bad = r.tool("verify_and_score", {}, verify, plan_idx=5, summarize=lambda o: {"score": o[0], "invalid_refs_removed": o[2]})
    used = {x for c in crit_out for x in c["refs"]}
    import re as _re
    for f in top_fixes: used |= set(_re.findall(r"E\d+", f))
    from ..guardrails import strip_invented_results as _sir
    from ..mbang import _deoutcome as _deo   # no weight-loss/body/outcome promises in any rewrite (29 Oct)
    for c in crit_out: c["fix"] = _deo(_sir(c["fix"]))
    top_fixes = [_deo(_sir(f)) for f in top_fixes]; rewrite = _deo(_sir(rewrite))
    # M5 part 1: deterministic line-level coaching fixes (quoted line, issue, fix, programme citation) for asset types the coaching layer knows
    from .. import coaching
    ck = COACH_KIND.get(kind)
    if opener: ck = "cold_video_pitch"   # the prospect-copy guards still apply; the pitch-only line rules are left out below
    lf = r.tool("line_fixes", {"type": ck}, lambda: coaching.line_fixes(text, ck), summarize=lambda o: {"fixes": len(o)}) if ck else []
    try: deep = r.tool("full_review", {"type": rub["label"]}, lambda: deep_f.result(timeout=150),
                       summarize=lambda o: {"fixes": len((o or {}).get("fixes", [])), "rewrite": bool((o or {}).get("rewrite"))})
    except Exception: deep = None
    # A16: findings only for what is in the draft (quoted span present, no tactic it doesn't use), no tics/[placeholders], rewrites
    # through the claim/story guard; any copy-guardrail block caps the score at a failing value with a "Blocked:" headline
    from .. import review_guard, critique
    try:
        from .. import member_context
        prof = member_context.profile(student) if student and not outside else None
    except Exception:
        prof = None
    cr = review_guard.clean_review({"criteria": crit_out, "summary": summary, "top_fixes": top_fixes, "rewrite": rewrite, "deep": deep}, text, prof)
    summary, top_fixes, rewrite, deep = cr["summary"], cr["top_fixes"], cr["rewrite"], cr["deep"]
    if opener: lf = [f for f in lf if not str(f.get("rule") or "").startswith("cvp_")]
    crit_out, summary, top_fixes, rewrite, deep = (_lo.clean(x, known) for x in (crit_out, summary, top_fixes, rewrite, deep))   # no method or tool names; an opener is never told to be longer
    lf = _lo.clean(lf)
    # P1-1: the verdict is written now, from the final statuses (and cta_asks()); model sentences that contradict them are dropped
    head = verdict_lines(crit_out, h, kind)
    # P1-2: a fetched or funnel page that shares nothing with the member's offer, niche or brand isn't treated as their own funnel
    topic = not_your_funnel(text, prof) if (source or kind == "funnel_page") and prof else None
    if topic: head = NOT_YOURS.format(topic=topic) + " " + head
    summary = (head + " " + consistent(summary, crit_out, h)).strip()
    if isinstance(deep, dict) and deep.get("verdict"): deep = {**deep, "verdict": (head + " " + consistent(deep["verdict"], crit_out, h)).strip()}
    blocks = [b for b in critique.guard_failures(text, ck in coaching.OUTREACH, ck not in coaching.OUTREACH) if b["blocking"]] + \
             [f for f in lf if f.get("blocking")]
    blocked = None
    if blocks:
        total = min(total, critique.BLOCK_CAP) if total is not None else None; blocked = "Blocked: " + "; ".join(critique.blocked_reasons(blocks))
    # addendum 1 (t985u) item 2: compliance findings lead the review (summary, verdict, what to change), each with its fix
    comp = compliance_findings(text)
    if comp:
        lead = compliance_lead(comp)
        top_fixes = [compliance_line(c) for c in comp] + list(top_fixes or [])
        summary = (lead + " " + summary).strip()
        if isinstance(deep, dict):
            deep = {**deep, "verdict": (lead + " " + str(deep.get("verdict") or "")).strip(),
                    "fixes": [{"title": "Compliance: " + c["area"], "before": c["quote"], "after": f'Take out "{c["quote"]}". {c["fix"]}', "why": c["why"]} for c in comp]
                             + [f for f in (deep.get("fixes") or [])]}
    cn = counts(crit_out)
    ans = review_answer(rub["label"], total, summary, top_fixes, deep, cn)
    if blocked and ans: ans = f"**{blocked}**\n\n" + ans
    try:   # FINAL A2: ad-review points carry references too: the programme lessons/SOPs the scored points were checked against
        from .. import attribution
        from .coach import grounded_marker
        refd = [e for e in ev_all if e["ref"] in used] or [e for e in ev_all if e.get("_origin") == "programme"]   # P8 #4: the lessons the points were checked against
        labs = [attribution.member_cite(e) for e in refd][:6]
        marker = grounded_marker(labs) if labs else ""
        # v6 P1-13: kept on the run record only (programme_refs below); the review the member reads never names a lesson
    except Exception: marker = ""
    from .. import member_face
    ans, deep, summary, top_fixes, rewrite, lf, crit_out = member_face.clean_draft(
        [ans,deep,summary,top_fixes,rewrite,lf,crit_out], text, video=kind=="loom_transcript")
    return r.finish({"answer": ans, "deep": deep, "type": kind, "type_label": rub["label"], "score": total, "blocked": blocked, "formula":
                     "score = weighted average of the scores (0-10) of the criteria the work shows evidence for, x 10; criteria not shown are left "
                     "out; no score when under half can be checked; any blocked claim caps it at " + str(critique.BLOCK_CAP),
                     "mode": mode, "criteria": crit_out, "counts": cn, "summary": summary, **({"not_your_funnel": topic} if topic else {}),
                     "top_fixes": top_fixes, "rewrite": rewrite, "checks": h, "evidence": [_safe_ev(e) for e in ([e for e in ev_all if e["ref"] in used] or ev_all[:6])],
                     "line_fixes": lf, "coaching_kind": ck, "compliance": comp, **({"programme_refs": marker} if marker else {})})


def compliance_findings(text):
    """Addendum 1 (t985u) item 2. Live (thread 1142): an ad scored 40 and the review never said why: "GUARANTEED" and "only 3 spots left"
    were not named anywhere the member could see. Every review now runs the ad compliance check on the work itself: guarantees, income
    claims, money-by-a-deadline, scarcity or urgency with no stated basis, before/after. Only what is quoted from the work is reported,
    most serious first, each with its fix."""
    from .. import ad_compliance
    try: issues = ad_compliance.check(text).get("issues") or []
    except Exception: return []
    rank = {"high": 0, "medium": 1}
    out = []
    for i in sorted(issues, key=lambda i: rank.get(i.get("severity"), 2)):
        q = next((str(x).strip() for x in (i.get("quotes") or []) if str(x).strip()), "")
        if not q or i.get("rule") not in ("guarantee", "income_claim", "money_time", "fake_scarcity", "before_after"): continue
        out.append({"rule": i["rule"], "area": i.get("area") or i["rule"], "quote": q[:140], "why": i.get("why") or "", "fix": i.get("fix") or "", "severity": i.get("severity") or "medium"})
    return out


_AREA_PLAIN = {"Guaranteed outcome": "outcome promise"}   # PR2 review: the chat scrub drops any line that says "guaranteed", even a finding about it

def compliance_line(c):
    area = str(c["area"] or "")
    return f'Compliance ({_AREA_PLAIN.get(area, area).lower()}): take out "{c["quote"]}". {c["fix"]}'


def compliance_lead(comp):
    n = len(comp)
    return (f"Fix compliance first: {n} line{'s' if n != 1 else ''} in this would get it rejected or mislead a buyer ("
            + "; ".join(f'"{c["quote"]}"' for c in comp[:4]) + "). Each has a fix under What to change.")


def _safe_ev(e):
    """P8 #4: a programme note is the rule the model checks against, never shown to the member: its row keeps the member label only."""
    if e.get("file") != "programme": return e
    from .. import attribution
    try: lab = attribution.member_cite(e).get("label") or "Programme lesson"
    except Exception: lab = "Programme lesson"
    return {"ref": e["ref"], "title": lab, "kind": e.get("kind"), "file": "", "lines": "", "quote": "", "at": e.get("at")}

def programme_evidence(q, start, seen, k=2):
    """P8 #4: evidence rows (E#) from the programme's method notes for a programme member's review (ad, VSL, funnel page...). Each row
    keeps its internal origin/path/time so attribution.member_cite labels it 'Programme, <lesson>, <time>'; the note text is only
    shown to the model as the rule, never to the member. [] for the owner, buyer/white-label workspaces or on any error."""
    try:
        from .. import tenancy, member_method
        if not (tenancy.is_client() and member_method.cites_on()): return []   # live-fixes-4: every member's review is grounded in the training (never attributed)
        out = []
        for nt in member_method.notes_meta(q):
            key = (nt.get("_path"), nt.get("title"))
            if key in seen: continue
            seen.add(key)
            out.append({"ref": f"E{start + len(out)}", "kind": nt.get("kind") or "lesson", "title": nt.get("title") or "Programme lesson",
                        "file": "programme", "lines": "", "quote": nt.get("text") or "", "quality": "ok", "chunk_id": None, "doc_id": "",
                        "_origin": nt.get("_origin") or "programme", "_path": nt.get("_path"), "at": nt.get("at")})
            if len(out) >= k: break
        return out
    except Exception:
        return []


def review_answer(label, score, summary, top_fixes, deep=None, cn=None):
    """Fix 13 Nov (P2): the member's thread shows output.answer. A review used to leave it empty (everything sat in output.deep),
    so the review looked like nothing came back. This is the same review as plain markdown: score, verdict, the fixes, next moves."""
    deep = deep if isinstance(deep, dict) else {}
    if score is None:   # G17: under half the rules could be checked from the work itself
        n = cn or {}
        out = [f"**{label} review: no overall score** (only {n.get('assessed', 0)} of {n.get('total', 0)} rules could be checked from what's in the work)"]
    else: out = [f"**{label} review: {score}/100**"]
    v = str(deep.get("verdict") or summary or "").strip()
    if v: out.append(v)
    fixes = [f for f in (deep.get("fixes") or []) if isinstance(f, dict) and f.get("after")]
    if fixes:
        out.append("**What to change**")
        from .. import attribution as _atm   # live b03ed11a: a reason that was only evidence refs showed as "(E1, E2)" after the fix
        for f in fixes[:6]:
            line = f"- **{f.get('title') or 'Fix'}**: {_atm.no_ref_marks(str(f['after']))}"
            why = _atm.no_ref_marks(str(f.get("why") or "")).strip(" .;,")
            if why and not _atm._REF_ONLY.match(why): line += f" _({why})_"
            out.append(line)
    elif top_fixes:
        from .. import attribution as _atm
        out.append("**What to change**"); out += [f"- {_atm.no_ref_marks(str(x))}" for x in top_fixes[:6] if str(x).strip()]
    nm = [x for x in (deep.get("next_moves") or []) if str(x).strip()]
    if nm: out.append("**Next moves**"); out += [f"- {x}" for x in nm[:4]]
    if deep.get("rewrite"): out.append("A full rewrite is below the review.")
    return "\n\n".join(out[:2]) + ("\n\n" + "\n".join(out[2:]) if len(out) > 2 else "")
