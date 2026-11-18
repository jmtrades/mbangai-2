"""P6 item 10: $0 diagnosis of the member visual path on THIS box (no model call, writes nothing).
Prints: library licence state, knowledge-store head, visual notes in the read view, stills hydrated vs LFS pointers, and per eval
question whether a showable still is reached (and why not).  Usage (Render shell, as the app user):
  setpriv --reuid=10001 --regid=10001 --clear-groups /app/.venv/bin/python /app/scripts/visual_doctor.py"""
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "evals" / "visual"))

def main():
    from operator_ai import config, library_licences, kb_sources
    import run_visual_eval as ev
    ks = Path(config.KNOWLEDGE_STORE)
    act = kb_sources.active_ids().get("ads_library", {})
    blobs = ks / "blobs"; n_ptr = n_real = 0
    try:
        import sqlite3
        c = sqlite3.connect(f"file:{(ks / 'index.sqlite').as_posix()}?mode=ro", uri=True)
        shas = [r[0].split(":", 2)[2] for r in c.execute("select distinct rid from records where rid like 'haynes:frame:%' limit 400")]
        c.close()
    except Exception as e:
        shas = []; print("index.sqlite not readable:", type(e).__name__)
    for h in shas:
        p = blobs / h[:2] / h
        try: head = p.open("rb").read(64)
        except OSError: continue
        if head.startswith(b"version https://git-lfs"): n_ptr += 1
        else: n_real += 1
    try: view = Path(config.STORE_VIEW).resolve().name
    except OSError: view = "?"
    print(json.dumps({"licences": {s: library_licences.licensed(s) for s in library_licences.SOURCES}, "store": str(ks), "view": view,
                      "ads_library_active": len(act), "visual_active": sum(1 for k in act if k.startswith("visual-")),
                      "stills_sampled": len(shas), "stills_hydrated": n_real, "stills_lfs_pointer": n_ptr}, indent=1))
    from operator_ai import library_licences as _ll
    print("library_health:", json.dumps(_ll.library_health()))   # FINAL A1: read_root + ads_library/visual counts + problems
    rd = ev.stills_ready()
    for r in rd["rows"]: print(r)
    print(f"READY {rd['ready']}/24 (bar {rd['needed']})" + (f": {rd['why']}" if rd["why"] else ""))
    return 0 if rd["ready"] >= rd["needed"] else 1

if __name__ == "__main__":
    sys.exit(main())
