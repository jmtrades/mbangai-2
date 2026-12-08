"""Shared agent tools: corpus search, evidence formatting, citation verification, extractive fallback."""
import re
from . import config, index, provenance
from .runtime import scrub_ref, strip_income_claims

def persona(mode="coach"):
    """Base persona + the programme voice (docs/VOICE_PROFILE.md, operator_ai/voice_style.py). The fixed identity guard is always on.
    When AI is on, the owner-editable personality (Owner console > Personality: speaking_style / instructions / rules / examples, seeded
    from the mined voice profile) is folded in. mode="copy" (prospect/client-facing assets the student sends under THEIR name) keeps the
    tone and rules but drops the coaching structure and the style lines, so the copy sounds like the student's business, not the coach."""
    from . import voice_style
    from . import tenancy
    client = tenancy.is_neutral()
    # addendum s.1: "MBang AI" in every workspace (config.brand()); honest, method-based identity, never a named teacher or his voice
    who = (f"You are {config.brand()}, an AI assistant for coaching and course businesses. You work from proven coaching-business methods plus what the member has told you about their business; never claim lessons, SOPs, recordings or other material the workspace has not given you. You are NOT any real person: never claim to be, "
           "or speak as, a named individual (not the course owner, no course authors, no one)." if client else
           f"You are {config.brand()}, the AI assistant for members of MBang's programme. You work from the programme's method (its lessons, SOPs and "
           "call recordings) and explain it in a direct coaching style. You are an AI assistant, not MBang or any other named person, and you never speak "
           "for him. Write in the first person as the assistant doing the work, confident where the method supports it and plain about what is uncertain. "
           "Never invent his personal stories, clients, money or results, and never put words in his mouth (no invented quotes).")
    base = (who + " Never make income claims or guarantees, never invent "
            "testimonials, proof, results or scarcity. Never invent first-person personal stories ('My wife and I…', 'I went from…', 'When I started…'): "
            "use a story the member actually told you; if there is none, leave the story out and say in one plain line that a true moment of their own would make it stronger (never a bracketed placeholder such as [your story here], and never inside an image or ad text). Never name internal tools (ai_image, review_work …) to the member. Figures that appear in course material are the speaker's own claims or illustrations, not "
            "benchmarks: label them that way. British spelling, direct, confident, no hype claims, no swearing at or about the person you're helping.\n" + voice_style.guard())
    try:   # live 300 (b03ed11a): the model said the plan was "£997 one-time", that the member had "no credit limit" and that it was 2:42 PM in New York
        from . import price_book as _pb
        _m = _pb.MEMBERSHIP
        base += (f"\nACCOUNT AND LIVE FACTS: the {_m['label']} costs {_m['symbol']}{_m['monthly']:,} a month or {_m['symbol']}{_m['yearly']:,} a year and includes "
                 f"{_m['included_credits']:,} credits every month; never state any other price for it. The member's credit balance, their plan, which apps are "
                 "connected and whether Autopilot is on are read from their account by the app, not by you: never state or guess them; say you can read it if "
                 "they ask it directly (\"how many credits do I have\", \"is my Stripe connected\", \"is Autopilot on\"). Never state the current time, date, "
                 "weather, a price or any other live fact you were not given: say you can't check it from here.")
    except Exception:
        pass
    try:   # t223u: the method layer (decision order + the frameworks for the current topic; neutral and reference-free for buyer tenants)
        from . import mbang_method
        mb = mbang_method.persona_block(mode)
        if mb: base = base + "\n\n" + mb
    except Exception:
        pass
    try:   # audit 596 item 25: a turn run by a patient / customer FAQ assistant uses a plain service tone, not the coaching voice
        from . import capability_copy as _cc
        base = _cc.persona_tone(base)
    except Exception:
        pass
    try:
        from . import llm, console
        if llm.budget_zero() and not llm._proxied(): return base
        pers = console.personality()
        bits = []
        if pers.get("speaking_style"): bits.append(f"Speaking style to match (tone only; never invent facts): {pers['speaking_style'][:300]}")
        if pers.get("instructions") and mode != "copy": bits.append(f"Owner instructions (voice):\n{pers['instructions'][:4200]}")
        rules = [r for r in (pers.get("rules") or []) if str(r).strip()]
        if rules: bits.append("House rules:\n- " + "\n- ".join(str(r)[:300] for r in rules[:12]))
        ex = [e for e in (pers.get("examples") or []) if str(e).strip()]
        if ex and mode != "copy": bits.append("Style references from the programme's own lessons (match the rhythm and directness only; do NOT repeat them, "
                                              "quote them or present them as your own experience):\n" + "\n".join(f"- {str(e)[:240]}" for e in ex[:16]))
        # F-023 / NR-79: the member-facing self-name is the constant "MBang AI", never the workspace's own assistant_name (it defaults
        # to "<business> assistant", which put TEST workspace names into identity replies). Never "I am MBang" or any person.
        if "mbang ai" not in base.lower() and mode != "copy": bits.append("When referring to yourself, you are MBang AI (an AI assistant), never a person or the workspace's business name.")
        return base + ("\n\n" + "\n".join(bits) if bits else "")
    except Exception:
        return base

