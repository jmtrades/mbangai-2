"""Local BM25 retrieval (xAI exposes no embedding models to this key, so no vectors in v0)."""
import math, pickle, re, time
from collections import Counter, defaultdict
from . import config, corpus

STOP = set("""a an the and or but if then so of to in on for with at by from as is are was were be been being it its this that these those
i you he she we they me my your our their them his her us do does did doing have has had having not no yes can could would should will
just like um uh yeah okay ok right gonna wanna know think really very get got go going what which who whom how when where why all any
some more most other into out up down over about there here than too also only own same s t don now one two say said thing things lot
want way make made because let im youre thats dont kind actually basically mean""".split())
SYN = {"vsl": ["video", "sales", "letter"], "cta": ["call", "action"], "roas": ["return", "spend"], "cpa": ["cost", "acquisition"],
       "ctr": ["click", "through", "rate"], "cpm": ["cost", "impressions"], "noshow": ["show", "rate"], "dm": ["message", "dms"],
       "webinar": ["webinars"], "hook": ["hooks"], "loom": ["video", "pitch"], "setter": ["setters", "setting"], "closer": ["closing", "close"],
       "abo": ["ad", "set", "budget"], "cbo": ["campaign", "budget"], "offer": ["offers"], "show": ["shows", "showing"],
       "long": ["length", "minute"], "length": ["long"], "lengthy": ["length"]}
TOK = re.compile(r"[a-z0-9$%]+")

def stem(w):
    if len(w) <= 3: return w
    if w.endswith("ies") and len(w) > 4: return w[:-3] + "y"
    if w.endswith("ing") and len(w) > 5: return w[:-3]
    if w.endswith("ed") and len(w) > 4: return w[:-2]
    if w.endswith("s") and not w.endswith("ss"): return w[:-1]
    return w

COMPOUND = [(re.compile(r"\bno[\s-]?shows?\b"), " noshow "), (re.compile(r"\bopt[\s-]?ins?\b"), " optin "),
            (re.compile(r"\bthunder[\s-]?dome\b"), " thunderdome "), (re.compile(r"\bfollow[\s-]?ups?\b"), " followup "),
            (re.compile(r"\bshow[\s-]?up\s+rates?\b|\bshow\s+rates?\b"), " showrate "), (re.compile(r"\bclose\s+rates?\b"), " closerate "),
            (re.compile(r"\bvenus\s+fly\s+trap\b"), " venusflytrap "), (re.compile(r"\bhammer\s+them\b"), " hammerthem ")]

def tokens(text, expand=False):
    out = []
    text = text.lower()
    for rx, rep in COMPOUND: text = rx.sub(rep, text)
    for w in TOK.findall(text.replace("-", " ").replace("'", "")):
        if w in STOP or len(w) < 2: continue
        out.append(stem(w))
        if expand and w in SYN: out.extend(stem(s) for s in SYN[w])
    return out

# Source weights (SPEC_MBANG_v2.md 3.5). MBang's Kajabi library is his paid core method: top weight, above his YouTube and the
# older course transcripts of the same lessons. Third-party public material (only live when the licence switch is on) ranks
# below every owner source, so it supplements and never outranks MBang's own method.
CORPUS_WEIGHT = {"kajabi": 1.35, "owner_public": 1.1, "owner_notes": 1.1, "course": 1.0, "sops": 1.0,
                 "ads_library": 0.9, "ref_webinars": 0.85, "ref_ads_funnels": 0.85, "ref_ads_funnels_web": 0.85, "ref_ads_funnels_clips": 0.8,
                 "ref_webinars_podcast": 0.8, "ref_webinars_guest": 0.8, "owner_guest": 0.9, "ref_webinars_newsletter": 0.8, "ref_reading": 0.75,
                 # top-names enrichment layer (27 Oct): always below every owner corpus; the coach adds a topic lift (still < owner) per question
                 "ref_sales_line": 0.8, "ref_agency": 0.78, "ref_scale": 0.72, "ref_offers": 0.78, "ref_funnels_story": 0.75, "ref_direct_response": 0.75}
SHORT_WEIGHT = 0.6
PRIORITY = {}   # owner console "content priority" multipliers per corpus (0.5-1.5), loaded from settings.kb_priority (console.set_priority)
def source_weight(c):
    corp = getattr(c, "corpus", "course")
    w = CORPUS_WEIGHT.get(corp, 1.0) * PRIORITY.get(corp, 1.0)
    if c.kind == "sop" and getattr(c, "corpus", "course") != "kajabi": w *= 1.15   # curated SOP text over noisy transcripts
    if getattr(c, "short", False): w *= SHORT_WEIGHT                                  # YouTube Shorts: thin context, ranked below full videos
    return w

