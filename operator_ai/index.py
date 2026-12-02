"""Local BM25 retrieval (xAI exposes no embedding models to this key, so no vectors in v0)."""
import json, math, os, pickle, re, time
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
                 "ads_library": 0.9, "ads_packs": 0.92, "ref_webinars": 0.85, "ref_ads_funnels": 0.85, "ref_ads_funnels_web": 0.85, "ref_ads_funnels_clips": 0.8,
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
_DOCS = {"sig": None, "n": None}   # documents behind the last signature (B-02: decides whether a cold start may build in this process)
def signature():
    if time.time() - _SIG["t"] < 30: return _SIG["v"]
    _SIG["v"] = _signature(); _SIG["t"] = time.time(); return _SIG["v"]

def _signature():
    """Cache key for the enabled document set (paths + sizes + mtimes + third-party switch). The legacy index.pkl is used
    while only the original course corpus is enabled, so adding the KB never silently changes a running demo."""
    import hashlib, os
    docs = corpus.list_documents()
    if all(d.get("corpus") in ("course", "sops") for d in docs): _DOCS.update(sig=None, n=len(docs)); return None
    h = hashlib.sha1(str(config.KB_THIRD_PARTY_PUBLIC).encode()); h.update(content_policy.version().encode())   # policy change -> rebuild
    for d in docs:
        # the path is part of the key (datacenter-v1): moving reads into the knowledge store rebuilds once; embeddings are reused
        st = os.stat(d["path"]); h.update(f"{d['doc_id']}|{d['path']}|{st.st_size}|{int(st.st_mtime)}".encode())
    _DOCS.update(sig=h.hexdigest()[:12], n=len(docs))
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
# B-02: a cold start (no index in this process, no pack for the signature) may build in-process only when the corpus has at most this many
# documents (~18 chunks each, so about INLINE_MAX chunks). Bigger: serve the newest existing pack, or an empty "warming up" index, and let
# scripts/kb_pack.py build in its own process. The live store (8,727+ docs, ~158k chunks) is never built inside a web worker again.
INLINE_MAX_DOCS = lambda: int(_os.environ.get("OPERATOR_KB_INLINE_MAX_DOCS", "1000"))

class WarmingIndex:
    """B-02: what a cold web process answers with while the first pack for a big corpus is built out of process. Empty, never raises;
    callers that need the library check warming() and say "Library is warming up" in plain words."""
    warming = True; pinned_from = None; emb_key = None; tf = None
    def __init__(self, sig): self.sig = "warming"; self.for_sig = sig; self.chunks = []; self.N = 0; self.avg = 0.0; self.k1 = 1.4; self.b = 0.75; self.len = []; self.df = {}; self.built = time.time()
    def idf(self, w): return 0.0
    def search(self, query, k=8, kinds=None, doc_ids=None, min_quality=None): return []

def warming():
    """True when the owner library in this process is still the empty warming-up index (never for a client tenant's own index)."""
    from . import tenancy
    if tenancy.is_client(): return False
    try: return bool(getattr(get_index(), "warming", False))
    except Exception: return False

_STATE = {"kind": None, "sig": None, "served_sig": None, "chunks": None, "at": None, "took_s": None}
def state():
    """For the boot line and the library health check: what the owner index in this process is and why."""
    return dict(_STATE)

def _note(kind, sig, ix, t0):
    _STATE.update(kind=kind, sig=sig, served_sig=getattr(ix, "sig", None), chunks=getattr(ix, "N", None), at=time.time(), took_s=round(time.time() - t0, 2))

def _pinned_index(pin):
    """Review of 5f971863, item 14: OPERATOR_KB_PACK_PATH=<directory of an existing built pack> opens THAT pack as it is, read-only, under
    the signature in its own meta.json. Nothing is rebuilt and no build is requested, whatever this box's document signature is now, so a
    named pack (say kbpack_39705b8a4cfe) can be proved after the live store has moved on. A path with no built pack is an error said
    plainly; it never falls back to building a different one. For proof runs and checks, not for a serving deploy: new documents are
    not picked up while it is set."""
    global _INDEX
    if _INDEX is not None and getattr(_INDEX, "pinned_from", None) == pin: return _INDEX
    with _OWNER_LK:
        if _INDEX is not None and getattr(_INDEX, "pinned_from", None) == pin: return _INDEX
        from pathlib import Path
        from . import kbstore
        d = Path(pin)
        if not (d / "meta.json").exists():
            raise FileNotFoundError(f"OPERATOR_KB_PACK_PATH={pin}: no built knowledge pack there (meta.json is missing). Nothing was rebuilt in its place.")
        pk = kbstore.PackedIndex(d); pk.pinned_from = pin
        _INDEX = pk; return _INDEX

