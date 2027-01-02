"""Deep reviews in the MBang AI voice: a full scored call review (sales SOPs, objection handling, rewritten lines, next steps)
and a 'what to change' pass for a piece of work (ad, VSL, funnel page, DM). Grounded on the knowledge base ([S#] refs, verified),
every rewritten line screened by the guardrails (no guarantees, income claims, fake scarcity or invented proof)."""
from . import mbang_method as _mm
import json, re
from . import llm, tools, guardrails

# addendum s.1: honest, method-based identity; MBang AI is an AI assistant, never presented as a named teacher or speaking for him
PERSONA_LINE = ("You are MBang AI, an AI assistant working from the programme's method, not MBang or any other named person: write in the first "
                "person as the assistant, never speak for him, be plain about what is uncertain, and never invent his personal stories or results.")
NEUTRAL_PERSONA_LINE = "You are MBang AI, an AI assistant: never name, quote or speak as any real person, coach or course author."
STYLE = ("Write every verdict the way the programme coaches: a direct claim, the reason, a concrete example from THIS material, a short check-in "
         "('right?'), then the move. Plain words, short lines, no hype. " + PERSONA_LINE +
         " Cite the SOURCES as [S#] whenever a point rests on them; never invent a source.")
RULES = ("Rewritten lines must be natural spoken/written words with no guarantees, no income or result claims, no invented testimonials or "
         "case studies, no fake scarcity ('limited spots', 'only N left'), no swearing even when the tone is blunt, and no prices unless the material already states one. Never promise a "
         "number the client will hit ('we get your show rate to 70%') and never invent social proof ('most of the people we work with...'). Cite only "
         "[S#] tags, no other bracket labels. No weight-loss, body or health outcome promises ('drop the weight in 12 weeks', 'kill the dad bod', "
         "'real results that last'): sell the process and the next step, never a result.")
# outcome promises and invented social proof the guardrail scanner misses
PROMISE = re.compile(r"\b(we(?:'ll| will)?|you(?:'ll| will)|this will|it will|that will)\s+(?:get|take|push|grow|double|triple|hit|reach|see)\b[^.?!]{0,60}?\d+\s*(?:%|x\b|percent)", re.I)
PROOF = re.compile(r"\b(?:most|many|all|lots|hundreds|thousands|plenty)\s+(?:of\s+)?(?:the\s+|our\s+)?[\w' -]{0,30}?(?:we(?:'ve| have)?\s+(?:work(?:ed)?|help(?:ed)?|coach(?:ed)?)(?:\s+with)?|our\s+(?:clients|students|members)|clients|students|members)\b", re.I)
TAG = re.compile(r"\[(?!S\d+\])[A-Z][A-Z \-_]{2,}\]")

OWNER_DISCLOSURE = "Written by MBang AI, an AI assistant. Not a person."   # addendum s.1: same honest line in every workspace (web brand.ts REVIEW)
CLIENT_DISCLOSURE = OWNER_DISCLOSURE
def _client():
    try:
        from . import tenancy
        return tenancy.is_neutral()   # t216u: programme members get the MBang AI voice
    except Exception: return False
def _style():
    """Buyer workspaces never name the course owner: the persona line is neutral there."""
    if not _client(): return STYLE
    return STYLE.replace(PERSONA_LINE, NEUTRAL_PERSONA_LINE)
def _disclosure(): return CLIENT_DISCLOSURE if _client() else OWNER_DISCLOSURE
SWEAR = re.compile(r"\b(?:bullshit|shit\w*|fuck\w*|bastard|crap|damn|arse|asshole|bitch\w*)\b", re.I)

def _norm(s): return re.sub(r"\s+", " ", str(s or "")).strip().lower()

def _int(v, hi):
    try: return max(0, min(hi, int(round(float(v)))))
    except Exception: return None

def _bad(text):
    """Screen the RAW model text (before any scrub): a line that promised a result, claimed income or faked scarcity is dropped, not patched."""
    from .mbang import URGE, _outcome
    t = str(text or "")
    return bool([f for f in guardrails.scan(t) if f["group"] in ("claims", "deception")] or URGE.search(t) or re.search(r"\bguarantee", t, re.I)
                or PROMISE.search(t) or PROOF.search(t) or _outcome(t))

