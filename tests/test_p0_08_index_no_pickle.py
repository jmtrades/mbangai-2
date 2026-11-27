"""Launch list P0-08: the search index is never loaded with pickle. On-disk form is one .ix1.npz (flat numpy arrays + a JSON header,
read with allow_pickle=False). A legacy index_<sig>[.c1].pkl is converted once through a restricted unpickler and kept as <name>.bak;
anything that is not a plain index (a pickle that would run code) is refused and nothing in it runs."""
import os, pickle, re
from collections import Counter, defaultdict
from pathlib import Path
import pytest
from operator_ai import index
from operator_ai.corpus import Chunk

TEXTS = ["Fix no shows with a reminder sequence before every sales call", "Webinar funnel: opt in page, reminder emails, replay",
         "Facebook ad hooks that stop the scroll", "Handle the price objection on a sales call", "Email follow up after the webinar replay",
         "Reminder texts cut no shows in half on booked calls", "Kajabi lesson: the offer stack and the price anchor",
         "Short clip: one hook, one call to action", "Naïve café pricing — unicode survives the round trip \U0001f680"]
QUERIES = ["no shows reminder", "webinar replay email", "price objection", "hook call action", "offer price", "zzqx", "café pricing"]

def _chunks():
    out = []
    for i, t in enumerate(TEXTS):
        out.append(Chunk(id=f"c{i}", doc_id=f"d{i % 4}", kind="sop" if i % 3 == 0 else "lesson", title=f"Lesson {i}", path=f"p/{i}.txt",
                         line_start=i + 1, line_end=i + 7, text=t, quality="garbled" if i == 4 else "ok",
                         corpus="kajabi" if i == 6 else "course", url=f"https://example.test/{i}" if i % 2 else "", short=(i == 7)))
    return out

def _results(ix):
    out = []
    for q in QUERIES:
        out.append([(r["chunk"].id, r["score"], r["coverage"]) for r in ix.search(q, k=10)])
        out.append([(r["chunk"].id, r["score"]) for r in ix.search(q, k=10, kinds={"sop"})])
    return out

def _legacy_shape(ix):
    """The pre-fix5p in-memory shape: a Counter per chunk, a list of ids per word, a plain list of lengths."""
    old = index.Index.__new__(index.Index); old.__dict__.update(ix.__dict__)
    old.tf = [Counter(index.tokens(c.title + " " + c.text)) for c in old.chunks]
    old.post = defaultdict(list)
    for w, (ids, _f) in ix.post.items(): old.post[w].extend(ids)
    old.len = list(ix.len); old.df = Counter(ix.df)
    return old

@pytest.fixture
def box(tmp_path, monkeypatch):
    monkeypatch.setattr(index.config, "DATA_DIR", tmp_path); monkeypatch.setattr(index, "signature", lambda: "t1")
    monkeypatch.setattr(index, "_INDEX", None); monkeypatch.setenv("OPERATOR_KB_PACK", "0")   # the heap path is the one that reads the file
    return tmp_path

# ---------------------------------------------------------------- (a) round trip
def test_round_trip_same_ids_and_scores(tmp_path):
    ix = index.Index(_chunks()); ix.sig = "t1"; want = _results(ix)
    assert any(want), "fixture must produce hits"
    p = index.index_path("t1", tmp_path); assert p.name == "index_t1.ix1.npz"
    assert index._dump(ix, p) is True and p.exists() and not list(tmp_path.glob("*.tmp"))
    got = index.load_file(p)
    assert isinstance(got, index.Index) and got.tf is None
    assert _results(got) == want
    assert (got.N, got.avg, got.k1, got.b, got.built) == (ix.N, ix.avg, ix.k1, ix.b, ix.built)
    assert dict(got.df) == dict(ix.df) and list(got.len) == list(ix.len)
    assert {w: (list(a), list(f)) for w, (a, f) in got.post.items()} == {w: (list(a), list(f)) for w, (a, f) in ix.post.items()}
    assert got.chunks == ix.chunks                                     # every field, with its type (int line numbers, bool short)
    assert type(got.chunks[7].short) is bool and type(got.chunks[3].line_start) is int

def test_file_is_plain_numpy_no_pickled_objects(tmp_path):
    import numpy as np
    ix = index.Index(_chunks()); p = index.index_path("t1", tmp_path); index._dump(ix, p)
    with np.load(p, allow_pickle=False) as z:                          # would raise on any object array
        for name in z.files: assert z[name].dtype != object, name
    assert b"operator_ai" not in p.read_bytes()                        # no class references inside the file

def test_empty_index_round_trips(tmp_path):
    ix = index.Index([]); p = index.index_path(None, tmp_path); assert p.name == "index.ix1.npz"
    assert index._dump(ix, p) is True
    got = index.load_file(p); assert got.N == 0 and got.chunks == [] and got.search("anything") == []

