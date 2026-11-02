"""Seed the course playbook store (DATA_DIR/capmap.db, table course_playbooks) from the capability inventory.

  python scripts/capmap_seed.py /workspace/launch-e2e/capmap/inventory.json [--no-emb]

The inventory is built from the read-only transcripts + SOPs (launch-e2e/capmap/build_inventory.py). Embeddings: bge-small (the app's local
model), title + description, normalised, stored float16 per row. Re-running replaces the table (idempotent)."""
import json, sys, time, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from operator_ai import capmap, config

def main(a):
    items = json.load(open(a[0]))
    emb = None
    if "--no-emb" not in a:
        import numpy as np
        from operator_ai import embeddings
        t0 = time.time()
        E = np.array(list(embeddings.model().embed([f"{x['title']}. {x.get('desc') or ''}"[:600] for x in items], batch_size=64)), dtype=np.float32)
        emb = E / np.linalg.norm(E, axis=1, keepdims=True)
        print(f"embedded {len(items)} in {time.time() - t0:.0f}s")
    n = capmap.seed(items, emb, version=int(time.time()))
    print(f"seeded {n} playbooks into {capmap.DB()}", json.dumps(capmap.stats()["by_category"]))

if __name__ == "__main__": main(sys.argv[1:])
