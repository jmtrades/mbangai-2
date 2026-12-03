"""fix3: the MEMBER METHOD layer. A member (client tenant) has no docs of their own on day one, so before fix3 every member answer was
generic "general guidance" under the same banner. This layer gives member answers and builds the programme's METHOD (principles,
order, frameworks) without the course itself reaching them:

- passages come from licensed sources only (library_licences.py, F-020: MBang's transcripts, SOPs and Kajabi modules, and the
  high-ticket ads library's transcripts and modules, each with an owner kill switch), via index.course_index();
- they are scrubbed (no MBang/Haynes/Fladlien/Devin or other names) and only ever go into the PROMPT as hidden guidance;
- the model is told to apply the ideas in its own words: no quotes, no [S#], no titles, no paths, no 'the course says';
- answers are checked for copied runs (copied()) and for names before they are shown (coach._best_practice).
Member retrieval and the Knowledge screen are unchanged. fix7: programme members (cites_on) also get [S#] pointers to the lesson/SOP by name.
Switch off with OPERATOR_MEMBER_METHOD=0 (members then get general guidance, as before)."""
import os, re

def on(): return os.environ.get("OPERATOR_MEMBER_METHOD", "1") != "0"

def programme_retrieval_on():
    """P0-3 override (Junior, 14 Nov 2026, master section 0.4.2): programme members' answers are grounded in the course library
    (index.course_index() via notes_meta) and cited by NEUTRAL lesson title only ("From your playbook: <lesson>"). Default ON;
    OPERATOR_PROGRAMME_RETRIEVAL=0 puts programme members back on the private, uncited method layer."""
    return os.environ.get("OPERATOR_PROGRAMME_RETRIEVAL", "1") != "0"

def _roots():
    """F-020: only sources with a switched-on licence row (library_licences.py): MBang's course transcripts, SOPs and Kajabi modules,
    and the high-ticket ads library (transcripts and Kajabi modules). A source switched Off by the owner is never read here."""
    from . import library_licences
    return library_licences.roots()

LIBRARY_MAX = 2   # at most this many library (non-programme) notes per answer: the programme's own lessons lead

_OFFTOPIC = re.compile(r"\b(?:capital of|weather|recipe|football|jokes?|poems?|haikus?|limericks?|song lyrics|who won|translate|population of|how tall|what time is it|birthday)\b", re.I)
_BIZ = re.compile(r"\b(?:client|customer|patient|lead|sale|sell|offer|price|pricing|ad|ads|funnel|webinar|vsl|email|content|post|hook|call|close|closing|"
                  r"follow[- ]?up|appointment|book|booking|show rate|team|hire|setter|closer|revenue|business|market|niche|brand|cold|dm|outreach|"
                  r"script|objection|retention|referral|scale|growth|marketing|launch|landing|page|copy|headline|cpl|cpa|roas|budget|mindset|goal|plan)s?\b", re.I)

def is_business(q):
    """Off-topic ('capital of France') questions get a plain answer: no method notes, no pivot onto the member's offer, no citations."""
    q = q or ""
    return not (_OFFTOPIC.search(q) and not _BIZ.search(q))

def _clean(t):
    from . import name_scrub, agent
    t = re.sub(r"\s+", " ", t or "")
    t = re.sub(r"\[\s*\d{1,2}:\d{2}(?::\d{2})?\s*\]|\b\d{1,2}:\d{2}:\d{2}\b", "", t)   # transcript timestamps
    t = _PLATFORMS.sub(lambda m: "the course platform" if m.group(0).lower().startswith("kajabi") else "the video player", t)   # visual 16 Nov: provider names never reach a member prompt
    return name_scrub.scrub(agent.client_net(agent.safe(t))).strip()

_PLATFORMS = re.compile(r"\b(?:kajabi|wistia)(?:'s)?\b", re.I)

