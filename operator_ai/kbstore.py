"""scale1: ONE shared, memory-mapped knowledge index for every worker process.

Before: each uvicorn worker unpickled its own copy of the owner BM25 index plus ~150k Chunk objects (~1 GB of private Python heap per
worker), and when the KB signature changed, the worker that noticed it rebuilt the index and re-embedded the whole corpus inside its own
heap (onnxruntime + glibc arenas never give that memory back: the 4 Nov leader reached 8.5 GB RSS / 10.9 GB peak).

Now: a pack directory DATA_DIR/kbpack_<sig>/ holds flat numpy arrays (postings, lengths, per-chunk columns, the policy "blocked" bit,
text as one utf-8 blob). Workers np.load(..., mmap_mode="r") it, so the bytes live ONCE in the OS page cache and are shared by N
workers on the box (and by any extra app process). Only tiny per-value tables (distinct kinds, corpora, doc ids) sit in each heap.
Packs are written by ONE process (scripts/kb_pack.py, or the first worker on a small corpus), atomically (tmp dir + rename), under a
file lock. Search results are the same BM25 numbers as index.Index.search."""
import fcntl, json, math, os, shutil, threading, time
from collections import OrderedDict, defaultdict
from dataclasses import fields
import numpy as np

VERSION = 1
_STR_CAT_MAX = 0.5   # a str column with <= N*0.5 distinct values is stored as codes + a value table

def pack_dir(data_dir, sig): return data_dir / f"kbpack_{sig or 'legacy'}"
def exists(data_dir, sig): return (pack_dir(data_dir, sig) / "meta.json").exists()

def _chunk_fields():
    from .corpus import Chunk
    return [f.name for f in fields(Chunk)]