def _clean(text, ev, n=600):
    from .mbang import _deurge, _deoutcome
    from .mbang import chat_clean
    from .reply_fixes import whole as _whole
    from . import story_guard
    t = _whole(TAG.sub("", chat_clean(guardrails.strip_invented_results(_deoutcome(_deurge(str(text or "")), fill=False), grounded=story_guard.MEMBER_TEXT.get()))), n)
    t, used, _ = tools.verify_citations(t, ev)
    t = re.sub(r"[^.!?\n]*" + SWEAR.pattern + r"[^.!?\n]*[.!?]?", "", t, flags=re.I)   # blunt, never crude: drop the sentence
    if _client():
        from .runtime import scrub
        t = scrub(t)
    t = re.sub(r"[ \t]+([.,;])", r"\1", re.sub(r"[ \t]{2,}", " ", t))
    return t.strip(), used

def _ground(queries, k=8):
    try: return tools.evidence_from(tools.search(queries, k=k, per_doc=2), prefix="S", query=queries)
    except Exception: return []

def _sources(ev, used):
    return [{k: e.get(k) for k in ("ref", "title", "file", "lines", "quote", "kind", "method")} | {"quote": (e.get("quote") or "")[:400]}
            for e in ev if e["ref"] in used]

def _ctx_block(ctx_line, seller=False):
    from . import review_input
    if not seller and review_input.OUTSIDE.get(): return review_input.OUTSIDE_NOTE.format(site=review_input.OUTSIDE.get())   # v6 P0-4
    if not ctx_line: return ""
    if seller:   # call review: this is the business the REP sells for, never the prospect's own business
        return (f"\nTHE SELLER'S BUSINESS (the rep sells this offer; it is NOT the prospect's business, never name it as theirs): {ctx_line}\n"
                "Match this tone in the verdict and rewritten lines.\n")
    return (f"\nTHEIR BUSINESS (background only, for tone and audience; write for exactly this business): {ctx_line}\n"
            "Never say the asset contains, offers or promises anything it does not. Any offer, programme length, price or figure you attribute to the asset "
            "must appear in the ASSET text itself; if the asset names no offer, say so rather than filling one in from this background.\n")

# t988u live: the member IS the rep unless they say otherwise; nobody's gender is assumed
CALL_PEOPLE = ("The member asking is the rep on this call: talk to them as 'you' about what you said; never say 'your closer', 'your rep' or 'your setter' "
               "unless the member said someone else ran the call. Refer to the prospect by their name from the transcript, or 'they/them'; "
               "never 'he/him' or 'she/her' unless the transcript itself makes it clear.")
# ---------------- call review ----------------
CALL_JSON = ('Return JSON: {"verdict": "4-6 short lines: claim, reason, example from the call, right?, the move", '
             '"score": 0-100 overall, "scorecard": [{"stage": "Opener|Discovery|Pain|Qualification|Offer/Pitch|Objections|Close|Tone and control", "score": 0-10, '
             '"why": "1-2 lines with [S#]", "best_line": "the rep\'s best line here (quote) or empty", "missed": "what was missing"}], '
             '"working": ["2-3 things the rep did well, each quoting the line"], '
             '"moments": [{"line": int turn number, "said": "exact rep words", "better": "what to say instead", "why": "with [S#]"}] (4-6, biggest cost first), '
             '"objections": [{"objection": "what the prospect said", "line": int, "type": "price|think|partner|time|trust|other", '
             '"handled": "how the rep handled it, honestly", "better_reply": "the reply to use", "move": "the principle, with [S#]"}], '
             '"next_steps": ["3-5 concrete things for the rep before the next call"], '
             '"follow_up": {"subject": "..", "body": "a short, honest follow-up message to this prospect (a DRAFT the rep reviews; no claims)"}, '
             '"practice": ["2-3 role-play prompts to drill"]}')