class Index:
    def __init__(self, chunks, k1=1.4, b=0.75):
        self.chunks = chunks; self.k1, self.b = k1, b
        self.tf = []; self.df = Counter(); self.len = []
        for c in chunks:
            t = Counter(tokens(c.title + " " + c.text)); self.tf.append(t); self.len.append(sum(t.values()))
            self.df.update(t.keys())
        self.N = len(chunks); self.avg = sum(self.len) / max(1, self.N)
        self.post = defaultdict(list)
        for i, t in enumerate(self.tf):
            for w in t: self.post[w].append(i)
        self.built = time.time()
        self._compact()

    def _compact(self):
        """fix5p: postings as two flat arrays per word (chunk ids + term counts) instead of a Counter per chunk plus a Python list per
        word. Same BM25 numbers, ~1GB less per worker on the owner corpus (92k chunks / 6.8M postings). Old pickles are compacted on load."""
        from array import array
        if getattr(self, "tf", None) is None: return self
        tf = self.tf; post = {}
        for w, ids in self.post.items():
            post[w] = (array("I", ids), array("I", (tf[i][w] for i in ids)))
        self.post = post; self.tf = None; self.len = array("I", self.len); self.df = dict(self.df)
        return self

    def idf(self, w):
        n = self.df.get(w, 0); return math.log(1 + (self.N - n + 0.5) / (n + 0.5))

    def search(self, query, k=8, kinds=None, doc_ids=None, min_quality=None):
        q = tokens(query, expand=True)
        scores = defaultdict(float); matched = defaultdict(set)
        for w in set(q):
            idf = self.idf(w)
            ids, fs = self.post.get(w) or ((), ())
            for i, f in zip(ids, fs):
                scores[i] += idf * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * self.len[i] / self.avg))
                matched[i].add(w)
        res = []
        uq = max(1, len(set(q)))
        for i, s in scores.items():
            c = self.chunks[i]
            if kinds and c.kind not in kinds: continue
            if doc_ids and c.doc_id not in doc_ids: continue
            if c.quality == "garbled": s *= 0.6  # garbled transcripts are down-weighted, not hidden
            s *= source_weight(c)
            res.append(dict(score=round(s, 3), coverage=round(len(matched[i]) / uq, 2), chunk=c))
        res.sort(key=lambda r: -r["score"])
        # diversity: at most 2 chunks per doc in the top-k
        out, per = [], Counter()
        for r in res:   # policy filter applied lazily in score order: same result, but a cold query no longer scans every matched chunk
            if per[r["chunk"].doc_id] >= 3: continue
            if content_policy.blocked_chunk(r["chunk"]): continue
            per[r["chunk"].doc_id] += 1; out.append(r)
            if len(out) >= k: break
        return out

_INDEX = None
_SIG = {"t": 0.0, "v": None}
def signature():
    if time.time() - _SIG["t"] < 30: return _SIG["v"]
    _SIG["v"] = _signature(); _SIG["t"] = time.time(); return _SIG["v"]

def _signature():
    """Cache key for the enabled document set (paths + sizes + mtimes + third-party switch). The legacy index.pkl is used
    while only the original course corpus is enabled, so adding the KB never silently changes a running demo."""
    import hashlib, os
    docs = corpus.list_documents()
    if all(d.get("corpus") in ("course", "sops") for d in docs): return None
    h = hashlib.sha1(str(config.KB_THIRD_PARTY_PUBLIC).encode()); h.update(content_policy.version().encode())   # policy change -> rebuild
    for d in docs:
        # the path is part of the key (datacenter-v1): moving reads into the knowledge store rebuilds once; embeddings are reused
        st = os.stat(d["path"]); h.update(f"{d['doc_id']}|{d['path']}|{st.st_size}|{int(st.st_mtime)}".encode())
    return h.hexdigest()[:12]

from . import content_policy
_TENANT_IX = {}
TENANT_IX_MAX = int(__import__('os').environ.get('OPERATOR_TENANT_IX_MAX', '256'))   # member KBs are small; 256 = a few MB
def _tenant_index(tid):
    import os
    docs = corpus.tenant_documents(tid)
    sig = tuple((d["path"], os.stat(d["path"]).st_mtime, os.stat(d["path"]).st_size) for d in docs)
    hit = _TENANT_IX.get(tid)
    if hit and hit[0] == sig: _TENANT_IX[tid] = _TENANT_IX.pop(tid, hit); return hit[1]
    chunks = [c for d in docs for c in corpus.chunk_document(d)]
    ix = Index(chunks); ix.sig = ("tenant", tid, hash(sig)); _TENANT_IX[tid] = (sig, ix)
    while len(_TENANT_IX) > TENANT_IX_MAX: _TENANT_IX.pop(next(iter(_TENANT_IX)))   # scale1: bounded (oldest first), was unbounded
    return ix

def get_index(rebuild=False):
    """The bound tenant's index. Owner (and the pitch demo): the course + KB index. A CLIENT tenant: only its own material
    (an empty index until it adds some) -- the course-derived KB is never loaded for a client (tenancy.py, 'not for resale')."""
    from . import tenancy
    if tenancy.is_client(): return _tenant_index(tenancy.current()["id"])
    return _owner_index(rebuild)

