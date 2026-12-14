#!/usr/bin/env python3
"""Knowledge-store hydration check (Package 43). Run BEFORE the app starts; read-only; exit 0 only when the store is usable.

The store location comes from $OPERATOR_KNOWLEDGE_STORE (documented default: <repo>/data/knowledge_store). No deployment path
is assumed. It checks:
  1. the ledger exists, every line parses, the hash chain head is recorded, and (when git is available) whether the ledger
     equals the committed pin (git HEAD:data/knowledge_store/ledger/ledger.jsonl);
  2. the read view views/current resolves to a complete view (.complete + .view.json) and every file the view lists is there
     (with --deep: and its sha256 equals the blob it was built from);
  3. counts: ledger entries, view files and blobs, each against an optional expected value
     (--expect-entries / --expect-view-files / --expect-blobs, or OPERATOR_KS_EXPECT_ENTRIES / _VIEW_FILES / _BLOBS);
  4. the Git LFS payloads: the list comes from `git lfs ls-files --long` (full sha256 oids), else from the
     filter=lfs lines of .gitattributes (the store is content-addressed, so the file name IS the sha256). Each payload must
     exist, must NOT still be an LFS pointer file, and must hash to its oid. The count must equal --expect-lfs
     (default OPERATOR_KS_EXPECT_LFS, else 8, the number of LFS payloads committed today). When the store is mounted
     outside a git checkout (the container), OPERATOR_KS_LFS_LIST names the .gitattributes file to read instead.

Usage: python scripts/ks_hydration_check.py [--store DIR] [--deep] [--json] [--skip-lfs-hash] [--trust-stamp]
Never writes to the store. Prints a JSON report with --json.

--trust-stamp / OPERATOR_KS_TRUST_STAMP=1 (14 Dec, deploy downtime): the 8 LFS payloads are about 1 GB and were hashed on every
start. A payload whose sha256 matched is recorded in a stamp BESIDE the store (<store>.lfs_verified.json: oid, size, mtime). On a
later start a payload with the same oid, size and mtime is not hashed again ("ok (verified earlier, unchanged)"); a new, replaced
or touched file is hashed as before. Without the flag nothing changes. The daily store verify (operator_ai/upkeep.py) still reads
every byte."""
import argparse, hashlib, json, os, re, subprocess, sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DEFAULT_STORE = REPO / "data" / "knowledge_store"
LFS_POINTER_PREFIX = b"version https://git-lfs"
DEFAULT_EXPECT_LFS = 8
# Option B (16 Nov 2026): .gitattributes LFS lines AFTER this marker are OPTIONAL at start (the programme-library key-frame stills;
# operator_ai/visual_knowledge falls back to text while one is still a pointer). They are reported, never block the start, are not
# hashed here, and do not count towards --expect-lfs. scripts/visual_lfs_rules.py writes them; keep that section last in the file.
OPTIONAL_MARKER = "# visual-frame stills: optional at start (visual_knowledge falls back to text)"


def store_root(explicit=None):
    return Path(explicit or os.environ.get("OPERATOR_KNOWLEDGE_STORE") or DEFAULT_STORE)


def sha_file(p, bufsize=1 << 20):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(bufsize), b""):
            h.update(b)
    return h.hexdigest()


def _git(args, cwd):
    try:
        r = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, timeout=120)
        return r.stdout if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def ledger_head(store):
    """(entries, last_seq, last_hash, last_commit_id, sha256_of_ledger_file, problems) - read-only."""
    p = Path(store) / "ledger" / "ledger.jsonl"
    probs = []
    if not p.is_file():
        return 0, None, None, None, None, [f"no ledger at {p.name}"]
    n, last, last_commit = 0, None, None
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for raw in f:
            h.update(raw)
            if not raw.strip():
                continue
            try:
                e = json.loads(raw)
            except ValueError:
                probs.append(f"ledger line {n + 1} is not JSON"); break
            n += 1; last = e
            if e.get("op") == "commit":
                last_commit = e.get("id")
    return n, (last or {}).get("seq"), (last or {}).get("h"), last_commit, h.hexdigest(), probs


