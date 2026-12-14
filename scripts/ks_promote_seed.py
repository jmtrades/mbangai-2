#!/usr/bin/env python3
"""P-1 (17 Nov): bring a newer knowledge store baked into the image (the seed, /opt/knowledge_store) onto an EXISTING live store
($OPERATOR_KNOWLEDGE_STORE on the persistent disk). The entrypoint used to seed only when the live store was absent, so a git ingest
(c0031739: 1,550 visual notes + 13,563 stills) never reached a disk that already had the 16,622-entry store.

Safe and idempotent, append-only:
  1. the seed's ledger hash chain must verify, and so must the live one;
  2. the live ledger must be an exact PREFIX of the seed's (same entry hashes). If live has entries the seed lacks (diverged), nothing
     is touched and it says so: that needs a person;
  3. disk: the copy must leave at least --floor-gb free (default 1 GiB) on the live disk, or nothing is touched;
  4. blobs the live store lacks are copied in (tmp + rename; an existing blob is never overwritten or deleted). LFS pointer files are
     copied as pointers; scripts/ks_lfs_fetch.py (run next by the entrypoint) hydrates them;
  5. the missing ledger lines are appended byte-for-byte, the derived index.sqlite is rebuilt from the ledger (the old one is kept as
     index.sqlite.pre-<head>), then views/<new commit> is built and views/current switched atomically. The previous view stays on
     disk for rollback (point views/current back at it).
Exit 0 always unless --strict (the boot must never fail because of this step); prints one HYDRATED/PROMOTE line for the log.

--fast (14 Dec, deploy downtime): every boot re-read and re-verified both 38 MB ledgers and looked for each of ~27,000 blobs, about
10 s, to conclude "up to date". A finished run now leaves a stamp BESIDE the live store (<store>.promote_stamp.json: the sha256 of
both ledgers and the current view). With --fast, when both ledgers still have those exact bytes and the same complete view is
current, the answer is the same and the full pass is skipped. Any difference, a missing or unreadable stamp, or no --fast: the full
pass runs as before."""
import argparse, hashlib, json, os, shutil, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

GIB = 1024 ** 3


def _lines(p):
    if not p.exists(): return []
    with open(p, "rb") as f: return [l for l in f.read().split(b"\n") if l.strip()]


def _is_pointer(p):
    try:
        if p.stat().st_size > 400: return False
        return p.read_bytes().startswith(b"version https://git-lfs")
    except OSError: return False


def _view_estimate(S, L, head_commit, cur):
    """Bytes the new view adds: build_view hard-links every file whose blob is unchanged from the current view, so only changed or
    new files cost space. Falls back to the seed view's full size when either view map is unreadable (over-estimate, never under)."""
    sv = S.views / head_commit if head_commit else None
    if not sv or not sv.exists(): return 0
    try:
        new = json.loads((sv / ".view.json").read_text(encoding="utf-8")).get("files", {})
        old = json.loads((L.views / cur / ".view.json").read_text(encoding="utf-8")).get("files", {}) if cur else {}
        return sum((sv / rel).stat().st_size for rel, h in new.items() if old.get(rel) != h and (sv / rel).exists())
    except (OSError, ValueError):
        return sum(p.stat().st_size for p in sv.rglob("*") if p.is_file())


def stamp_path(live):
    return Path(str(Path(live)).rstrip("/\\") + ".promote_stamp.json")


def _sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()


def fingerprint(live, seed):
    """Everything an "up to date" answer depends on: both ledgers byte for byte, and which complete view is current."""
    from operator_ai import knowledge_store as K
    S, L = K.Store(Path(seed)), K.Store(Path(live))
    cur = (L.views / "current").resolve().name if (L.views / "current").exists() else None
    return {"seed_ledger": _sha(S.ledger), "live_ledger": _sha(L.ledger), "view": cur,
            "view_complete": bool(cur) and (L.views / cur / ".complete").exists()}


