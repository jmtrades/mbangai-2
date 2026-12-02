"""Knowledge layers (27 Oct): the programme owner's own material is the PRIMARY layer: it ranks first, sets the method, the order of
steps and the voice. The top-names enrichment corpora (kb_sources.TOPNAMES) sit on top as ENRICHMENT: each question is routed to the
one or two enrichment layers that fit its topic (sales calls / objections / tonality / sales teams -> sales-call method; agency, client
acquisition, outreach -> agency method; offers, leads, pricing -> offer method; content, mindset, scale -> scale method; funnels,
story, webinars -> funnel method; copy, direct response -> direct-response method). At most MAX_ENRICH enrichment passages ever join
an answer, always after the programme passages. Students never see who is behind a layer (neutral method labels, runtime.scrub)."""
import re
from . import index, kb_sources

MAX_ENRICH = 3
MAX_ENRICH_LIBRARY = 5   # with the paid ads library routed: up to 2 library passages on top of the 3 (still after every programme passage)
OWNER_CORPORA = {"course", "sops", "kajabi", "owner_public", "owner_notes", "owner_guest"}
ROUTES = [
    ("ref_sales_line", re.compile(r"\b(sales?\s*calls?|clos(e|er|ers|ing)|objections?|think about it|tonality|tone|rapport|certainty|loop(ing)?|"
                                  r"script|pitch|discovery|setter|sales\s*(team|rep|reps|training|manager)|reps?\b|prospect|follow[\s-]?up|"
                                  r"not interested|too expensive|spouse|partner|can't afford|price objection|role[\s-]?play)", re.I)),
    ("ref_agency", re.compile(r"\b(agency|agencies|clients?|outreach|cold\s*(email|dm|call|outreach)|dms?|retainer|niche|smma|"
                              r"land(ing)?\s+(my|your|the)?\s*first|lead\s*gen|prospecting|growth\s*operator|fulfil?ment|case\s*stud)", re.I)),
    ("ref_offers", re.compile(r"\b(offers?|pricing|price|guarantee|value\s*equation|leads?|lead\s*magnet|upsell|bonus(es)?|"
                              r"sales\s*team|hiring|money\s*model|scal(e|ing)\s+sales)", re.I)),
    ("ref_scale", re.compile(r"\b(content|mindset|habits?|scale|scaling|personal\s*brand|social\s*media|attention|reading|mentors?|"
                             r"discipline|motivation|long[\s-]term|compounding)", re.I)),
    ("ref_funnels_story", re.compile(r"\b(funnels?|webinars?|story|stories|storytelling|hook|epiphany|opt[\s-]?in|landing\s*page|vsl|"
                                     r"value\s*ladder|attractive\s*character|launch)", re.I)),
    ("ads_library", re.compile(r"\b(ads?\b|advert|facebook|fb\b|meta\b|instagram|creatives?|cpm|cpl|cpa|roas|scal(e|ing)|budget|campaigns?|"
                               r"show[\s-]?(up\s*)?rates?|no[\s-]?shows?|confirmation|thank[\s-]?you\s*page|booked\s*calls?|call\s*funnel|"
                               r"applications?|vsl|webinars?|funnels?|landing\s*page|opt[\s-]?in|sales?\s*calls?|clos(e|er|ers|ing)|objections?|"
                               r"setters?|appointment|high[\s-]?ticket|offers?|messaging|retarget|follow[\s-]?up)", re.I)),
    ("ref_direct_response", re.compile(r"\b(copy|copywriting|direct[\s-]?response|headlines?|sales\s*letter|newsletter|emails?|"
                                       r"ads?\b|advert|marketing\s*message|usp|positioning)", re.I)),
]

# Targeted lexical search terms per layer: the question's own topic words + the layer's core vocabulary (a raw question's filler
# words otherwise match long interview chatter).
FOCUS = {"ref_sales_line": "objection objections loop looping certainty tonality close closing prospect script",
         "ref_agency": "agency clients client outreach cold prospecting niche retainer offer",
         "ref_offers": "offer value dream outcome perceived likelihood time delay effort sacrifice guarantee bonuses scarcity urgency",
         "ref_scale": "content scale mindset habits attention",
         "ref_funnels_story": "funnel hook story offer webinar",
         "ref_direct_response": "direct response copy headline offer deadline follow-up",
         "ads_library": "funnel ads call show rate webinar close offer",
         "ads_packs": "agency client clients standards positioning expert failure comfort brand social presence"}

