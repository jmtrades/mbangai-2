"""scale1: build the shared, memory-mapped KB pack (operator_ai/kbstore.py) and its embeddings for the CURRENT signature, in this one
separate process, so app workers never do it in their own heap. Safe to run any time: exits at once if another build holds the lock or
everything is already built. Reuses vectors of unchanged chunks (same id + text) from earlier packs / embeddings, so only new chunks are
embedded. Zero AI calls (local CPU model). Usage: PYTHONPATH=. .venv/bin/python scripts/kb_pack.py [--no-embed] [--why TEXT]"""
import argparse, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("MALLOC_ARENA_MAX", "2"); os.environ["OPERATOR_KB_BUILDER"] = "off"
import numpy as np
from operator_ai import config, corpus, index, kbstore, embeddings

def reuse_vectors(pk, key, m, filled):
    """B-02: copy the vectors of unchanged chunks (same id + text length) from every older pack whose embeddings exist straight into
    m (this pack's matrix, row for row). Before, each one was copied into a Python dict first (~158k small arrays held twice)."""
    ids, tx = pk.cols["id"], pk.cols["text"]
    want = {(ids.get(i), len(tx.get(i))): i for i in range(pk.N)}
    for d in sorted(config.DATA_DIR.glob("kbpack_*"), key=lambda p: p.stat().st_mtime, reverse=True):
        if filled.all(): break
        try:
            if d.name.endswith(".tmp") or not (d / "meta.json").exists(): continue
            old = kbstore.PackedIndex(d)
            if not old.emb_key or old.emb_key == key: continue
            e = embeddings.EMB_DIR / f"emb_{old.emb_key}.npy"
            if not e.exists(): continue
            mm = np.load(e, mmap_mode="r"); oids = old.cols["id"]; otx = old.cols["text"]
            for i in range(min(old.N, mm.shape[0])):
                j = want.get((oids.get(i), len(otx.get(i))))
                if j is not None and not filled[j]: m[j] = mm[i]; filled[j] = True
            del mm, old
        except Exception as ex: print("reuse skip", d.name, type(ex).__name__, ex)
    return int(filled.sum())

def legacy_reuse(limit=2):
    """Older embeddings that have no pack: match them through the newest cached indexes (heavy; only in this process).
    P0-08: read through index.read_any (the .ix1.npz form, or a legacy file through the restricted reader); never plain pickle."""
    import gc
    n = 0
    for p in index.cache_files()[:6]:
        try:
            chunks = index.read_any(p).chunks; e = embeddings.EMB_DIR / f"emb_{embeddings._key(chunks)}.npy"
            if e.exists():
                m = np.load(e, mmap_mode="r")
                for c, v in zip(chunks, m): embeddings.REUSE.setdefault((c.id, len(c.text)), np.array(v))
                n += 1
            del chunks; gc.collect()
            if n >= limit: break
        except Exception as ex: print("legacy skip", p.name, type(ex).__name__, ex)

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--no-embed", action="store_true"); ap.add_argument("--why", default="manual"); a = ap.parse_args()
    t0 = time.time()
    fd = kbstore.build_lock(config.DATA_DIR)
    if fd is None:
        # Do not treat a lock miss as success: ingest used to exit here and leave the live app on a stale index.
        print(time.strftime("%F %T"), "kb_pack: another build holds the lock; waiting")
        for i in range(60):
            time.sleep(10)
            index._SIG["t"] = 0
            if kbstore.exists(config.DATA_DIR, index.signature()):
                print(time.strftime("%F %T"), "kb_pack: current signature already packed while waiting")
                return 0
            fd = kbstore.build_lock(config.DATA_DIR)
            if fd is not None:
                break
        else:
            print(time.strftime("%F %T"), "kb_pack: timed out waiting for lock")
            return 1
    index._SIG["t"] = 0; sig = index.signature()
    print(time.strftime("%F %T"), f"kb_pack start sig={sig} why={a.why}")
    for attempt in (1, 2):
        if kbstore.exists(config.DATA_DIR, sig):
            break
        try:
            # B-02: streamed straight from the documents into the pack; never the whole Index (a Counter per chunk) in this heap
            _, n, key = kbstore.write_stream(corpus.iter_chunks(), config.DATA_DIR, sig, log=lambda s: print(s, flush=True))
        except FileNotFoundError as e:
            if attempt == 2:
                raise
            print(time.strftime("%F %T"), "kb_pack: missing file during build, retry once:", e)
            time.sleep(2); index._SIG["t"] = 0; sig = index.signature()
            print(time.strftime("%F %T"), f"kb_pack retry sig={sig} why={a.why}")
            continue
        print(time.strftime("%F %T"), f"INFO kb_pack pack written: sig={sig} chunks={n} build_s={time.time()-t0:.0f} peak_rss_mb={kbstore.peak_rss_mb()}", flush=True)
        import gc; gc.collect(); kbstore.trim()
        break
    pk = kbstore.PackedIndex(kbstore.pack_dir(config.DATA_DIR, sig)); key = pk.emb_key
    out = embeddings.EMB_DIR / f"emb_{key}.npy"
    if a.no_embed or out.exists(): print("embeddings:", "skipped" if a.no_embed else "already built", out.name); return 0
    m = np.zeros((pk.N, 384), dtype=np.float32); filled = np.zeros(pk.N, dtype=bool)
    reuse_vectors(pk, key, m, filled)
    ids, tx, ti = pk.cols["id"], pk.cols["text"], pk.cols["title"]
    if filled.sum() < pk.N * 0.5:
        legacy_reuse()
        for i in np.nonzero(~filled)[0].tolist():
            v = embeddings.REUSE.get((ids.get(i), len(tx.get(i))))
            if v is not None: m[i] = v; filled[i] = True
        embeddings.REUSE.clear()
    todo = np.nonzero(~filled)[0].tolist()
    print(f"reused {pk.N-len(todo)}/{pk.N} vectors; embedding {len(todo)}")
    B = 2048
    for s in range(0, len(todo), B):
        part = todo[s:s + B]
        texts = [f"{ti.get(i)}. {tx.get(i)}"[:1500] for i in part]
        new = np.array(list(embeddings.model().embed(texts, batch_size=int(os.environ.get("OPERATOR_EMB_BATCH", "16")))), dtype=np.float32)
        new /= np.linalg.norm(new, axis=1, keepdims=True) + 1e-9; m[part] = new
        print(f"  {min(s+B, len(todo))}/{len(todo)}", flush=True)
    embeddings.save_atomic(out, m)
    print(time.strftime("%F %T"), f"kb_pack done: {out.name} {m.shape} in {time.time()-t0:.0f}s peak_rss_mb={kbstore.peak_rss_mb()}"); return 0

if __name__ == "__main__": sys.exit(main())