def write(ix, data_dir, sig, emb_key=None, blocked=None):
    """Write ix (index.Index, compact or not) as a pack. Atomic: readers see either no pack or a complete one."""
    from .corpus import Chunk
    final = pack_dir(data_dir, sig)
    if (final / "meta.json").exists(): return final
    tmp = final.with_name(f"{final.name}.{os.getpid()}.tmp")
    shutil.rmtree(tmp, ignore_errors=True); tmp.mkdir(parents=True)
    ix._compact() if getattr(ix, "tf", None) is not None else None
    words = sorted(ix.post)
    width = max([len(w.encode()) for w in words] or [1])
    np.save(tmp / "vocab.npy", np.array([w.encode() for w in words], dtype=f"S{width}"))
    off = np.zeros(len(words) + 1, dtype=np.int64)
    for j, w in enumerate(words): off[j + 1] = off[j] + len(ix.post[w][0])
    ids = np.empty(int(off[-1]), dtype=np.uint32); tf = np.empty(int(off[-1]), dtype=np.uint32)
    for j, w in enumerate(words):
        a, b = ix.post[w]; ids[off[j]:off[j + 1]] = np.frombuffer(a, dtype=np.uint32) if hasattr(a, "typecode") and a.itemsize == 4 else np.asarray(a, dtype=np.uint32)
        tf[off[j]:off[j + 1]] = np.frombuffer(b, dtype=np.uint32) if hasattr(b, "typecode") and b.itemsize == 4 else np.asarray(b, dtype=np.uint32)
    np.save(tmp / "post_off.npy", off); np.save(tmp / "post_ids.npy", ids); np.save(tmp / "post_tf.npy", tf)
    np.save(tmp / "len.npy", np.asarray(ix.len, dtype=np.uint32))
    chunks = ix.chunks; n = len(chunks); cols = {}
    for name in _chunk_fields():
        vals = [getattr(c, name, getattr(Chunk, name, None)) for c in chunks]
        if all(isinstance(v, bool) for v in vals):
            np.save(tmp / f"c_{name}.npy", np.array(vals, dtype=np.uint8)); cols[name] = "bool"
        elif all(isinstance(v, int) and not isinstance(v, bool) for v in vals):
            np.save(tmp / f"c_{name}.npy", np.array(vals, dtype=np.int64)); cols[name] = "int"
        else:
            vals = ["" if v is None else str(v) for v in vals]
            uniq = sorted(set(vals))
            if len(uniq) <= max(1, int(n * _STR_CAT_MAX)) and name != "text":
                code = {v: i for i, v in enumerate(uniq)}
                np.save(tmp / f"c_{name}.npy", np.array([code[v] for v in vals], dtype=np.int32))
                (tmp / f"c_{name}.json").write_text(json.dumps(uniq)); cols[name] = "cat"
            else:
                enc = [v.encode() for v in vals]; o = np.zeros(n + 1, dtype=np.int64)
                o[1:] = np.cumsum([len(e) for e in enc]) if enc else []
                with open(tmp / f"c_{name}.bin", "wb") as f:
                    for e in enc: f.write(e)
                np.save(tmp / f"c_{name}.off.npy", o); cols[name] = "blob"
    if blocked is None:
        # Default all-False. PackedIndex.search still calls content_policy.blocked_chunk on each hit
        # (bitmap is a pre-filter). Full bitmap: OPERATOR_KB_BLOCKED=1 or pass blocked= explicitly.
        import os as _os
        if _os.environ.get("OPERATOR_KB_BLOCKED", "0") == "1":
            from . import content_policy
            n = len(chunks); blocked = [False] * n
            for i, c in enumerate(chunks):
                blocked[i] = bool(content_policy.blocked_chunk(c))
                if i and i % 25000 == 0: print(f"  blocked bitmap {i}/{n}", flush=True)
        else:
            blocked = [False] * len(chunks)
            print(f"  blocked bitmap: deferred ({len(chunks)} False; runtime filter active)", flush=True)
    np.save(tmp / "blocked.npy", np.array(blocked, dtype=np.uint8))
    meta = dict(version=VERSION, sig=sig, N=ix.N, avg=ix.avg, k1=ix.k1, b=ix.b, built=getattr(ix, "built", time.time()), cols=cols,
                emb_key=emb_key, words=len(words), postings=int(off[-1]), written=time.time())
    (tmp / "meta.json").write_text(json.dumps(meta))
    try: os.replace(tmp, final)
    except OSError:   # another writer won the race: theirs is complete, drop ours
        shutil.rmtree(tmp, ignore_errors=True)
    return final