# system-builder (live 2 Dec): "In two sentences, what is ..." searched the lessons for "two" and "sentences" too, which pulled rambling
# call transcripts above "How to Land BIG Clients". Length/format instructions are about the reply, not the topic: left out of the search.
_FORMAT_ASK = re.compile(r"\b(?:in|using|with)\s+(?:just\s+|only\s+)?(?:one|two|three|four|five|a few|\d{1,2})\s+(?:short\s+)?(?:sentences?|lines?|words?|bullets?|bullet points?|points?|paragraphs?)\b"
                         r"|\b(?:in\s+a\s+nutshell|briefly|quickly|short answer|tl;?dr|in short|keep it short|quick question|one-liner)\b", re.I)

def retrieval_query(q):
    """The question without reply-format instructions ("in two sentences", "briefly"), for searching the training."""
    out = re.sub(r"\s{2,}", " ", _FORMAT_ASK.sub(" ", q or "")).strip(" ,;:-")
    return out if len(out.split()) >= 2 else (q or "")

def notes(question, k=5, maxc=520):
    """Up to k scrubbed method passages for a member question ([] when off, off-topic or nothing relevant). Prompt-only."""
    return [n["text"] for n in notes_meta(question, k, maxc)]

def notes_meta(question, k=5, maxc=520):
    """notes() with each passage's lesson/SOP title and kind ("lesson" | "SOP"), for programme members' citations (fix7)."""
    if not on() or not is_business(question): return []
    try:
        from . import index, guardrails, config
        ix = index.course_index()
        hits = ix.search(retrieval_query(question), k=40)
    except Exception:
        return []
    _n = lambda x: str(x or "").replace("\\", "/")   # one separator on both sides (Windows chunk paths use '\', roots end in '/')
    roots = tuple(_n(x) for x in _roots()); sop = _n(config.SOPS_DIR)
    from . import library_licences as _LL
    _lic = lambda p: _LL.allowed(p, roots)   # R3: by absolute prefix here, or the same store-relative path when the pack was built under another root
    if not roots: return []   # every source switched Off: members get solid general practice, no notes, no refs
    hits = [h for h in hits if _lic(getattr(h["chunk"], "path", ""))]
    hits, _ = guardrails.screen_results(hits)
    top = max([h.get("score", 0) for h in hits] or [0])
    out, per = [], {}
    lead = []
    try:   # polish1: a clear framework match puts up to 2 passages from that framework's own lessons/SOPs first
        from . import mbang_method as _mm
        md = _mm.source_docs(question)
        if md:
            fh = [h for h in ix.search(question, k=6, doc_ids=md) if _lic(getattr(h["chunk"], "path", ""))]
            fh = [h for h in guardrails.screen_results(fh)[0] if getattr(h["chunk"], "quality", "ok") != "garbled"]
            sops = [h for h in fh if _n(h["chunk"].path).startswith(sop)]   # an SOP states the step plainly: one SOP + one lesson when both exist
            lead = [dict(h, _lead=True) for h in (sops[:1] + [h for h in fh if h not in sops[:1]])[:2]]
    except Exception:
        lead = []
    try:   # P6 item 10: a visual question leads with the best library visual note that has a showable still (else transcripts filled the
        # two library slots and the vision step never saw a visual note: eval visual-20261117-235933 had 0 vision calls on 24/24 rows)
        from . import visual_knowledge as _vk
        if _vk.is_visual_question(question) and not any(_vk.wid_of(getattr(h["chunk"], "path", "")) for h in lead):
            vh = _vk.best_visual_hit([h for h in hits if getattr(h["chunk"], "quality", "ok") != "garbled"], top, question=question)
            if vh is None:   # retest 29b01706 (v12/v19/v21): no visual note in the general top hits -> a visual-notes-only search
                _okh = lambda h: (_lic(getattr(h["chunk"], "path", "")) and getattr(h["chunk"], "quality", "ok") != "garbled"
                                  and bool(guardrails.screen_results([h])[0]))
                vh = _vk.fallback_visual_hit(ix, question, ok=_okh)
            if vh is not None: lead = lead[:1] + [dict(vh, _lead=True)] + lead[1:]
    except Exception:
        pass
    _cid = lambda h: getattr(h["chunk"], "id", None) or id(h["chunk"])
    seen_ids = {_cid(h) for h in lead}
    for h in lead + sorted([h for h in hits if _cid(h) not in seen_ids], key=lambda h: -h.get("score", 0)):
        c = h["chunk"]
        if not h.get("_lead") and h.get("score", 0) < top * 0.45: break
        if getattr(c, "quality", "ok") == "garbled": continue
        d = getattr(c, "doc_id", c.path)
        if per.get(d, 0) >= 2: continue
        if not _lib_ok(c, out): continue
        per[d] = per.get(d, 0) + 1
        t = _clean(c.text)[:maxc]
        if len(t) > 80:
            title = _clean(getattr(c, "title", "") or "").strip(" -|:") or "Programme lesson"
            from . import attribution as _at, tools as _tl
            _o = _at.origin_of(str(c.path), getattr(c, "doc_id", ""), getattr(c, "title", ""), "", "")
            from . import visual_knowledge as _vk
            _w = _vk.wid_of(c.path)   # a library visual note: its key-frame stills may go to the vision model (coach) when they are safe
            out.append({"text": t, "title": title[:90], "kind": "SOP" if _n(c.path).startswith(sop) else "lesson",
                        "_origin": _o, "_path": str(c.path), "_lines": f"{getattr(c, 'line_start', '')}-{getattr(c, 'line_end', '')}",
                        **({"_visual": _w} if _w else {}),
                        **({"at": _tl._ts(c).get("at")} if _o == "programme" and _tl._ts(c).get("at") else {})})
        if len(out) >= k: break
    return out