def ledger_hash_at(store, seq):
    """The entry hash recorded at `seq` in this store's ledger, or None."""
    p = Path(store) / "ledger" / "ledger.jsonl"
    if not p.is_file():
        return None
    with open(p, "rb") as f:
        for raw in f:
            if not raw.strip():
                continue
            try:
                e = json.loads(raw)
            except ValueError:
                return None
            if e.get("seq") == seq:
                return e.get("h")
    return None


def committed_pin(store, repo=REPO):
    """Pointer to the committed pin of the ledger: git HEAD, the committed ledger blob id, and whether the working ledger equals it."""
    store = Path(store).resolve()
    try:
        rel = (store / "ledger" / "ledger.jsonl").relative_to(Path(repo).resolve()).as_posix()
    except ValueError:
        return {"git": False, "reason": "store is outside the repository"}
    head = _git(["rev-parse", "HEAD"], repo)
    blob = _git(["rev-parse", f"HEAD:{rel}"], repo)
    work = _git(["hash-object", rel], repo)
    if not head or not blob:
        return {"git": False, "reason": "git or the committed ledger is unavailable"}
    b, w = blob.decode().strip(), (work or b"").decode().strip()
    return {"git": True, "head": head.decode().strip(), "ledger_path": rel, "ledger_blob": b, "working_ledger_blob": w or None,
            "ledger_matches_commit": bool(w) and w == b}


def lfs_payloads(store, repo=REPO):
    """[(relative_path, sha256_oid)] for the LFS payloads inside the store, plus where the list came from."""
    store = Path(store).resolve()
    listed = os.environ.get("OPERATOR_KS_LFS_LIST")      # e.g. /app/.gitattributes in the container, where the store is a mount
    try:
        store_rel = store.relative_to(Path(repo).resolve()).as_posix() + "/"
    except ValueError:
        if not listed:
            return [], "store is outside the repository and OPERATOR_KS_LFS_LIST is not set (no committed LFS list applies)"
        store_rel = os.environ.get("OPERATOR_KS_REPO_PATH", "data/knowledge_store").rstrip("/") + "/"
    out = None if listed else _git(["lfs", "ls-files", "--long"], repo)
    rows = []
    if out is not None:
        for line in out.decode("utf-8", "replace").splitlines():
            m = re.match(r"^([0-9a-f]{64}) [*-] (.+)$", line.strip())
            if m:
                rows.append((m.group(2), m.group(1)))
        src = "git lfs ls-files --long"
    else:
        ga = Path(listed) if listed else Path(repo) / ".gitattributes"
        src = f"{ga.name} (content-addressed names)"
        if ga.is_file():
            for line in ga.read_text(encoding="utf-8", errors="replace").splitlines():
                parts = line.split()
                if len(parts) >= 2 and "filter=lfs" in parts[1:]:
                    name = Path(parts[0]).name
                    if re.fullmatch(r"[0-9a-f]{64}", name):
                        rows.append((parts[0], name))
    rows = [(r, oid) for r, oid in rows if r.startswith(store_rel)]
    return [(r[len(store_rel):], oid) for r, oid in rows], src


def optional_oids(repo=REPO):
    """sha256 names of the LFS payloads listed after OPTIONAL_MARKER in .gitattributes (OPERATOR_KS_LFS_LIST in the container)."""
    listed = os.environ.get("OPERATOR_KS_LFS_LIST")
    ga = Path(listed) if listed else Path(repo) / ".gitattributes"
    out, on = set(), False
    if not ga.is_file():
        return out
    for line in ga.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.strip() == OPTIONAL_MARKER:
            on = True; continue
        parts = line.split()
        if on and len(parts) >= 2 and "filter=lfs" in parts[1:] and re.fullmatch(r"[0-9a-f]{64}", Path(parts[0]).name):
            out.add(Path(parts[0]).name)
    return out


def split_optional(rows, optional):
    """(required_rows, optional_rows) for [(rel, oid)]."""
    return [r for r in rows if r[1] not in optional], [r for r in rows if r[1] in optional]


def lfs_stamp_path(root):
    return Path(str(Path(root)).rstrip("/\\") + ".lfs_verified.json")


def _read_stamp(root):
    try:
        d = json.loads(lfs_stamp_path(root).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}