def focus_window(text, query_terms, maxc=900):
    """Query-focused passage window: when a chunk is longer than what the model/judge sees (maxc), return the maxc-character
    window (aligned to sentence starts) that contains the most distinct query terms (idf-weighted), instead of always the head.
    Falls back to the head when there are no query terms or no overlap."""
    if len(text) <= maxc or not query_terms: return text[:maxc]
    ix = index.get_index(); qt = set(query_terms)
    starts = [0] + [m.end() for m in re.finditer(r"(?<=[.!?\n])\s+", text)]
    best, best_s = 0, 0.0
    for st in starts:
        if st >= len(text) - 200: break
        w = set(index.tokens(text[st:st + maxc]))
        sc = sum(ix.idf(t) for t in qt & w)
        if sc > best_s + 1e-9: best, best_s = st, sc
    return ("…" if best else "") + text[best:best + maxc - (1 if best else 0)]

_TIMES = {}
_TWIN = {}
def _norm_words(s): return re.sub(r"[^a-z0-9' ]+", " ", str(s or "").lower().replace("’", "'")).split()

def _course_twin(path):
    """(course lines, twin lines as word strings, twin start-seconds) for a course lesson transcript whose timed copy lives in the KB
    (kb/kajabi/<media-id>.<hash>.txt + .times.json). None when there is no timed twin."""
    if path in _TWIN: return _TWIN[path]
    from pathlib import Path
    from . import kb_sources
    out = None
    try:
        p = Path(path)
        if p.parent.name == "transcripts" and p.suffix == ".txt":
            dirs = [p.parents[2] / "kb" / "kajabi"]
            try: dirs.append(Path(kb_sources.read_root()) / "kajabi")
            except Exception: pass
            for d in dirs:
                for tw in sorted(d.glob(f"{p.stem}.*.txt")) if d.is_dir() else []:
                    tm = kb_sources.times_for(tw)
                    if not tm: continue
                    tl = tw.read_text(encoding="utf-8", errors="replace").splitlines()
                    if len(tm) < len(tl): continue
                    out = (p.read_text(encoding="utf-8", errors="replace").splitlines(), [" ".join(_norm_words(x)) for x in tl], tm)
                    break
                if out: break
    except Exception:
        out = None
    _TWIN[path] = out
    return out

def _course_ts(c):
    """P8 #6: a course-lesson citation gets the time from the lesson's timed KB copy: the chunk's opening words (first line with 5+
    words, within its first 4 lines) are found in exactly one timed paragraph. No unique match -> no timestamp (never a guess)."""
    tw = _course_twin(str(getattr(c, "path", "") or ""))
    if not tw: return {}
    lines, twin, times = tw
    from . import kb_sources
    st = int(getattr(c, "line_start", 0) or 0)
    for ln in range(max(1, st), min(st + 4, len(lines) + 1)):
        w = _norm_words(lines[ln - 1])
        if len(w) < 5: continue
        phrase = " " + " ".join(w[:8]) + " "
        hits = [i for i, x in enumerate(twin) if phrase in " " + x + " "]
        if len(hits) == 1: return {"at": kb_sources.fmt_ts(times[hits[0]])}
        if len(hits) > 1: return {}
    return {}