def write_stream(chunks, data_dir, sig, k1=1.4, b=0.75, log=None):
    """B-02: write the pack for `chunks` (any iterable, read ONCE) without ever holding them all. Same files and the same BM25 numbers
    as write(Index(list(chunks))) (tests/test_b02_index_memory.py compares them file by file), but the builder keeps only flat
    postings arrays, one code per short column value and the text going straight to disk: no Chunk list, no Counter per chunk. That
    Counter-per-chunk heap was what took the 2 GiB box down when a cold start built the 158k-chunk index. Returns (path, chunks, emb_key);
    emb_key is embeddings._key over the same chunks (id + text length), computed as they pass."""
    import hashlib
    from array import array
    from collections import Counter
    from .corpus import Chunk
    from . import index as _ix
    final = pack_dir(data_dir, sig)
    tmp = final.with_name(f"{final.name}.{os.getpid()}.tmp")
    shutil.rmtree(tmp, ignore_errors=True); tmp.mkdir(parents=True)
    names = _chunk_fields(); types = {f.name: f.type for f in fields(Chunk)}
    numeric = {n: ("bool" if types[n] is bool else "int") for n in names if types[n] in (bool, int)}
    strs = [n for n in names if n not in numeric and n != "text"]
    num = {n: array("q") for n in numeric}
    codes = {n: array("i") for n in strs}; table = {n: {} for n in strs}
    toff = array("q", [0]); tbin = open(tmp / "c_text.bin", "wb")
    post = {}; lens = array("I"); blocked = bytearray()
    want_blocked = os.environ.get("OPERATOR_KB_BLOCKED", "0") == "1"
    if want_blocked: from . import content_policy
    h = hashlib.sha1(); n = 0
    try:
        for c in chunks:
            t = Counter(_ix.tokens(c.title + " " + c.text)); lens.append(sum(t.values()))
            for w, f in t.items():
                p = post.get(w)
                if p is None: p = post[w] = (array("I"), array("I"))
                p[0].append(n); p[1].append(f)
            for name in numeric: num[name].append(int(getattr(c, name, getattr(Chunk, name, 0)) or 0))
            for name in strs:
                v = getattr(c, name, getattr(Chunk, name, None)); v = "" if v is None else str(v)
                tb = table[name]; code = tb.get(v)
                if code is None: code = tb[v] = len(tb)
                codes[name].append(code)
            e = ("" if c.text is None else str(c.text)).encode(); tbin.write(e); toff.append(toff[-1] + len(e))
            blocked.append(1 if want_blocked and content_policy.blocked_chunk(c) else 0)
            h.update(c.id.encode()); h.update(str(len(c.text)).encode())
            n += 1
            if log and n % 25000 == 0: log(f"  streamed {n} chunks, {len(post)} words")
    finally: tbin.close()
    if not want_blocked and log: log(f"  blocked bitmap: deferred ({n} False; runtime filter active)")
    words = sorted(post)
    width = max([len(w.encode()) for w in words] or [1])
    np.save(tmp / "vocab.npy", np.array([w.encode() for w in words], dtype=f"S{width}"))
    off = np.zeros(len(words) + 1, dtype=np.int64)
    for j, w in enumerate(words): off[j + 1] = off[j] + len(post[w][0])
    ids = np.empty(int(off[-1]), dtype=np.uint32); tf = np.empty(int(off[-1]), dtype=np.uint32)
    for j, w in enumerate(words):
        a, bb = post.pop(w)   # free each word's arrays as soon as they are copied
        ids[off[j]:off[j + 1]] = np.frombuffer(a, dtype=np.uint32); tf[off[j]:off[j + 1]] = np.frombuffer(bb, dtype=np.uint32)
    del post
    np.save(tmp / "post_off.npy", off); np.save(tmp / "post_ids.npy", ids); np.save(tmp / "post_tf.npy", tf)
    del ids, tf
    np.save(tmp / "len.npy", np.frombuffer(lens, dtype=np.uint32) if n else np.zeros(0, dtype=np.uint32))
    cols = {}
    for name in names:   # same column kinds as write(): an empty corpus has every column "bool" there (all() of nothing)
        if n == 0:
            np.save(tmp / f"c_{name}.npy", np.zeros(0, dtype=np.uint8)); cols[name] = "bool"
            if name == "text": (tmp / "c_text.bin").unlink(missing_ok=True)
        elif name in numeric:
            k = numeric[name]
            np.save(tmp / f"c_{name}.npy", np.frombuffer(num[name], dtype=np.int64).astype(np.uint8 if k == "bool" else np.int64)); cols[name] = k
        elif name == "text":
            np.save(tmp / "c_text.off.npy", np.frombuffer(toff, dtype=np.int64)); cols[name] = "blob"
        else:
            tb = table.pop(name); cd = np.frombuffer(codes.pop(name), dtype=np.int32)
            byid = [None] * len(tb)
            for v, i in tb.items(): byid[i] = v
            del tb
            if len(byid) <= max(1, int(n * _STR_CAT_MAX)):
                order = sorted(range(len(byid)), key=byid.__getitem__); rank = np.empty(len(byid), dtype=np.int32); rank[order] = np.arange(len(byid), dtype=np.int32)
                np.save(tmp / f"c_{name}.npy", rank[cd]); (tmp / f"c_{name}.json").write_text(json.dumps([byid[i] for i in order])); cols[name] = "cat"
            else:
                o = np.zeros(n + 1, dtype=np.int64)
                with open(tmp / f"c_{name}.bin", "wb") as f:
                    for j, i in enumerate(cd.tolist()):
                        e = byid[i].encode(); f.write(e); o[j + 1] = o[j] + len(e)
                np.save(tmp / f"c_{name}.off.npy", o); cols[name] = "blob"
            del byid, cd
    np.save(tmp / "blocked.npy", np.frombuffer(bytes(blocked), dtype=np.uint8))
    total = int(sum(lens)); key = h.hexdigest()[:12]
    meta = dict(version=VERSION, sig=sig, N=n, avg=total / max(1, n), k1=k1, b=b, built=time.time(), cols=cols,
                emb_key=key, words=len(words), postings=int(off[-1]), written=time.time())
    (tmp / "meta.json").write_text(json.dumps(meta))
    if (final / "meta.json").exists(): shutil.rmtree(tmp, ignore_errors=True); return final, n, key
    try: os.replace(tmp, final)
    except OSError: shutil.rmtree(tmp, ignore_errors=True)   # another writer won the race: theirs is complete, drop ours
    return final, n, key

