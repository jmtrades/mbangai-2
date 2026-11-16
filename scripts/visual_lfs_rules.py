"""After a real visual ingest: route every key-frame still blob (kind visual-frame) through Git LFS so raw JPEGs never become plain Git
objects. Follows the existing per-blob pattern in .gitattributes (one line per blob path; existing blobs are never rewritten or
re-hashed). Idempotent: lines already present are skipped. Run BEFORE `git add data/knowledge_store`.

  python scripts/visual_lfs_rules.py [--store data/knowledge_store] [--check]

--check prints how many frame blobs still lack a rule and exits 1 if any do (use it as the pre-commit gate)."""
import argparse, re, sqlite3, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LINE = "data/knowledge_store/blobs/{a}/{h} filter=lfs diff=lfs merge=lfs -text"
sys.path.insert(0, str(Path(__file__).resolve().parent))
from ks_hydration_check import OPTIONAL_MARKER as MARKER   # noqa: E402

def _after_marker_only_frames(text):
    tail = text.split(MARKER + "\n", 1)[1] if MARKER + "\n" in text else ""
    return all(re.fullmatch(r"data/knowledge_store/blobs/[0-9a-f]{2}/[0-9a-f]{64} filter=lfs diff=lfs merge=lfs -text", l) for l in tail.splitlines() if l.strip())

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
    if a.check and want and MARKER not in have:
        print(f"{len(want)} frame blobs, optional-stills marker missing"); return 1
    if a.check:
        print(f"{len(want)} frame blobs, {len(missing)} without an LFS rule"); return 1 if missing else 0
    if missing:
        # Option B: frame lines live in the LAST section of the file, under hc.OPTIONAL_MARKER, so the start check treats them as
        # optional (answers fall back to text while one is a pointer). The "data/knowledge_store/** -text" line above sets only
        # -text, so filter=lfs from these lines still applies. Written LF with binary IO (the repo is LF).
        head = raw if raw.endswith("\n") else raw + "\n"
        if MARKER not in head.splitlines(): head += "\n" + MARKER + "\n"
        elif head.splitlines()[-1] != MARKER and not _after_marker_only_frames(head): raise SystemExit("the optional-stills section must be the last part of .gitattributes")
        ga.write_bytes(head.encode("utf-8") + "".join(m + "\n" for m in missing).encode("utf-8"))
    print(f"{len(want)} frame blobs; added {len(missing)} LFS rule(s)")
    return 0

if __name__ == "__main__":
    sys.exit(main())
