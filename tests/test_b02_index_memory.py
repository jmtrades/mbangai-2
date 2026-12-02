"""B-02 (MASTER_LAUNCH_PROMPT_20261202): the search index must never be built inside a web process on the 2 GiB box.

d98b4924 rebuilt the 158k-chunk BM25 index in-process at boot (Index(): a Counter per chunk), the site was 502 for ~6 minutes and the
process was OOM-killed. These tests hold the fix:
  - kbstore.write_stream builds the SAME pack as kbstore.write(Index(...)) while streaming (no Chunk list, no Counter per chunk), and its
    peak memory is a small fraction of the old path's;
  - a cold process with a big corpus and no pack for its signature serves the newest existing pack (or an empty "warming up" index),
    asks scripts/kb_pack.py to build, and never builds here;
  - scripts/kb_pack.py streams;
  - Render opens the port before the index load (index_in_background), /ready says "warming up", chat says it in plain words;
  - the boot line names the index, its size and memory.
"""
import json, random, sys, tracemalloc
from pathlib import Path

import numpy as np
import pytest

from operator_ai.corpus import Chunk
from operator_ai.index import Index
from operator_ai import config, corpus, embeddings, index, kbstore

ROOT = Path(__file__).resolve().parents[1]
WORDS = [f"w{i}" for i in range(4000)] + "facebook ads webinar funnel offer show rate closer setter booking creative hook".split()


