"""scale1: shared mmap KB pack is search-identical to the heap Index; app workers never re-embed a big corpus."""
from pathlib import Path
import numpy as np
import pytest

from operator_ai.corpus import Chunk
from operator_ai.index import Index
from operator_ai import kbstore, embeddings


def _chunk(i, text, kind="sop", corpus="mbang", doc="d1", short=False):
    return Chunk(
        id=f"c{i}", doc_id=doc, kind=kind, title=f"Title {i}", path=f"/p/{doc}",
        line_start=i, line_end=i + 1, text=text, quality="ok", corpus=corpus,
        source="test", author="tester", url="", licence_status="owner",
        method_label="Programme method", method_internal="Programme",
        provenance="test", short=short,
    )


CORPUS = [
    _chunk(0, "facebook ads media buying scaling budget and creative testing"),
    _chunk(1, "webinar funnel application page booking confirmation show rate"),
    _chunk(2, "copywriting headlines hooks offers and landing page structure", doc="d2"),
    _chunk(3, "facebook ads creative fatigue and audience testing", doc="d2"),
    _chunk(4, "accountability coaching check in and follow up cadence", kind="transcript", corpus="kajabi", doc="d3"),
    _chunk(5, "short tip", short=True, doc="d4"),
]


@pytest.fixture()
def pack_dir(tmp_path):
    ix = Index(list(CORPUS)); ix.sig = "t1"
    kbstore.write(ix, tmp_path, "t1", emb_key="ek1")
    return tmp_path, ix


def test_pack_search_matches_heap(pack_dir):
    td, ix = pack_dir
    pk = kbstore.PackedIndex(kbstore.pack_dir(td, "t1"))
    assert pk.N == ix.N and abs(pk.avg - ix.avg) < 1e-9
    for q in ["facebook ads creative", "webinar funnel booking", "accountability coaching", "short tip"]:
        a = [(r["chunk"].id, round(r["score"], 3), r["coverage"]) for r in ix.search(q, k=5)]
        b = [(r["chunk"].id, round(r["score"], 3), r["coverage"]) for r in pk.search(q, k=5)]
        assert a == b, (q, a, b)


def test_pack_kinds_and_doc_filter(pack_dir):
    td, ix = pack_dir
    pk = kbstore.PackedIndex(kbstore.pack_dir(td, "t1"))
    a = [r["chunk"].id for r in ix.search("facebook ads", k=5, kinds={"sop"})]
    b = [r["chunk"].id for r in pk.search("facebook ads", k=5, kinds={"sop"})]
    assert a == b and a
    a = [r["chunk"].id for r in ix.search("facebook", k=5, doc_ids={"d2"})]
    b = [r["chunk"].id for r in pk.search("facebook", k=5, doc_ids={"d2"})]
    assert a == b == ["c3"]


def test_lazy_chunks_and_columns(pack_dir):
    td, _ = pack_dir
    pk = kbstore.open_pack(td, "t1")
    assert pk.chunks[0].id == "c0"
    assert "facebook" in pk.chunks[0].text
    assert pk.column("kind") == [c.kind for c in CORPUS]
    assert list(pk.rows_where("doc_id", "d2")) == [2, 3]
    ix = Index(list(CORPUS))
    assert pk.df_of("facebook") == ix.df.get("facebook", 0)
    assert "facebook" in pk.df and pk.df.get("missing", 0) == 0


def test_write_is_atomic_and_idempotent(tmp_path):
    ix = Index(list(CORPUS)); ix.sig = "t2"
    d1 = kbstore.write(ix, tmp_path, "t2", emb_key="e")
    d2 = kbstore.write(ix, tmp_path, "t2", emb_key="e")
    assert d1 == d2 and (d1 / "meta.json").exists()
    assert not list(tmp_path.glob("kbpack_t2.*.tmp"))


def test_request_build_throttled(tmp_path, monkeypatch):
    calls = []
    import subprocess as sp
    monkeypatch.setattr(sp, "Popen", lambda *a, **k: calls.append(a) or type("P", (), {"pid": 1})())
    monkeypatch.setenv("OPERATOR_KB_BUILDER", "spawn")
    from operator_ai import config
    monkeypatch.setattr(config, "ROOT", Path(__file__).resolve().parents[1])
    kbstore._REQ["at"] = 0.0
    assert kbstore.request_build(tmp_path, "test") is True
    assert kbstore.request_build(tmp_path, "again") is False
    assert calls and "kb_pack.py" in str(calls[0])


def test_embeddings_skip_inline_on_big_corpus(tmp_path, monkeypatch):
    monkeypatch.setenv("OPERATOR_KB_INLINE_MAX", "2")
    embeddings.EMB_DIR = tmp_path
    embeddings._mat = embeddings._ids = embeddings._for = None
    import threading
    me, asked = threading.get_ident(), []
    # only this thread's call counts: in a full shard other threads of the shared app process (boot warm-up, /ready) may read the
    # monkeypatched index too, and now that reads no longer queue behind the build lock they reach request_build during this test
    monkeypatch.setattr(kbstore, "request_build", lambda *a, **k: (threading.get_ident() == me and asked.append(1)) or True)

    class FakeIx:
        chunks = CORPUS
        emb_key = None

    monkeypatch.setattr("operator_ai.index.get_index", lambda: FakeIx())
    monkeypatch.setattr("operator_ai.tenancy.is_client", lambda: False)
    from operator_ai import config
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    mat, ids = embeddings.vectors(build=True)
    assert mat is None and ids is None and asked == [1]


def test_save_atomic(tmp_path):
    p = tmp_path / "emb_x.npy"
    m = np.zeros((3, 4), dtype=np.float32); m[1] = 1
    embeddings.save_atomic(p, m)
    assert p.exists() and not list(tmp_path.glob("*.tmp.npy"))
    assert float(np.load(p)[1, 0]) == 1.0


def test_tenant_index_bounded(monkeypatch):
    from operator_ai import index as ixmod
    ixmod._TENANT_IX.clear()
    monkeypatch.setattr(ixmod, "TENANT_IX_MAX", 3)
    monkeypatch.setattr("operator_ai.corpus.tenant_documents", lambda tid: [])
    monkeypatch.setattr("operator_ai.corpus.chunk_document", lambda d: [])
    for i in range(5):
        ixmod._tenant_index(f"t{i}")
    assert len(ixmod._TENANT_IX) == 3


def test_web_role_skips_leader(monkeypatch):
    from operator_ai import leader
    monkeypatch.setenv("OPERATOR_ROLE", "web")
    leader._state.update(fd=None, started=False, role="follower")
    assert leader.process_role() == "web"
    assert leader.try_acquire() is False
