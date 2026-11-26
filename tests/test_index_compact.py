"""fix5p: the BM25 index keeps postings as flat arrays (no Counter per chunk). Same scores as the reference maths; legacy pickles
are compacted once into index_<sig>.ix1.npz (P0-08: no pickle on disk) and the legacy file is kept as <name>.bak for a rollback."""
import math, pickle
from collections import Counter
from operator_ai import index
from operator_ai.corpus import Chunk

TEXTS = ["Fix no shows with a reminder sequence before every sales call", "Webinar funnel: opt in page, reminder emails, replay",
         "Facebook ad hooks that stop the scroll", "Handle the price objection on a sales call", "Email follow up after the webinar replay",
         "Reminder texts cut no shows in half on booked calls"]
def _chunks():
    return [Chunk(id=f"c{i}", doc_id=f"d{i % 4}", kind="lesson", title=f"Lesson {i}", path="x", line_start=1, line_end=2, text=t, quality="ok")
            for i, t in enumerate(TEXTS)]

def _ref(chunks, query, k1=1.4, b=0.75):
    tf = [Counter(index.tokens(c.title + " " + c.text)) for c in chunks]; ln = [sum(t.values()) for t in tf]
    df = Counter(); [df.update(t.keys()) for t in tf]; N = len(chunks); avg = sum(ln) / N; sc = Counter()
    for w in set(index.tokens(query, expand=True)):
        idf = math.log(1 + (N - df.get(w, 0) + 0.5) / (df.get(w, 0) + 0.5))
        for i, t in enumerate(tf):
            if w in t: f = t[w]; sc[i] += idf * f * (k1 + 1) / (f + k1 * (1 - b + b * ln[i] / avg))
    return sc

def test_compact_scores_match_reference():
    ch = _chunks(); ix = index.Index(ch)
    assert ix.tf is None and all(len(a) == len(f) for a, f in ix.post.values())
    for q in ("no shows reminder", "webinar replay email", "price objection", "zzqx"):
        ref = _ref(ch, q); got = ix.search(q, k=10)
        for r in got:
            i = ch.index(r["chunk"]); assert abs(r["score"] - round(ref[i] * index.source_weight(r["chunk"]), 3)) < 1e-3
        assert {ch.index(r["chunk"]) for r in got} <= set(ref)
        if q == "zzqx": assert got == []

def test_legacy_pickle_compacted_beside_original(tmp_path, monkeypatch):
    ix = index.Index(_chunks()); want = [(r["chunk"].id, r["score"]) for r in ix.search("no shows reminder")]
    legacy = index.Index.__new__(index.Index); legacy.__dict__.update(ix.__dict__)
    # rebuild the pre-fix5p shape: a Counter per chunk and plain id lists
    legacy.tf = [Counter(index.tokens(c.title + " " + c.text)) for c in legacy.chunks]
    legacy.post = {w: list(a) for w, (a, _f) in ix.post.items()}; legacy.len = list(ix.len)
    monkeypatch.setattr(index.config, "DATA_DIR", tmp_path); monkeypatch.setattr(index, "signature", lambda: "t1")
    monkeypatch.setattr(index, "_INDEX", None)
    p = tmp_path / "index_t1.pkl"; pickle.dump(legacy, open(p, "wb")); before = p.read_bytes()
    got = index._owner_index()
    assert got.tf is None and [(r["chunk"].id, r["score"]) for r in got.search("no shows reminder")] == want
    # P0-08: the compact form is now index_<sig>.ix1.npz (no pickle); the legacy bytes are kept unchanged as <name>.bak
    assert (tmp_path / "index_t1.pkl.bak").read_bytes() == before and not p.exists()
    c1 = tmp_path / "index_t1.ix1.npz"; assert c1.exists() and not (tmp_path / "index_t1.c1.pkl").exists()
    assert index.load_file(c1).tf is None
    monkeypatch.setattr(index, "_INDEX", None)
    assert [(r["chunk"].id, r["score"]) for r in index._owner_index().search("no shows reminder")] == want
    assert not list(tmp_path.glob("*.tmp"))