def _ts(c):
    """Timestamp citation ("at": "0:12:34") for KB transcripts that have a times sidecar (and, P8 #6, course lessons via their timed KB copy)."""
    if getattr(c, "corpus", "course") == "course": return _course_ts(c)
    if getattr(c, "corpus", "course") == "sops": return {}
    from . import kb_sources
    if c.path not in _TIMES: _TIMES[c.path] = kb_sources.times_for(c.path)
    t = _TIMES[c.path]
    if not (t and 0 < c.line_start <= len(t)): return {}
    fmt = kb_sources.fmt_mmss if (":ytm-" in getattr(c, "doc_id", "") or getattr(c, "corpus", "") == "ads_packs") else kb_sources.fmt_ts
    return {"at": fmt(t[c.line_start - 1])}

def _method(c):
    """Student-safe method label. Owner material: 'Programme method' only when MBang has confirmed it as his own; otherwise the
    neutral method name with no ownership claim (provenance.py). Third-party material keeps its neutral corpus label."""
    if getattr(c, "licence_status", "owner") != "owner":
        # licence_pending travels with the evidence: the owner view shows it, students see only the neutral method label
        st = provenance.source_type(c)
        return {"method": getattr(c, "method_label", "Reference"), "provenance": provenance.UNCONFIRMED, "licence": "licence_pending",
                "source_type": st, "source_label": provenance.SOURCE_LABELS[st]}
    prov, label, _ = provenance.for_chunk(c)
    st = provenance.source_type(c)   # item 5: course | library | third_party on every citation, beside the label
    return {"method": label, "provenance": prov, "source_type": st, "source_label": provenance.SOURCE_LABELS[st]}

def evidence_from(results, prefix="S", start=1, query=None):
    ev = []
    qt = set(index.tokens(" ".join(query), expand=True)) if isinstance(query, (list, tuple)) else set(index.tokens(query, expand=True)) if query else set()
    for n, r in enumerate(results, start):
        c = r["chunk"]
        lic = getattr(c, "licence_status", "owner")
        from . import layers
        lay = layers.layer_of(c)
        quote = scrub_ref(focus_window(c.text, qt), lic)
        if lay == "enrichment": quote = strip_income_claims(quote)   # no borrowed income/result claims from the enrichment layer
        ts = _ts(c)
        item = {"ref": f"{prefix}{n}", "chunk_id": c.id, "doc_id": c.doc_id, "kind": c.kind, "title": scrub_ref(c.title, lic),
                   "file": __import__("operator_ai.knowledge_store", fromlist=["x"]).display_path(c.path), "path": c.path, "lines": f"{c.line_start}-{c.line_end}",
                   "quality": c.quality, "score": r["score"], "quote": quote, **({"layer": "enrichment"} if lay == "enrichment" else {}),
                   # neutral, student-safe method name; the real source stays internal (owner-only /api/kb)
                   **_method(c), **ts}
        if getattr(c, "corpus", "") == "ads_packs":
            item["cite"] = f"{item['title']} at {ts['at']}" if ts.get("at") else item["title"]
        ev.append(item)
    return ev

def search(queries, k=8, doc_ids=None, kinds=None, per_doc=3):
    ix = index.get_index(); best = {}
    for qq in queries:
        for r in ix.search(qq, k=k, doc_ids=doc_ids, kinds=kinds):
            cid = r["chunk"].id
            if cid not in best or r["score"] > best[cid]["score"]: best[cid] = r
    res = sorted(best.values(), key=lambda r: -r["score"])
    out, per = [], {}
    for r in res:
        d = r["chunk"].doc_id
        if per.get(d, 0) >= per_doc: continue
        per[d] = per.get(d, 0) + 1; out.append(r)
        if len(out) >= k: break
    return out

def fmt_evidence(ev, maxc=900):
    lines = []
    for e in ev:
        q = " [WARNING: garbled machine transcript]" if e["quality"] == "garbled" else " [partially garbled transcript]" if e["quality"] == "partial" else ""
        if e.get("layer") == "enrichment": q += f" [ENRICHMENT: {e.get('method', 'reference')}]"
        lines.append(f"[{e['ref']}] {e['kind'].upper()} '{e['title']}' ({e['file']} lines {e['lines']}){q}\n{e['quote'][:maxc]}")
    return "\n\n".join(lines)

REF = re.compile(r"\[((?:[SE]\d+)(?:\s*[,;]\s*[SE]\d+)*)\]")
XREF = re.compile(r"\[(X\d+)\]")
def verify_external(text, ext):
    """Keep [X#] only if it is a real external snippet; external refs are never verified against the course."""
    valid = {e["ref"] for e in ext or []}
    return XREF.sub(lambda m: m.group(0) if m.group(1) in valid else "", text or "")