def _lib_ok(c, out):
    """F-020: the programme leads; library passages (origin library_*) fill at most LIBRARY_MAX of the notes."""
    from . import attribution as _at
    o = _at.origin_of(str(c.path), getattr(c, "doc_id", ""), getattr(c, "title", ""), "", "")
    return o == "programme" or sum(1 for n in out if n.get("_origin") != "programme") < LIBRARY_MAX

def cites_on():
    """fix7: members who joined through MBang's programme (tenancy.is_programme) are his students, so answers built on his lessons/SOPs
    point to the lesson by name ([S#] + a sources card: title and kind only, never the passage, a path or a timestamp). Buyer /
    white-label workspaces stay on the private, uncited method layer. Switch off with OPERATOR_MEMBER_CITES=0."""
    if os.environ.get("OPERATOR_MEMBER_CITES", "1") == "0": return False
    if not programme_retrieval_on(): return False   # P0-3: OPERATOR_PROGRAMME_RETRIEVAL (default 1)
    try:
        from . import tenancy
        return tenancy.is_client() and tenancy.is_programme()
    except Exception:
        return False

CITE_PROMPT = ("\n\nPROGRAMME NOTES (passages from the programme's lessons, SOPs and library, numbered [S#] with the lesson name; a note tagged LIBRARY is "
               "reference material from the programme library, NOT MBang's own teaching: never present a LIBRARY idea as MBang's): base your answer on the "
               "principles, order and frameworks in these notes and apply them to the member's situation. After each point that comes from a note put its "
               "ref in square brackets, e.g. [S2]; only cite a note that really says it. Put every idea in your own words: never quote or copy a sentence, "
               "never name any person, never write 'the course says'. If the notes don't fit the question, answer from solid practice with no refs.\n")

def fmt_cite(ns): return "".join(f"\n[S{i}] ({'LIBRARY ' if str(n.get('_origin', 'library')).startswith('library') else ''}{n['kind']}: {n['title']}) {n['text']}" for i, n in enumerate(ns, 1))

def evidence(ns):
    """Internal ev rows for tools.prune_citations / verify_citations (quote = the note text; never shown to the member)."""
    return [{"ref": f"S{i}", "quote": n["text"], "title": n["title"], "kind": n["kind"]} for i, n in enumerate(ns, 1)]

_NAMES = re.compile(r"\b(?:jeremy|haynes|mbang(?:\s*ai)?|megalodon|kie(?:\.ai)?|xai|grok|kajabi|wistia|skool|loom|openai|anthropic|elevenlabs|higgsfield|deepgram|livekit|sendgrid)\b['’]?s?", re.I)   # P0-3: + platform/provider names


