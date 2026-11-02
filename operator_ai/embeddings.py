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

def model():
    global _model
    with _lock:
        if _model is None:
            from fastembed import TextEmbedding
            # throttled (21 Oct 14:49: OOM with the transcription pipeline): 2 threads, small batches by default
            _model = TextEmbedding(MODEL, cache_dir=str(EMB_DIR / "models"), threads=int(os.environ.get("OPERATOR_EMB_THREADS", "2")))
    return _model

def _key(chunks):
    h = hashlib.sha1(); [h.update(c.id.encode()) or h.update(str(len(c.text)).encode()) for c in chunks]
    return h.hexdigest()[:12]

REUSE = {}    # {(chunk_id, len(text)): vector}, filled by scripts/kb_build.py from the previous snapshot
_for = None   # the Index object the cached matrix belongs to (the KB snapshot can be promoted while the app runs)
def vectors(build=True):
    global _mat, _ids, _for
    from . import tenancy
    if tenancy.is_client(): return None, None   # client tenants: lexical search over their own material only (no shared matrix)
    ix = index.get_index()
    if _mat is not None and _for is ix: return _mat, _ids
    _mat = _ids = None; _for = ix
    chunks = ix.chunks
    p = EMB_DIR / f"emb_{_key(chunks)}.npy"
    if p.exists():
        _mat = np.load(p, mmap_mode="r"); _ids = [c.id for c in chunks]; return _mat, _ids   # fix5p: read-only mmap, page cache shared by all workers
    if not build: _for = None; return None, None
    # reuse already-computed vectors for unchanged chunks (same id, same text length); embed only the new ones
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
    np.save(p, m); _mat = m; _ids = [c.id for c in chunks]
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