def _owner_index(rebuild=False):
    """scale1: the owner index is ONE memory-mapped pack shared by every worker (operator_ai/kbstore.py). A worker that sees a new
    KB signature keeps serving the index it has and asks ONE separate process (scripts/kb_pack.py) to build the new pack; it never
    rebuilds a 150k-chunk index or re-embeds the corpus inside its own heap. The lock stops N request threads building at once."""
    global _INDEX
    pin = _os.environ.get("OPERATOR_KB_PACK_PATH")
    if pin: return _pinned_index(pin)
    sig = signature()
    if _INDEX is not None and not rebuild and getattr(_INDEX, "sig", None) == sig: return _INDEX
    with _OWNER_LK:
        sig = signature(); t0 = time.time()
        if _INDEX is not None and not rebuild and getattr(_INDEX, "sig", None) == sig: return _INDEX
        if PACK_ON() and not rebuild:
            from . import kbstore
            pk = kbstore.open_pack(config.DATA_DIR, sig)
            if pk is not None:
                old = _INDEX; _INDEX = pk; pk.sig = sig
                if old is not None and not isinstance(old, kbstore.PackedIndex): del old; kbstore.trim()
                _note("pack", sig, pk, t0)
                return _INDEX
            if _INDEX is not None:   # new signature, no pack yet: keep answering from the current index, build out of process
                kbstore.request_build(config.DATA_DIR); return _INDEX
            ndocs = _DOCS["n"] if _DOCS["sig"] == sig and _DOCS["n"] is not None else len(corpus.list_documents())
            if ndocs > INLINE_MAX_DOCS():
                # B-02: a cold process and a big corpus with no pack for this signature (a knowledge-store change, or a fresh disk).
                # Never build it here: serve the newest pack there is (the previous signature) or, with none at all, the empty
                # warming-up index, and ask ONE separate low-memory process (scripts/kb_pack.py) to build the new pack.
                prev = kbstore.newest_pack(config.DATA_DIR)
                kbstore.request_build(config.DATA_DIR, why="cold start: no pack for this signature")
                if prev is not None:
                    try:
                        _INDEX = kbstore.PackedIndex(prev); _note("previous_pack", sig, _INDEX, t0); return _INDEX
                    except Exception as e: print("index: previous pack unreadable:", prev.name, type(e).__name__, e, flush=True)
                _INDEX = WarmingIndex(sig); _note("warming", sig, _INDEX, t0); return _INDEX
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
        _INDEX = ix; _note("pack" if PACK_ON() and getattr(ix, "dir", None) else "heap", sig, ix, t0); return _INDEX

def _emb_key(ix):
    from . import embeddings
    return embeddings._key(ix.chunks)

def _owner_index_heap(sig, rebuild=False):
    """The pre-scale1 path: read (or build) the index into this process. Used once on a cold box and by scripts/kb_pack.py.
    P0-08: the file is index_<sig>.ix1.npz (flat numpy arrays + a JSON header, no pickle). A legacy index_<sig>[.c1].pkl is converted
    once (_migrate_legacy) and never read again."""
    pn = index_path(sig)
    if not rebuild:
        if pn.exists():
            try:
                ix = load_file(pn); ix.sig = sig; return ix
            except Exception as e:
                print(f"index: {pn.name} unreadable ({type(e).__name__}: {e}); rebuilding")
        ix = _migrate_legacy(sig, pn)
        if ix is not None: ix.sig = sig; return ix
    ix = Index(corpus.build_chunks()); ix.sig = sig
    _dump(ix, pn)
    return ix

# ---- P0-08: on-disk form of the heap index. No pickle: one uncompressed .npz of plain numpy arrays, read with allow_pickle=False ----
FORMAT = 1
SUFFIX = ".ix1.npz"
MIGRATE_ON = lambda: _os.environ.get("OPERATOR_INDEX_MIGRATE", "1") != "0"   # "0": a legacy file is read in memory only, nothing is written or renamed
_CAT_MAX = 0.5   # a text column with <= N*0.5 distinct values is stored as codes + a value table (same rule as kbstore)

def index_path(sig, data_dir=None):
    d = config.DATA_DIR if data_dir is None else data_dir
    return d / (("index" if sig is None else f"index_{sig}") + SUFFIX)