def test_owner_heap_writes_new_format_and_reads_it_back(box, monkeypatch):
    calls = []
    monkeypatch.setattr(index.corpus, "build_chunks", lambda: calls.append(1) or _chunks())
    first = index._owner_index_heap("t1"); want = _results(first)
    assert (box / "index_t1.ix1.npz").exists() and not list(box.glob("*.pkl")) and calls == [1]
    again = index._owner_index_heap("t1")
    assert calls == [1] and again.sig == "t1" and _results(again) == want          # second boot: loaded from the file, not rebuilt

# ---------------------------------------------------------------- (b) one-time migration
@pytest.mark.parametrize("name,shape", [("index_t1.c1.pkl", "compact"), ("index_t1.pkl", "legacy")])
def test_legacy_pickle_is_migrated_once_and_kept_as_bak(box, monkeypatch, name, shape):
    ix = index.Index(_chunks()); want = _results(ix)
    old = ix if shape == "compact" else _legacy_shape(ix)
    p = box / name
    with open(p, "wb") as f: pickle.dump(old, f, protocol=pickle.HIGHEST_PROTOCOL)
    before = p.read_bytes()
    monkeypatch.setattr(index.corpus, "build_chunks", lambda: pytest.fail("must convert the legacy file, not rebuild"))
    got = index._owner_index_heap("t1")
    assert got.tf is None and got.sig == "t1" and _results(got) == want
    new = box / "index_t1.ix1.npz"; bak = box / (name + ".bak")
    assert new.exists(), "new-format file written"
    assert bak.exists() and bak.read_bytes() == before, "old file kept, byte for byte, as <name>.bak"
    assert not p.exists(), "the pickle path is gone: it can never be read again"
    assert not list(box.glob("*.tmp"))
    # next boot: the new file only. A reader that opened any pickle would fail the test.
    monkeypatch.setattr(index, "read_legacy", lambda *a, **k: pytest.fail("legacy pickle read after the conversion"))
    assert _results(index._owner_index_heap("t1")) == want
    assert _results(index.load_file(new)) == want

def test_migration_through_the_public_loader(box, monkeypatch):
    """Same thing through index._owner_index() with the shared pack on (the production path on a box that has no pack yet)."""
    monkeypatch.setenv("OPERATOR_KB_PACK", "1")
    ix = index.Index(_chunks()); want = [(r["chunk"].id, r["score"]) for r in ix.search("no shows reminder")]
    with open(box / "index_t1.c1.pkl", "wb") as f: pickle.dump(ix, f, protocol=pickle.HIGHEST_PROTOCOL)
    monkeypatch.setattr(index.corpus, "build_chunks", lambda: pytest.fail("must not rebuild"))
    got = index._owner_index()
    assert [(r["chunk"].id, r["score"]) for r in got.search("no shows reminder")] == want
    assert (box / "index_t1.ix1.npz").exists() and (box / "index_t1.c1.pkl.bak").exists() and not (box / "index_t1.c1.pkl").exists()

@pytest.mark.parametrize("proto", [0, 2, 3, 4, pickle.HIGHEST_PROTOCOL])
def test_old_pickle_protocols_and_older_chunk_shape(box, monkeypatch, proto):
    """Every pickle protocol, and chunks pickled before a metadata field existed (no such attribute): defaults fill in."""
    monkeypatch.setattr(index.corpus, "build_chunks", lambda: pytest.fail("must convert the legacy file, not rebuild"))
    chunks = _chunks()
    ix = index.Index(chunks)
    for c in ix.chunks: del c.__dict__["short"]; del c.__dict__["provenance"]
    want = _results(ix)                                                 # what the old code answered from that older shape
    with open(box / "index_t1.pkl", "wb") as f: pickle.dump(_legacy_shape(ix) if proto % 2 == 0 else ix, f, protocol=proto)
    got = index._owner_index_heap("t1")
    assert got.chunks[0].short is False and got.chunks[0].provenance == ""
    assert _results(got) == want
    assert (box / "index_t1.pkl.bak").exists() and (box / "index_t1.ix1.npz").exists()

def test_where_it_cannot_write_it_loads_in_memory_and_leaves_the_file(box, monkeypatch, capsys):
    """A read-only / store-managed location: the legacy file is still read safely, nothing is renamed, the reason is logged."""
    ix = index.Index(_chunks()); want = _results(ix)
    p = box / "index_t1.c1.pkl"
    with open(p, "wb") as f: pickle.dump(ix, f, protocol=pickle.HIGHEST_PROTOCOL)
    before = p.read_bytes()
    def no_write(*a, **k): raise PermissionError("read-only location")
    monkeypatch.setattr(index.os, "replace", no_write)
    monkeypatch.setattr(index.corpus, "build_chunks", lambda: pytest.fail("must not rebuild"))
    got = index._owner_index_heap("t1")
    assert _results(got) == want
    assert p.read_bytes() == before and not (box / "index_t1.c1.pkl.bak").exists() and not (box / "index_t1.ix1.npz").exists()
    assert not list(box.glob("*.tmp"))
    assert "index" in capsys.readouterr().out.lower()

