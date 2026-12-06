"""datacenter-v1: the permanent knowledge store (operator_ai/knowledge_store.py) and the single read path.
Store tests run against temp dirs only (no kernel flags, no sudo, never the live store)."""
import ast, json, os, sqlite3, subprocess, sys
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "operator_ai"

# ---------------------------------------------------------------- single read path (static guard)
FORBIDDEN = ("/workspace/course", "/workspace/sops", "/workspace/haynes", "data/kb", "method_data", "/workspace/refs/mbang", "knowledge_dataset/versions")
# attribution.py: only reads the method catalog's titles (to strip them from member text); it never serves lesson text
# modules allowed to name the originals: the store's own ingester and the config that points the store at its sources
ALLOW_LITERALS = {"knowledge_store.py": FORBIDDEN, "attribution.py": ("method_data",), "config.py": ("data/kb",), "kb_sources.py": ("/workspace/refs/mbang",)}   # kb_sources: provenance URL metadata only
# config.KB_DIR is the ingestion WRITE side; only these modules may touch it (reads go through kb_sources.read_root())
ALLOW_KB_DIR = {"kb_sources.py", "youtube_mac.py", "console.py", "config.py", "ingest_haynes.py"}

def _strings(tree):
    doc = set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.body and isinstance(n.body[0], ast.Expr) \
                and isinstance(getattr(n.body[0], "value", None), ast.Constant):
            doc.add(id(n.body[0].value))
    for n in ast.walk(tree):
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in doc: yield n

def test_no_code_path_reads_transcripts_or_sops_directly():
    bad = []
    for f in sorted(PKG.rglob("*.py")):
        tree = ast.parse(f.read_text(encoding="utf-8")); allow = ALLOW_LITERALS.get(f.name, ())
        for n in _strings(tree):
            for lit in FORBIDDEN:
                if lit in n.value and lit not in allow: bad.append(f"{f.name}:{n.lineno}: {lit!r} in {n.value[:60]!r}")
        if f.name not in ALLOW_KB_DIR:
            for n in ast.walk(tree):
                if isinstance(n, ast.Attribute) and n.attr == "KB_DIR": bad.append(f"{f.name}:{n.lineno}: reads config.KB_DIR (use kb_sources.read_root())")
    assert not bad, "knowledge must be read from the knowledge store view only:\n" + "\n".join(bad)

def test_no_package_relative_method_file():
    src = (PKG / "mbang_method.py").read_text()
    assert "os.path.dirname(__file__)" not in src.split("def load", 1)[0].split("def _path", 1)[1].split("\n\n", 1)[0]