def _chunks(n, seed=7):
    """A synthetic corpus generated lazily: ~150 words per chunk, Zipf-ish vocabulary, a few documents per corpus."""
    rnd = random.Random(seed)
    corpora = ["kajabi", "course", "sops", "ads_library", "ref_scale"]
    for i in range(n):
        doc = f"doc{i // 18}"
        words = [WORDS[min(len(WORDS) - 1, int(rnd.paretovariate(1.1)) * 3 + rnd.randrange(3))] for _ in range(150)]
        yield Chunk(id=f"{doc}#{i % 18 + 1}", doc_id=doc, kind="sop" if i % 7 == 0 else "transcript", title=f"Lesson {i // 18}",
                    path=f"/ks/{doc}.txt", line_start=i % 18 * 10 + 1, line_end=i % 18 * 10 + 9, text=" ".join(words),
                    quality="garbled" if i % 41 == 0 else "ok", corpus=corpora[(i // 18) % len(corpora)], source="test", author="tester",
                    url="" if i % 3 else f"https://example.invalid/{doc}", licence_status="owner", method_label="Programme method",
                    method_internal="Programme", provenance="test", short=(i % 13 == 0))


def _files(d):
    out = {}
    for p in sorted(d.iterdir()):
        if p.name == "meta.json":
            m = json.loads(p.read_text()); m.pop("built"); m.pop("written"); out[p.name] = m
        elif p.suffix == ".npy": out[p.name] = np.load(p).tolist()
        elif p.suffix == ".json": out[p.name] = json.loads(p.read_text())
        else: out[p.name] = p.read_bytes()
    return out


@pytest.mark.parametrize("n", [0, 1, 300])
def test_b02_stream_pack_is_the_same_pack_file_by_file(tmp_path, n):
    rows = list(_chunks(n))
    ix = Index(list(rows)); key = embeddings._key(rows)
    kbstore.write(ix, tmp_path / "a", "s1", emb_key=key)
    path, count, skey = kbstore.write_stream(iter(rows), tmp_path / "b", "s1")
    assert count == n and skey == key and path == kbstore.pack_dir(tmp_path / "b", "s1")
    a, b = _files(kbstore.pack_dir(tmp_path / "a", "s1")), _files(path)
    assert sorted(a) == sorted(b)
    for name in a: assert a[name] == b[name], name
    if n:
        pa, pb = kbstore.PackedIndex(kbstore.pack_dir(tmp_path / "a", "s1")), kbstore.PackedIndex(path)
        for q in ["facebook ads creative", "webinar funnel booking", "show rate closer", "w12 w40"]:
            assert [(r["chunk"].id, r["score"]) for r in pa.search(q)] == [(r["chunk"].id, r["score"]) for r in pb.search(q)], q
            # the heap Index breaks score ties in a different order than any pack (true before B-02 too): compare the scores
            assert [r["score"] for r in pb.search(q)] == [r["score"] for r in ix.search(q)], q


def _peak(fn):
    tracemalloc.start(); tracemalloc.reset_peak()
    try: fn(); return tracemalloc.get_traced_memory()[1]
    finally: tracemalloc.stop()


def test_b02_stream_build_peak_memory_is_a_fraction_of_the_old_build(tmp_path):
    """The old builder (Index over a list of every Chunk + kbstore.write) against write_stream over a generator, same 6,000 chunks.
    Measured here: the stream holds only flat postings and short-column codes. Extrapolated per chunk to the live 158,389 chunks the
    streamed peak must stay well under the 1.2 GB build target (B-02 b)."""
    N = 6000
    old = _peak(lambda: kbstore.write(Index(list(_chunks(N))), tmp_path / "old", "s1", emb_key="k"))
    new = _peak(lambda: kbstore.write_stream(_chunks(N), tmp_path / "new", "s1"))
    assert new < old * 0.5, f"streamed build peak {new/1e6:.1f} MB is not well under the old build's {old/1e6:.1f} MB"
    per_chunk = new / N
    assert per_chunk * 158_389 < 600e6, f"streamed build would peak at ~{per_chunk * 158_389 / 1e6:.0f} MB of Python heap on the live corpus"


@pytest.fixture()
def cold(tmp_path, monkeypatch):
    """A cold owner index in a tmp data dir, a 'big' corpus (more documents than OPERATOR_KB_INLINE_MAX_DOCS), and every in-process
    build path booby-trapped."""
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(index, "_INDEX", None)
    monkeypatch.setattr(index, "signature", lambda: "newsig000001")
    monkeypatch.setenv("OPERATOR_KB_INLINE_MAX_DOCS", "3")
    monkeypatch.delenv("OPERATOR_KB_PACK_PATH", raising=False); monkeypatch.delenv("OPERATOR_KB_PACK", raising=False)
    monkeypatch.setattr(corpus, "list_documents", lambda *a, **k: [{"doc_id": f"d{i}"} for i in range(10)])
    asked = []
    monkeypatch.setattr(kbstore, "request_build", lambda *a, **k: asked.append(k.get("why") or (a[1] if len(a) > 1 else "")) or True)
    def boom(*a, **k): raise AssertionError("the index was built inside the web process")
    monkeypatch.setattr(index, "_owner_index_heap", boom); monkeypatch.setattr(index, "Index", boom)
    kbstore._OPEN.clear()
    yield tmp_path, asked
    kbstore._OPEN.clear()


def test_b02_cold_start_serves_the_previous_pack_and_builds_out_of_process(cold):
    data, asked = cold
    kbstore.write_stream(_chunks(40), data, "oldsig000001")
    ix = index._owner_index()
    assert isinstance(ix, kbstore.PackedIndex) and ix.sig == "oldsig000001" and ix.N == 40
    assert asked and "cold start" in asked[0]
    assert index.state()["kind"] == "previous_pack" and index.state()["sig"] == "newsig000001"
    assert ix.search("w3 w6"), "members still get answers from the previous pack"
    assert index._owner_index() is ix                                  # still building: the same pack keeps answering
    kbstore.write_stream(_chunks(50), data, "newsig000001")          # scripts/kb_pack.py finished
    new = index._owner_index()
    assert isinstance(new, kbstore.PackedIndex) and new.sig == "newsig000001" and new.N == 50 and index.state()["kind"] == "pack"


def test_b02_cold_start_with_no_pack_at_all_is_warming_up_never_a_build(cold):
    data, asked = cold
    ix = index._owner_index()
    assert isinstance(ix, index.WarmingIndex) and ix.N == 0 and ix.search("anything") == [] and index.warming() is True
    assert asked and index.state()["kind"] == "warming"
    assert embeddings.vectors(build=True) == (None, None)            # nothing embedded inline while warming
    kbstore.write_stream(_chunks(20), data, "newsig000001")
    assert index._owner_index().N == 20 and index.warming() is False


def test_b02_warming_library_is_said_plainly_in_chat_and_on_ready(cold, monkeypatch):
    from operator_ai.agents import coach
    from operator_ai import app as A
    from tests.test_v2 import client
    client("owner")                                                    # the app's startup: database tables, demo owner
    index._owner_index()
    out = coach.run("How do I raise my show rate on sales calls?")
    assert coach.LIBRARY_WARMING in out["answer"] and out["coverage_signal"] == "library_warming" and out["citations"] == []
    for bad in ("index", "pack", "signature", "Error", "kb_pack"): assert bad not in out["answer"]
    bl = dict(A._ready_blockers())
    assert "warming_index" in bl and "warming up" in bl["warming_index"]


def test_b02_small_corpus_keeps_the_inline_build(tmp_path, monkeypatch):
    """Tests and sandboxes (a few documents) still get their index at once, packed in-process."""
    monkeypatch.setattr(config, "DATA_DIR", tmp_path); monkeypatch.setattr(index, "_INDEX", None)
    monkeypatch.setattr(index, "signature", lambda: "small0000001"); monkeypatch.delenv("OPERATOR_KB_PACK_PATH", raising=False)
    monkeypatch.setattr(corpus, "list_documents", lambda *a, **k: [{"doc_id": "d0"}])
    monkeypatch.setattr(corpus, "build_chunks", lambda *a, **k: list(_chunks(30)))
    asked = []; monkeypatch.setattr(kbstore, "request_build", lambda *a, **k: asked.append(1))
    kbstore._OPEN.clear()
    try:
        ix = index._owner_index()
        assert ix.N == 30 and not getattr(ix, "warming", False) and asked == []
    finally: kbstore._OPEN.clear()


def test_b02_kb_pack_script_streams_and_logs_memory(tmp_path, monkeypatch, capsys):
    sys.path.insert(0, str(ROOT / "scripts"))
    import kb_pack
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(index, "signature", lambda: "packsig00001")
    monkeypatch.setattr(corpus, "iter_chunks", lambda *a, **k: _chunks(60))
    def boom(*a, **k): raise AssertionError("kb_pack built the whole Index in its heap")
    monkeypatch.setattr(index, "_owner_index_heap", boom)
    monkeypatch.setattr(sys, "argv", ["kb_pack.py", "--no-embed", "--why", "test"])
    assert kb_pack.main() == 0
    assert kbstore.exists(tmp_path, "packsig00001") and kbstore.PackedIndex(kbstore.pack_dir(tmp_path, "packsig00001")).N == 60
    out = capsys.readouterr().out
    assert "INFO kb_pack pack written: sig=packsig00001 chunks=60" in out and "peak_rss_mb=" in out


def test_b02_render_opens_the_port_before_the_index(monkeypatch):
    from operator_ai import app as A
    monkeypatch.delenv("OPERATOR_INDEX_BACKGROUND", raising=False); monkeypatch.delenv("OPERATOR_ENV", raising=False)
    monkeypatch.setenv("RENDER", "true")
    assert A.index_in_background() is True
    monkeypatch.setenv("OPERATOR_ENV", "production"); assert A.index_in_background() is True
    monkeypatch.setenv("OPERATOR_INDEX_BACKGROUND", "0"); assert A.index_in_background() is False


def test_b02_boot_line_names_the_index_and_memory(cold, capsys):
    from operator_ai import app as A
    kbstore.write_stream(_chunks(25), cold[0], "oldsig000001")
    index._owner_index()
    line = A._index_boot_line()
    assert line.startswith("INFO index ready: kind=previous_pack sig=newsig000001 served_sig=oldsig000001 chunks=25")
    assert "rss_mb=" in line and "peak_rss_mb=" in line and "separate process" in line
    assert line in capsys.readouterr().out


def test_b02_peak_rss_is_a_real_number_on_this_platform():
    """The boot line and kb_pack log print peak memory; 0.0 or None there would hide the number B-02 is judged on."""
    v = kbstore.peak_rss_mb()
    assert isinstance(v, float) and v > 1.0, v