def _legacy_paths(sig, data_dir=None):
    d = config.DATA_DIR if data_dir is None else data_dir
    base = "index" if sig is None else f"index_{sig}"
    return [d / f"{base}.c1.pkl", d / f"{base}.pkl"]   # fix5p compact form first, then the original

def cache_files(data_dir=None):
    """Every index cache file in the data dir, newest first: the new form plus legacy files not converted yet (never the .bak copies)."""
    d = config.DATA_DIR if data_dir is None else data_dir
    return sorted(list(d.glob("index*" + SUFFIX)) + list(d.glob("index*.pkl")), key=lambda p: p.stat().st_mtime, reverse=True)

def read_any(p):
    """For the maintenance scripts: an index file of either generation, read safely into memory; nothing is written."""
    return load_file(p) if p.name.endswith(SUFFIX) else read_legacy(p)

def _blob(strs):
    import numpy as np
    enc = [s.encode("utf-8", "surrogatepass") for s in strs]
    off = np.zeros(len(enc) + 1, dtype=np.int64)
    if enc: off[1:] = np.cumsum([len(e) for e in enc])
    return np.frombuffer(b"".join(enc), dtype=np.uint8), off

def _unblob(blob, off):
    b = blob.tobytes(); o = off.tolist()
    if not o or o[0] != 0 or o[-1] != len(b) or any(o[i] > o[i + 1] for i in range(len(o) - 1)): raise ValueError("bad text offsets")
    return [b[o[i]:o[i + 1]].decode("utf-8", "surrogatepass") for i in range(len(o) - 1)]

def _u32(a):
    import numpy as np
    if hasattr(a, "typecode") and a.itemsize == 4: return np.frombuffer(a, dtype=np.uint32)
    return np.asarray(a, dtype=np.uint32)

def _to_arrays(ix):
    """The index as {name: numpy array}. Postings are three flat arrays (offsets, chunk ids, term counts), per-chunk fields are
    columns, text is one utf-8 blob per column; the scalars sit in a JSON header stored as bytes."""
    import numpy as np
    from dataclasses import fields
    if getattr(ix, "tf", None) is not None: ix._compact()
    words = list(ix.post); n = len(ix.chunks)
    if set(ix.df) - set(ix.post): raise ValueError("document frequencies without postings")
    out = {}
    out["vocab.blob"], out["vocab.off"] = _blob(words)
    off = np.zeros(len(words) + 1, dtype=np.int64)
    for j, w in enumerate(words): off[j + 1] = off[j] + len(ix.post[w][0])
    ids = np.empty(int(off[-1]), dtype=np.uint32); tf = np.empty(int(off[-1]), dtype=np.uint32)
    for j, w in enumerate(words):
        a, f = ix.post[w]
        if len(a) != len(f): raise ValueError("postings out of step")
        ids[off[j]:off[j + 1]] = _u32(a); tf[off[j]:off[j + 1]] = _u32(f)
    out["post.off"], out["post.ids"], out["post.tf"] = off, ids, tf
    out["df"] = np.array([ix.df.get(w, 0) for w in words], dtype=np.int64)
    out["len"] = np.array(_u32(ix.len), dtype=np.uint32)
    if len(out["len"]) != n or ix.N != n: raise ValueError("chunk count out of step")
    cols = []
    for fld in fields(corpus.Chunk):
        name = fld.name; vals = [getattr(c, name) for c in ix.chunks]   # a field added after an old index was written: the class default
        if all(type(v) is bool for v in vals): out[f"c.{name}"] = np.array(vals, dtype=np.uint8); kind = "bool"
        elif all(type(v) is int for v in vals): out[f"c.{name}"] = np.array(vals, dtype=np.int64); kind = "int"
        else:
            kind = "str" if all(type(v) is str for v in vals) else "json"
            if kind == "json": vals = [json.dumps(v) for v in vals]       # anything else must be plain JSON data (raises otherwise)
            uniq = list(dict.fromkeys(vals))
            if len(uniq) <= max(1, int(n * _CAT_MAX)):
                code = {v: i for i, v in enumerate(uniq)}; kind += "cat"
                out[f"c.{name}.codes"] = np.array([code[v] for v in vals], dtype=np.int32); vals = uniq
            out[f"c.{name}.blob"], out[f"c.{name}.off"] = _blob(vals)
        cols.append([name, kind])
    sig = getattr(ix, "sig", None)
    meta = dict(format=FORMAT, N=ix.N, avg=ix.avg, k1=ix.k1, b=ix.b, built=getattr(ix, "built", time.time()), cols=cols,
                sig=sig if isinstance(sig, str) else None, words=len(words), postings=int(off[-1]), written=time.time())
    out["meta"] = np.frombuffer(json.dumps(meta).encode(), dtype=np.uint8)
    return out

