"""P-1: scripts/ks_promote_seed.py brings a newer image seed onto an existing live store, append-only, with refusals that touch nothing.
Temp stores only (never data/knowledge_store)."""
import json, shutil, sys
from pathlib import Path
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import ks_promote_seed as P
from operator_ai import knowledge_store as K


def _put(st, items, note):
    b = []
    for rid, text in items:
        st.stage(b, rid, text.encode(), source="mbang", authorship="test", kind="document", title=rid, view=f"kb/{rid}.txt")
    return st.commit(b, note)["id"]


@pytest.fixture
def pair(tmp_path, monkeypatch):
    monkeypatch.setenv("OPERATOR_KS_NO_FLAGS", "1")
    seed = K.Store(tmp_path / "seed").init()
    c1 = _put(seed, [("a", "alpha"), ("b", "bravo")], "first"); seed.build_view(c1)
    shutil.copytree(seed.root, tmp_path / "live", symlinks=True)           # the disk got the OLD store on its first boot
    cur = tmp_path / "live" / "views" / "current"
    if not (cur.is_symlink() or cur.is_junction()):                        # Windows: copytree copies a junction as a real directory
        import os
        shutil.rmtree(cur, onerror=lambda f, p, e: (os.chmod(p, 0o666), f(p))); K.Store(tmp_path / "live")._point_current(c1)
    c2 = _put(seed, [("c", "charlie"), ("b", "bravo v2")], "git ingest"); seed.build_view(c2)
    return K.Store(tmp_path / "live"), seed, c1, c2


def test_promotes_new_entries_blobs_and_view_and_keeps_the_old_view(pair):
    live, seed, c1, c2 = pair
    r = P.promote(live.root, seed.root, floor_bytes=0)
    assert r["action"] == "promoted" and r["new_entries"] == 3 and r["view_before"] == c1 and r["view_after"] == c2
    assert [e["h"] for e in live.read_ledger()] == [e["h"] for e in seed.read_ledger()]
    assert K.verify_chain(list(live.read_ledger()))[0]
    v = live.views / "current"
    assert (v / "kb/c.txt").read_text() == "charlie" and (v / "kb/b.txt").read_text() == "bravo v2"
    assert (live.views / c1 / ".complete").exists()                        # rollback: the previous view is still there
    assert list(live.root.glob("index.sqlite.pre-*"))
    assert P.promote(live.root, seed.root, floor_bytes=0)["action"] == "up_to_date"   # idempotent


def test_a_boot_that_died_before_the_reindex_is_finished_on_the_next_boot(pair):
    live, seed, c1, c2 = pair
    extra = seed.ledger.read_bytes()[len(live.ledger.read_bytes()):]
    with open(live.ledger, "ab") as f: f.write(extra)                       # ledger appended, index + view never updated
    for sub in seed.blobs.iterdir():
        if sub.is_dir() and len(sub.name) == 2:
            for b in sub.iterdir():
                d = live.blob_path(b.name)
                if not d.exists(): d.parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(b, d)
    r = P.promote(live.root, seed.root, floor_bytes=0)
    assert r["action"] == "promoted" and r["view_after"] == c2                 # Store.db() catches the index up from the ledger
    assert (live.views / "current" / "kb/c.txt").read_text() == "charlie"


def test_diverged_live_store_is_refused_untouched(pair):
    live, seed, c1, _ = pair
    _put(live, [("z", "written on the live disk")], "live-only")
    before = live.ledger.read_bytes()
    r = P.promote(live.root, seed.root, floor_bytes=0)
    assert r["action"] == "refused" and "diverged" in r["reason"] and live.ledger.read_bytes() == before


def test_disk_floor_refuses_before_copying_anything(pair):
    live, seed, c1, _ = pair
    before = sorted(p.name for p in live.blobs.rglob("*") if p.is_file())
    r = P.promote(live.root, seed.root, floor_bytes=10 ** 18)
    assert r["action"] == "refused" and r["reason"].startswith("disk:")
    assert sorted(p.name for p in live.blobs.rglob("*") if p.is_file()) == before and (live.views / "current").resolve().name == c1


def test_broken_seed_chain_is_refused(pair):
    live, seed, *_ = pair
    lines = seed.ledger.read_bytes().split(b"\n"); e = json.loads(lines[1]); e["title"] = "tampered"
    lines[1] = json.dumps(e).encode(); seed.ledger.write_bytes(b"\n".join(lines))
    assert P.promote(live.root, seed.root, floor_bytes=0)["action"] == "refused"


def test_main_never_fails_the_boot(pair, capsys):
    live, seed, *_ = pair
    assert P.main(["--store", str(live.root), "--seed", str(seed.root), "--floor-gb", "0"]) == 0
    out = capsys.readouterr().out
    assert "PROMOTE " in out and '"action": "promoted"' in out and "HYDRATED entries=" in out
    assert P.main(["--store", str(live.root / "nope"), "--seed", str(seed.root)]) == 0


def test_entrypoint_runs_the_promote_before_the_lfs_fetch():
    sh = (Path(__file__).resolve().parents[1] / "deploy/entrypoint.sh").read_text(encoding="utf-8")
    assert sh.index("ks_promote_seed.py") < sh.index('ks_lfs_fetch.py" --store "$KS" ||')