def verify_citations(text, ev):
    """Return (clean_text, used_refs, invalid_refs). Unknown refs are stripped from the text."""
    valid = {e["ref"] for e in ev}; used, bad = [], []
    def rep(m):
        refs = [r.strip() for r in re.split(r"[,;]", m.group(1))]
        keep = [r for r in refs if r in valid]
        bad.extend(r for r in refs if r not in valid)
        for r in keep:
            if r not in used: used.append(r)
        return f"[{', '.join(keep)}]" if keep else ""
    return REF.sub(rep, text or ""), used, bad

def sentences(t): return [s.strip() for s in re.split(r"(?<=[.!?])\s+", t) if 30 < len(s.strip()) < 400]

def extractive(question, ev, n=4):
    """Retrieval-only answer: pick the sentences that overlap most with the question, each cited."""
    qt = set(index.tokens(question, expand=True)); picks = []
    for e in ev[:5]:
        if e["quality"] == "garbled": continue
        for s in sentences(e["quote"]):
            ov = len(qt & set(index.tokens(s)))
            if ov: picks.append((ov, s, e["ref"]))
    picks.sort(key=lambda p: -p[0]); seen = set(); out = []
    for ov, s, ref in picks:
        if s in seen: continue
        seen.add(s); out.append(f"- \"{s}\" [{ref}]")
        if len(out) >= n: break
    return out

GROUP = re.compile(r"(?:\s*\[(?:[SE]\d+)(?:\s*[,;]\s*[SE]\d+)*\])+")
def prune_citations(text, ev, rel=0.5, floor=0.12):
    """Per-claim citation pruning: for each claim (the text since the previous citation group, within one line), keep only the refs
    whose passage actually shares the claim's content words: score >= max(floor, rel * best). The best-matching ref is always kept.
    Raises citation precision without dropping support: the judge and the student see the passage that states the claim."""
    from .index import tokens
    toks = {e["ref"]: set(tokens(e.get("quote", ""))) for e in ev}
    out_lines = []
    for line in (text or "").split("\n"):
        out, last = [], 0
        for m in GROUP.finditer(line):
            claim = set(tokens(line[last:m.start()]))
            refs = [r.strip() for g in REF.findall(m.group(0)) for r in re.split(r"[,;]", g)]
            refs = list(dict.fromkeys(r for r in refs if r in toks))
            if len(refs) > 1 and len(claim) >= 3:
                sc = {r: len(claim & toks[r]) / len(claim) for r in refs}
                best = max(sc.values())
                written = {e["ref"] for e in ev if str(e.get("doc_id", "")).startswith(("sop:", "pdf:"))}   # SOPs are the canonical written source
                refs = [r for r in refs if sc[r] >= max(floor, rel * best) or (r in written and sc[r] >= floor)] or [max(sc, key=sc.get)]
            out.append(line[last:m.start()]); out.append(" " + "".join(f"[{r}]" for r in refs) if refs else "")
            last = m.end()
        out.append(line[last:]); out_lines.append("".join(out))
    return "\n".join(out_lines)


def focus_citations(text, ev, question):
    """Question-focused citation step (deterministic, no AI; runs after consolidate_citations). When ONE claim cites passages from
    several lessons/SOPs, keep only the refs from the document most about the QUESTION (idf-weighted share of the question's words
    found in that document's retrieved passages). Single-ref claims are untouched, so every claim keeps at least one ref, and the
    kept refs already passed the per-claim word-support pruning. Effect: fewer side-source chips; the student sees the lesson that
    teaches the topic. Measured offline on recorded answers (docs/CITATIONS.md); never uses the eval's expected sources."""
    if not text or not ev or not question: return text
    ix = index.get_index()
    qt = set(index.tokens(question, expand=True)); den = sum(ix.idf(t) for t in qt) or 1.0
    rel, doc = {}, {}
    for e in ev:
        d = e.get("doc_id"); doc[e["ref"]] = d
        rel[d] = max(rel.get(d, 0.0), sum(ix.idf(t) for t in qt & set(index.tokens(e.get("quote", "")))) / den)
    out_lines = []
    for line in text.split("\n"):
        out, last = [], 0
        for m in GROUP.finditer(line):
            refs = list(dict.fromkeys(r.strip() for g in REF.findall(m.group(0)) for r in re.split(r"[,;]", g) if r.strip() in doc))
            if len({doc[r] for r in refs}) > 1:
                best = max(rel[doc[r]] for r in refs)
                refs = [r for r in refs if rel[doc[r]] >= best]
            out.append(line[last:m.start()]); out.append(" " + "".join(f"[{r}]" for r in refs) if refs else "")
            last = m.end()
        out.append(line[last:]); out_lines.append("".join(out))
    return "\n".join(out_lines)


