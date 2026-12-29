"""Package 21: editable ad / VSL scripts, variants and briefs built from the member's own customer language.

What this module does (deterministic, offline, nothing leaves the machine, nothing is written to any ad account):
buying_reasons(member)  -> the evidenced reasons someone would buy, each tied to a profile field or a member-provided testimonial.
                           A reason with no evidence is listed under needs_evidence and never becomes an ad.
variant(member, reason) -> one whole ad (hook / body / CTA) built around ONE reason, with a stated market-awareness level and ONE
                           intended action, plus the checks: reason continuity, one action, hook claims (unverified numbers, authority,
                           scarcity rejected), compliance, fabrication (no number that isn't in the evidence), competitor overlap
                           (structure may be reused; any verbatim run longer than MAX_RUN words fails), awareness fit.
script_for(variant)     -> a timed VSL-style beat sheet for that variant, same single reason from hook to CTA.
label_set(variants)     -> 'new_reason' vs 'presentation_refresh': a new hook, presenter or background on the same body is a refresh,
                           not a new buying reason. Diversified means distinct reasons across the set.
cadence(member)         -> which production route the member's actual team and spend support: the volume route (50+ creatives a
                           week) or 15-20 genuinely different whole ads a month. Never defaults to the high-volume target; when
                           resources are unknown the status is 'uncertain' and the manageable route is proposed pending confirmation.
                           The source's own cadence wording is abbreviated and inconsistent, so every cadence carries that caveat.
brief(member, ...)      -> the editable brief: reasons, variants, diversity labels, cadence, uncertainty notes, and the explicit approval
                           step (approval_required True; native_write False) that sits before any write to a platform.

Teaching basis (internal provenance, never shown as a named identity): sops/ad_diversification.txt (reasons -> whole ads, two paths,
hook-body-CTA alignment) and sops/direct_response_ad_creation.txt (one immediate measurable action; copy check before upload).
The source guidance is dated account observation, not independent current-platform verification; see UNCERTAINTY."""
import re
from . import ad_compliance as AC
from . import guardrails as G
from . import hook_lab as HL

VERSION = "creative_brief@1"
SOURCES = {"sop": ["sops/ad_diversification.txt:111-188", "sops/ad_diversification.txt:968-999", "sops/direct_response_ad_creation.txt:18-19", "sops/direct_response_ad_creation.txt:1500-1520"]}
MAX_RUN = 8   # a shared verbatim run of more than this many words is copying, not structure

UNCERTAINTY = [
    "Cadence figures come from the source's own account observations in mid-2025 and are abbreviated inconsistently there ('50+ creatives per week', "
    "'50X a week', 'approximately 200 creatives per month' for the volume path; '15-20 unique ads per month' for the diverse path). They are "
    "treated as a dated range to confirm against your own results, not a current platform rule.",
    "Nothing here has been tested against a live ad account. Every variant is a draft for you to edit and approve.",
]

AWARENESS = {
    "unaware": "Lead with the person and their situation, not the problem or the offer.",
    "problem_aware": "Lead with the problem in their own words and what leaving it costs.",
    "solution_aware": "Lead with the method and how it differs from what they have tried.",
    "product_aware": "Lead with the offer and member-provided proof; answer one objection.",
    "most_aware": "Lead with the offer and the action; keep it short.",
}
# one intended action per ad: id -> (imperative phrase, action type)
ACTIONS = {"book_call": ("book a call", "book"), "apply": ("apply", "apply"), "download": ("download the guide", "download"),
           "watch": ("watch the training", "watch"), "buy": ("order it", "buy"), "message": ("send us a message", "message")}
ACTION_TYPES = {"book": r"\b(?:book|schedule|reserve)\b", "apply": r"\b(?:apply|application|register|sign up|join|enrol+)\b",
                "download": r"\b(?:download|grab|get (?:the|your) (?:guide|checklist|pdf))\b", "watch": r"\bwatch\b",
                "buy": r"\b(?:buy|order|purchase|checkout|add to (?:cart|basket))\b", "message": r"\b(?:reply|message|dm|comment|text us)\b"}