def neutral_title(t):
    """Live fix A5: a lesson/SOP title as a member sees it: no person, brand or provider name, no file noise."""
    t = re.sub(r"\.(?:txt|md|pdf|docx?)$", "", str(t or ""), flags=re.I)
    t = _NAMES.sub("", re.sub(r"[_]+", " ", t))
    # LB-10: a title that was already brand-scrubbed upstream carries the scrub's stand-in phrases ("The library material VSL Masterclass
    # (the course platform module 4)"); they are not part of a lesson's name either
    t = re.sub(r"\b(?:the|your) (?:library material|course platform|video player)\b", "", t, flags=re.I)
    t = re.sub(r"^\s*the course\b\s*", "", t, flags=re.I)
    t = re.sub(r"\s*,\s*\d{1,2}:\d{2}(?::\d{2})?\s*$", "", t)                  # no timestamps
    t = re.sub(r"\((?:library|signed)\)", "", t, flags=re.I)
    t = re.sub(r"\(\s*(?:module|lesson|video|part)?\s*\d*\s*\)", "", t, flags=re.I)   # P0-3: "(Kajabi module 4)" leaves no "( module 4)"
    t = re.sub(r"\s{2,}", " ", t).strip(" -:,·")
    return t[:80]


def playbook_line(nm, n=2):
    """'_From your playbook: <title>; <title>_' for the lessons/SOPs an answer was built on (neutral titles only), or ''."""
    ts = list(dict.fromkeys(x for x in (neutral_title(m.get("title")) for m in (nm or [])) if len(x) >= 4))[:n]
    return ("_From your playbook: " + "; ".join(ts) + "_") if ts else ""


def public_cites(ns, used, answer=""):
    """attribution-v1: what the member sees for each cited note: one honest label ("MBang programme, <lesson>, <ts>" for his own material,
    "Programme library: High-ticket ads playbook (...)" for library material, never labelled as his), plus a <=15-word preview in MBang
    AI's own words. No passage text, path or lines. The _origin/_path keys are INTERNAL (kept in the run for the owner's verification
    view; the client JSON net and the chat card hook strip them before anything reaches the member)."""
    from . import attribution
    by = {f"S{i}": n for i, n in enumerate(ns, 1)}
    out = []
    for r in used:
        if r not in by: continue
        n = by[r]
        src = {"ref": r, "title": n["title"], "kind": n["kind"], "_origin": n.get("_origin"), "_path": n.get("_path"), "at": n.get("at")}
        mc = attribution.member_cite(src, answer, source_text=n.get("text") or "")
        _nt = neutral_title(n["title"]) or "Programme lesson"   # P0-3 / master 0.4.1: members see a neutral lesson title only, never a person/brand/provider
        mc = {**mc, "label": "From your playbook: " + _nt, "title": _nt}   # A5: no programme/brand name
        out.append({**mc, "_origin": n.get("_origin"), "_path": n.get("_path"), "_lines": n.get("_lines")})
    try:
        from . import tenancy
        if out and tenancy.is_client(): attribution.record("coach", "method_cites", [{**o, "title": by[o["ref"]]["title"]} for o in out], answer)
    except Exception: pass
    return out

PROMPT = ("\n\nMETHOD NOTES (private guidance from this workspace's built-in growth method; the member never sees them): base your answer on the "
          "principles, order and frameworks in these notes and apply them to the member's situation. Put every idea in your own words: never quote "
          "or copy a sentence, never mention notes, sources, lessons, a course, a programme or any person, never add [S#] refs. If the notes don't "
          "fit the question, answer from solid practice instead.\n")

def fmt(ns): return "".join(f"\n[note {i}] {n}" for i, n in enumerate(ns, 1))

def copied(answer, ns, n=9):
    """True if the answer repeats an n-word run from a method note (the course is not for resale: ideas yes, wording no)."""
    def grams(t):
        w = re.findall(r"[a-z0-9']+", (t or "").lower())
        return {" ".join(w[i:i + n]) for i in range(max(0, len(w) - n + 1))}
    a = grams(answer)
    return bool(a) and any(a & grams(x) for x in ns)