def peak_rss_mb():
    """This process's peak resident memory in MB (Linux/macOS ru_maxrss; Windows peak working set), or None."""
    try:
        import resource, sys
        r = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return round(r / (1024 * 1024 if sys.platform == "darwin" else 1024), 1)
    except Exception: pass
    try:
        import ctypes
        from ctypes import wintypes
        class PMC(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD), ("PeakWorkingSetSize", ctypes.c_size_t),
                        ("WorkingSetSize", ctypes.c_size_t), ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        k32.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
        k32.K32GetProcessMemoryInfo.restype = wintypes.BOOL
        pmc = PMC(); pmc.cb = ctypes.sizeof(PMC)
        if not k32.K32GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb): return None
        return round(pmc.PeakWorkingSetSize / (1024 * 1024), 1) or None
    except Exception: return None

def rss_mb():
    """This process's current resident memory in MB (Linux /proc), or None elsewhere."""
    try:
        with open("/proc/self/statm") as f: return round(int(f.read().split()[1]) * os.sysconf("SC_PAGE_SIZE") / (1024 * 1024), 1)
    except Exception: return None

def newest_pack(data_dir):
    """The most recently written complete pack under data_dir (any signature), or None. B-02: a cold start whose signature has no
    pack yet serves this one while scripts/kb_pack.py builds the new one in its own process."""
    best = None
    for d in data_dir.glob("kbpack_*"):
        m = d / "meta.json"
        if d.name.endswith(".tmp") or not m.exists(): continue
        try: w = json.loads(m.read_text()).get("written") or m.stat().st_mtime
        except Exception: continue
        if best is None or w > best[0]: best = (w, d)
    return None if best is None else best[1]

class _Col:
    """One per-chunk column, read straight from the mmap."""
    def __init__(self, d, name, kind):
        self.kind = kind
        if kind == "cat": self.codes = np.load(d / f"c_{name}.npy", mmap_mode="r"); self.values = json.loads((d / f"c_{name}.json").read_text())
        elif kind == "blob": self.off = np.load(d / f"c_{name}.off.npy", mmap_mode="r"); self.blob = np.memmap(d / f"c_{name}.bin", dtype=np.uint8, mode="r") if (d / f"c_{name}.bin").stat().st_size else np.zeros(0, np.uint8)
        else: self.arr = np.load(d / f"c_{name}.npy", mmap_mode="r")
    def get(self, i):
        if self.kind == "cat": return self.values[int(self.codes[i])]
        if self.kind == "blob": return bytes(self.blob[int(self.off[i]):int(self.off[i + 1])]).decode()
        if self.kind == "bool": return bool(self.arr[i])
        return int(self.arr[i])

