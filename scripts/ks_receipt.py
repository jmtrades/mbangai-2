"""Read-only raw-byte integrity receipt for the knowledge store (no writes under data/knowledge_store).

Checks, on raw bytes with no line-ending normalisation:
- ledger.jsonl SHA-256, line count, hash chain (knowledge_store.verify_chain), head hash;
- every blob referenced by a ledger put: exists, SHA-256(raw bytes) == file name;
- every view file listed in views/<commit>/.view.json: exists, SHA-256 == recorded blob hash;
- files present in the view directory but not listed in .view.json (expected: only .complete and .view.json);
- views/current: kind (symlink / junction / directory / text file) and resolved target;
- Git LFS: each tracked LFS path's SHA-256 == the pointer oid in HEAD, and its size == pointer size;
- Git: which store paths differ from HEAD in the working tree (runtime files) and whether HEAD differs from a base commit.
Usage: python scripts/ks_receipt.py [--base <commit>] [--out receipt.json]
"""
import argparse, hashlib, json, os, subprocess, sys, time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
STORE = Path(os.environ.get("OPERATOR_KNOWLEDGE_STORE", REPO / "data" / "knowledge_store"))

def sha(p, bs=1 << 20):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(bs), b""): h.update(b)
    return h.hexdigest()

def git(*a):
    return subprocess.run(["git", *a], cwd=REPO, capture_output=True, text=True, encoding="utf-8").stdout

def link_kind(p):
    if p.is_symlink(): return "symlink", os.readlink(p)
    if os.name == "nt" and p.is_dir():
        try:
            if p.is_junction(): return "junction", os.readlink(p)
        except (AttributeError, OSError): pass
    if p.is_dir(): return "directory", None
    if p.is_file(): return "file", p.read_text(errors="replace")[:200]
    return "missing", None

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--base"); ap.add_argument("--out"); a = ap.parse_args()
    from operator_ai.knowledge_store import verify_chain
    t0 = time.time(); r = {"store": str(STORE), "checked_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "problems": []}
    led = STORE / "ledger" / "ledger.jsonl"
    raw = led.read_bytes(); lines = raw.splitlines()
    entries = [json.loads(l) for l in lines if l.strip()]
    ok, msg, n = verify_chain(entries)
    r["ledger"] = {"sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw), "lines": len(lines), "chain_ok": ok, "chain_msg": msg,
                   "head": entries[-1]["h"] if entries else None, "puts": sum(e["op"] == "put" for e in entries),
                   "commits": sum(e["op"] == "commit" for e in entries), "crlf_bytes": raw.count(b"\r\n")}
    if not ok: r["problems"].append("ledger chain: " + msg)
    blobs = {e["blob"]: e["bytes"] for e in entries if e["op"] == "put"}
    bmiss, bbad, bsize = [], [], []
    for h, nb in blobs.items():
        p = STORE / "blobs" / h[:2] / h
        if not p.exists(): bmiss.append(h); continue
        if p.stat().st_size != nb: bsize.append(h)
        if sha(p) != h: bbad.append(h)
    on_disk = sum(1 for _ in (STORE / "blobs").glob("*/*"))
    r["blobs"] = {"referenced": len(blobs), "on_disk": on_disk, "missing": len(bmiss), "hash_mismatch": len(bbad), "size_mismatch": len(bsize),
                  "examples": (bmiss + bbad + bsize)[:5]}
    if bmiss or bbad or bsize: r["problems"].append("blobs")
    r["views"] = {}
    for vd in sorted(p for p in (STORE / "views").iterdir() if p.name != "current"):
        vj = vd / ".view.json"
        if not vj.exists(): r["views"][vd.name] = {"view_json": False}; continue
        files = json.loads(vj.read_text(encoding="utf-8"))["files"]
        bad = [rel for rel, h in files.items() if not (vd / rel).is_file() or sha(vd / rel) != h]
        present = {str(p.relative_to(vd)).replace(os.sep, "/") for p in vd.rglob("*") if p.is_file()}
        extra = sorted(present - set(files))
        r["views"][vd.name] = {"listed": len(files), "files_on_disk": len(present), "bad": len(bad), "bad_examples": bad[:5], "not_listed": extra}
        if bad: r["problems"].append(f"view {vd.name}: {len(bad)} bad")
        if set(extra) - {".complete", ".view.json"}: r["problems"].append(f"view {vd.name}: unexpected unlisted files")
    kind, target = link_kind(STORE / "views" / "current")
    r["views_current"] = {"kind": kind, "target": target, "git_records_as": git("ls-files", "-s", "--", "data/knowledge_store/views/current").split(" ")[0] or None,
                          "git_blob_text": git("show", "HEAD:data/knowledge_store/views/current").strip()}
    lfs = []
    for line in git("lfs", "ls-files", "-l").splitlines():
        oid, _, path = line.split(" ", 2); path = path.strip()
        ptr = git("show", f"HEAD:{path}"); size = next((int(x.split()[1]) for x in ptr.splitlines() if x.startswith("size ")), None)
        full = git("show", f"HEAD:{path}").split("sha256:")[1].split()[0] if "sha256:" in ptr else oid
        p = REPO / path; got = sha(p) if p.exists() else None
        lfs.append({"path": path, "pointer_oid": full, "pointer_size": size, "file_sha256": got, "file_size": p.stat().st_size if p.exists() else None,
                    "ok": got == full and p.stat().st_size == size})
    r["lfs"] = {"objects": len(lfs), "all_ok": all(x["ok"] for x in lfs), "items": lfs}
    if not r["lfs"]["all_ok"]: r["problems"].append("lfs")
    r["git"] = {"head": git("rev-parse", "HEAD").strip(), "worktree_changes_under_store": git("status", "--porcelain", "--", "data/knowledge_store").splitlines()}
    if a.base: r["git"]["committed_changes_since_base"] = git("diff", "--name-only", f"{a.base}..HEAD", "--", "data/knowledge_store").splitlines()
    r["ok"] = not r["problems"]; r["seconds"] = round(time.time() - t0, 1)
    out = json.dumps(r, indent=1)
    if a.out: Path(a.out).write_text(out, encoding="utf-8")
    print(json.dumps({k: r[k] for k in ("ok", "problems", "ledger", "blobs", "views_current", "seconds")}, indent=1))
    print("views:", {k: {kk: vv for kk, vv in v.items() if kk != "bad_examples"} for k, v in r["views"].items()})
    print("lfs:", r["lfs"]["objects"], "all_ok", r["lfs"]["all_ok"]); print("git:", r["git"])
    return 0 if r["ok"] else 1

if __name__ == "__main__": sys.exit(main())