@_mm.applies(kind='call_review', text=0)
def call(transcript, res, ctx_line="", on_screen=None):
    """res = call_review.score() output (rules-only evidence). Returns the deep review dict, or None when the AI is off."""
    if not llm.available(): return None
    from .call_review import split_turns
    turns = split_turns(transcript)
    objs = sorted({o["type"] for o in res.get("objections", [])})
    q = ["sales call opener agenda frame the call", "sales call discovery questions", "find the prospect's biggest problem pain", "qualify the prospect decision timeline",
         "pitch the offer on a sales call", "handle objections on a sales call", "close the sale next steps", "show rate sales call"] + [f"{o} objection sales call" for o in objs]
    ev = _ground(q, k=10)
    rules = []
    for st in res.get("stages", []):
        for ru in st.get("rules", []):
            if ru.get("quote") and ru["quote"] not in rules: rules.append(ru["quote"])
    body = ("TRANSCRIPT (numbered turns):\n" + "\n".join(f"{x['n']}. {x['who']}: {x['text']}" for x in turns)[:14000] +
            f"\n\nRULES-ONLY CHECKS: overall {res.get('overall')}/10, rep talk share {res.get('talk_share_pct')}%, biggest leak: "
            f"{(res.get('biggest_leak') or {}).get('label')}; objections raised: {json.dumps([{k: o[k] for k in ('type', 'line', 'isolated')} for o in res.get('objections', [])])}; "
            f"compliance flags: {json.dumps(res.get('compliance', []))[:600]}\n\nPROGRAMME SALES RULES:\n- " + "\n- ".join(rules[:12]) +
            (("\n\nON SCREEN (still frames from the recording, described by a vision pass; use only to judge what was shown, never quote it as speech):\n- "
              + "\n- ".join(f"{f.get('ts')}: {f.get('seen')}" for f in on_screen[:6] if isinstance(f, dict))) if on_screen else "") +
            f"\n\nSOURCES:\n{tools.fmt_evidence(ev, 600)}" + _ctx_block(ctx_line, seller=True))
    try:
        out, _ = llm.chat(tools.persona("coach") + "\n\nYou are reviewing a recorded sales call (every party consented) for the rep, against the programme's "
                          "sales SOPs. Be thorough and honest: score hard, quote the rep's exact words, and rewrite the lines that cost the most. " + CALL_PEOPLE + " " + _style() + " " + RULES +
                          "\n" + CALL_JSON, body, json_mode=True, max_tokens=3800, temperature=0.3)
    except Exception:
        return None
    if not isinstance(out, dict) or not out.get("scorecard"): return None
    used = set()
    def c(t, n=600):
        s, u = _clean(t, ev, n); used.update(u); return s
    # Package 34: no invented quotes. A model "quote" must be words that are actually in the transcript; otherwise it is replaced by the real
    # line at the turn number it cites, or dropped. What was dropped or replaced is reported in quote_check, never silently kept.
    hay = _norm(transcript); by_line = {x["n"]: x["text"] for x in turns}
    removed = []
    def real(quote, line, where):
        q = str(quote or "")[:300]
        if q and _norm(q) in hay: return q, False
        try: n = int(line)
        except (TypeError, ValueError): n = None
        if n in by_line:
            removed.append({"where": where, "quote": q[:160], "replaced_with_line": n}); return by_line[n][:300], True
        removed.append({"where": where, "quote": q[:160], "replaced_with_line": None}); return None, True
    moments = []
    for m in (out.get("moments") or [])[:6]:
        if not isinstance(m, dict) or not m.get("better"): continue
        if _bad(m["better"]): continue
        said, fixed = real(m.get("said"), m.get("line"), "moments.said")
        if said is None: continue   # quotes words nobody said and points at no real line: dropped
        better = c(m["better"], 400)
        moments.append({"line": m.get("line"), "said": said, "better": better, "why": c(m.get("why"), 400), **({"quote_corrected": True} if fixed else {})})
    objections = []
    for o in (out.get("objections") or [])[:6]:
        if not isinstance(o, dict): continue
        said, fixed = real(o.get("objection"), o.get("line"), "objections.objection")
        if said is None: continue
        br = "" if _bad(o.get("better_reply")) else c(o.get("better_reply"), 400)
        objections.append({"objection": said[:240], "line": o.get("line"), "type": str(o.get("type") or "other")[:20],
                           "handled": c(o.get("handled"), 300), "better_reply": br, "move": c(o.get("move"), 300), **({"quote_corrected": True} if fixed else {})})
    def best(s):
        q = str(s.get("best_line") or "")[:240]
        if q and _norm(q) not in hay: removed.append({"where": "scorecard.best_line", "quote": q[:160], "replaced_with_line": None}); return ""
        return q
    fu = out.get("follow_up") if isinstance(out.get("follow_up"), dict) else {}
    fbody = "" if _bad(fu.get("body")) else c(fu.get("body"), 1200)
    review = {
        "verdict": c(out.get("verdict"), 900),
        "score": _int(out.get("score"), 100),
        "scorecard": [{"stage": str(s.get("stage", ""))[:40], "score": _int(s.get("score"), 10) or 0,
                       "why": c(s.get("why"), 400), "best_line": best(s), "missed": c(s.get("missed"), 300)}
                      for s in (out.get("scorecard") or [])[:7] if isinstance(s, dict)],
        "working": [c(w, 300) for w in (out.get("working") or [])[:3]],
        "moments": moments, "objections": objections,
        "next_steps": [c(x, 300) for x in (out.get("next_steps") or [])[:5]],
        "follow_up": {"subject": str(fu.get("subject") or "")[:120], "body": fbody, "note": "Draft only. Nothing is sent."},
        "practice": [c(x, 300) for x in (out.get("practice") or [])[:3]],
    }
    review["sources"] = _sources(ev, used)
    review["disclosure"] = _disclosure()
    review["basis"] = "model (screened by the guardrails; every quote checked against the transcript)"
    review["quote_check"] = {"verified": not removed, "removed": removed}
    return review

