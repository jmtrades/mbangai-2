"""Load the programme-library visual notes + key-frame stills from a staging pack into a knowledge store (CLAUDE_VISUAL_PROMPT 16 Nov).

Reconstructed on the Windows box from the record shape in the brief (the pack's own load_visual_knowledge.py was not on this machine);
the work is done by operator_ai.visual_knowledge.ingest_haynes_visual, which keeps the pack's rails: read-only on the pack and the
frames tree, never writes under the protected trees (knowledge_store.VISUAL_FORBIDDEN), 10 GB free-disk floor, and refuses a primary
store (data/knowledge_store) unless --ingest-checkout on a jmtrades/mbangai-2 checkout.

  python scripts/load_visual_knowledge.py --dry-run --pack <pack> [--frames-root <visual tree>] [--store <store, read-only>]
  python scripts/load_visual_knowledge.py --apply --store <temp store> --copy-from <a store COPY, never the live/repo store> --pack <pack>
  python scripts/load_visual_knowledge.py --apply --store data/knowledge_store --ingest-checkout --pack <pack> --frames-root <tree>

--copy-from copies ledger + index + STATE into an empty --store and hard-links the blobs (no views), like the pack's dry run."""
import argparse, json, os, shutil, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from operator_ai import knowledge_store as ks, visual_knowledge as vk   # noqa: E402

def copy_store(src, dst):
    src, dst = Path(src), Path(dst)
    if dst.exists() and any(dst.iterdir()): raise SystemExit(f"--store {dst} is not empty; --copy-from needs an empty target")
    vk.guard_store(dst)
    (dst / "ledger").mkdir(parents=True, exist_ok=True)
    for rel in ("ledger/ledger.jsonl", "index.sqlite", "STATE.json"):
        if (src / rel).exists(): shutil.copyfile(src / rel, dst / rel)
    n = 0
    for p in (src / "blobs").glob("??/*"):
        q = dst / "blobs" / p.parent.name / p.name; q.parent.mkdir(parents=True, exist_ok=True)
        try: os.link(p, q)
        except OSError: shutil.copyfile(p, q)
        n += 1
    return n

def main(argv=None):
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True); g.add_argument("--dry-run", action="store_true"); g.add_argument("--apply", action="store_true")
    ap.add_argument("--pack", required=True); ap.add_argument("--store"); ap.add_argument("--copy-from"); ap.add_argument("--frames-root")
    ap.add_argument("--ingest-checkout", action="store_true"); ap.add_argument("--no-view", action="store_true")
    a = ap.parse_args(argv)
    if a.apply and not a.store: ap.error("--apply needs --store")
    st = ks.Store(a.store) if a.store else ks.Store(Path(a.pack) / ".dry-run-store-unused")
    if a.copy_from:
        if not a.apply: ap.error("--copy-from is for --apply")
        print(json.dumps({"copied_blobs": copy_store(a.copy_from, a.store)}))
    r = vk.ingest_haynes_visual(a.pack, st, frames_root=a.frames_root, allow_primary=a.ingest_checkout, dry_run=a.dry_run,
                                build_view=not a.no_view)
    if a.apply and r.get("ok"):
        r["ledger_verify"] = ks.verify_chain(list(st.read_ledger()))
    r["no_transcript"] = r.get("no_transcript", [])[:50]
    print(json.dumps(r, indent=1, default=str))
    return 0 if r.get("ok") else 2

if __name__ == "__main__":
    sys.exit(main())