def focus_query(question, corp):
    rx = dict(ROUTES).get(corp)
    words = [m.group(0) for m in rx.finditer(question or "")] if rx else []
    quoted = re.findall(r"[\'\"\u2018\u201c]([^\'\"\u2019\u201d]{3,60})[\'\"\u2019\u201d]", question or "")   # the objection/line being asked about
    focus = FOCUS.get(corp, "").split()
    if quoted:   # a named objection/line: keep the query tight so the passage that discusses it wins
        return " ".join(quoted * 2 + focus[:3]).strip()
    return " ".join(words * 2 + focus).strip()

def layer_of(c):
    corp = getattr(c, "corpus", "course")
    if corp in OWNER_CORPORA or getattr(c, "licence_status", "owner") == "owner": return "programme"
    return "enrichment" if corp in kb_sources.TOPNAMES else "reference"

def route(question):
    """Enrichment corpora that fit this question, best first (max 2 public layers; the paid ads library joins whenever it fits)."""
    hits = []; lib = False
    for corp, rx in ROUTES:
        n = len(rx.findall(question or ""))
        if not n: continue
        if corp == kb_sources.LIBRARY: lib = True
        else: hits.append((n, corp))
    hits.sort(key=lambda x: -x[0])
    return ([kb_sources.LIBRARY] if lib else []) + [c for _, c in hits[:2]]

_DOCS = {}
def _doc_ids(corpus):
    ix = index.get_index(); key = (id(ix), corpus)
    if key not in _DOCS:
        if len(_DOCS) > 64: _DOCS.clear()   # scale1: keyed by id(ix); bounded so old indexes do not pile up
        _DOCS[key] = {d for d, cp in zip(index.column(ix, "doc_id"), index.column(ix, "corpus")) if (cp or "") == corpus}
    return _DOCS[key]

def blend(question, res, limit=12, recall=None):
    """res: ranked retrieval results. Returns (blended, info). Programme passages first (their order kept), then other references,
    then up to MAX_ENRICH enrichment passages: routed layers first, pulled in by a targeted lexical search when the main recall missed them."""
    info = {"routed": route(question), "added": []}
    prog = [r for r in res if layer_of(r["chunk"]) == "programme"]
    ref = [r for r in res if layer_of(r["chunk"]) == "reference"]
    enr = [r for r in res if layer_of(r["chunk"]) == "enrichment"]
    have = {r["chunk"].id for r in res}
    if recall is None:
        from .retrieval import recall
    routed = list(info["routed"])
    if "ads_packs" not in routed:
        routed.append("ads_packs")  # packed lessons: always try a targeted pull so course/lesson titles can compete
    for corp in routed:
        ids = set(_doc_ids(corp))
        if corp == kb_sources.LIBRARY:
            ids |= _doc_ids("ads_packs")
        if not ids: continue
        fq = focus_query(question, corp)
        if corp == "ads_packs":
            fq = (question or "").strip() + (" " + fq if fq else "")
        variants = [fq] if fq else []
        if corp == "ads_packs" and question and question not in variants:
            variants.insert(0, question)
        if not variants: continue
        for r in recall(variants[0], variants, pool=4, doc_filter=ids, dense=False)[:2]:
            if r["chunk"].id not in have and r.get("score", 1) > 0:
                enr.insert(len(info["added"]), r); have.add(r["chunk"].id); info["added"].append(r["chunk"].id)   # targeted hits lead
    routed = set(info["routed"])
    enr.sort(key=lambda r: 0 if getattr(r["chunk"], "corpus", "") in routed else 1)   # stable: routed layers first
    lib_ids = set(getattr(kb_sources, "LIBRARY_CORPORA", (kb_sources.LIBRARY,)))
    lib = [r for r in enr if getattr(r["chunk"], "corpus", "") in lib_ids]
    lib.sort(key=lambda r: 0 if getattr(r["chunk"], "corpus", "") == "ads_packs" else 1)  # prefer packed transcripts
    lib = lib[:2]
    rest = [r for r in enr if getattr(r["chunk"], "corpus", "") not in lib_ids][:MAX_ENRICH]
    enr = (lib + rest)[:MAX_ENRICH_LIBRARY if lib else MAX_ENRICH]
    keep_main = max(0, limit - len(enr))
    out = (prog + ref)[:keep_main] + enr
    info["enrichment"] = [r["chunk"].id for r in enr]
    return out, info