PROBE = r'''
import json, os
from operator_ai import config, kb_sources, mbang_method, member_method
v = str(config.STORE_VIEW)
out = {"view": v, "transcripts": str(config.TRANSCRIPTS_DIR), "sops": str(config.SOPS_DIR), "course": str(config.COURSE_DIR),
       "method": mbang_method._path(), "kb_read": str(kb_sources.read_root()), "active": str(kb_sources.active_path()),
       "roots": list(member_method._roots())}
if os.environ.get("PROBE_DOCS") and os.path.isdir(v):
    from operator_ai import corpus
    out["docs"] = [d["path"] for d in corpus.list_documents()]
print(json.dumps(out))
'''
def _probe(docs=False):
    env = {k: v for k, v in os.environ.items() if not k.startswith("OPERATOR_")}
    env.update(OPERATOR_KB_DIR=str(Path(ROOT) / "data" / "kb"), OPERATOR_DATA_DIR=os.environ.get("OPERATOR_DATA_DIR", "/tmp/ks_probe_data"))
    if docs: env["PROBE_DOCS"] = "1"
    r = subprocess.run([sys.executable, "-c", PROBE], cwd=ROOT, env=env, capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr[-2000:]
    return json.loads(r.stdout.strip().splitlines()[-1])

def test_production_defaults_read_from_store_view():
    p = _probe(); v = p["view"]
    assert Path(v).as_posix().endswith("knowledge_store/views/current")
    for k in ("transcripts", "sops", "course", "method", "kb_read", "active"): assert p[k].startswith(v), (k, p[k])
    assert all(r.startswith(v) for r in p["roots"]), p["roots"]

@pytest.mark.skipif(not Path("/workspace/operator-ai/data/knowledge_store/views/current/.view.json").exists(), reason="live store not built on this box")
def test_every_retrievable_document_lives_in_the_store_view():
    p = _probe(docs=True)
    assert p["docs"], "no documents"
    outside = [d for d in p["docs"] if not d.startswith(p["view"])]
    assert not outside, outside[:5]

# ---------------------------------------------------------------- the store itself
@pytest.fixture
def ks(tmp_path, monkeypatch):
    monkeypatch.setenv("OPERATOR_KS_NO_FLAGS", "1")
    src = tmp_path / "src"
    for d, files in {"course/transcripts": {f"t{i}.txt": f"lesson {i} [00:01] you need a clear offer {i}\n" for i in range(10)},
                     "sops": {"sales.txt": "SOP: call the lead within five minutes\n", "ads.txt": "Jeremy Haynes hammer them ad strategy\n"},
                     "method": {"mbang_method.json": json.dumps({"frameworks": []})},
                     "kb/owner_public": {"a.txt": "public talk text here for tests\n"},
                     "refs/mbang_all": {"notes.md": "signed SOP digest\n"}}.items():
        (src / d).mkdir(parents=True, exist_ok=True)
        for n, t in files.items(): (src / d / n).write_text(t)
    for n in ("COURSE", "SOPS", "METHOD", "KB", "REFS"):
        monkeypatch.setenv(f"OPERATOR_KS_{n}_SRC", str(src / {"COURSE": "course", "SOPS": "sops", "METHOD": "method", "KB": "kb", "REFS": "refs"}[n]))
    from operator_ai import knowledge_store as K
    monkeypatch.setattr(K, "HAYNES_SRC", tmp_path / "no_haynes")
    st = K.Store(tmp_path / "store").init()
    return K, st, src, tmp_path

def test_sync_tags_sources_and_builds_view(ks):
    K, st, src, _ = ks
    assert K.sync(st) == 15
    s = K.stats(st)
    assert s["by_source"]["mbang"]["records"] == 13
    assert s["by_source"]["library-sop-authored-by-haynes"]["records"] == 1 and s["by_source"]["library-sop"]["records"] == 1
    v = st.root / "views" / "current"
    assert (v / "course/transcripts/t3.txt").read_text().startswith("lesson 3") and (v / "method/mbang_method.json").exists()
    r, _ = st.get("course:transcripts/t3.txt")
    cite = json.loads(r["cite"]); assert cite["file"] == "course/transcripts/t3.txt" and cite["original"].endswith("t3.txt")
    assert K.display_path(str(v / "sops/sales.txt")) == "sops/sales.txt"
    assert K.sync(st) == 0                                   # incremental: nothing changed, nothing added

def test_corrections_are_new_versions_and_old_versions_stay(ks):
    K, st, src, _ = ks
    K.sync(st); f = src / "sops/sales.txt"; f.write_text("SOP: call the lead within one minute\n"); os.utime(f, (1e9, 1e9))
    assert K.sync(st) == 1
    h = st.history("sops:sales.txt"); assert [x["ver"] for x in h] == [1, 2] and h[1]["supersedes"] == 1
    assert b"five minutes" in st.get("sops:sales.txt", 1)[1] and b"one minute" in st.get("sops:sales.txt")[1]
    assert "one minute" in (st.root / "views/current/sops/sales.txt").read_text()

def test_removed_original_is_withdrawn_not_deleted(ks):
    K, st, src, _ = ks
    K.sync(st); (src / "course/transcripts/t9.txt").unlink(); K.sync(st)
    h = st.history("course:transcripts/t9.txt"); assert h[-1]["status"] == "withdrawn"
    assert b"lesson 9" in st.get("course:transcripts/t9.txt")[1]       # content retained forever
    assert not (st.root / "views/current/course/transcripts/t9.txt").exists()

def test_no_delete_or_update_api_and_index_is_append_only(ks):
    K, st, *_ = ks
    K.sync(st)
    assert not [m for m in dir(K.Store) if any(w in m.lower() for w in ("delete", "remove", "update", "purge", "drop", "overwrite"))]
    c = sqlite3.connect(st.db_path)
    for q in ("update records set title='x'", "delete from records", "delete from entries", "update commits set note='x'"):
        with pytest.raises(sqlite3.DatabaseError, match="append-only"): c.execute(q)
    blob = next(st.blobs.glob("??/*")); assert oct(blob.stat().st_mode)[-3:] == "444"

def test_verify_detects_tampered_ledger_and_corrupt_or_missing_blob(ks):
    K, st, *_ = ks
    K.sync(st); assert K.verify(st)["ok"]
    blob = next(st.blobs.glob("??/*")); os.chmod(blob, 0o644); blob.write_bytes(b"tampered"); os.chmod(blob, 0o444)
    r = K.verify(st); assert not r["ok"] and any("corrupt" in p for p in r["problems"])
    lines = st.ledger.read_text().splitlines(); e = json.loads(lines[2]); e["title"] = "edited"; lines[2] = K.canon(e)
    st.ledger.write_text("\n".join(lines) + "\n")
    r = K.verify(st); assert any("tampered" in p or "chain" in p for p in r["problems"])

def test_restore_drill_rebuilds_everything_from_the_mirror_alone(ks):
    K, st, src, tmp = ks
    K.sync(st); (src / "sops/new.txt").write_text("another SOP\n"); K.sync(st)
    m = tmp / "mirror"; assert K.mirror(st, m) >= 1; assert K.mirror(st, m) == 0       # incremental
    r = K.restore_drill(m, keep=tmp / "restored", store=st, write=False)
    assert r["ok"], r["problems"]
    assert r["compare"]["root_match"] and r["compare"]["view_match"]
    assert (tmp / "restored/views/current/sops/new.txt").read_text() == "another SOP\n"
    rep = tmp / "replica"; assert K.replicate(st, rep) > 0 and K.replicate(st, rep) == 0

def test_haynes_ingest_cli_from_manifest_jsonl(ks):
    K, st, _, tmp = ks
    h = tmp / "haynes_drop"; h.mkdir()
    (h / "l1.txt").write_text("Lesson text about scaling ads with a testing budget and creatives\n")
    rows = [dict(id="p1", kind="lesson", product="Ads Mastery", module="Module 2", lesson="Testing budgets", url="https://example.invalid/l1", text_file="l1.txt"),
            dict(id="w1", kind="video", product="Ads Mastery", module="Module 2", lesson="Testing budgets (video)", url="https://example.invalid/l1",
                 text="[00:00:05] the first thing is the testing budget you set aside")]
    (h / "manifest.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    env = {k: v for k, v in os.environ.items() if not k.startswith("OPERATOR_KNOWLEDGE")}
    env.update(OPERATOR_KNOWLEDGE_STORE=str(st.root), OPERATOR_KS_NO_FLAGS="1")
    r = subprocess.run([sys.executable, "-m", "operator_ai.knowledge_store", "ingest", "--source", "haynes", str(h / "manifest.jsonl")],
                       cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-1500:]
    st2 = K.Store(st.root)
    rec, data = st2.get("haynes:lesson:p1"); cite = json.loads(rec["cite"])
    assert rec["source"] == "haynes" and b"testing budget" in data
    assert cite["product"] == "Ads Mastery" and cite["module"] == "Module 2" and cite["lesson"] == "Testing budgets" and cite["url"].endswith("/l1")
    man = (st.root / "views/current/kb/ads_library/manifest.jsonl").read_text()
    assert "Testing budgets" in man and len(man.splitlines()) == 2

def test_haynes_library_corpus_speaks_neutrally():
    from operator_ai import kb_sources
    c = kb_sources.CORPORA["ads_library"]
    assert "haynes" not in c["method_label"].lower() and "mbang" not in c["method_label"].lower()

# ---------------------------------------------------------------- haynes-kb-v1: neutral library paths + append-only mirror
def test_library_view_paths_are_neutral(ks):
    K, st, _, tmp = ks
    h = tmp / "hd"; h.mkdir(); (h / "l.txt").write_text("Show rate: confirm every booked call by text and email the same day\n")
    (h / "manifest.jsonl").write_text(json.dumps(dict(id="p9", kind="lesson", product="Jeremy's Masterclass Show Rate Mastery", lesson="Confirmations",
                                                      text_file="l.txt")) + "\n")
    assert K.ingest_haynes(h / "manifest.jsonl", st) == 2
    rec = st.current("haynes:lesson:p9"); assert rec["view"].startswith("kb/ads_library/m") and "jeremy" not in rec["view"].lower()
    assert K.ingest_haynes(h / "manifest.jsonl", st) == 0               # unchanged: no new versions

def _mirrored(ks):
    K, st, src, tmp = ks
    K.sync(st); m = tmp / "mirror"; assert K.mirror(st, m) == 1
    (src / "sops/more.txt").write_text("more SOP text\n"); K.sync(st); assert K.mirror(st, m) == 1
    assert [r["pack"][:7] for r in K.mirror_log(st) if "pack" in r] == ["p000001", "p000002"] and K.mirror_check(st, m, deep=True) == []
    return K, st, src, m

def test_mirror_deleted_pack_raises_alert_and_blocks_new_packs(ks):
    K, st, src, m = _mirrored(ks)
    first = sorted((m / "packs").glob("p000001*.tar"))[0]; first.unlink()
    (src / "sops/x.txt").write_text("x\n"); K.sync(st)
    with pytest.raises(RuntimeError, match="append-only"): K.mirror(st, m)
    integ = json.loads((st.root / "integrity.json").read_text())
    assert integ["ok"] is False and any("DELETED" in p for p in integ["problems"])

def test_mirror_rewritten_extra_and_regressed_head_are_problems(ks):
    K, st, src, m = _mirrored(ks)
    p2 = sorted((m / "packs").glob("p000002*.tar"))[0]; data = bytearray(p2.read_bytes()); data[-1] ^= 1; p2.write_bytes(bytes(data))
    assert any("REWRITTEN" in x for x in K.mirror_check(st, m, deep=True))
    (m / "packs/p000009-000000001-000000002.tar").write_bytes(b"x"); (m / "packs/p000009-000000001-000000002.tar.sha256").write_text("ab  x\n")
    assert any("not in the primary's pack log" in x for x in K.mirror_check(st, m))
    hd = json.loads((m / "HEAD.json").read_text()); hd["seq"] = 1; (m / "HEAD.json").write_text(json.dumps(hd))
    assert any("regressed" in x for x in K.mirror_check(st, m))

def test_mirror_never_overwrites_an_existing_pack(ks):
    K, st, src, tmp = ks
    K.sync(st); m = tmp / "mirror"; (m / "packs").mkdir(parents=True)
    n = st.head()[0]; name = f"p000001-{1:09d}-{n:09d}.tar"; squat = m / "packs" / name
    squat.write_bytes(b"someone else's bytes"); (m / "packs" / (name + ".sha256")).write_text("ab  x\n")   # a COMPLETE pack
    with pytest.raises(OSError, match="corrupt; not adopting"): K.mirror(st, m)
    assert squat.read_bytes() == b"someone else's bytes" and json.loads((st.root / "integrity.json").read_text())["ok"] is False

def test_mirror_incomplete_leftover_is_kept_aside_not_overwritten(ks):
    K, st, src, tmp = ks
    K.sync(st); m = tmp / "mirror"; (m / "packs").mkdir(parents=True)
    n = st.head()[0]; name = f"p000001-{1:09d}-{n:09d}.tar"; (m / "packs" / name).write_bytes(b"half a pack")   # no .sha256
    assert K.mirror(st, m) == 1
    kept = list((m / "packs").glob(name + ".partial-*")); assert len(kept) == 1 and kept[0].read_bytes() == b"half a pack"
    assert K.mirror_check(st, m, deep=True) == []

def test_mirror_interrupted_run_is_a_warning_and_next_run_finishes(ks, monkeypatch):
    K, st, src, m = _mirrored(ks)
    (src / "sops/z.txt").write_text("z\n"); K.sync(st)
    real = K.json.dumps
    def boom(*a, **k):   # pack shipped + logged, then the run dies before HEAD.json
        if isinstance(a[0], dict) and a[0].get("format"): raise OSError(22, "Invalid argument")
        return real(*a, **k)
    monkeypatch.setattr(K.json, "dumps", boom)
    with pytest.raises(OSError): K.mirror(st, m)
    monkeypatch.setattr(K.json, "dumps", real)
    w = []; assert K.mirror_check(st, m, warnings=w) == [] and any("interrupted" in x for x in w)
    assert K.mirror(st, m) == 0 and json.loads((m / "HEAD.json").read_text())["packs"] == 3 and K.mirror_check(st, m, deep=True) == []

def test_mirror_retries_a_refused_write(ks, monkeypatch):
    K, st, src, tmp = ks
    K.sync(st); m = tmp / "mirror"; real = K.shutil.copyfileobj; calls = {"n": 0}
    def flaky(a, b, n=0):
        calls["n"] += 1
        if calls["n"] == 1: raise OSError(22, "Invalid argument")
        return real(a, b, n)
    monkeypatch.setattr(K.shutil, "copyfileobj", flaky); monkeypatch.setattr(K.time, "sleep", lambda s: None)
    assert K.mirror(st, m) == 1 and calls["n"] == 2 and K.mirror_check(st, m, deep=True) == []

def test_mirror_adopts_existing_packs_once(ks):
    K, st, src, m = _mirrored(ks)
    K._mirror_log(st).unlink()                                        # a store from before the pack log
    (src / "sops/y.txt").write_text("y\n"); K.sync(st); assert K.mirror(st, m) == 1
    log = [r for r in K.mirror_log(st) if "pack" in r]; assert [r.get("adopted", False) for r in log] == [True, True, False] and K.mirror_check(st, m, deep=True) == []

def test_mirror_big_pack_is_written_as_volumes_and_restores(ks, monkeypatch, tmp_path):
    K, st, src, tmp = ks
    monkeypatch.setattr(K, "VOL_MAX", 700)                                # the real mount refuses files over ~100MB
    K.sync(st); m = tmp / "mirror"; assert K.mirror(st, m) == 1
    p = sorted((m / "packs").glob("p000001*.tar"))[0]; vols = K._vols(p)
    assert len(vols) > 1 and all(q.stat().st_size <= 700 for q in vols)
    rec = [r for r in K.mirror_log(st) if "pack" in r][0]; assert rec["volumes"] == len(vols) and rec["size"] == K.pack_size(p)
    assert K.mirror_check(st, m, deep=True) == []
    r = K.restore_drill(m, keep=tmp_path / "rs", store=st, write=False); assert r["ok"], r
    vols[-1].unlink()                                                     # a lost volume is caught like a rewritten pack
    assert any("REWRITTEN" in x for x in K.mirror_check(st, m, deep=True))