def test_migration_switch_off_never_writes(box, monkeypatch):
    monkeypatch.setenv("OPERATOR_INDEX_MIGRATE", "0")
    ix = index.Index(_chunks()); want = _results(ix)
    p = box / "index_t1.c1.pkl"
    with open(p, "wb") as f: pickle.dump(ix, f, protocol=pickle.HIGHEST_PROTOCOL)
    got = index._owner_index_heap("t1")
    assert _results(got) == want and sorted(x.name for x in box.iterdir()) == ["index_t1.c1.pkl"]

# ---------------------------------------------------------------- (c) a pickle that would run code
class _Touch:
    def __init__(self, marker): self.marker = marker
    def __reduce__(self): return (open, (self.marker, "w"))
class _Shell:
    def __init__(self, marker): self.marker = marker
    def __reduce__(self): return (os.system, (f'echo owned > "{self.marker}"',))
class _Eval:
    def __init__(self, marker): self.marker = marker
    def __reduce__(self): return (eval, (f"open({self.marker!r}, 'w').close()",))
class _Stranger:
    """Not code execution, but not an index class either: still refused."""
    def __init__(self, marker): self.x = 1

@pytest.mark.parametrize("evil", [_Touch, _Shell, _Eval, _Stranger])
@pytest.mark.parametrize("name", ["index_t1.pkl", "index_t1.c1.pkl"])
def test_malicious_pickle_is_refused_and_nothing_runs(box, monkeypatch, evil, name):
    marker = str(box / "MARKER")
    p = box / name
    with open(p, "wb") as f: pickle.dump(evil(marker), f)
    before = p.read_bytes()
    with pytest.raises(pickle.UnpicklingError): index.read_legacy(p)
    assert not os.path.exists(marker)
    # an index holding a booby-trapped object deep inside is refused the same way
    inner = index.Index(_chunks()); inner.extra = [{"k": evil(marker)}]
    p2 = box / "nested.pkl"
    with open(p2, "wb") as f: pickle.dump(inner, f)
    with pytest.raises(pickle.UnpicklingError): index.read_legacy(p2)
    assert not os.path.exists(marker)
    # the boot path: refused, the index is rebuilt from the corpus, the file is left where it was (not blessed as a .bak)
    monkeypatch.setattr(index.corpus, "build_chunks", _chunks)
    got = index._owner_index_heap("t1")
    assert not os.path.exists(marker), "payload ran"
    assert _results(got) == _results(index.Index(_chunks()))
    assert p.read_bytes() == before and (box / "index_t1.ix1.npz").exists() and not (box / (name + ".bak")).exists()

def test_a_pickle_whose_top_object_is_not_an_index_is_refused(tmp_path):
    p = tmp_path / "index_x.pkl"
    with open(p, "wb") as f: pickle.dump({"chunks": []}, f)
    with pytest.raises(pickle.UnpicklingError): index.read_legacy(p)

def test_new_format_loader_refuses_object_arrays(tmp_path):
    """A hand-made .ix1.npz carrying a pickled object array must not be unpickled by numpy either."""
    import numpy as np
    marker = str(tmp_path / "MARKER"); p = tmp_path / "index_t1.ix1.npz"
    with open(p, "wb") as f: np.savez(f, meta=np.array([_Touch(marker)], dtype=object))
    with pytest.raises(Exception): index.load_file(p)
    assert not os.path.exists(marker)

# ---------------------------------------------------------------- (d) the acceptance grep
def test_no_pickle_load_anywhere_under_operator_ai():
    root = Path(index.__file__).resolve().parent; bad = []
    rx = re.compile(r"pickle\s*\.\s*loads?\b|\bcPickle\b|from\s+pickle\s+import\s+[^\n]*\bloads?\b")
    files = sorted(root.rglob("*.py")); assert len(files) > 50
    for f in files:
        for n, line in enumerate(f.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if rx.search(line): bad.append(f"{f.relative_to(root)}:{n}: {line.strip()[:120]}")
    assert not bad, "\n".join(bad)

def test_index_module_does_not_pickle_dump_either():
    src = Path(index.__file__).read_text(encoding="utf-8")
    assert not re.search(r"pickle\s*\.\s*dumps?\b", src)

def test_scripts_read_indexes_through_the_safe_loader():
    root = Path(index.__file__).resolve().parent.parent / "scripts"
    for name in ("kb_pack.py", "kb_build.py", "prune_caches.py"):
        src = (root / name).read_text(encoding="utf-8")
        assert not re.search(r"pickle\s*\.\s*loads?\b", src), name