def _dump(ix, p):
    """Atomic write (temp file + os.replace): a reader sees the old file, no file, or a complete new one. True when written."""
    import numpy as np
    tmp = p.with_name(f"{p.name}.{os.getpid()}.tmp")
    try:
        arrays = _to_arrays(ix)
        with open(tmp, "wb") as f: np.savez(f, **arrays)
        os.replace(tmp, p); return True
    except Exception as e:
        print(f"index: {p.name} not written ({type(e).__name__}: {e})")
        try: os.unlink(tmp)
        except Exception: pass
        return False

def _meta(z):
    m = z["meta"]
    if m.dtype.kind != "u" or m.dtype.itemsize != 1: raise ValueError("bad header")
    meta = json.loads(m.tobytes().decode())
    if not isinstance(meta, dict) or meta.get("format") != FORMAT: raise ValueError("unknown index file format")
    return meta

def load_file(p):
    """Read an .ix1.npz written by _dump into a compact Index. numpy refuses object arrays here (allow_pickle=False), so nothing in
    the file can run code; a malformed file raises and the caller rebuilds."""
    import numpy as np
    from array import array
    from dataclasses import fields
    with np.load(p, allow_pickle=False) as z:
        meta = _meta(z); n = int(meta["N"])
        words = _unblob(z["vocab.blob"], z["vocab.off"])
        off = z["post.off"].tolist(); ids = np.ascontiguousarray(z["post.ids"], dtype=np.uint32); tf = np.ascontiguousarray(z["post.tf"], dtype=np.uint32)
        ln = np.ascontiguousarray(z["len"], dtype=np.uint32); df = z["df"].tolist()
        if len(off) != len(words) + 1 or len(df) != len(words) or len(set(words)) != len(words): raise ValueError("vocabulary out of step")
        if off[0] != 0 or off[-1] != len(ids) or len(ids) != len(tf) or any(off[i] > off[i + 1] for i in range(len(words))): raise ValueError("postings out of step")
        if len(ln) != n or (len(ids) and int(ids.max()) >= n): raise ValueError("chunk ids out of range")
        known = {f.name for f in fields(corpus.Chunk)}; names, cols = [], []
        for name, kind in meta["cols"]:
            if name not in known: continue                                 # a field the Chunk class no longer has
            if kind == "bool": vals = [bool(v) for v in z[f"c.{name}"].tolist()]
            elif kind == "int": vals = z[f"c.{name}"].tolist()
            else:
                vals = _unblob(z[f"c.{name}.blob"], z[f"c.{name}.off"])
                if kind.startswith("json"): vals = [json.loads(v) for v in vals]
                if kind.endswith("cat"): vals = [vals[i] for i in z[f"c.{name}.codes"].tolist()]   # equal values share one object
            if len(vals) != n: raise ValueError(f"column {name} out of step")
            names.append(name); cols.append(vals)
    ix = Index.__new__(Index)
    ix.chunks = [corpus.Chunk(**dict(zip(names, row))) for row in zip(*cols)] if n else []
    ix.k1, ix.b, ix.N, ix.avg, ix.built = meta["k1"], meta["b"], n, meta["avg"], meta["built"]
    ix.tf = None; ix.df = dict(zip(words, df)); ix.len = array("I"); post = {}
    if ix.len.itemsize == 4:
        ix.len.frombytes(ln.tobytes()); ib = memoryview(ids.tobytes()); fb = memoryview(tf.tobytes())
        for j, w in enumerate(words):
            a = array("I"); a.frombytes(ib[4 * off[j]:4 * off[j + 1]]); f = array("I"); f.frombytes(fb[4 * off[j]:4 * off[j + 1]]); post[w] = (a, f)
    else:   # a platform whose C unsigned int is not 4 bytes: slower, same values
        ix.len = array("I", ln.tolist())
        for j, w in enumerate(words): post[w] = (array("I", ids[off[j]:off[j + 1]].tolist()), array("I", tf[off[j]:off[j + 1]].tolist()))
    ix.post = post
    return ix

