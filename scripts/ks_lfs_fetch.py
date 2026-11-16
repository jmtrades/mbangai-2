#!/usr/bin/env python3
"""Replace Git LFS pointer files in the knowledge store with their real payloads (container first boot).

A hosted build can receive the repository without its LFS payloads (the clone leaves the small pointer files in place).
The store is content-addressed, so each payload's file name is its sha256. This script finds every listed payload that is
still a pointer, asks the Git LFS batch API for a download link, streams the payload to a temporary file, checks its
sha256 and size, and only then moves it into place. Payloads that are already real files are left alone, so it is a no-op
on a hydrated store and safe to run on every start.

Settings (names only):
  OPERATOR_KNOWLEDGE_STORE   the store (default <repo>/data/knowledge_store)
  OPERATOR_KS_LFS_LIST       .gitattributes to read the payload list from (default <repo>/.gitattributes)
  OPERATOR_KS_LFS_REPO       the repository URL the LFS objects live in (default https://github.com/jmtrades/mbangai-2.git)
  OPERATOR_KS_LFS_TOKEN      a read-only token for that repository; needed only when a pointer must be fetched

Exit 0: nothing to fetch, or every pointer was replaced and verified. Exit 1: a pointer remains. Never prints the token.
Optional payloads (listed after ks_hydration_check.OPTIONAL_MARKER: the visual-frame stills) are skipped by the default run and
fetched by --optional-only in batches of 100, best effort, always exit 0 (deploy/entrypoint.sh runs it in the background).
Usage: python scripts/ks_lfs_fetch.py [--store DIR] [--dry-run] [--optional-only]"""
import argparse, base64, hashlib, json, os, re, sys, tempfile, urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ks_hydration_check as hc   # same payload list and pointer test as the start check

DEFAULT_REPO = "https://github.com/jmtrades/mbangai-2.git"
LFS_JSON = "application/vnd.git-lfs+json"


def pointer_info(path):
    """(oid, size) if `path` is an LFS pointer file, else None."""
    p = Path(path)
    if not p.is_file() or p.stat().st_size > 1024:
        return None
    raw = p.read_bytes()
    if not raw.startswith(hc.LFS_POINTER_PREFIX):
        return None
    t = raw.decode("utf-8", "replace")
    oid = re.search(r"^oid sha256:([0-9a-f]{64})$", t, re.M)
    size = re.search(r"^size (\d+)$", t, re.M)
    return (oid.group(1), int(size.group(1))) if oid and size else None


def _auth(token):
    return "Basic " + base64.b64encode(f"x-access-token:{token}".encode()).decode() if token else None


def batch(repo, token, objects, opener=urllib.request.urlopen):
    """POST the LFS batch download request; returns {oid: (href, headers)} for the objects the server offers."""
    url = repo.rstrip("/") + ("" if repo.endswith(".git") else ".git") + "/info/lfs/objects/batch"
    body = json.dumps({"operation": "download", "transfers": ["basic"], "objects": [{"oid": o, "size": s} for o, s in objects]}).encode()
    h = {"Accept": LFS_JSON, "Content-Type": LFS_JSON}
    if token: h["Authorization"] = _auth(token)
    with opener(urllib.request.Request(url, data=body, headers=h, method="POST"), timeout=60) as r:
        data = json.loads(r.read())
    out = {}
    for o in data.get("objects", []):
        dl = (o.get("actions") or {}).get("download")
        if dl and dl.get("href"):
            out[o["oid"]] = (dl["href"], dl.get("header") or {})
    return out


def download(href, headers, dest, oid, size, opener=urllib.request.urlopen):
    """Stream to a temp file beside `dest`, verify sha256 + size, then atomically replace `dest`."""
    dest = Path(dest)
    fd, tmp = tempfile.mkstemp(prefix=".lfs-", dir=str(dest.parent))
    h, n = hashlib.sha256(), 0
    try:
        with os.fdopen(fd, "wb") as f, opener(urllib.request.Request(href, headers=headers), timeout=600) as r:
            for chunk in iter(lambda: r.read(1 << 20), b""):
                f.write(chunk); h.update(chunk); n += len(chunk)
        if n != size or h.hexdigest() != oid:
            raise ValueError(f"payload check failed (got {n} bytes, sha256 {h.hexdigest()[:12]})")
        os.chmod(tmp, 0o644)
        os.replace(tmp, dest)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)


