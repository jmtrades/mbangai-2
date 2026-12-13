"""Local dense embeddings (CPU, fastembed + BAAI/bge-small-en-v1.5, 384-d). Cached to data/emb_<hash>.npy.
No external embedding API is used (xAI exposes none to this key)."""
import hashlib, threading
import numpy as np
from . import config, index

MODEL = "BAAI/bge-small-en-v1.5"
import os
EMB_DIR = __import__("pathlib").Path(os.environ.get("OPERATOR_EMB_DIR", config.ROOT / "data"))  # shared model + vector cache (read-only for tests)
QPREFIX = "Represent this sentence for searching relevant passages: "
_lock = threading.Lock()
_model = None; _mat = None; _ids = None

def model_cache_dir():
    """Where the search model lives. OPERATOR_EMB_MODEL_DIR, else $HF_HOME/fastembed when HF_HOME is set (Render: HF_HOME=/data/.cache on
    the persistent disk, so a reboot never re-downloads it), else <OPERATOR_EMB_DIR>/models."""
    p = os.environ.get("OPERATOR_EMB_MODEL_DIR", "").strip() or (os.path.join(os.environ["HF_HOME"], "fastembed") if os.environ.get("HF_HOME", "").strip() else "")
    return __import__("pathlib").Path(p) if p else EMB_DIR / "models"

def model():
    global _model
    with _lock:
        if _model is None:
            import socket
            if getattr(socket, "_opai_net_guard", False):
                os.environ["HF_HUB_OFFLINE"] = "1"   # the model on disk is used; the offline suite must not dial huggingface.co
            from fastembed import TextEmbedding
            # throttled (21 Oct 14:49: OOM with the transcription pipeline): 2 threads, small batches by default
            _model = TextEmbedding(MODEL, cache_dir=str(model_cache_dir()), threads=int(os.environ.get("OPERATOR_EMB_THREADS", "2")))
    return _model

def _key(chunks):
    h = hashlib.sha1(); [h.update(c.id.encode()) or h.update(str(len(c.text)).encode()) for c in chunks]
    return h.hexdigest()[:12]

REUSE = {}    # {(chunk_id, len(text)): vector}, filled by scripts/kb_build.py / kb_pack.py from the previous snapshot
_for = None   # the Index object the cached matrix belongs to (the KB snapshot can be promoted while the app runs)
_vlk = threading.Lock()
INLINE_MAX = lambda: int(os.environ.get("OPERATOR_KB_INLINE_MAX", "20000"))

class _Ids:
    """Chunk ids by row, read from the index on demand (scale1: no 150k-string list per worker)."""
    def __init__(self, ix): self._ix = ix
    def __len__(self): return len(self._ix.chunks)
    def __getitem__(self, i): return self._ix.chunks[i].id
    def __iter__(self): return (self._ix.chunks[i].id for i in range(len(self)))

def save_atomic(p, m):
    """np.save to a temp name, then rename: a worker can never mmap a half-written matrix."""
    tmp = p.with_name(f"{p.stem}.{os.getpid()}.tmp.npy"); np.save(tmp, m); os.replace(tmp, p)

def vectors(build=True):
    """The shared embedding matrix for the owner index: a read-only mmap of data/emb_<key>.npy (one copy in the page cache for every
    worker). scale1: an app worker never embeds a big corpus itself; if the file is missing it asks scripts/kb_pack.py (one separate
    process) to build it and answers BM25-only meanwhile. Only corpora <= OPERATOR_KB_INLINE_MAX chunks (tests, sandboxes) embed inline."""
    global _mat, _ids, _for
    from . import tenancy
    if tenancy.is_client(): return None, None   # client tenants: lexical search over their own material only (no shared matrix)
    ix = index.get_index()
    if _mat is not None and _for is ix: return _mat, _ids
    # 15 Nov fix lane: a read (build=False: search/ready) never waits behind a build. The boot warm-up holds _vlk while it loads the model
    # and embeds; every coach answer used to block on it (40 s+ offline, "run did not finish"). Busy -> BM25-only for now, as documented.
    if not build and not _vlk.acquire(blocking=False): return None, None
    if build: _vlk.acquire()
    try:
        return _vectors_locked(ix, build)
    finally:
        _vlk.release()

def _vectors_locked(ix, build):
    global _mat, _ids, _for
    if True:
        if _mat is not None and _for is ix: return _mat, _ids
        chunks = ix.chunks
        key = getattr(ix, "emb_key", None) or _key(chunks)
        p = EMB_DIR / f"emb_{key}.npy"
        if p.exists():
            m = np.load(p, mmap_mode="r")   # fix5p: read-only mmap, page cache shared by all workers
            if m.shape[0] == len(chunks): _mat, _ids, _for = m, _Ids(ix), ix; return _mat, _ids
        _mat = _ids = None; _for = None
        if not build: return None, None
        if len(chunks) > INLINE_MAX():
            from . import kbstore, config as _cfg
            kbstore.request_build(_cfg.DATA_DIR, "embeddings missing"); return None, None
        # small corpus: reuse already-computed vectors for unchanged chunks (same id, same text length); embed only the new ones
        m = np.zeros((len(chunks), 384), dtype=np.float32); todo = []
        for i, c in enumerate(chunks):
            v = REUSE.get((c.id, len(c.text)))
            if v is not None: m[i] = v
            else: todo.append(i)
        if todo:
            texts = [f"{chunks[i].title}. {chunks[i].text}"[:1500] for i in todo]
            new = np.array(list(model().embed(texts, batch_size=int(os.environ.get("OPERATOR_EMB_BATCH", "16")))), dtype=np.float32)
            new /= np.linalg.norm(new, axis=1, keepdims=True) + 1e-9
            m[todo] = new
        save_atomic(p, m); _mat = m; _ids = _Ids(ix); _for = ix
        return _mat, _ids

def ready(): return vectors(build=False)[0] is not None

from . import content_policy
def search(query, k=24, doc_filter=None):
    from . import tenancy
    if tenancy.is_client(): return []
    mat, ids = vectors(build=False)
    if mat is None: return []
    q = np.array(list(model().embed([QPREFIX + query]))[0], dtype=np.float32); q /= np.linalg.norm(q) + 1e-9
    sims = mat @ q
    order = np.argsort(-sims)
    chunks = index.get_index().chunks; out = []
    for i in order[: k * 4]:
        c = chunks[i]
        if doc_filter and c.doc_id not in doc_filter: continue
        if content_policy.blocked_chunk(c): continue
        out.append({"score": float(sims[i]), "coverage": 1.0, "chunk": c})
        if len(out) >= k: break
    return out