_ACT_RX = {k: re.compile(v, re.I) for k, v in ACTION_TYPES.items()}
_STOP = HL._STOP | {"their", "them", "what", "when", "where", "which", "about", "would", "could", "should", "there", "these", "those", "than", "then",
                    "also", "just", "very", "really", "every", "each", "some", "most", "many", "much", "well", "here", "been", "being", "were",
                    "will", "want", "wants", "like", "keep", "keeps", "stop", "without", "while", "still", "before", "after", "because", "ever",
                    "told", "said", "says", "with", "that", "this", "from", "your", "they", "have", "does", "done", "doing", "make", "made",
                    "gets", "getting", "need", "needs", "right", "thing", "things", "something", "someone", "anyone", "everyone", "offer"}

def _t(v, n=160): return re.sub(r"\s+", " ", str(v or "")).strip().rstrip(".")[:n]
def _lc(v): v = _t(v); return v[:1].lower() + v[1:] if v and not re.match(r"^[A-Z]\w*[A-Z]|^I\b", v) else v
def _cap(v): v = _t(v); return v[:1].upper() + v[1:]
def _words(t): return re.findall(r"[a-z0-9]+", (t or "").lower())
def _anchors(text): return sorted({w for w in re.findall(r"[a-z]{4,}", (text or "").lower()) if w not in _STOP})
def _nums(t): return {x.strip(".,") for x in re.findall(r"\d[\d,.]*", t or "") if x.strip(".,")}
def _gerund(v):
    v = _lc(v)
    return v if re.match(r"^\w+ing\b", v) else v

# ------------------------------------------------------------------ evidence and reasons
def evidence_pool(member):
    """Everything a number or claim may be checked against: profile values, member-provided testimonials, evidence the member typed."""
    p = (member or {}).get("profile") or {}
    parts = [str(v) for v in p.values() if v not in (None, "")]
    parts += [str(t) for t in (member or {}).get("testimonials") or [] if str(t).strip()]
    for r in (member or {}).get("buying_reasons") or []:
        if isinstance(r, dict):
            parts += [str(r.get("reason") or ""), str(r.get("evidence") or "")]
    return " \n ".join(parts)

def buying_reasons(member):
    """-> {reasons: [...], needs_evidence: [...]} . Each reason: id, category, reason (member wording), evidence [{source, text}], anchors."""
    m = member or {}; p = m.get("profile") or {}
    out, needs = [], []
    def add(rid, cat, reason, aim, ev):
        out.append({"id": rid, "category": cat, "reason": reason, "aim": aim, "evidence": ev, "anchors": _anchors(reason + " " + " ".join(e["text"] for e in ev))})
    if p.get("pain"): add("avoid_pain", "avoid a cost they already feel", f"stop {_lc(p['pain'])}", f"stop {_lc(p['pain'])}", [{"source": "profile:pain", "text": _t(p["pain"])}])
    if p.get("result"): add("outcome", "get the result they want", _lc(p['result']), _lc(p['result']), [{"source": "profile:result", "text": _t(p["result"])}])
    if p.get("mechanism"): add("mechanism", "a method that works differently", f"a different way of doing it: {_t(p['mechanism'])}", f"use {_t(p['mechanism'])}", [{"source": "profile:mechanism", "text": _t(p["mechanism"])}])
    if p.get("avatar"): add("fit", "built for people like them", f"made for {_lc(p['avatar'])}, not a general audience", f"work from a plan made for {_lc(p['avatar'])}", [{"source": "profile:avatar", "text": _t(p["avatar"])}])
    if p.get("timeframe_days") not in (None, ""):
        add("timeframe", "a defined timeframe", f"a plan with a defined {_t(p['timeframe_days'])}-day timeframe", f"work to a defined {_t(p['timeframe_days'])}-day plan", [{"source": "profile:timeframe_days", "text": _t(p["timeframe_days"])}])
    if p.get("deliverables"): add("included", "knowing exactly what they get", f"knowing exactly what's included: {_lc(p['deliverables'])}", "know exactly what you get", [{"source": "profile:deliverables", "text": _t(p["deliverables"])}])
    for i, t in enumerate([x for x in m.get("testimonials") or [] if str(x).strip()], 1):
        t = _t(t, 400); gist = re.split(r"(?<=[.!?])\s+", t)[0][:120].rstrip(".")
        add(f"client_words_{i}", "what a client said (member-provided)", f"in a client's words: {gist}", "see if it fits", [{"source": "testimonial (member-provided)", "text": t}])
    for i, r in enumerate(m.get("buying_reasons") or [], 1):
        if not isinstance(r, dict): r = {"reason": str(r)}
        reason = _t(r.get("reason"))
        if not reason: continue
        ev = _t(r.get("evidence"), 400)
        if ev: add(f"member_reason_{i}", "a reason the member stated, with evidence", reason, f"have {_lc(reason)}", [{"source": "member-stated evidence", "text": ev}])
        else: needs.append({"reason": reason, "why": "no evidence given; it stays out of the ads until you add what backs it"})
    return {"reasons": out, "needs_evidence": needs}