def write_stamp(live, seed, result):
    """After a finished full pass only. Best effort: a read-only disk just means the next boot does the full pass again."""
    try:
        fp = fingerprint(live, seed)
        if not fp["view_complete"] or fp["view"] != result.get("head_commit"): return False
        tmp = stamp_path(live).with_suffix(".tmp")
        tmp.write_text(json.dumps({"fingerprint": fp, "head_commit": result.get("head_commit"),
                                   "live_entries": result.get("live_entries"), "seed_entries": result.get("seed_entries")}, sort_keys=True), encoding="utf-8")
        os.replace(tmp, stamp_path(live))
        return True
    except Exception: return False


def fast_up_to_date(live, seed):
    """The stamped answer when nothing it depended on has changed, else None (the caller runs the full pass)."""
    try:
        st = json.loads(stamp_path(live).read_text(encoding="utf-8"))
        fp = fingerprint(live, seed)
        if st.get("fingerprint") != fp or not fp["view_complete"] or fp["view"] != st.get("head_commit"): return None
        return {"live": str(live), "seed": str(seed), "action": "up_to_date", "fast": True, "head_commit": st.get("head_commit"),
                "live_entries": st.get("live_entries"), "seed_entries": st.get("seed_entries"), "new_entries": 0, "new_blobs": 0,
                "new_blob_bytes": 0, "view_before": fp["view"]}
    except Exception: return None


