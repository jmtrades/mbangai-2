"""Prune stale search caches in the data dir (each KB change leaves a ~150MB index_<sig>.ix1.npz and a ~50-100MB emb_<key>.npy).
Kept always: the course-only index, the ACTIVE index (current signature) and its embeddings, plus the newest --keep of each
(kb_build reuses vectors from the newest snapshots). Everything here is a rebuildable cache; no user data is touched.
Dry run by default.  Usage: .venv/bin/python scripts/prune_caches.py [--keep 3] [--apply]"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from operator_ai import config, index, embeddings

def main():
    keep = int(sys.argv[sys.argv.index("--keep") + 1]) if "--keep" in sys.argv else 3
    apply = "--apply" in sys.argv
    d = config.DATA_DIR
    sig = index.signature()
    # P0-08: the index cache is index_<sig>.ix1.npz. Legacy index_<sig>[.c1].pkl files not converted yet are handled the same way
    # as before; the <name>.bak copies a conversion leaves are never touched here (delete them by hand once the release is settled).
    active_ix = index.index_path(sig)
    keep_set = {d / "index.pkl", index.index_path(None), active_ix, d / ("index.pkl" if sig is None else f"index_{sig}.pkl")}
    pkls = sorted(list(d.glob("index_*.pkl")) + list(d.glob("index_*" + index.SUFFIX)), key=lambda p: p.stat().st_mtime, reverse=True)
    keep_set |= set(pkls[:keep])
    for p in list(keep_set):   # fix5p: a legacy index_<sig>.pkl and its compact index_<sig>.c1.pkl are kept (or dropped) as a pair
        if p.name.endswith(index.SUFFIX): continue
        keep_set.add(p.with_name(p.name[:-len(".c1.pkl")] + ".pkl") if p.name.endswith(".c1.pkl") else p.with_name(p.stem + ".c1.pkl"))
    for p in list(keep_set):                                   # the embeddings that belong to each kept index
        if p.exists():
            try:
                keep_set.add(embeddings.EMB_DIR / f"emb_{embeddings._key(index.read_any(p).chunks)}.npy")
            except Exception as e:
                print("could not read", p.name, type(e).__name__, "- keeping all embeddings to be safe"); return 1
    embs = sorted(embeddings.EMB_DIR.glob("emb_*.npy"), key=lambda p: p.stat().st_mtime, reverse=True)
    keep_set |= set(embs[:keep])
    drop = [p for p in pkls + embs if p not in keep_set]
    size = sum(p.stat().st_size for p in drop)
    print(f"active index: {active_ix.name}; keeping {len(pkls) + len(embs) - len(drop)} cache files; "
          f"{'deleting' if apply else 'would delete'} {len(drop)} files, {size / 1e9:.2f} GB")
    if apply:
        for p in drop: p.unlink(missing_ok=True)
    return 0
sys.exit(main())
