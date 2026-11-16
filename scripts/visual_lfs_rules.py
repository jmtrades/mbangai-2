"""After a real visual ingest: route every key-frame still blob (kind visual-frame) through Git LFS so raw JPEGs never become plain Git
objects. Follows the existing per-blob pattern in .gitattributes (one line per blob path; existing blobs are never rewritten or
re-hashed). Idempotent: lines already present are skipped. Run BEFORE `git add data/knowledge_store`.

  python scripts/visual_lfs_rules.py [--store data/knowledge_store] [--check]

--check prints how many frame blobs still lack a rule and exits 1 if any do (use it as the pre-commit gate)."""
import argparse, sqlite3, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LINE = "data/knowledge_store/blobs/{a}/{h} filter=lfs diff=lfs merge=lfs -text"

def frame_blobs(store):
    c = sqlite3.connect(f"file:{(Path(store) / 'index.sqlite').as_posix()}?mode=ro", uri=True)
    try: return sorted({r[0] for r in c.execute("select blob from records where kind='visual-frame'")})
    finally: c.close()

def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("--store", default=str(ROOT / "data" / "knowledge_store")); ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    ga = ROOT / ".gitattributes"
    raw = ga.read_bytes().decode("utf-8")
    have = set(raw.splitlines())
    want = [LINE.format(a=h[:2], h=h) for h in frame_blobs(a.store)]
    missing = [w for w in want if w not in have]
    if a.check:
        print(f"{len(want)} frame blobs, {len(missing)} without an LFS rule"); return 1 if missing else 0
    if missing:
        # appended at the end: the "data/knowledge_store/** -text" line sets only -text, so filter=lfs from these lines still applies
        # whichever comes later; written LF with binary IO (the repo is LF)
        add = "".join(m + "\n" for m in missing)
        ga.write_bytes((raw if raw.endswith("\n") else raw + "\n").encode("utf-8") + add.encode("utf-8"))
    print(f"{len(want)} frame blobs; added {len(missing)} LFS rule(s)")
    return 0

if __name__ == "__main__":
    sys.exit(main())