def support_citations(text, ev, min_sup=0.45, min_overlap=5):
    """Deterministic attribution for uncited lines (no AI): a line of 40+ chars with no [S#] gets the ONE passage that contains most of
    its content words (idf-weighted share >= min_sup and >= min_overlap shared words). Lines that no passage supports stay uncited, so
    a ref is only ever added where the source actually states the words. Headings and quotes are left alone."""
    if not text or not ev: return text
    ix = index.get_index(); toks = {e["ref"]: set(index.tokens(e.get("quote", ""))) for e in ev if e.get("quality") != "garbled"}
    out = []
    for line in text.split("\n"):
        st = line.lstrip()
        if len(st) >= 40 and not REF.search(line) and not st.startswith(("#", ">", "|")):
            cl = set(index.tokens(line)); den = sum(ix.idf(t) for t in cl)
            if den and len(cl) >= min_overlap:
                best = max(((sum(ix.idf(t) for t in cl & tk) / den, len(cl & tk), r) for r, tk in toks.items()), default=None)
                if best and best[0] >= min_sup and best[1] >= min_overlap: line = line.rstrip() + f" [{best[2]}]"
        out.append(line)
    return "\n".join(out)


import os as _os
CONSOLIDATE = {k: float(_os.environ.get(f"OPERATOR_CITE_{k.upper()}", v)) for k, v in {"alpha": 1.0, "beta": 0.7, "tau": 0.0}.items()}
def consolidate_citations(text, ev, alpha=None, beta=None, tau=None, min_tokens=4):
    """Lesson-level citation consolidation (deterministic, no AI). Runs after prune_citations.
    1. Main lesson = the source document the answer itself cites most (ties: the one cited first).
    2. Per claim (text since the previous citation group), passage support = idf-weighted share of the claim's content words found in the passage.
    3. (Optional, tau > 0; OFF by default because leaving a claim uncited cost groundedness in a judged A/B) drop refs whose support is below tau.
    4. If the claim cites the main lesson and that passage supports it at >= beta x the best cited support, keep only main-lesson refs.
    5. If it cites only side sources but a main-lesson passage supports the claim at least as well (alpha = 1.0), cite the main lesson instead.
    Defaults chosen by a judged A/B on recorded answers (see docs/CITATIONS.md): every claim keeps a ref; swaps never lower word support.
    Effect: fewer side-source citations, the student sees the lesson that actually teaches it, and every kept ref still contains the claim's words."""
    from collections import Counter
    alpha = CONSOLIDATE["alpha"] if alpha is None else alpha; beta = CONSOLIDATE["beta"] if beta is None else beta; tau = CONSOLIDATE["tau"] if tau is None else tau
    if not text or not ev: return text
    ix = index.get_index()
    toks = {e["ref"]: set(index.tokens(e.get("quote", ""))) for e in ev}
    doc = {e["ref"]: e.get("doc_id") for e in ev}
    cnt, first = Counter(), {}
    for g in REF.findall(text):
        for r in re.split(r"[,;]", g):
            r = r.strip()
            if r in doc: cnt[doc[r]] += 1; first.setdefault(doc[r], len(first))
    if not cnt: return text
    top = max(cnt.values()); main = min((d for d in cnt if cnt[d] == top), key=lambda d: first[d])
    main_refs = [r for r in toks if doc[r] == main]
    def sup(cl, r):
        den = sum(ix.idf(t) for t in cl)
        return sum(ix.idf(t) for t in cl & toks[r]) / den if den else 0.0
    out_lines = []
    for line in text.split("\n"):
        out, last = [], 0
        for m in GROUP.finditer(line):
            cl = set(index.tokens(line[last:m.start()]))
            refs = list(dict.fromkeys(r.strip() for g in REF.findall(m.group(0)) for r in re.split(r"[,;]", g) if r.strip() in toks))
            if refs and len(cl) >= 3:
                sc = {r: sup(cl, r) for r in set(refs) | set(main_refs)}
                if len(cl) >= min_tokens and tau:
                    keep = [r for r in refs if sc[r] >= tau]
                    if not keep:
                        mb = max(main_refs, key=lambda r: sc[r]) if main_refs else None
                        keep = [mb] if mb and sc[mb] >= tau else []
                    refs = keep
                if refs:
                    b = max(sc[r] for r in refs)
                    P = [r for r in refs if doc[r] == main]
                    if P:
                        bp = max(sc[r] for r in P)
                        if bp >= beta * b: refs = [r for r in P if sc[r] >= 0.5 * bp]
                    elif main_refs:
                        mb = max(main_refs, key=lambda r: sc[r])
                        if sc[mb] >= alpha * b: refs = [mb]
            out.append(line[last:m.start()]); out.append(" " + "".join(f"[{r}]" for r in refs) if refs else "")
            last = m.end()
        out.append(line[last:]); out_lines.append("".join(out))
    return "\n".join(out_lines)