class LazyChunks:
    """Sequence of corpus.Chunk built on demand from the mmap (small LRU), so a worker never holds 150k Chunk objects."""
    def __init__(self, store, cache=4096):
        self._s = store; self._lru = OrderedDict(); self._cap = cache; self._lk = threading.Lock()
    def __len__(self): return self._s.N
    def _make(self, i):
        from .corpus import Chunk
        return Chunk(**{name: col.get(i) for name, col in self._s.cols.items()})
    def __getitem__(self, i):
        if isinstance(i, slice): return [self[j] for j in range(*i.indices(len(self)))]
        i = int(i)
        if i < 0: i += len(self)
        if not 0 <= i < len(self): raise IndexError(i)
        with self._lk:
            c = self._lru.get(i)
            if c is not None: self._lru.move_to_end(i); return c
        c = self._make(i)
        with self._lk:
            self._lru[i] = c
            if len(self._lru) > self._cap: self._lru.popitem(last=False)
        return c
    def __iter__(self):
        for i in range(len(self)): yield self._make(i)   # full scans do not churn the LRU
    def __bool__(self): return len(self) > 0

class PackedIndex:
    """Drop-in for index.Index on the owner corpus (same attributes used by callers: chunks, N, avg, k1, b, sig, built, idf, search)."""
    def __init__(self, d):
        self.dir = d; m = json.loads((d / "meta.json").read_text()); self.meta = m
        self.N, self.avg, self.k1, self.b, self.built = m["N"], m["avg"], m["k1"], m["b"], m["built"]
        self.emb_key = m.get("emb_key"); self.sig = m.get("sig"); self.tf = None
        L = lambda f: np.load(d / f, mmap_mode="r")
        self.vocab = L("vocab.npy"); self.off = L("post_off.npy"); self.pids = L("post_ids.npy"); self.ptf = L("post_tf.npy")
        self.len = L("len.npy"); self.blocked = L("blocked.npy")
        self.cols = {name: _Col(d, name, kind) for name, kind in m["cols"].items()}
        self.chunks = LazyChunks(self)
        self._w = None; self._wk = None
    # ---- vocabulary ----
    def _slot(self, w):
        b = w.encode()
        if len(b) > self.vocab.dtype.itemsize: return -1
        j = int(np.searchsorted(self.vocab, np.array(b, dtype=self.vocab.dtype)))
        return j if j < len(self.vocab) and self.vocab[j] == b else -1
    def df_of(self, w):
        j = self._slot(w); return 0 if j < 0 else int(self.off[j + 1] - self.off[j])
    @property
    def df(self): return _DF(self)
    def idf(self, w):
        n = self.df_of(w); return math.log(1 + (self.N - n + 0.5) / (n + 0.5))
    # ---- columns (fast scans without building Chunk objects) ----
    def column(self, name):
        col = self.cols[name]
        if col.kind == "cat": return [col.values[int(x)] for x in col.codes]
        return [col.get(i) for i in range(self.N)]
    def rows_where(self, name, value):
        col = self.cols[name]
        if col.kind == "cat":
            try: code = col.values.index(value)
            except ValueError: return np.zeros(0, dtype=np.int64)
            return np.nonzero(np.asarray(col.codes) == code)[0]
        return np.array([i for i in range(self.N) if col.get(i) == value], dtype=np.int64)
    def _weights(self):
        from . import index as _ix
        key = (tuple(sorted(_ix.PRIORITY.items())), tuple(sorted(_ix.CORPUS_WEIGHT.items())), _ix.SHORT_WEIGHT)
        if self._wk == key: return self._w
        corp = self.cols["corpus"]; kind = self.cols["kind"]
        wc = np.array([_ix.CORPUS_WEIGHT.get(v, 1.0) * _ix.PRIORITY.get(v, 1.0) for v in corp.values])[np.asarray(corp.codes)]
        sop = np.asarray(kind.codes) == (kind.values.index("sop") if "sop" in kind.values else -1)
        notk = np.asarray(corp.codes) != (corp.values.index("kajabi") if "kajabi" in corp.values else -1)
        w = wc * np.where(sop & notk, 1.15, 1.0)
        if "short" in self.cols: w = w * np.where(np.asarray(self.cols["short"].arr) > 0, _ix.SHORT_WEIGHT, 1.0)
        q = self.cols["quality"]; garb = q.values.index("garbled") if "garbled" in q.values else -1
        w = w * np.where(np.asarray(q.codes) == garb, 0.6, 1.0)
        self._w, self._wk = w, key; return w
    def search(self, query, k=8, kinds=None, doc_ids=None, min_quality=None):
        from . import index as _ix, content_policy
        q = set(_ix.tokens(query, expand=True)); uq = max(1, len(q))
        acc = None; cnt = None
        for w in q:
            j = self._slot(w)
            if j < 0: continue
            a, b = int(self.off[j]), int(self.off[j + 1])
            if a == b: continue
            if acc is None: acc = np.zeros(self.N); cnt = np.zeros(self.N, dtype=np.int32)
            ids = np.asarray(self.pids[a:b]); f = np.asarray(self.ptf[a:b], dtype=np.float64)
            idf = math.log(1 + (self.N - (b - a) + 0.5) / ((b - a) + 0.5))
            acc[ids] += idf * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * np.asarray(self.len)[ids] / self.avg))
            cnt[ids] += 1
        if acc is None: return []
        cand = np.nonzero(cnt)[0]
        if kinds:
            kc = self.cols["kind"]; ok = [i for i, v in enumerate(kc.values) if v in kinds]
            cand = cand[np.isin(np.asarray(kc.codes)[cand], ok)]
        if doc_ids:
            dc = self.cols["doc_id"]
            if dc.kind == "cat":
                ok = [i for i, v in enumerate(dc.values) if v in doc_ids]; cand = cand[np.isin(np.asarray(dc.codes)[cand], ok)]
            else: cand = np.array([i for i in cand if dc.get(int(i)) in doc_ids], dtype=np.int64)
        if not len(cand): return []
        sc = acc[cand] * self._weights()[cand]
        order = cand[np.argsort(-sc, kind="stable")]; scd = dict(zip(cand.tolist(), sc.tolist()))
        dcol = self.cols["doc_id"]; out, per = [], defaultdict(int)
        for i in order.tolist():
            d = dcol.get(i)
            if per[d] >= 3: continue
            if self.blocked[i]: continue
            c = self.chunks[i]
            if content_policy.blocked_chunk(c): continue   # bitmap is the fast pre-filter; this catches a rule added after the pack
            per[d] += 1; out.append(dict(score=round(scd[i], 3), coverage=round(int(cnt[i]) / uq, 2), chunk=c))
            if len(out) >= k: break
        return out