# ------------------------------------------------------------------ checks
def continuity(hook, body, cta, reason, others=(), shared=()):
    """Hook, body and CTA argue the same one reason: the reason's anchors appear in hook and body, and no other reason's anchors take over.
    shared = words every ad in the set may use (offer name, who it's for); they don't count as another reason taking over."""
    a = set(reason["anchors"]); hk, bd, ct = set(_words(hook)), set(_words(body)), set(_words(cta))
    hook_hits, body_hits, cta_hits = sorted(a & hk), sorted(a & bd), sorted(a & ct)
    drift = []
    for o in others:
        if o["id"] == reason["id"]: continue
        own = set(o["anchors"]) - a - set(shared)
        if len(own & bd) >= 2 and len(own & bd) > len(body_hits): drift.append(o["id"])
    ok = bool(hook_hits) and bool(body_hits) and not drift
    return {"ok": ok, "reason_id": reason["id"], "hook_hits": hook_hits, "body_hits": body_hits, "cta_hits": cta_hits, "drift": drift}

def one_action_check(*texts):
    """Exactly one intended action type across the given lines (the CTA, usually)."""
    t = " ".join(x or "" for x in texts); found = [k for k, rx in _ACT_RX.items() if rx.search(t)]
    return {"ok": len(found) == 1, "actions": found, "why": "" if len(found) == 1 else ("no action asked for" if not found else "more than one action: pick one")}

def fabrication_scan(text, member):
    """No number that isn't in the evidence pool, no invented result, no claim the house rules block."""
    pool = evidence_pool(member); ev = _nums(pool); hits = []
    for n in sorted(_nums(text)):
        if n not in ev and n.replace(",", "") not in {x.replace(",", "") for x in ev}: hits.append({"type": "unsupported_number", "match": n})
    for f in G.scan(text):
        if f["group"] == "claims": hits.append({"type": "claim", "match": f["match"], "rule": f["rule"]})
    if G.INVENTED.search(text or ""): hits.append({"type": "invented_result", "match": G.INVENTED.search(text).group(0)[:80]})
    return {"ok": not hits, "hits": hits}

def _ngrams(words, n): return {tuple(words[i:i + n]) for i in range(max(0, len(words) - n + 1))}

def competitor_overlap(text, competitor_texts, max_run=MAX_RUN):
    """Longest verbatim word run shared with any supplied competitor text. Structure is free to reuse; a run longer than max_run fails."""
    w = _words(text); longest, where = 0, ""
    for ct in competitor_texts or []:
        cw = _words(ct)
        if not cw or not w: continue
        n = max_run + 1
        if _ngrams(w, n) & _ngrams(cw, n):
            while n <= len(w) and _ngrams(w, n) & _ngrams(cw, n): n += 1
            run = n - 1
        else:
            run = 0
            for k in range(min(len(w), max_run), 0, -1):
                if _ngrams(w, k) & _ngrams(cw, k): run = k; break
        if run > longest: longest = run; where = " ".join(next(iter(_ngrams(w, run) & _ngrams(cw, run)))) if run else ""
    return {"ok": longest <= max_run, "longest_shared_run": longest, "max_run": max_run, "shared": where}

def competitor_structure(text):
    """What may be learned from a competitor ad: its structure only (hook type, beat order, CTA type), never its words."""
    lines = [l.strip() for l in re.split(r"(?<=[.!?])\s+|\n+", text or "") if l.strip()]
    if not lines: return {"hook_type": "", "beats": 0, "cta_type": "", "length_words": 0}
    first = lines[0]
    hook_type = "question" if first.endswith("?") else "statement" if not re.search(r"\b(?:i|we|my|our)\b", first, re.I) else "first_person"
    acts = one_action_check(lines[-1])["actions"]
    return {"hook_type": hook_type, "beats": len(lines), "cta_type": acts[0] if acts else "none", "length_words": len(_words(text)),
            "note": "Structure only. Write your own words from your customers' language; the overlap check fails any copied run."}

