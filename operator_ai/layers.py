"""Knowledge layers (27 Oct): the programme owner's own material is the PRIMARY layer: it ranks first, sets the method, the order of
steps and the voice. The top-names enrichment corpora (kb_sources.TOPNAMES) sit on top as ENRICHMENT: each question is routed to the
one or two enrichment layers that fit its topic (sales calls / objections / tonality / sales teams -> sales-call method; agency, client
acquisition, outreach -> agency method; offers, leads, pricing -> offer method; content, mindset, scale -> scale method; funnels,
story, webinars -> funnel method; copy, direct response -> direct-response method). At most MAX_ENRICH enrichment passages ever join
an answer, always after the programme passages. Students never see who is behind a layer (neutral method labels, runtime.scrub)."""
import re
from . import index, kb_sources

MAX_ENRICH = 3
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
         "ref_direct_response": "direct response copy headline offer deadline follow-up"}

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
    """Enrichment corpora that fit this question, best first (max 2)."""
    hits = []
    for corp, rx in ROUTES:
        n = len(rx.findall(question or ""))
        if n: hits.append((n, corp))
    hits.sort(key=lambda x: -x[0])
    return [c for _, c in hits[:2]]

_DOCS = {}
def _doc_ids(corpus):
    ix = index.get_index(); key = (id(ix), corpus)
    if key not in _DOCS: _DOCS[key] = {c.doc_id for c in ix.chunks if getattr(c, "corpus", "") == corpus}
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
    for corp in info["routed"]:
        ids = _doc_ids(corp)
        if not ids: continue
        fq = focus_query(question, corp)
        for r in recall(fq, [fq], pool=4, doc_filter=ids, dense=False)[:2]:
            if r["chunk"].id not in have and r.get("score", 1) > 0:
                enr.insert(len(info["added"]), r); have.add(r["chunk"].id); info["added"].append(r["chunk"].id)   # targeted hits lead
    routed = set(info["routed"])
    enr.sort(key=lambda r: 0 if getattr(r["chunk"], "corpus", "") in routed else 1)   # stable: routed layers first
    enr = enr[:MAX_ENRICH]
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
          "MUST include at least one concrete step taken from it (cited), placed after the programme's steps.")

_TAG = [(re.compile(r"\*\*\s*ENRICHMENT\s+(drill|step|technique)\s*:?\s*\*\*", re.I), r"**Extra \1:**"),
        (re.compile(r"\bENRICHMENT\s+(drill|step|technique)\b", re.I), r"Extra \1"),
        (re.compile(r"\bENRICHMENT\s+(adds|says|suggests)\s*:?", re.I), "Also:"),
        (re.compile(r"\[?\s*ENRICHMENT(?::[^\]]*)?\s*\]?\s*", re.I), "")]
def clean_answer(s):
    """Remove the internal layer tag from a model answer (the student only ever sees neutral wording)."""
    for rx, rep in _TAG: s = rx.sub(rep, s or "")
    return s
