"""Promote the programme-library visual notes into the live KB snapshot (ACTIVE.json) THROUGH THE KNOWLEDGE STORE, for a checkout
that has no data/kb write side (e.g. the Windows box). scripts/kb_build.py is the normal path, but it writes data/kb/ACTIVE.json and then
re-syncs the store from source trees that only exist on the Linux box (and prunes old views, which are committed here).

What it does (append-only, no AI, no network):
  1. reads the current ACTIVE.json from the store's read view and the ads-library manifest in the same view;
  2. adds ONLY the manifest rows with doc_type "visual" and status ok to ACTIVE["ads_library"] ({id: file}); nothing else changes;
  3. stages that as a new version of the store record kb:ACTIVE.json (same source / authorship / kind / view / cite as before),
     commits, and builds the read view (views/current). No views are pruned.
Idempotent: when every visual row is already promoted it stages nothing.

  python scripts/kb_promote_visual.py [--store data/knowledge_store] [--dry-run]"""
import argparse, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from operator_ai import knowledge_store as ks   # noqa: E402

RID, VIEW, CORPUS = "kb:ACTIVE.json", "kb/ACTIVE.json", ks.LIBRARY_CORPUS

def promote(store_root=None, dry_run=False):
    st = ks.Store(store_root or ks.ROOT).init()
    with st.lock():
        rec, data = st.get(RID)
        act = json.loads(data.decode("utf-8"))
        _, man = st.get("haynes:manifest")
        rows = [json.loads(l) for l in man.decode("utf-8").splitlines() if l.strip()]
        vis = {r["id"]: r["file"] for r in rows if r.get("doc_type") == "visual" and r.get("status") == "ok"}
        lib = dict(act.get(CORPUS) or {})
        add = {k: v for k, v in vis.items() if lib.get(k) != v}
        out = {"visual_rows": len(vis), "newly_promoted": len(add), "ads_library_before": len(lib), "commit": None}
        if not add or dry_run: return out
        lib.update(add); act[CORPUS] = lib
        batch = []
        st.stage(batch, RID, json.dumps(act).encode("utf-8"), source=rec["source"], authorship=rec["authorship"], kind=rec["kind"],
                 title=rec["title"], view=VIEW, origin=rec["origin"], mtime=rec["mtime"], cite=json.loads(rec["cite"] or "{}"),
                 meta={"reason": f"promote {len(add)} visual notes (kb_promote_visual.py)"})
        c = st.commit(batch, note=f"promote {len(add)} visual notes into ACTIVE.json")
        out.update(commit=c["id"], ads_library_after=len(lib))
    st.build_view()
    return out

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--store"); ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    print(json.dumps(promote(a.store, a.dry_run), indent=1))