def awareness_fit(hook, awareness, member, reason):
    p = (member or {}).get("profile") or {}; hl = (hook or "").lower()
    need = {"unaware": _anchors(p.get("avatar")), "problem_aware": _anchors(p.get("pain")) or reason["anchors"], "solution_aware": _anchors(p.get("mechanism")),
            "product_aware": _anchors(p.get("offer")), "most_aware": []}.get(awareness, [])
    if awareness == "most_aware": ok = bool(one_action_check(hook)["actions"]) and bool(_anchors(p.get("offer")) and any(a in hl for a in _anchors(p.get("offer"))))
    else: ok = (not need) or any(a in hl for a in need)
    return {"ok": ok, "awareness": awareness, "rule": AWARENESS.get(awareness, ""), "looked_for": need[:6]}

# ------------------------------------------------------------------ variant
def _phrase(reason):
    r = reason["reason"]
    return re.sub(r"^(?:in a client's words|a different way of doing it|knowing exactly what's included):\s*", "", r)

def _hook(reason, awareness, p, action):
    offer = _t(p.get("offer")) or "[your offer]"; avatar = _lc(p.get("avatar")) or "[who it's for]"; mech = _t(p.get("mechanism")); pain = _lc(p.get("pain"))
    ph = reason.get("aim") or _phrase(reason); cat = reason["category"]
    if cat.startswith("what a client said"):
        lead = {"unaware": f"{_cap(avatar)}: here's what one client told us, in their words.",
                "problem_aware": f"{_cap(pain)}? A client perspective on {offer}." if pain else f"One client said this about {offer}.",
                "solution_aware": f"Here's what one client said after trying {_lc(mech or offer)}.",
                "product_aware": f"{offer}, in one client's own words.",
                "most_aware": f"{offer} is open. One client's words, then {ACTIONS[action][0]}."}
        return lead.get(awareness, lead["problem_aware"])
    lead = {"unaware": f"{_cap(avatar)}: there's a simpler way to {ph}.",
            "problem_aware": (f"Still {_gerund(pain)}? That cost is the one thing this is built to stop." if reason["id"] == "avoid_pain" else
                              f"Still {_gerund(pain)}? Here's a way to {ph}.") if pain else f"Here's the one reason this matters: {ph}.",
            "solution_aware": f"Here's how {mech} helps {avatar} {ph}." if mech else f"Here's how {avatar} {ph}, step by step.",
            "product_aware": f"Inside {_lc(offer)}: how {avatar} {ph}.",
            "most_aware": f"{offer} is open. {_cap(ACTIONS[action][0])} if you want to {ph}."}
    return lead.get(awareness, lead["problem_aware"])

def _body(reason, p):
    offer = _t(p.get("offer")) or "the offer"; avatar = _lc(p.get("avatar")) or "[who it's for]"; ph = _phrase(reason); cat = reason["category"]
    ev = reason["evidence"][0]
    if cat.startswith("what a client said"):
        return (f"Member-provided testimonial: \"{ev['text']}\" "
                f"{_cap(offer)} is for {avatar}.")
    if reason["id"] == "avoid_pain":
        return (f"Most {avatar} are told to keep going the same way, and {_lc(p.get('pain'))} is the cost. "
                f"{_cap(offer)} is built to {ph}: that is the one thing it is for. If that is the cost you feel most, this is for you.")
    if reason["id"] == "outcome":
        return (f"For {avatar}, the point is to {ph}. {_cap(offer)} is set up around that one result, nothing else. "
                f"We show you the steps, in order, and you decide if it fits.")
    if reason["id"] == "mechanism":
        return (f"{_cap(offer)} works through {_t(p.get('mechanism'))}. That is a different way of doing it, and it is why {avatar} who tried the usual advice try this next. "
                f"We walk you through how it works before you decide anything.")
    if reason["id"] == "fit":
        return (f"{_cap(offer)} is {ph}. Everything in it is written for {avatar}, so you are not adapting advice meant for someone else. "
                f"If that describes you, the next step is simple.")
    if reason["id"] == "timeframe":
        return (f"{_cap(offer)} is {ph}. You know the start, the end and what happens each week, so you are not guessing how long this takes. "
                f"That is the one reason this ad is about.")
    if reason["id"] == "included":
        return (f"With {offer} you know exactly what you get: {_lc(p.get('deliverables'))}. No vague promises, just the list. "
                f"That is the one reason this ad is about.")
    return (f"Here is the reason, in plain words: {ph}. {_cap(offer)} is built around it for {avatar}. "
            f"Member-stated evidence: {ev['text']}")