# ---------------- work review ----------------
WORK_JSON = ('Return JSON: {"verdict": "4-6 short lines: claim, reason, example quoting the asset, right?, the move", '
             '"working": ["2-3 things that already work, quoting the line"], '
             '"fixes": [{"title": "short name", "before": "exact line(s) from the asset", "after": "the rewritten line(s) to paste", "why": "with [S#]"}] (4-6, biggest impact first), '
             '"rewrite": "the full improved version of the asset (same format and roughly the same length; keep what works)", '
             '"next_moves": ["2-4 concrete next steps (test, measure, ship)"]}')

@_mm.applies(kind='review', text=0, kind_arg='type_label')
def work(text, type_label, ev, ctx_line=""):
    """A second pass next to the rubric scoring: verdict, before/after fixes and a full rewrite. ev = the reviewer's evidence (refs E#)."""
    if not llm.available(): return None
    ev2 = _ground([f"{type_label} best practice", f"{type_label} hook", f"{type_label} call to action"], k=6)
    try:
        out, _ = llm.chat(tools.persona("coach") + f"\n\nYou are the Work Reviewer. The asset is a {type_label}. Tell the student exactly what to change, "
                          "line by line, against the programme's rules. Judge it as the thing it is: never compare it to or steer it towards a webinar, VSL or other funnel type "
                          "the asset doesn't mention. Keep the rewrite strictly within the submitted section. "
                          "Never introduce a video, watch step, VSL, calendar embed, extra page or funnel step that isn't in the submitted copy. " + _style() + " " + RULES + "\n" + WORK_JSON,
                          f"SOURCES:\n{tools.fmt_evidence(ev2, 600)}" + _ctx_block(ctx_line) + f"\n\nASSET:\n\"\"\"\n{text[:10000]}\n\"\"\"",
                          json_mode=True, max_tokens=3500, temperature=0.4)
    except Exception:
        return None
    if not isinstance(out, dict): return None
    used = set()
    def c(t, n=600):
        s, u = _clean(t, ev2, n); used.update(u); return s
    fixes = []
    for f in (out.get("fixes") or [])[:6]:
        if not isinstance(f, dict) or not f.get("after"): continue
        if _bad(f["after"]): continue
        after = c(f["after"], 700) or "Cut this line: nothing in it can be said honestly."
        fixes.append({"title": str(f.get("title", ""))[:80], "before": str(f.get("before", ""))[:500], "after": after, "why": c(f.get("why"), 400)})
    rw = "" if _bad(out.get("rewrite")) else c(out.get("rewrite"), 6000)
    return {"verdict": c(out.get("verdict"), 900), "working": [c(w, 300) for w in (out.get("working") or [])[:3]], "fixes": fixes,
            "rewrite": rw, "next_moves": [c(x, 300) for x in (out.get("next_moves") or [])[:4]],
            "sources": _sources(ev2, used), "disclosure": _disclosure()}