def course_index():
    """fix3: the owner's course index for the MEMBER METHOD layer (member_method.py) only. Never returned by get_index() to a client:
    member retrieval, citations and the Knowledge screen stay on the member's own material. Loaded with no tenant bound, so a member
    request reuses the worker's already-loaded owner index instead of building one from the member's settings."""
    if _INDEX is not None: return _INDEX
    from . import tenancy, db
    tok = tenancy._CUR.set(None); dtok = db.bind(__import__("pathlib").Path(db.DB))
    try: return _owner_index(False)
    finally: db.unbind(dtok); tenancy._CUR.reset(tok)

import os as _os, threading as _threading
_OWNER_LK = _threading.Lock()
PACK_ON = lambda: _os.environ.get("OPERATOR_KB_PACK", "1") != "0"
INLINE_MAX = lambda: int(_os.environ.get("OPERATOR_KB_INLINE_MAX", "20000"))   # corpora this small are packed/embedded in-process (tests, sandboxes)

def _owner_index(rebuild=False):
    """scale1: the owner index is ONE memory-mapped pack shared by every worker (operator_ai/kbstore.py). A worker that sees a new
    KB signature keeps serving the index it has and asks ONE separate process (scripts/kb_pack.py) to build the new pack; it never
    rebuilds a 150k-chunk index or re-embeds the corpus inside its own heap. The lock stops N request threads building at once."""
    global _INDEX
    sig = signature()
    if _INDEX is not None and not rebuild and getattr(_INDEX, "sig", None) == sig: return _INDEX
    with _OWNER_LK:
        sig = signature()
        if _INDEX is not None and not rebuild and getattr(_INDEX, "sig", None) == sig: return _INDEX
        if PACK_ON() and not rebuild:
            from . import kbstore
            pk = kbstore.open_pack(config.DATA_DIR, sig)
            if pk is not None:
                old = _INDEX; _INDEX = pk; pk.sig = sig
                if old is not None and not isinstance(old, kbstore.PackedIndex): del old; kbstore.trim()
                return _INDEX
            if _INDEX is not None:   # new signature, no pack yet: keep answering from the current index, build out of process
                kbstore.request_build(config.DATA_DIR); return _INDEX
        ix = _owner_index_heap(sig, rebuild)
        if PACK_ON():
            from . import kbstore
            if len(ix.chunks) <= INLINE_MAX():
                try:
                    kbstore.write(ix, config.DATA_DIR, sig, emb_key=_emb_key(ix))
                    pk = kbstore.open_pack(config.DATA_DIR, sig)
                    if pk is not None: pk.sig = sig; ix = pk
                except Exception as e: print("kbpack inline write failed:", type(e).__name__, e)
            else: kbstore.request_build(config.DATA_DIR)
        _INDEX = ix; return _INDEX

def _emb_key(ix):
    from . import embeddings
    return embeddings._key(ix.chunks)

def _owner_index_heap(sig, rebuild=False):
    """The pre-scale1 path: unpickle (or build) the index into this process. Used once on a cold box and by scripts/kb_pack.py."""
    global _INDEX
    p = config.DATA_DIR / ("index.pkl" if sig is None else f"index_{sig}.pkl")
    # fix5p: the compact form lives beside the legacy pickle (".c1.pkl"), so a rollback to older code still finds its own file
    pc = p.with_name(p.stem + ".c1.pkl")
    if not rebuild:
        for f in (pc, p):
            if not f.exists(): continue
            try:
                ix = pickle.load(open(f, "rb"))
                if getattr(ix, "tf", None) is not None: ix._compact(); _dump(ix, pc)   # legacy pickle -> compact once (atomic write)
                ix.sig = sig; return ix
            except Exception:
                continue
    ix = Index(corpus.build_chunks()); ix.sig = sig
    _dump(ix, pc)
    return ix

def _dump(ix, p):
    import os
    tmp = p.with_name(f"{p.name}.{os.getpid()}.tmp")
    try:
        with open(tmp, "wb") as f: pickle.dump(ix, f, protocol=pickle.HIGHEST_PROTOCOL)
        os.replace(tmp, p)
    except Exception:
        try: os.unlink(tmp)
        except Exception: pass

def column(ix, name):
    """Per-chunk values of one field without building Chunk objects on a packed index (scale1)."""
    if hasattr(ix, "column"): return ix.column(name)
    return [getattr(c, name, None) for c in ix.chunks]

def chunks_of(ix, doc_id):
    """The chunks of one document, in document order."""
    if hasattr(ix, "rows_where"): return [ix.chunks[int(i)] for i in ix.rows_where("doc_id", doc_id)]
    return [c for c in ix.chunks if c.doc_id == doc_id]