def _cta(action, reason, p, urgency=None):
    phrase, _ = ACTIONS.get(action, ACTIONS["book_call"])
    tail = reason.get("aim") or _phrase(reason)
    line = f"{_cap(phrase)} to {tail}." if reason["id"] != "outcome" and not reason["id"].startswith("client_words_") else f"{_cap(phrase)}."
    if isinstance(urgency, dict) and _t(urgency.get("text")) and _t(urgency.get("basis")):
        line += f" {_cap(urgency['text'])} because {_lc(urgency['basis'])}."
    return line

def _directed(p, reason, awareness):
    """Write an evidenced angle, then select the shot for this stage of awareness."""
    from .teaching_example import lesson
    offer, method, who, goal, pain = (_t(p.get(k)) for k in ("offer", "mechanism", "avatar", "result", "pain"))
    plan = lesson(offer, method, who, goal)
    if not plan or not pain:
        return None
    key = reason["id"]
    subject = reason["evidence"][0]["text"]
    first = _t(re.split(r"(?:,(?!\d{3}(?!\d))|[;])", _t(p.get("deliverables")))[0])
    # A full ad is a scene, an argument and an action. Change the demonstration
    # as well as the lead when the audience already knows the method or product.
    if key.startswith("client_words_"):
        return None
    lead = {"avoid_pain": f"{_cap(pain)}? {plan.question}",
            "outcome": f"One goal after {pain} — {goal}.",
            "mechanism": f"{_cap(method)} in practice. The problem — {pain}.",
            "fit": f"For {who}. Does this sound familiar — {pain}?",
            "included": f"{_cap(first)}. What does that mean for {pain}?",
            "timeframe": f"{_cap(pain)}? What fits in a {subject}-day plan?"}.get(key)
    if not lead:
        return None
    focus = {"included": first, "timeframe": f"{subject}-day plan"}.get(key, subject)
    stage = {"unaware": 0, "problem_aware": 0, "solution_aware": 1, "product_aware": 2, "most_aware": 2}[awareness]
    angle = {"avoid_pain": 0, "outcome": 2, "mechanism": 1, "fit": 2, "included": 1, "timeframe": 0}[key]
    title, shot, demo = plan.beats[(angle + stage) % 3]
    if awareness == "solution_aware":
        lead = f"{_cap(method)}. {plan.question}" if key == "mechanism" else f"{_cap(method)} in practice — {focus}."
    elif awareness == "product_aware":
        lead = f"Inside {offer} — {focus}."
    elif awareness == "unaware":
        lead = f"For {who}. " + (plan.opening if key == "fit" else f"Today's focus — {focus}.")
    else:
        if awareness == "most_aware":
            return None
    point = {"avoid_pain": f"That's a starting point for discussing {pain} in {offer}.",
             "outcome": f"Start with the outcome you want — {goal}.",
             "mechanism": f"This is a way to explore {method}.",
             "fit": f"We designed {offer} for {who}.",
             "included": f"Included in {offer} — {subject}.",
             "timeframe": f"The plan covers {subject} days."}[key]
    if key not in ("avoid_pain", "fit", "included") and awareness != "product_aware":
        point += f" That's our focus in {offer}."
    if awareness == "product_aware":
        body = f"{point} {plan.bring} {demo}"
    elif awareness == "solution_aware":
        body = f"{demo} {point}" if key == "mechanism" else f"{demo} {point} {plan.question}"
    else:
        if key == "avoid_pain":
            body = f"{plan.opening} {demo} {point}"
        elif key in ("included", "fit"):
            body = f"{point} {plan.bring} {demo}"
        elif key == "mechanism":
            body = f"{demo} {point}"
        else:
            body = f"{point} {demo}"
    return lead, body, shot, title