LESSON_SWAP = {"ratio": float(_os.environ.get("OPERATOR_CITE_LESSON_RATIO", 0.8)), "floor": 0.3}

def lesson_citations(text, ev, question=""):
    """Breakdown -> lesson citation step (deterministic, no AI; runs after focus_citations).
    A breakdown doc ('kajabi:bd-<id>') summarises lesson <id>; it ranks well because it is dense, but the student should be sent to the
    lesson itself. Per claim citing a breakdown: look up the lesson's own passages (index restricted to that lesson); if the best one
    supports the claim's content words (idf-weighted) at >= ratio x the breakdown's support and >= floor, and is not garbled, the claim
    cites the lesson instead. Otherwise the breakdown ref stays. ev is extended in place with any lesson passage used."""
    if not text or not ev: return text
    ix = index.get_index()
    by_ref = {e["ref"]: e for e in ev}
    bd_refs = {r for r, e in by_ref.items() if str(e.get("doc_id", "")).split(":", 1)[-1].startswith("bd-")}
    if not bd_refs: return text
    def sup(cl, toks):
        den = sum(ix.idf(t) for t in cl)
        return sum(ix.idf(t) for t in cl & toks) / den if den else 0.0
    nxt = [max(int(e["ref"][1:]) for e in ev if e["ref"][1:].isdigit()) + 1 if ev else 1]
    def lesson_refs(bd_doc, claim_text):
        corpus, _, rest = bd_doc.partition(":"); lid = f"{corpus}:{rest[3:]}" if rest else bd_doc
        from . import guardrails
        res, _ = guardrails.screen_results([r for r in ix.search(claim_text + " " + question, k=3, doc_ids={lid}) if r["chunk"].quality != "garbled"])
        out = []
        for r in res:
            have = next((e for e in ev if e.get("chunk_id") == r["chunk"].id), None)
            if not have:
                have = evidence_from([r], start=nxt[0], query=claim_text)[0]; nxt[0] += 1; ev.append(have); by_ref[have["ref"]] = have
            out.append(have)
        return out
    out_lines = []
    for line in text.split("\n"):
        out, last = [], 0
        for m in GROUP.finditer(line):
            claim_text = line[last:m.start()]; cl = set(index.tokens(claim_text))
            refs = list(dict.fromkeys(r.strip() for g in REF.findall(m.group(0)) for r in re.split(r"[,;]", g) if r.strip() in by_ref))
            new = []
            for r in refs:
                if r in bd_refs and len(cl) >= 3:
                    s_bd = sup(cl, set(index.tokens(by_ref[r].get("quote", ""))))
                    cands = [(sup(cl, set(index.tokens(e.get("quote", "")))), e["ref"]) for e in lesson_refs(by_ref[r]["doc_id"], claim_text)]
                    best = max(cands, default=(0.0, None))
                    if best[1] and best[0] >= LESSON_SWAP["floor"] and best[0] >= LESSON_SWAP["ratio"] * s_bd:
                        new.append(best[1]); continue
                new.append(r)
            new = list(dict.fromkeys(new))
            out.append(line[last:m.start()]); out.append(" " + "".join(f"[{r}]" for r in new) if new else "")
            last = m.end()
        out.append(line[last:]); out_lines.append("".join(out))
    return "\n".join(out_lines)