BATCH_MAX = 100   # the Git LFS batch API takes at most 100 objects per request


def run_optional(store=None, repo=None, token=None, opener=urllib.request.urlopen, rows=None, optional=None):
    """Option B: fetch the OPTIONAL payloads (visual-frame stills listed after hc.OPTIONAL_MARKER) in batches of BATCH_MAX.
    Best effort: every failure is counted and printed, and the exit code is always 0 (they never block or fail a start)."""
    root = hc.store_root(store)
    rows = rows if rows is not None else hc.lfs_payloads(root)[0]
    _, opt = hc.split_optional(rows, optional if optional is not None else hc.optional_oids())
    need = [(rel, *pi) for rel, _ in opt for pi in [pointer_info(root / rel)] if pi]
    print(f"optional LFS payloads listed: {len(opt)}, still pointers: {len(need)}")
    if not need: return 0
    repo = repo or os.environ.get("OPERATOR_KS_LFS_REPO") or DEFAULT_REPO
    token = token if token is not None else (os.environ.get("OPERATOR_KS_LFS_TOKEN") or "").strip()
    if not token:
        print("optional stills not fetched: OPERATOR_KS_LFS_TOKEN is not set (answers fall back to text)"); return 0
    got = bad = 0
    for i in range(0, len(need), BATCH_MAX):
        part = need[i:i + BATCH_MAX]
        try: links = batch(repo, token, [(oid, size) for _, oid, size in part], opener=opener)
        except Exception as e:
            print(f"optional batch {i // BATCH_MAX + 1} failed: {type(e).__name__}"); bad += len(part); continue
        for rel, oid, size in part:
            if oid not in links: bad += 1; continue
            try: download(links[oid][0], links[oid][1], root / rel, oid, size, opener=opener); got += 1
            except Exception: bad += 1
    print(f"optional stills fetched: {got}, not fetched: {bad}")
    return 0


def run(store=None, repo=None, token=None, dry_run=False, opener=urllib.request.urlopen, rows=None, optional=None):
    root = hc.store_root(store)
    rows = rows if rows is not None else hc.lfs_payloads(root)[0]
    rows, _opt = hc.split_optional(rows, optional if optional is not None else hc.optional_oids())   # required payloads only here
    need = []
    for rel, oid in rows:
        pi = pointer_info(root / rel)
        if pi:
            need.append((rel, pi[0], pi[1]))
    print(f"LFS payloads listed: {len(rows)}, still pointers: {len(need)}")
    if not need or dry_run:
        return 0 if not need else 1
    repo = repo or os.environ.get("OPERATOR_KS_LFS_REPO") or DEFAULT_REPO
    token = token if token is not None else (os.environ.get("OPERATOR_KS_LFS_TOKEN") or "").strip()
    if not token:
        print("PROBLEM: pointers present and OPERATOR_KS_LFS_TOKEN is not set; cannot fetch the LFS payloads")
        return 1
    try:
        links = batch(repo, token, [(oid, size) for _, oid, size in need], opener=opener)
    except Exception as e:
        print(f"PROBLEM: LFS batch request failed: {type(e).__name__}"); return 1
    bad = 0
    for rel, oid, size in need:
        if oid not in links:
            print(f"PROBLEM: the server offered no download for {rel}"); bad += 1; continue
        href, headers = links[oid]
        try:
            download(href, headers, root / rel, oid, size, opener=opener)
            print(f"fetched {rel} ({size} bytes, sha256 verified)")
        except Exception as e:
            print(f"PROBLEM: {rel}: {type(e).__name__}: {str(e)[:120]}"); bad += 1
    return 1 if bad else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="replace LFS pointer files in the knowledge store with verified payloads")
    ap.add_argument("--store"); ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--optional-only", action="store_true", help="fetch the optional visual-frame stills (best effort, exit 0)")
    a = ap.parse_args(argv)
    return run_optional(a.store) if a.optional_only else run(a.store, dry_run=a.dry_run)


if __name__ == "__main__":
    sys.exit(main())
