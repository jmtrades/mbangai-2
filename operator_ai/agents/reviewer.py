"""Work Reviewer: scored audit of a student asset against the course's own rules, with exact fixes and citations."""
from .. import mbang_method as _mm
import re
from .. import llm, tools, guardrails
from ..rubrics import RUBRICS, AI_WORDS, detect
from ..runtime import Run, scrub

CTA_VERB = r"(?:book|click|tap|apply|register|sign up|call (?:us|me|now|our)|dm|message|reply|watch|grab|join|schedule|comment|visit|download|get (?:started|your|the)|claim|reserve|text|fill (?:out|in)|follow us|submit|contact us|let me know)"
CTA_START = re.compile(r"^\s*(?:(?:so|just|now|then|also|go ahead and|simply)[, ]+)?" + CTA_VERB + r"\b", re.I)
CTA_INLINE = re.compile(r"\b(?:link (?:below|in (?:the )?bio)|book a (?:call|slot|time)|dm me|reply (?:with|yes|y)\b|comment ['\"]?\w+['\"]? below)", re.I)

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

FLOOR_KINDS = {"ad", "funnel_page"}   # where the rubric's CTA rule is exactly "one clear CTA" (VSL/Loom CTAs must also be "book a call": left to the model)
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

def assess(crit, text, h):
    """Each criterion gets status pass / fail / not_assessable (shown as "Not shown"). A quote that isn't in the work is dropped."""
    for c in crit:
        has = quoted(c.get("quote"), text)
        if c.get("quote") and not has: c["quote"] = ""
        if c.get("status") == "not_assessable": pass   # the rules-only fallback had nothing to check this with
        elif c["score"] >= PASS_AT:
            clean = c["key"] in ABSENCE_KEYS and not h.get("guardrail_flags") and not (c["key"] == "language" and h.get("ai_words"))
            if has: c["status"] = "pass"
            elif clean:
                c["status"] = "pass"; c["evidence"] = f"Checked all {h.get('words', 0)} words: nothing of this kind found."
            else: c["status"] = "not_assessable"
        else: c["status"] = "fail"
        if c["status"] == "not_assessable": c["issue"] = NOT_SHOWN
    return crit

def counts(crit):
    """One list, every count: "N of M pass", "K to fix" and "J not shown" can never disagree."""
    n = {"pass": 0, "fail": 0, "not_assessable": 0}
    for c in crit: n[c.get("status") if c.get("status") in n else "fail"] += 1
    return {**n, "total": len(crit), "assessed": n["pass"] + n["fail"]}

def weighted(crit):
    """Score over the assessed criteria only; None (withheld) when fewer than half of them could be assessed."""
    got = [c for c in crit if c.get("status") in ("pass", "fail")]
    if not got or 2 * len(got) < len(crit): return None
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
    if k == "length" and kind == "loom_transcript": s, why = (8, "Length in range.") if 5 <= h["est_minutes_spoken"] <= 15 else (4, f"~{h['est_minutes_spoken']} min spoken; SOP range is 5-15.")
    return s, why

COACH_KIND = {"dm_script": "dm", "loom_transcript": "cold_video_pitch"}