def _write_stamp(root, d):
    """Beside the store, never inside it. Best effort: when it cannot be written the next start hashes again."""
    try:
        tmp = lfs_stamp_path(root).with_suffix(".tmp")
        tmp.write_text(json.dumps(d, sort_keys=True), encoding="utf-8"); os.replace(tmp, lfs_stamp_path(root))
    except OSError: pass


def check(store=None, repo=REPO, deep=False, lfs_hash=True, expect=None, lfs_rows=None, optional=None, trust_stamp=False):
    """Returns the report dict; report['ok'] is the go/no-go. `lfs_rows` / `optional` (a set of oids) override the lists (tests).
    trust_stamp: skip the sha256 of an LFS payload already verified on an earlier run and unchanged since (same oid, size, mtime)."""
    root = store_root(store)
    stamp = _read_stamp(root) if (trust_stamp and lfs_hash and not deep) else {}
    stamp_new = {}
    expect = dict(expect or {})
    for k in ("entries", "view_files", "blobs"):
        if expect.get(k) is None and os.environ.get(f"OPERATOR_KS_EXPECT_{k.upper()}"):
            expect[k] = int(os.environ[f"OPERATOR_KS_EXPECT_{k.upper()}"])
    if expect.get("lfs") is None:
        expect["lfs"] = int(os.environ.get("OPERATOR_KS_EXPECT_LFS") or DEFAULT_EXPECT_LFS)
    rep = {"store": str(root), "ok": False, "problems": [], "warnings": [], "counts": {}, "expect": expect}
    P = rep["problems"]
    if not root.is_dir():
        P.append("knowledge store directory not found (set OPERATOR_KNOWLEDGE_STORE)"); return rep
    n, seq, h, cid, lsha, lp = ledger_head(root)
    P += lp
    rep["ledger"] = {"entries": n, "head_seq": seq, "head_hash": h, "last_commit": cid, "sha256": lsha}
    rep["pin"] = committed_pin(root, repo)
    if rep["pin"].get("git") and not rep["pin"].get("ledger_matches_commit"):
        rep["warnings"].append("working ledger differs from the committed pin (store moved ahead of, or away from, git HEAD)")
    # view
    cur = root / "views" / "current"
    vfiles = 0
    if not cur.exists():
        P.append("views/current does not resolve (missing junction/symlink, or a checkout replaced it with a text file)")
    elif not cur.is_dir():
        P.append("views/current is not a directory")
    else:
        vj, comp = cur / ".view.json", cur / ".complete"
        if not comp.exists() or not vj.exists():
            P.append("views/current is not a complete view (.complete/.view.json missing)")
        else:
            meta = json.loads(vj.read_text(encoding="utf-8"))
            files = meta.get("files", {})
            rep["view"] = {"commit": meta.get("commit"), "resolved": cur.resolve().name}
            if cid and meta.get("commit") and meta["commit"] != cid:
                rep["warnings"].append(f"view {meta['commit']} is not the ledger's last commit {cid} (rebuild the view)")
            missing, changed = [], []
            for rel, bh in files.items():
                fp = cur / rel
                if not fp.is_file():
                    missing.append(rel); continue
                vfiles += 1
                if deep and sha_file(fp) != bh:
                    changed.append(rel)
            if missing: P.append(f"{len(missing)} view files missing (e.g. {missing[0]})")
            if changed: P.append(f"{len(changed)} view files differ from their blobs (e.g. {changed[0]})")
            if not files: P.append("view lists no files")
    blobs = sum(1 for d in (root / "blobs").glob("*") if d.is_dir() for f in d.iterdir() if f.is_file()) if (root / "blobs").is_dir() else 0
    rep["counts"] = {"entries": n, "view_files": vfiles, "blobs": blobs}
    for k in ("entries", "view_files", "blobs"):
        if expect.get(k) is not None and rep["counts"][k] != expect[k]:
            P.append(f"count {k}={rep['counts'][k]} != expected {expect[k]}")
    if blobs == 0: P.append("no blobs")
    # LFS payloads
    rows, src = (lfs_rows, "given") if lfs_rows is not None else lfs_payloads(root, repo)
    rows, opt_rows = split_optional(rows, optional if optional is not None else optional_oids(repo))
    lfs = {"source": src, "expected": expect["lfs"], "found": len(rows), "files": []}
    ostate = {"listed": len(opt_rows), "hydrated": 0, "pointers": 0, "missing": 0}
    for rel, oid in opt_rows:   # optional stills: existence + pointer test only (no hashing at start; readers verify sha256 themselves)
        fp = root / rel
        if not fp.is_file(): ostate["missing"] += 1; continue
        with open(fp, "rb") as f: head = f.read(len(LFS_POINTER_PREFIX))
        ostate["pointers" if head == LFS_POINTER_PREFIX else "hydrated"] += 1
    lfs["optional"] = ostate
    if ostate["pointers"] or ostate["missing"]:
        rep["warnings"].append(f"{ostate['pointers'] + ostate['missing']} optional visual-frame still(s) not hydrated yet (answers fall back to text)")
    for rel, oid in rows:
        fp = root / rel
        item = {"path": rel, "oid": oid}
        if not fp.is_file():
            item["state"] = "missing"
        else:
            with open(fp, "rb") as f: head = f.read(len(LFS_POINTER_PREFIX))
            if head == LFS_POINTER_PREFIX:
                item["state"] = "pointer (not hydrated: run git lfs pull)"
            elif lfs_hash:
                st = fp.stat(); sig = {"oid": oid, "size": st.st_size, "mtime_ns": st.st_mtime_ns}
                if st.st_size > 0 and stamp.get(rel) == sig:
                    item["state"] = "ok (verified earlier, unchanged)"; stamp_new[rel] = sig
                else:
                    item["state"] = "ok" if sha_file(fp) == oid else "hash mismatch"
                    if item["state"] == "ok": stamp_new[rel] = sig
            else:
                item["state"] = "ok (size only)" if fp.stat().st_size > 0 else "empty"
        lfs["files"].append(item)
    bad = [x for x in lfs["files"] if not x["state"].startswith("ok")]
    if bad: P.append(f"{len(bad)} LFS payload(s) not hydrated/valid (e.g. {bad[0]['path']}: {bad[0]['state']})")
    if len(rows) != expect["lfs"]: P.append(f"LFS payload count {len(rows)} != expected {expect['lfs']}")
    if trust_stamp and lfs_hash and not deep and stamp_new != stamp: _write_stamp(root, stamp_new)
    rep["lfs"] = lfs
    rep["ok"] = not P
    return rep