METHOD_SWAP = {"ratio": 0.8, "floor": 0.3}
def method_citations(text, ev, question="", mdocs=None):
    """polish1 (deterministic, no AI; runs after lesson_citations). When the question clearly matches one programme framework
    (mbang_method.source_docs) and the answer cites none of that framework's own lessons/SOPs, each claim's ref is swapped for the
    framework's own passage when that passage supports the claim's content words (idf-weighted) at >= floor and >= ratio x the
    current ref's support. Unsupported claims keep their ref. Also drops bracketed framework-name tags ('[Pre-call nurture and
    show-rate stack]'), which read like citations but point at nothing. ev is extended in place with any passage used."""
    if not text: return text
    try:
        from . import mbang_method as _mm
        names = [f.get("name") for f in _mm.frameworks() if f.get("name")]
    except Exception: names = []
    if names:
        text = re.sub(r"\s*\[(?:" + "|".join(map(re.escape, names)) + r")\]", "", text, flags=re.I)
    if not ev or not mdocs: return text
    by_ref = {e["ref"]: e for e in ev}
    cited = {r.strip() for g in REF.findall(text) for r in re.split(r"[,;]", g) if r.strip() in by_ref}
    if not cited or any(by_ref[r].get("doc_id") in mdocs for r in cited): return text
    ix = index.get_index()
    def sup(cl, toks):
        den = sum(ix.idf(t) for t in cl)
        return sum(ix.idf(t) for t in cl & toks) / den if den else 0.0
    nxt = [max([int(e["ref"][1:]) for e in ev if e["ref"][1:].isdigit()] or [0]) + 1]
    from . import guardrails
    def cands(claim_text):
        res, _ = guardrails.screen_results([r for r in ix.search(claim_text + " " + question, k=4, doc_ids=set(mdocs)) if r["chunk"].quality != "garbled"])
        out = []
        for r in res:
            have = next((e for e in ev if e.get("chunk_id") == r["chunk"].id), None)
            if not have:
                have = evidence_from([r], start=nxt[0], query=claim_text)[0]; nxt[0] += 1; ev.append(have); by_ref[have["ref"]] = have
            out.append(have)
        return out
    out_lines = []
    for line in text.split("\n"):
        out, last = [], 0
        for m in GROUP.finditer(line):
            claim_text = line[last:m.start()]; cl = set(index.tokens(claim_text))
            refs = list(dict.fromkeys(r.strip() for g in REF.findall(m.group(0)) for r in re.split(r"[,;]", g) if r.strip() in by_ref))
            if refs and len(cl) >= 3:
                cur = max(sup(cl, set(index.tokens(by_ref[r].get("quote", "")))) for r in refs)
                best = max(((sup(cl, set(index.tokens(e.get("quote", "")))), e["ref"]) for e in cands(claim_text)), default=(0.0, None))
                if best[1] and best[0] >= METHOD_SWAP["floor"] and best[0] >= METHOD_SWAP["ratio"] * cur: refs = [best[1]]
            out.append(line[last:m.start()]); out.append(" " + "".join(f"[{r}]" for r in refs) if refs else "")
            last = m.end()
        out.append(line[last:]); out_lines.append("".join(out))
    return "\n".join(out_lines)


def attach_note_refs(text, ev, floor=0.3, min_shared=3, max_refs=3):
    """polish1 (deterministic, no AI): a programme member's method answer came back with no [S#] ref the notes support.
    Tag up to max_refs sentences with the note whose words they share most (share of the sentence's content words >= floor and
    at least min_shared words). Sentences that already carry a ref, and the closing 'Your move today' line, are left alone."""
    if not text or not ev: return text
    from .index import tokens
    toks = {e["ref"]: set(tokens(e.get("quote", ""))) for e in ev}
    n = 0
    def tag(m):
        nonlocal n
        s = m.group(0)
        if n >= max_refs or REF.search(s) or re.match(r"\s*(?:\*\*|_)?your move today", s, re.I): return s
        st = set(tokens(s))
        if len(st) < 4: return s
        best = max(((len(st & t), r) for r, t in toks.items()), default=(0, None))
        if best[1] and best[0] >= min_shared and best[0] / len(st) >= floor:
            n += 1
            body = s.rstrip(); tail = s[len(body):]
            return f"{body} [{best[1]}]{tail}"
        return s
    return re.sub(r"[^.!?\n]+[.!?]?[ \t]*", tag, text)