def variant(member, reason, awareness="problem_aware", action="book_call", vid=None, presenter="", background="", competitors=None, others=None):
    """One whole ad around ONE evidenced reason. Editable fields: hook, body, cta (presenter/background are presentation only)."""
    m = member or {}; p = m.get("profile") or {}
    awareness = awareness if awareness in AWARENESS else "problem_aware"; action = action if action in ACTIONS else "book_call"
    hook, body, cta = _hook(reason, awareness, p, action), _body(reason, p), _cta(action, reason, p, m.get("urgency"))
    scene = _directed(p, reason, awareness)
    if scene:
        hook, body, shot, overlay = scene
        cta = _cap(ACTIONS[action][0]) + "."
        urgency = m.get("urgency")
        if isinstance(urgency, dict) and _t(urgency.get("text")) and _t(urgency.get("basis")):
            cta += f" {_cap(urgency['text'])} because {_lc(urgency['basis'])}."
    v = {"id": vid or f"v_{reason['id']}", "reason_id": reason["id"], "reason": reason["reason"], "reason_category": reason["category"], "evidence": reason["evidence"],
         "awareness": awareness, "awareness_rule": AWARENESS[awareness], "intended_action": action, "hook": hook, "body": body, "cta": cta,
         "presenter": _t(presenter), "background": _t(background), "editable": ["hook", "body", "cta"], "label": "new_reason"}
    if scene: v.update(shot=shot, overlay=overlay)
    v["checks"] = run_checks(v, m, reason, competitors=competitors, others=others)
    v["ok"] = all(c["ok"] for c in v["checks"].values())
    return v

def run_checks(v, member, reason, competitors=None, others=None):
    p = (member or {}).get("profile") or {}
    full = " ".join((v["hook"], v["body"], v["cta"]))
    comp = AC.check(full)
    claims = HL.claim_scan(v["hook"], evidence_pool(member), authority=str(p.get("authority") or (member or {}).get("authority") or ""))
    shared = _anchors(" ".join(str(p.get(k) or "") for k in ("offer", "avatar", "niche", "business_name")))
    return {"reason_continuity": continuity(v["hook"], v["body"], v["cta"], reason, others or [], shared),
            "one_action": one_action_check(v["cta"]),
            "hook_claims": claims,
            "awareness_fit": awareness_fit(v["hook"], v["awareness"], member, reason),
            "compliance": {"ok": comp["score"] >= 85, "score": comp["score"], "issues": [i["area"] for i in comp["issues"]], "rewrite": comp["rewrite"] if comp["score"] < 85 else ""},
            "fabrication": fabrication_scan(full, member),
            "competitor_overlap": competitor_overlap(full, competitors or (member or {}).get("competitor_text") or [])}

def recheck(v, member, reasons, competitors=None):
    """After the member edits hook/body/cta, run every check again on the edited text."""
    r = next((x for x in reasons if x["id"] == v["reason_id"]), None)
    if r is None: raise ValueError("Unknown reason for this variant; pick a reason from the brief.")
    v = dict(v); v["checks"] = run_checks(v, member, r, competitors=competitors, others=reasons); v["ok"] = all(c["ok"] for c in v["checks"].values())
    return v

# ------------------------------------------------------------------ VSL / video beat sheet
def checked_script(script, evidence=""):
    """Rebuild the beat boundaries after cleaning, including legacy scripts."""
    from . import claim_check, output_guard, case_proof
    beats = script.get("beats") or []
    if not isinstance(beats,list) or not beats or not all(isinstance(b,dict) for b in beats): return script
    seconds = script.get("seconds") or beats[-1].get("to") or 60
    if not isinstance(seconds,(int,float)) or seconds < len(beats): return script
    start, lines = 0, []
    for i,beat in enumerate(beats):
        raw = re.sub(r"(?i)\[(?:cut:|claim removed|rewrite)[^\]]*\]", "", str(beat.get("line") or ""))
        line = claim_check.generated(case_proof.drop(raw, str(evidence)),evidence)
        line = output_guard.guard(line,member_text=str(evidence),fragment=True)[0] if line else ""
        end = beat.get("to")
        if not isinstance(end,(float,int)): end = round((i+1)*seconds/len(beats))
        end = seconds if i+1 == len(beats) else min(max(start+1,end),seconds-len(beats)+i+1)
        lines.append({**beat,"from":start,"to":end,"line":line,"compliance": AC.check(line)["score"] if line.strip() else 100})
        start = end
    return {**script,"beats":lines,"seconds":seconds}


