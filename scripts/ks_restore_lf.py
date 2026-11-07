"""Restore byte-exact knowledge-store files that Git's autocrlf mutated on this Windows checkout.

Only rewrites a file when (a) it contains CRLF and (b) the CRLF->LF form hashes to the content address Git holds
for that path (git show HEAD:path).  Nothing is deleted; nothing whose committed content isn't reproduced is touched.
Usage: python ks_restore_lf.py <repo> [--apply]
"""
import hashlib, os, subprocess, sys

repo = sys.argv[1]; apply = "--apply" in sys.argv
os.chdir(repo)
paths = subprocess.run(["git", "ls-files", "-z", "data/knowledge_store"], capture_output=True, check=True).stdout.split(b"\0")
paths = [p.decode() for p in paths if p]
# committed blob ids for every tracked path, one batch
ls = subprocess.run(["git", "ls-files", "-s", "-z", "data/knowledge_store"], capture_output=True, check=True).stdout.split(b"\0")
blob_of = {}
for e in ls:
    if not e: continue
    meta, path = e.decode().split("\t", 1); blob_of[path] = meta.split()[1]
fixed = skipped = clean = missing = 0; bad = []
for p in paths:
    if not os.path.exists(p) or os.path.isdir(p): missing += 1; continue
    with open(p, "rb") as f: b = f.read()
    if b"\r\n" not in b: clean += 1; continue
    n = b.replace(b"\r\n", b"\n")
    want = blob_of.get(p)
    git_sha_n = hashlib.sha1(b"blob %d\0" % len(n) + n).hexdigest()
    if git_sha_n != want:
        git_sha_raw = hashlib.sha1(b"blob %d\0" % len(b) + b).hexdigest()
        if git_sha_raw == want: clean += 1; continue      # committed with CRLF: correct as is
        skipped += 1; bad.append(p); continue
    if apply:
        tmp = p + ".lfrestore"
        with open(tmp, "wb") as f: f.write(n)
        os.replace(tmp, p)
    fixed += 1
print(f"tracked={len(paths)} already_exact={clean} restored={'' if apply else 'would restore '}{fixed} skipped_unverifiable={skipped} missing={missing}")
if bad: print("unverifiable (left untouched):", bad[:10])
