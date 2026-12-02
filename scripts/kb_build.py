"""Promote the ingested KB to the live app (SPEC_MBANG_v2.md section 3.4). Local only, zero AI calls.
  1. Snapshot every manifest item with status ok into data/kb/ACTIVE.json (third-party items are listed too, but stay
     invisible unless OPERATOR_KB_THIRD_PARTY_PUBLIC=1: the licence switch is checked at read time).
  2. Pre-build (BEFORE promoting) the BM25 index and the local CPU embeddings for the default (switch OFF) document set, so a running app
     picks the new snapshot up without a cold rebuild. --with-third-party also pre-builds the switch-ON set.
Usage: PYTHONPATH=. .venv/bin/python scripts/kb_build.py [--with-third-party] [--dry-run]"""
import argparse, json, time
from pathlib import Path
from operator_ai import config, kb_sources

def store_sync(note):
    """datacenter-v1: the app reads the KB from the knowledge store's read view. Sync the store (append-only; new versions only)
    so the snapshot is taken from, and the promoted ACTIVE.json lands in, the store. No-op for a sandbox KB_DIR."""
    if Path(kb_sources.read_root()) == Path(config.KB_DIR): return
    from operator_ai import knowledge_store as ks
    n = ks.sync(ks.Store(config.KNOWLEDGE_STORE), only=["kb", "haynes"]); print(f"knowledge store sync ({note}): {n} new versions")

def snapshot():
    # superseded.json: older copies of a video replaced by a better source (operator_ai/youtube_mac.py) stay out of ACTIVE
    sup = kb_sources.superseded()
    return {cid: {m["id"]: m["file"] for m in kb_sources.read_manifest(cid) if m.get("status") == "ok" and m["id"] not in sup.get(cid, {})}
            for cid in kb_sources.CORPORA}

def load_reuse():
    """Vectors of the currently live index (legacy index.pkl or the active snapshot), keyed by (chunk id, text length)."""
    import numpy as np
    from operator_ai import embeddings, index
    for p in index.cache_files():   # P0-08: .ix1.npz, or a legacy file through the restricted reader; never plain pickle
        try:
            chunks = index.read_any(p).chunks; e = embeddings.EMB_DIR / f"emb_{embeddings._key(chunks)}.npy"
            if e.exists():
                m = np.load(e)
                for c, v in zip(chunks, m): embeddings.REUSE.setdefault((c.id, len(c.text)), v)
        except Exception as ex:
            print("skip", p.name, ex)
    print(f"reusable vectors: {len(embeddings.REUSE)}")

def prebuild(third_party):
    config.KB_THIRD_PARTY_PUBLIC = third_party
    from operator_ai import index, embeddings
    index._SIG["t"] = 0; index._INDEX = None
    t = time.time(); ix = index.get_index(rebuild=False); n = len(ix.chunks)
    embeddings._mat = None; embeddings._for = None
    m, _ = embeddings.vectors(build=True)
    # Large corpora (> OPERATOR_KB_INLINE_MAX) defer embeddings to scripts/kb_pack.py; still promote the snapshot.
    shape = getattr(m, "shape", None)
    if shape is None:
        print(f"third_party={third_party}: {n} chunks, index sig {ix.sig}, embeddings deferred to kb_pack.py in {time.time() - t:.0f}s")
    else:
        print(f"third_party={third_party}: {n} chunks, index sig {ix.sig}, embeddings {shape} in {time.time() - t:.0f}s")

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--with-third-party", action="store_true"); ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    if not a.dry_run: store_sync("before snapshot")
    snap = snapshot()
    print({k: len(v) for k, v in snap.items()})
    if a.dry_run: raise SystemExit
    # pre-build against the snapshot first; only then promote it (the running app only ever sees a ready snapshot)
    load_reuse()
    kb_sources._ACTIVE_OVERRIDE = snap
    prebuild(False)
    if a.with_third_party: prebuild(True)
    tmp = kb_sources.active_write_path().with_suffix(".staging"); tmp.write_text(json.dumps(snap)); tmp.replace(kb_sources.active_write_path())
    store_sync("promote ACTIVE.json")
    print("promoted", kb_sources.active_write_path(), "->", kb_sources.active_path())