PROMPT = ("\nKNOWLEDGE LAYERS: sources tagged [ENRICHMENT] are the programme's extended reference library, layered on top of the programme. "
          "They ARE part of the SOURCES you answer from and cite. The programme's own sources (no tag) come first: they set the method, the order "
          "of steps, the terms and the voice, so lead with them. Then use ENRICHMENT sources to add the specific technique, drill, line to say "
          "or principle the programme sources don't already give, phrased in the programme's own terms and cited like any source. If the programme "
          "sources miss a part of the question but an ENRICHMENT source covers it, answer that part from the ENRICHMENT source (cited) instead of "
          "saying it isn't covered. When an ENRICHMENT source adds a usable technique, end with one short 'Extra drill:' line built on it (cited). "
          "Never write the word ENRICHMENT. Skip an ENRICHMENT source that is off-topic. Never name, quote as a person, or attribute anything to an "
          "individual, brand, show or book behind any source; never repeat a result, revenue, income or net-worth figure from an ENRICHMENT "
          "source; never claim to be, or speak as, anyone. The 'which part isn't covered' opening sentence is only for a part that NO source "
          "covers (programme or extended library); if an extended-library source covers it, skip that sentence and just answer, citing it. "
          "Write short separate lines or numbered steps, each ending with its citation. If any extended-library source is on-topic, the answer "
          "MUST include at least one concrete step taken from it (cited), placed after the programme's steps. "
          "CONFLICTS: if an ENRICHMENT source disagrees with a programme source (numbers, order of steps, what to do), follow the programme "
          "source and drop the conflicting enrichment point. PARAPHRASE enrichment sources in your own words as MBang AI; never copy a run "
          "of more than 15 words from any source, and never write in the first person as the source's speaker (no 'I'm ...', 'my agency', "
          "'my clients', 'when I ran').")

QUOTE_MAX = 15
_W = re.compile(r"[a-z0-9']+")
def cap_quotes(answer, ev, max_words=QUOTE_MAX):
    """Belt and braces for the quote limit: any run of more than max_words words copied verbatim from an enrichment passage is cut to
    max_words words plus an ellipsis. Returns (answer, n_cut)."""
    if not answer: return answer, 0
    grams = set(); n = max_words + 1
    for e in ev or []:
        if e.get("layer") != "enrichment": continue
        w = _W.findall((e.get("quote") or "").lower())
        grams.update(tuple(w[i:i + n]) for i in range(len(w) - n + 1))
    if not grams: return answer, 0
    toks = [(m.group(0).lower(), m.start(), m.end()) for m in _W.finditer(answer.lower())]
    hit = [False] * len(toks)
    for i in range(len(toks) - n + 1):
        if tuple(t[0] for t in toks[i:i + n]) in grams:
            for j in range(i, i + n): hit[j] = True
    spans = []; i = 0
    while i < len(toks):
        if hit[i]:
            j = i
            while j + 1 < len(toks) and hit[j + 1]: j += 1
            spans.append((i, j)); i = j + 1
        else: i += 1
    out = answer
    for i, j in reversed(spans):   # keep the first max_words words of the copied run
        cut_from = toks[i + max_words - 1][2]; cut_to = toks[j][2]
        out = out[:cut_from] + "\u2026" + out[cut_to:]
    return out, len(spans)

_TAG = [(re.compile(r"\*\*\s*ENRICHMENT\s+(drill|step|technique)\s*:?\s*\*\*", re.I), r"**Extra \1:**"),
        (re.compile(r"\bENRICHMENT\s+(drill|step|technique)\b", re.I), r"Extra \1"),
        (re.compile(r"\bENRICHMENT\s+(adds|says|suggests)\s*:?", re.I), "Also:"),
        (re.compile(r"\[?\s*ENRICHMENT(?::[^\]]*)?\s*\]?\s*", re.I), "")]
def clean_answer(s):
    """Remove the internal layer tag from a model answer (the student only ever sees neutral wording)."""
    for rx, rep in _TAG: s = rx.sub(rep, s or "")
    return s
