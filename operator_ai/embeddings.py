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
            _model = TextEmbedding(MODEL, cache_dir=str(EMB_DIR / "models"))
    return _model

def _key(chunks):
    h = hashlib.sha1(); [h.update(c.id.encode()) or h.update(str(len(c.text)).encode()) for c in chunks]
    return h.hexdigest()[:12]

def vectors(build=True):
    global _mat, _ids
    if _mat is not None: return _mat, _ids
    chunks = index.get_index().chunks
    p = EMB_DIR / f"emb_{_key(chunks)}.npy"
    if p.exists():
        _mat = np.load(p); _ids = [c.id for c in chunks]; return _mat, _ids
    if not build: return None, None
    texts = [f"{c.title}. {c.text}"[:1500] for c in chunks]
    m = np.array(list(model().embed(texts, batch_size=64)), dtype=np.float32)
    m /= np.linalg.norm(m, axis=1, keepdims=True) + 1e-9
    np.save(p, m); _mat = m; _ids = [c.id for c in chunks]
    return _mat, _ids

def ready(): return vectors(build=False)[0] is not None

def search(query, k=24, doc_filter=None):
    mat, ids = vectors(build=False)
    if mat is None: return []
    q = np.array(list(model().embed([QPREFIX + query]))[0], dtype=np.float32); q /= np.linalg.norm(q) + 1e-9
    sims = mat @ q
    order = np.argsort(-sims)
    chunks = index.get_index().chunks; out = []
    for i in order[: k * 4]:
        c = chunks[i]
        if doc_filter and c.doc_id not in doc_filter: continue
        out.append({"score": float(sims[i]), "coverage": 1.0, "chunk": c})
        if len(out) >= k: break
    return out