class _DF:
    """Read-only mapping view (word -> document frequency) for callers that used Index.df."""
    def __init__(self, p): self.p = p
    def get(self, w, d=0): n = self.p.df_of(w); return n if n else d
    def __getitem__(self, w):
        n = self.p.df_of(w)
        if not n: raise KeyError(w)
        return n
    def __contains__(self, w): return self.p.df_of(w) > 0
    def __len__(self): return len(self.p.vocab)

_OPEN = {}
_OLK = threading.Lock()
def open_pack(data_dir, sig):
    d = pack_dir(data_dir, sig)
    with _OLK:
        p = _OPEN.get(str(d))
        if p is None and (d / "meta.json").exists():
            p = PackedIndex(d); _OPEN.clear(); _OPEN[str(d)] = p   # one live pack per process; an old one is dropped (its mmap freed)
        return p

def build_lock(data_dir):
    """Exclusive, non-blocking: True if this process may build packs/embeddings now."""
    d = data_dir / "run"; d.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(d / "kbpack.lock"), os.O_RDWR | os.O_CREAT, 0o600)
    try: fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB); return fd
    except OSError: os.close(fd); return None

def trim():
    """Hand freed heap back to the OS (glibc keeps it otherwise; that is what pinned the 4 Nov leader at 8.5 GB)."""
    try:
        import ctypes; ctypes.CDLL("libc.so.6").malloc_trim(0)
    except Exception: pass