def promote(live, seed, floor_bytes=GIB, dry_run=False):
    from operator_ai import knowledge_store as K
    live, seed = Path(live), Path(seed)
    out = {"live": str(live), "seed": str(seed), "action": "none"}
    S, L = K.Store(seed), K.Store(live)
    if not S.ledger.exists(): return dict(out, action="skip", reason="seed has no ledger")
    if not L.ledger.exists(): return dict(out, action="skip", reason="live store has no ledger (first boot seeds it instead)")
    sl, ll = _lines(S.ledger), _lines(L.ledger)
    se = [json.loads(x) for x in sl]; le = [json.loads(x) for x in ll]
    ok, why, _ = K.verify_chain(se)
    if not ok: return dict(out, action="refused", reason=f"seed ledger chain broken: {why}")
    ok, why, _ = K.verify_chain(le)
    if not ok: return dict(out, action="refused", reason=f"live ledger chain broken: {why}")
    out.update(live_entries=len(le), seed_entries=len(se))
    if len(le) > len(se) or [e["h"] for e in le] != [e["h"] for e in se[:len(le)]]:
        return dict(out, action="refused", reason="live store has diverged from the seed (entries the seed does not have): nothing touched")
    new_lines = sl[len(ll):]
    # blobs the live store lacks (append-only)
    todo, need = [], 0
    if S.blobs.exists():
        for sub in S.blobs.iterdir():
            if not sub.is_dir() or len(sub.name) != 2: continue
            for b in sub.iterdir():
                dst = L.blob_path(b.name)
                if not dst.exists(): todo.append((b, dst)); need += b.stat().st_size
    head_commit = next((e["id"] for e in reversed(se) if e.get("op") == "commit"), None)
    cur = (L.views / "current").resolve().name if (L.views / "current").exists() else None
    view_needed = bool(head_commit) and not ((L.views / head_commit / ".complete").exists() and cur == head_commit)
    if L.db_path.exists() and L.head()[0] != len(ll): view_needed = True     # index behind the ledger: finish the interrupted promote
    out.update(new_entries=len(new_lines), new_blobs=len(todo), new_blob_bytes=need, head_commit=head_commit, view_before=cur)
    if not new_lines and not todo and not view_needed: return dict(out, action="up_to_date")
    view_est = _view_estimate(S, L, head_commit, cur)
    free = shutil.disk_usage(live).free
    out.update(free_bytes=free, view_estimate_bytes=view_est)
    if free - need - view_est < floor_bytes:
        return dict(out, action="refused", reason=f"disk: {free} free, needs {need + view_est}, floor {floor_bytes}: nothing touched")
    if dry_run: return dict(out, action="would_promote")
    with L.lock():
        (L.blobs / "tmp").mkdir(parents=True, exist_ok=True)
        for src, dst in todo:
            if dst.exists(): continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            tmp = L.blobs / "tmp" / (dst.name + ".promote")
            shutil.copyfile(src, tmp); os.replace(tmp, dst)
            try: os.chmod(dst, 0o444)
            except OSError: pass
        if new_lines:
            # re-check under the lock: nobody appended to live since we read it
            if _lines(L.ledger) != ll: return dict(out, action="refused", reason="live ledger changed while promoting: blobs copied, ledger untouched")
            fd = os.open(L.ledger, os.O_WRONLY | os.O_APPEND)
            try: os.write(fd, b"".join(x + b"\n" for x in new_lines)); os.fsync(fd)
            finally: os.close(fd)
            if L.db_path.exists(): shutil.copy2(L.db_path, L.db_path.with_name(f"index.sqlite.pre-{len(ll)}"))
            L.reindex()
        # a boot that died between the ledger append and the reindex: the ledger is complete, the derived index is behind
        if L.head()[0] != len(_lines(L.ledger)):
            if L.db_path.exists(): shutil.copy2(L.db_path, L.db_path.with_name(f"index.sqlite.pre-{L.head()[0]}"))
            L.reindex(); out["reindexed"] = True
    pointers = [r["rid"] for r in L.current_all() if r.get("view") and _is_pointer(L.blob_path(r["blob"]))]
    if pointers:
        return dict(out, action="promoted_view_held", reason=f"{len(pointers)} view records are still LFS pointers (e.g. {pointers[0]}); "
                    "the data is in place, the view switches on the next boot after ks_lfs_fetch", view_after=cur)
    L.build_view(head_commit)
    after = (L.views / "current").resolve().name
    n = L.db().execute("select count(*) from entries").fetchone()[0]
    return dict(out, action="promoted", view_after=after, entries_after=n, previous_view_kept=cur)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--store", default=os.environ.get("OPERATOR_KNOWLEDGE_STORE", ""))
    ap.add_argument("--seed", default=os.environ.get("OPERATOR_KS_SEED", "/opt/knowledge_store"))
    ap.add_argument("--floor-gb", type=float, default=1.0)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--strict", action="store_true", help="exit 1 when refused (default: always 0, the boot carries on)")
    ap.add_argument("--fast", action="store_true", help="skip the full pass when both ledgers and the view are unchanged since the last finished run")
    a = ap.parse_args(argv)
    if not a.store or not Path(a.store).exists() or not Path(a.seed).exists():
        print(f"PROMOTE skip: store={a.store!r} seed={a.seed!r} (missing)"); return 0
    r = fast_up_to_date(a.store, a.seed) if (a.fast and not a.dry_run) else None
    if r is None:
        try: r = promote(a.store, a.seed, floor_bytes=int(a.floor_gb * GIB), dry_run=a.dry_run)
        except Exception as e:
            r = {"action": "error", "reason": f"{type(e).__name__}: {e}"}
        if not a.dry_run and r.get("action") in ("promoted", "up_to_date"): write_stamp(a.store, a.seed, r)
    print("PROMOTE " + json.dumps(r, sort_keys=True), flush=True)
    if r.get("action") in ("promoted", "promoted_view_held", "up_to_date"):
        try:
            from operator_ai import knowledge_store as K
            L = K.Store(a.store); n = L.db().execute("select count(*) from entries").fetchone()[0]
            print(f"HYDRATED entries={n} view={(L.views / 'current').resolve().name} (after promote: {r['action']})", flush=True)
            if L._db is not None: L._db.close(); L._db = None      # leave no handle on index.sqlite behind
        except Exception as e: print("HYDRATED count failed:", type(e).__name__)
    return 1 if (a.strict and r.get("action") in ("refused", "error")) else 0


if __name__ == "__main__":
    sys.exit(main())