@_mm.applies(kind='review', text=0, kind_arg='kind')
def run(text, kind="auto", student=None, _started=None):
    r = Run("reviewer", f"Review ({kind}): {text[:60]}", {"kind": kind, "chars": len(text), "student": student}, subject=student or "")
    if _started: _started(r.id)
    from .. import review_input as _ri
    if _ri.URL.search(text or "") and _ri.words(_ri.URL.sub(" ", text)) < _ri.MIN_WORDS:
        # retest 29b01706 #4 (G16/G17): a link with nothing fetched behind it is never scored, rewritten or charged
        msg = _ri.VIDEO_MSG if any(_ri.is_video(x) for x in _ri.URL.findall(text)) else _ri.PAGE_MSG
        return _not_reviewed(r, msg, "link not opened")
    if _ri.words(text) < _ri.MIN_WORDS:   # G16/G18: under 15 real words there is nothing to score: ask for the work, charge nothing
        return _not_reviewed(r, SHORT_MSG, "too little to review")
    r.plan(["Identify asset type", "Load the course rubric for that type", "Run rule checks (length, hook, CTA, AI words, compliance)",
            "Retrieve the course passage behind each rule", "Score each criterion with exact fixes + citations", "Verify citations and compute the score"])
    if kind == "auto" or kind not in RUBRICS:
        kind = r.tool("detect_asset_type", {"chars": len(text)}, lambda: detect(text), plan_idx=0)
    else:
        r.tool("detect_asset_type", {"given": kind}, lambda: kind, plan_idx=0)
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
    _ex = ThreadPoolExecutor(1); deep_f = _ex.submit(_ctx_runner(), deep_review.work, text, rub["label"], ev_all, ctx_line); _ex.shutdown(wait=False)
    try:
        sysmsg = tools.persona() + (
            "\nYou are the Work Reviewer. Audit the student's asset ONLY against the rubric criteria, using the course EVIDENCE passages as the rules. "
            "For each criterion: score 0-10, quote the weak part of the asset, give an EXACT fix (rewritten line(s) the student can paste), and cite evidence refs like [E3]. "
            "If the evidence doesn't actually support a criterion, say 'course material thin here' and score conservatively. Never invent results, testimonials or prices; a fix must never imply proof the student didn't supply: leave that claim out (no [placeholders], no [First Name]). "
            "Never give the reader or the student's client a situation the asset doesn't state (a job, children, a partner, money trouble, health, a backstory): use only the asset's own words. Be strict: generic hooks ('business owner who wants growth') score 4 or below. "
            "no pricing or fee wording in fixes. Return JSON: {\"criteria\":[{\"key\":..,\"score\":0-10,\"issue\":..,\"quote\":..,\"fix\":..,\"refs\":[\"E1\"]}],"
            "\"summary\":\"2-3 sentences\",\"top_fixes\":[\"3 most important fixes, each with [E#]\"],\"rewrite\":\"improved version of the first 1-3 lines/hook\"}")
        rubtxt = "\n".join(f"- {c['key']}: {c['label']} (evidence: {', '.join(crit_ev[c['key']])})" for c in rub["criteria"])
        out, secs = r.tool("llm.score_asset", {"criteria": len(rub["criteria"]), "evidence": len(ev_all)}, lambda: llm.chat(
            sysmsg, f"ASSET TYPE: {rub['label']}\nRULE CHECKS: {h}\n\nRUBRIC:\n{rubtxt}\n\nEVIDENCE:\n{tools.fmt_evidence(ev_all, 700)}\n\nASSET:\n\"\"\"\n{text[:12000]}\n\"\"\"",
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
            crit_out.append({"key": c["key"], "label": c["label"], "weight": c["w"], "score": s, "issue": why, "quote": q, "fix": "See the cited course rule.", "refs": crit_ev[c["key"]][:1],
                             **({"status": "not_assessable"} if why.startswith("Heuristic only") else {})})
        summary = "Heuristic review only (AI unavailable). Scores are rough rule checks; read the cited course passages for each rule."
    crit_out = r.tool("rule_calibration", {"cta_asks": h["cta_asks"]}, lambda: calibrate(crit_out, h, kind), summarize=lambda o: [(c["key"], c["score"]) for c in o if c["key"] == "cta"]) if mode == "ai" else crit_out
    crit_out = r.tool("evidence_check", {"criteria": len(crit_out)}, lambda: assess(crit_out, text, h), summarize=lambda o: counts(o))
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
    lf = r.tool("line_fixes", {"type": ck}, lambda: coaching.line_fixes(text, ck), summarize=lambda o: {"fixes": len(o)}) if ck else []
    try: deep = r.tool("full_review", {"type": rub["label"]}, lambda: deep_f.result(timeout=150),
                       summarize=lambda o: {"fixes": len((o or {}).get("fixes", [])), "rewrite": bool((o or {}).get("rewrite"))})
    except Exception: deep = None
    # A16: findings only for what is in the draft (quoted span present, no tactic it doesn't use), no tics/[placeholders], rewrites
    # through the claim/story guard; any copy-guardrail block caps the score at a failing value with a "Blocked:" headline
    from .. import review_guard, critique
    try:
        from .. import member_context
        prof = member_context.profile(student) if student else None
    except Exception:
        prof = None
    cr = review_guard.clean_review({"criteria": crit_out, "summary": summary, "top_fixes": top_fixes, "rewrite": rewrite, "deep": deep}, text, prof)
    summary, top_fixes, rewrite, deep = cr["summary"], cr["top_fixes"], cr["rewrite"], cr["deep"]
    blocks = [b for b in critique.guard_failures(text, ck in coaching.OUTREACH, ck not in coaching.OUTREACH) if b["blocking"]] + \
             [f for f in lf if f.get("blocking")]
    blocked = None
    if blocks:
        total = min(total, critique.BLOCK_CAP) if total is not None else None; blocked = "Blocked: " + "; ".join(critique.blocked_reasons(blocks))
    cn = counts(crit_out)
    ans = review_answer(rub["label"], total, summary, top_fixes, deep, cn)
    if blocked and ans: ans = f"**{blocked}**\n\n" + ans
    try:   # FINAL A2: ad-review points carry references too: the programme lessons/SOPs the scored points were checked against
        from .. import attribution
        from .coach import grounded_marker
        refd = [e for e in ev_all if e["ref"] in used] or [e for e in ev_all if e.get("_origin") == "programme"]   # P8 #4: the lessons the points were checked against
        labs = [attribution.member_cite(e) for e in refd][:6]
        marker = grounded_marker(labs) if labs else ""
        if marker and ans: ans = ans.rstrip() + "\n\n" + marker
    except Exception: marker = ""
    return r.finish({"answer": ans, "deep": deep, "type": kind, "type_label": rub["label"], "score": total, "blocked": blocked, "formula":
                     "score = weighted average of the scores (0-10) of the criteria the work shows evidence for, x 10; criteria not shown are left "
                     "out; no score when under half can be checked; any blocked claim caps it at " + str(critique.BLOCK_CAP),
                     "mode": mode, "criteria": crit_out, "counts": cn, "summary": summary,
                     "top_fixes": top_fixes, "rewrite": rewrite, "checks": h, "evidence": [_safe_ev(e) for e in ([e for e in ev_all if e["ref"] in used] or ev_all[:6])],
                     "line_fixes": lf, "coaching_kind": ck, **({"programme_refs": marker} if marker else {})})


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
        if not (tenancy.is_client() and tenancy.is_programme() and member_method.cites_on()): return []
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
        for f in fixes[:6]:
            line = f"- **{f.get('title') or 'Fix'}**: {f['after']}"
            if f.get("why"): line += f" _({f['why']})_"
            out.append(line)
    elif top_fixes:
        out.append("**What to change**"); out += [f"- {x}" for x in top_fixes[:6] if str(x).strip()]
    nm = [x for x in (deep.get("next_moves") or []) if str(x).strip()]
    if nm: out.append("**Next moves**"); out += [f"- {x}" for x in nm[:4]]
    if deep.get("rewrite"): out.append("A full rewrite is below the review.")
    return "\n\n".join(out[:2]) + ("\n\n" + "\n".join(out[2:]) if len(out) > 2 else "")
