"""scale1: build the shared, memory-mapped KB pack (operator_ai/kbstore.py) and its embeddings for the CURRENT signature, in this one
separate process, so app workers never do it in their own heap. Safe to run any time: exits at once if another build holds the lock or
everything is already built. Reuses vectors of unchanged chunks (same id + text) from earlier packs / embeddings, so only new chunks are
embedded. Zero AI calls (local CPU model). Usage: PYTHONPATH=. .venv/bin/python scripts/kb_pack.py [--no-embed] [--why TEXT]"""
import argparse, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("MALLOC_ARENA_MAX", "2"); os.environ["OPERATOR_KB_BUILDER"] = "off"
import numpy as np
from operator_ai import config, index, kbstore, embeddings

def reuse_vectors(ix, key):
    """{(chunk id, text length): vector} from every older pack whose embeddings exist."""
    for d in sorted(config.DATA_DIR.glob("kbpack_*"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            pk = kbstore.PackedIndex(d)
            if not pk.emb_key or pk.emb_key == key: continue
            e = embeddings.EMB_DIR / f"emb_{pk.emb_key}.npy"
            if not e.exists(): continue
            m = np.load(e, mmap_mode="r"); ids = pk.cols["id"]; tx = pk.cols["text"]
            for i in range(pk.N): embeddings.REUSE.setdefault((ids.get(i), len(tx.get(i))), np.array(m[i]))
        except Exception as ex: print("reuse skip", d.name, type(ex).__name__, ex)
    return len(embeddings.REUSE)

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
            ix = index._owner_index_heap(sig)
        except FileNotFoundError as e:
            if attempt == 2:
                raise
            print(time.strftime("%F %T"), "kb_pack: missing file during build, retry once:", e)
            time.sleep(2); index._SIG["t"] = 0; sig = index.signature()
            print(time.strftime("%F %T"), f"kb_pack retry sig={sig} why={a.why}")
            continue
        key = embeddings._key(ix.chunks)
        kbstore.write(ix, config.DATA_DIR, sig, emb_key=key); print(f"pack written: {len(ix.chunks)} chunks in {time.time()-t0:.0f}s")
        del ix; import gc; gc.collect()
        break
    pk = kbstore.PackedIndex(kbstore.pack_dir(config.DATA_DIR, sig)); key = pk.emb_key
    out = embeddings.EMB_DIR / f"emb_{key}.npy"
    if a.no_embed or out.exists(): print("embeddings:", "skipped" if a.no_embed else "already built", out.name); return 0
    reuse_vectors(pk, key)
    ids, tx, ti = pk.cols["id"], pk.cols["text"], pk.cols["title"]
    hit = sum(1 for i in range(pk.N) if (ids.get(i), len(tx.get(i))) in embeddings.REUSE)
    if hit < pk.N * 0.5: legacy_reuse()
    m = np.zeros((pk.N, 384), dtype=np.float32); todo = []
    for i in range(pk.N):
        v = embeddings.REUSE.get((ids.get(i), len(tx.get(i))))
        if v is not None: m[i] = v
        else: todo.append(i)
    print(f"reused {pk.N-len(todo)}/{pk.N} vectors; embedding {len(todo)}")
    B = 2048
    for s in range(0, len(todo), B):
        part = todo[s:s + B]
        texts = [f"{ti.get(i)}. {tx.get(i)}"[:1500] for i in part]
        new = np.array(list(embeddings.model().embed(texts, batch_size=int(os.environ.get("OPERATOR_EMB_BATCH", "16")))), dtype=np.float32)
        new /= np.linalg.norm(new, axis=1, keepdims=True) + 1e-9; m[part] = new
        print(f"  {min(s+B, len(todo))}/{len(todo)}", flush=True)
    embeddings.save_atomic(out, m)
    print(time.strftime("%F %T"), f"kb_pack done: {out.name} {m.shape} in {time.time()-t0:.0f}s"); return 0

if __name__ == "__main__": sys.exit(main())
