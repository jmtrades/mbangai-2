"""Recreate knowledge-store files that are missing from the working tree from the committed Git objects (byte-exact).

Only paths `git ls-files -d` reports as deleted under data/knowledge_store are written; existing files are never touched.
Usage: python ks_restore_from_git.py <repo> [--apply]
"""
import os, subprocess, sys

repo = sys.argv[1]; apply = "--apply" in sys.argv
os.chdir(repo)
deleted = [p for p in subprocess.run(["git", "ls-files", "-d", "-z", "data/knowledge_store"], capture_output=True, check=True).stdout.decode().split("\0") if p]
entries = {}
for e in subprocess.run(["git", "ls-files", "-s", "-z", "data/knowledge_store"], capture_output=True, check=True).stdout.decode().split("\0"):
    if not e: continue
    meta, path = e.split("\t", 1); mode, sha, _stage = meta.split()
    entries[path] = (mode, sha)
print(f"deleted tracked paths: {len(deleted)}")
if not apply:
    print("dry run; pass --apply to write"); sys.exit(0)
proc = subprocess.Popen(["git", "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
written = skipped = 0
for p in deleted:
    mode, sha = entries[p]
    if mode == "120000": skipped += 1; continue          # symlink entry (views/current): not recreated here
    if os.path.exists(p): skipped += 1; continue
    proc.stdin.write((sha + "\n").encode()); proc.stdin.flush()
    head = proc.stdout.readline().decode().split()
    if len(head) < 3 or head[1] != "blob": raise SystemExit(f"unexpected object for {p}: {head}")
    size = int(head[2]); data = proc.stdout.read(size); proc.stdout.read(1)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".restore"
    with open(tmp, "wb") as f: f.write(data)
    os.replace(tmp, p); written += 1
proc.stdin.close(); proc.wait()
print(f"written={written} skipped={skipped}")