def main(argv=None):
    ap = argparse.ArgumentParser(description="knowledge store hydration check (read-only)")
    ap.add_argument("--store"); ap.add_argument("--deep", action="store_true"); ap.add_argument("--json", action="store_true")
    ap.add_argument("--skip-lfs-hash", action="store_true", help="existence + not-a-pointer only (faster)")
    ap.add_argument("--expect-entries", type=int); ap.add_argument("--expect-view-files", type=int)
    ap.add_argument("--expect-blobs", type=int); ap.add_argument("--expect-lfs", type=int)
    ap.add_argument("--trust-stamp", action="store_true", help="do not re-hash an LFS payload verified on an earlier run and unchanged since")
    a = ap.parse_args(argv)
    trust = a.trust_stamp or (os.environ.get("OPERATOR_KS_TRUST_STAMP") or "").strip() == "1"
    rep = check(a.store, deep=a.deep, lfs_hash=not a.skip_lfs_hash, trust_stamp=trust,
                expect={"entries": a.expect_entries, "view_files": a.expect_view_files, "blobs": a.expect_blobs, "lfs": a.expect_lfs})
    if a.json:
        print(json.dumps(rep, indent=1))
    else:
        c = rep["counts"]
        print(f"knowledge store {'HYDRATED' if rep['ok'] else 'NOT READY'}: entries={c.get('entries')} view_files={c.get('view_files')} "
              f"blobs={c.get('blobs')} lfs={rep.get('lfs', {}).get('found')}/{rep['expect']['lfs']}")
        for p in rep["problems"]: print("  PROBLEM", p)
        for w in rep["warnings"]: print("  warning", w)
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