_REQ = {"at": 0.0}
def request_build(data_dir, why="new KB signature"):
    """Ask ONE separate, low-priority process to build the pack + embeddings for the current signature. At most once per 5 min per
    worker; the builder itself takes kbpack.lock, so N workers asking at once still give one build. Never blocks the request."""
    if os.environ.get("OPERATOR_KB_BUILDER", "spawn") == "off": return False
    now = time.time()
    if now - _REQ["at"] < 300: return False
    _REQ["at"] = now
    import subprocess, sys
    from . import config
    root = config.ROOT; log = data_dir / "logs"; log.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, MALLOC_ARENA_MAX="2", PYTHONPATH=str(root), OPERATOR_KB_BUILDER="off")
    try:
        from . import shutdown as _sd
        if _sd.requested(): return False   # the app is going down: nothing new is started
        with open(log / "kb_pack.log", "ab") as out:
            p = subprocess.Popen(["nice", "-n", "10", sys.executable, str(root / "scripts" / "kb_pack.py"), "--why", why], cwd=str(root), env=env,
                                 stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True, close_fds=True)
        with _CH_LK: _CHILDREN[:] = [c for c in _CHILDREN if c.poll() is None] + [p]
        return True
    except Exception as e:
        print("kb_pack spawn failed:", type(e).__name__, e); return False

# Audit of 596beae5, item 16: the builder is started in its own session (so a terminal's Ctrl-C or the worker's process group does not
# take it), which also meant nothing ended it: after the server stopped, `scripts/kb_pack.py --why "embeddings missing"` kept running,
# reparented to init. Every builder this process starts is tracked and ended when the app stops (the shutdown signal's hook, the same
# one the timer loops use) and at interpreter exit. Ending it is safe: packs and embeddings are written to a temp name and renamed, and
# kbpack.lock is a flock the kernel releases, so the next start simply asks for the build again.
_CHILDREN, _CH_LK = [], threading.Lock()
def children():
    """The builders this process started that are still running."""
    with _CH_LK:
        _CHILDREN[:] = [c for c in _CHILDREN if c.poll() is None]
        return list(_CHILDREN)

def _end(p, sig_name):
    import signal
    try:
        if os.name == "posix": os.killpg(p.pid, getattr(signal, sig_name))   # its own session = its own group: `nice` and python together
        elif sig_name == "SIGKILL": p.kill()
        else: p.terminate()
    except (ProcessLookupError, PermissionError, OSError): pass

def stop_children(grace_s=5.0):
    """Terminate every running builder; one that has not gone after `grace_s` is killed. Returns how many were asked to stop."""
    kids = children()
    for p in kids: _end(p, "SIGTERM")
    end = time.time() + max(0.0, float(grace_s))
    for p in kids:
        try: p.wait(timeout=max(0.05, end - time.time()))
        except Exception:
            _end(p, "SIGKILL")
            try: p.wait(timeout=5)
            except Exception: pass
    children()
    return len(kids)

def _register_stop():
    import atexit
    from . import shutdown as _sd
    _sd.on_stop(stop_children); atexit.register(stop_children)
    return True
AT_EXIT_REGISTERED = _register_stop()

def status(data_dir):
    """For /ready and the owner command centre: is the live signature packed and embedded?"""
    from . import index, embeddings
    sig = index.signature(); d = pack_dir(data_dir, sig); out = {"sig": sig, "packed": (d / "meta.json").exists()}
    if out["packed"]:
        m = json.loads((d / "meta.json").read_text()); k = m.get("emb_key")
        out.update(chunks=m["N"], emb_key=k, embedded=bool(k) and (embeddings.EMB_DIR / f"emb_{k}.npy").exists(),
                   bytes=sum(f.stat().st_size for f in d.iterdir()))
    return out