# The one-time conversion has to read the old file once. Only these names may be resolved while it does: the index class, the chunk
# dataclass and the plain containers they are made of. Anything else in the stream (os.system, eval, a foreign class) is refused before
# it is built or called. Stream opcodes can only call what find_class hands back, so nothing outside this set can run.
_LEGACY_OK = {("operator_ai.index", "Index"), ("operator_ai.corpus", "Chunk"), ("collections", "Counter"), ("collections", "defaultdict"),
              ("builtins", "list"), ("builtins", "dict"), ("builtins", "set"), ("builtins", "tuple"), ("builtins", "object"),
              ("array", "array"), ("array", "_array_reconstructor"), ("copyreg", "_reconstructor"),
              # the same containers under the names a protocol <= 2 stream uses for them
              ("__builtin__", "list"), ("__builtin__", "dict"), ("__builtin__", "set"), ("__builtin__", "tuple"), ("__builtin__", "object"),
              ("copy_reg", "_reconstructor")}

class _LegacyReader(pickle.Unpickler):
    def find_class(self, module, name):
        if (module, name) not in _LEGACY_OK:
            raise pickle.UnpicklingError(f"legacy index refused: {module}.{name} is not an index type")
        return super().find_class(module, name)

def read_legacy(p):
    """A pre-P0-08 index file, through the restricted reader. Raises pickle.UnpicklingError on anything that is not a plain index."""
    try:
        with open(p, "rb") as f: ix = _LegacyReader(f).load()
    except pickle.UnpicklingError: raise
    except Exception as e:
        raise pickle.UnpicklingError(f"legacy index unreadable: {type(e).__name__}: {e}") from None
    if type(ix) is not Index or not isinstance(getattr(ix, "chunks", None), list) or any(type(c) is not corpus.Chunk for c in ix.chunks):
        raise pickle.UnpicklingError("legacy index refused: the file does not hold an index")
    if not all(hasattr(ix, a) for a in ("post", "df", "len", "N", "avg", "k1", "b")):
        raise pickle.UnpicklingError("legacy index refused: incomplete index")
    if getattr(ix, "tf", None) is not None: ix._compact()
    else: ix.tf = None
    return ix

def _migrate_legacy(sig, pn):
    """One time: legacy index_<sig>[.c1].pkl -> index_<sig>.ix1.npz, old file(s) kept as <name>.bak (never deleted, never read again).
    Where this process cannot write (read-only or store-managed data dir) or OPERATOR_INDEX_MIGRATE=0, the index is still loaded
    safely in memory and the file is left alone. A refused file is left where it is and the caller rebuilds from the corpus."""
    for f in _legacy_paths(sig, pn.parent):
        if not f.exists(): continue
        try: ix = read_legacy(f)
        except Exception as e:
            print(f"index: legacy file {f.name} not used ({e})"); continue
        ix.sig = sig
        if not MIGRATE_ON():
            print(f"index: legacy file {f.name} loaded in memory (OPERATOR_INDEX_MIGRATE=0, nothing written)"); return ix
        if not (_dump(ix, pn) and _written_ok(pn, ix)):
            print(f"index: legacy file {f.name} loaded in memory; conversion not written here, it will be tried again next start"); return ix
        for g in _legacy_paths(sig, pn.parent):
            if not g.exists(): continue
            bak = g.with_name(g.name + ".bak"); i = 0
            while bak.exists(): i += 1; bak = g.with_name(f"{g.name}.bak.{i}")   # never overwrite an earlier backup
            try: os.replace(g, bak)
            except OSError as e: print(f"index: could not rename {g.name} ({type(e).__name__}); {pn.name} is used from now on anyway")
        print(f"index: converted {f.name} -> {pn.name} ({ix.N} chunks); the old file is kept as {f.name}.bak")
        return ix
    return None

def _written_ok(p, ix):
    """Cheap check before the old file is renamed: the new file opens and its header matches what was written."""
    import numpy as np
    try:
        with np.load(p, allow_pickle=False) as z: m = _meta(z)
        return m["N"] == ix.N and m["words"] == len(ix.post)
    except Exception as e:
        print(f"index: {p.name} failed its check ({type(e).__name__}: {e})"); return False

def column(ix, name):
    """Per-chunk values of one field without building Chunk objects on a packed index (scale1)."""
    if hasattr(ix, "column"): return ix.column(name)
    return [getattr(c, name, None) for c in ix.chunks]

def chunks_of(ix, doc_id):
    """The chunks of one document, in document order."""
    if hasattr(ix, "rows_where"): return [ix.chunks[int(i)] for i in ix.rows_where("doc_id", doc_id)]
    return [c for c in ix.chunks if c.doc_id == doc_id]