def script_for(v, seconds=60, evidence=""):
    """A timed beat sheet from one variant: the same single reason from hook to CTA. Lines are editable; checks travel with it."""
    sents = [s for s in re.split(r"(?<=[.!?\"])\s+", v["body"]) if s.strip()]
    mid = max(1, len(sents) // 2)
    beats = [(0, 5, "Hook", v["hook"]), (5, int(seconds * 0.35), "Why this reason", " ".join(sents[:mid])),
             (int(seconds * 0.35), int(seconds * 0.8), "What it means for you", " ".join(sents[mid:]) or (sents[-1] if sents else "")),
             (int(seconds * 0.8), seconds, "One action", v["cta"])]
    lines = [{"from": a, "to": b, "beat": n, "line": l, "compliance": AC.check(l)["score"] if l.strip() else 100} for a, b, n, l in beats]
    return checked_script({"version": VERSION, "variant_id": v["id"], "reason_id": v["reason_id"], "awareness": v["awareness"], "intended_action": v["intended_action"],
            "seconds": seconds, "beats": lines, "editable": True, "one_action": one_action_check(lines[-1]["line"]),
            "format": "Vertical 9:16 main cut; film the whole ad as one unit around this one reason; do not splice this hook onto another body."},evidence)

# ------------------------------------------------------------------ diversity
def _sig(v): return re.sub(r"[^a-z0-9 ]", "", (v.get("body", "") + " " + v.get("cta", "")).lower()).strip()

def label_set(variants):
    """'new_reason' once per reason; a second variant on the same reason, or the same body+CTA under a new hook / presenter / background,
    is a 'presentation_refresh'. Returns the labelled list plus the diversity summary."""
    seen_reason, seen_sig, out = {}, {}, []
    for v in variants:
        v = dict(v); why = ""
        if v["reason_id"] in seen_reason: why = f"same buying reason as {seen_reason[v['reason_id']]}"
        elif _sig(v) in seen_sig: why = f"same body and CTA as {seen_sig[_sig(v)]} (hook, presenter or background swap)"
        if why: v["label"] = "presentation_refresh"; v["label_why"] = why
        else: v["label"] = "new_reason"; seen_reason[v["reason_id"]] = v["id"]; seen_sig[_sig(v)] = v["id"]
        out.append(v)
    distinct = len(seen_reason); cats = len({v["reason_category"] for v in out if v["label"] == "new_reason"})
    return {"variants": out, "distinct_reasons": distinct, "distinct_categories": cats, "presentation_refreshes": sum(v["label"] == "presentation_refresh" for v in out),
            "diversified": distinct >= 2 and distinct == len([v for v in out if v["label"] == "new_reason"]),
            "rule": "A new hook, presenter or background on the same body is a refresh, not a new buying reason. Diversified means distinct reasons across the set."}

# ------------------------------------------------------------------ cadence from actual resources
VOLUME_WEEKLY, DIVERSE_MONTHLY = (50, None), (15, 20)
def _count_people(s):
    s = str(s or ""); n = re.findall(r"\d+", s)
    if n: return sum(int(x) for x in n)
    return len([x for x in re.split(r",(?!\d{3}(?!\d))|\band\b|\+|/", s) if x.strip()]) if s.strip() else None

def cadence(member):
    """Route by the member's actual resources (creative team, current weekly output, spend). Unknown resources -> 'uncertain' and the
    manageable route is proposed pending confirmation; the high-volume target is never the default."""
    m = member or {}; p = m.get("profile") or {}; r = m.get("resources") or {}
    team = r.get("creative_team"); cpw = r.get("creatives_per_week"); spend = p.get("ad_spend")
    try: team = int(team) if team not in (None, "") else None
    except (TypeError, ValueError): team = None
    try: cpw = float(cpw) if cpw not in (None, "") else None
    except (TypeError, ValueError): cpw = None
    try: spend = float(str(spend).replace(",", "").replace("$", "").replace("£", "")) if spend not in (None, "") else None
    except (TypeError, ValueError): spend = None
    basis = []
    if team is not None: basis.append(f"creative team: {team}")
    if cpw is not None: basis.append(f"current output: {cpw:g} creatives a week")
    if spend is not None: basis.append(f"monthly ad spend on file: {spend:g}")
    if p.get("team"): basis.append(f"sales team on file: {_t(p['team'])}")
    known = (team is not None or cpw is not None) and spend is not None
    volume_ok = bool((cpw is not None and cpw >= VOLUME_WEEKLY[0]) or (team is not None and team >= 3 and spend is not None and spend >= 20000))
    if not known:
        route, status = "diverse_whole_ads", "uncertain"
        note = ("Resources not confirmed (creative team size, current weekly output and spend are needed). The manageable route is proposed "
                "pending confirmation; this is not a high-volume target.")
    elif volume_ok:
        route, status = "volume", "resourced"
        note = "Your stated output and spend support the volume route. It still needs weekly fatigue relaunches and a production system; confirm you want that load."
    else:
        route, status = "diverse_whole_ads", "resourced"
        note = "Your team and spend fit 15-20 genuinely different whole ads a month, each around a different buying reason."
    target = {"volume": "50+ creatives a week (source also writes '50X a week' and '~200 a month')", "diverse_whole_ads": "15-20 whole ads a month, each a different buying reason"}[route]
    return {"version": VERSION, "route": route, "target": target, "status": status, "resource_basis": basis or ["no resource information given"], "note": note,
            "source_applicability": "uncertain", "source_caveats": UNCERTAINTY[:1], "volume_route_eligible": volume_ok}

# ------------------------------------------------------------------ brief
APPROVAL_STEP = {"order": "before any write to an ad platform", "approval_required": True,
                 "what": ["You read every variant's hook, body and CTA and edit the words to match how your customers speak.",
                          "You confirm each evidence line is real and yours (testimonials are marked member-provided; numbers must come from your profile or proof).",
                          "You confirm any deadline or limit is true and has the stated basis.",
                          "Only then is a variant marked approved; the approval tap happens in the spend guard, not here."],
                 "native_write": False}

def brief(member, awareness="problem_aware", action="book_call", max_variants=None, competitors=None, presenter="", background=""):
    m = member or {}; p = m.get("profile") or {}
    if not (p.get("offer") or p.get("niche")): raise ValueError("Tell me the offer (and niche) first; the brief is built from your profile and your customers' words.")
    br = buying_reasons(m); reasons = br["reasons"]
    if not reasons: raise ValueError("No evidenced buying reasons yet: fill pain, result, mechanism or who it's for, or paste a real client testimonial.")
    cad = cadence(m)
    n = max_variants or (len(reasons) if cad["route"] == "diverse_whole_ads" else min(len(reasons), 5))
    comps = competitors if competitors is not None else m.get("competitor_text") or []
    vs = [variant(m, r, awareness=awareness, action=action, competitors=comps, others=reasons, presenter=presenter, background=background) for r in reasons[:max(1, n)]]
    div = label_set(vs)
    lang = {"profile_fields_used": [k for k in ("niche", "offer", "mechanism", "avatar", "result", "pain", "timeframe_days", "deliverables", "voice_samples") if p.get(k) not in (None, "")],
            "testimonials_member_provided": len([t for t in m.get("testimonials") or [] if str(t).strip()]),
            "competitor_texts_structure_only": [competitor_structure(c) for c in comps]}
    return {"version": VERSION, "member_language": lang, "reasons": reasons, "needs_evidence": br["needs_evidence"], "variants": div["variants"],
            "diversity": {k: v for k, v in div.items() if k != "variants"}, "cadence": cad, "awareness": awareness, "intended_action": action,
            "approval_required": True, "approval_step": APPROVAL_STEP, "native_write": False, "editable": True,
            "all_checks_pass": all(v["ok"] for v in div["variants"]), "uncertainty": UNCERTAINTY,
            "demo": bool(m.get("demo"))}

def brief_markdown(b):
    L = [f"## Creative brief · {len(b['variants'])} ads.", "",
         f"Market awareness: {b['awareness'].replace('_', ' ')}. One intended action: {ACTIONS[b['intended_action']][0]}.", "",
         f"**Cadence ({b['cadence']['status']}):** " + ("Confirm team, spend and output first." if b["cadence"]["status"] == "uncertain" else b["cadence"]["target"]), ""]
    if b["needs_evidence"]: L += ["**Left out until you add evidence:** " + "; ".join(x["reason"] for x in b["needs_evidence"]), ""]
    for v in b["variants"]:
        tag = "" if v["label"] == "new_reason" else f" _(presentation refresh: {v.get('label_why', '')})_"
        L += [f"### {v['reason']}{tag}.", f"- **Hook (edit):** {v['hook']}", f"- **Body (edit):** {v['body']}", f"- **CTA (edit):** {v['cta']}"]
        if v.get("shot"): L.append(f"- Opening shot: {v['shot']}")
        bad = [k for k, c in v["checks"].items() if not c["ok"]]
        L += [f"- Checks: {'all pass' if not bad else 'fix: ' + ', '.join(bad)}", ""]
    L += ["**Before anything is published**", "Check customer language. Verify figures, quotes and deadlines. Approve in the spend guard.",
          "**Uncertainty**", "Historical cadence only. Untested on your account."]
    return "\n".join(L) + "\n"
