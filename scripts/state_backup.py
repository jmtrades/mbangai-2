#!/usr/bin/env python3
"""Full application-state backup and verified, all-or-nothing restore (Package 43). Called by scripts/backup.sh and
scripts/restore.sh; usable directly:

  python scripts/state_backup.py backup  --data DATA_DIR --out BACKUP_DIR
  python scripts/state_backup.py verify  ARCHIVE.tgz
  python scripts/state_backup.py restore ARCHIVE.tgz --data DATA_DIR [--check] [--keep-extra] [--allow-ks-mismatch] [--allow-no-ks]

What a backup holds (archive format operator-ai-backup/2, MANIFEST.json at the root):
  * every SQLite database: DATA/*.db, tenants/**/*.db, domains/*.db and any .db inside the file sets (online SQLite backup,
    consistent while the app runs), with its schema versions (PRAGMA user_version, the data_layer _schema_version rows,
    table -> columns, and a fingerprint of sqlite_master);
  * application state files: tenants/ (whole tree), the member-content file sets (sites, uploads, deliverables, ...),
    the authoritative AI ledger (ai_ledger/), webinars, settings;
  * vault files: every secrets/vault.bin (owner and per-tenant), which are encrypted at rest. The vault KEYS
    (vault.key) are NOT included unless OPERATOR_BACKUP_INCLUDE_VAULT_KEYS=1: keys are escrowed separately (Builder-owned),
    and the manifest records whether they travelled. Other secrets (*.pem, secrets.env, *.key) are never included;
  * the knowledge store REFERENCE, not its 1.9 GB of content: store format, ledger entry count, head seq + head hash,
    last commit id, the sha256 of the ledger file, the read-view commit, the LFS payload list, and the committed pin
    (git HEAD + whether the working ledger equals the committed ledger blob). Restore refuses to run when the current
    store does not contain that head (same seq with the same hash), unless --allow-ks-mismatch;
  * sha256 + size of EVERY file in the archive.

Restore refuses partial restores: any file missing, extra, changed or corrupt, a DB failing PRAGMA integrity_check, a
legacy archive without per-file hashes, or databases in the target that the archive does not know about (--keep-extra
to accept) stop it BEFORE anything is touched. Files are staged next to their targets and verified again, then swapped
in; the replaced files are kept as <name>.pre_restore_<ts>; on a failure during the swap the previous files are put back.
"""
import argparse, datetime as _dt, glob, hashlib, json, os, shutil, sqlite3, subprocess, sys, tarfile, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ks_hydration_check as ks  # noqa: E402

FORMAT = "operator-ai-backup/2"
FILE_SETS = ["sites", "deliverable_files", "agent_uploads", "uploads", "video_ads", "invites", "playbooks", "schedules", "agent_memory",
             "kb", "catalog", "creatives/live_jobs.json", "creatives/queue.json",
             "tenants", "domains", "ai_ledger", "webinars", "webinarrun", "settings"]
SKIP_SUFFIXES = ("-wal", "-shm", "-journal", ".part", ".pre_restore")
NEVER = (".pem", "secrets.env")


def _now(): return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")
def _sha(p): return ks.sha_file(p)


def _is_secret(rel, include_keys):
    """True when a file must not travel. vault.bin (ciphertext) travels; vault.key only on explicit opt-in."""
    name = rel.rsplit("/", 1)[-1]
    parts = rel.split("/")
    if name.endswith(NEVER): return True
    if name == "vault.bin": return False
    if name == "vault.key": return not include_keys
    if name.endswith(".key"): return True
    if "secrets" in parts[:-1]: return True        # anything else in a secrets/ dir stays out
    return False


def _skip(rel):
    n = rel.rsplit("/", 1)[-1]
    return n.endswith(SKIP_SUFFIXES) or ".pre_restore_" in n or ".restoring_" in n


def schema_info(db_path):
    c = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        tables = {r[0]: r[1] for r in c.execute("SELECT name, sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")}
        cols = {t: [r[1] for r in c.execute(f"PRAGMA table_info('{t}')")] for t in tables}
        sv = {}
        if "_schema_version" in tables:
            sv = {r[0]: r[1] for r in c.execute("SELECT store, version FROM _schema_version")}
        allsql = "\n".join(f"{r[0]}|{r[1]}|{r[2] or ''}" for r in c.execute("SELECT type, name, sql FROM sqlite_master ORDER BY type, name"))
        return {"user_version": c.execute("PRAGMA user_version").fetchone()[0], "data_layer_versions": sv, "tables": cols,
                "fingerprint": hashlib.sha256(allsql.encode()).hexdigest()}
    finally:
        c.close()


def ks_pointer(store=None, allow_missing=False, verify_lfs=False):
    root = ks.store_root(store)
    if not root.is_dir() or not (root / "ledger" / "ledger.jsonl").is_file():
        if allow_missing:
            return {"present": False, "reason": "no knowledge store at backup time (OPERATOR_BACKUP_ALLOW_NO_KS=1)"}
        raise SystemExit(f"backup refused: no knowledge store ledger under OPERATOR_KNOWLEDGE_STORE ({root.name}); "
                         "set OPERATOR_KNOWLEDGE_STORE, or OPERATOR_BACKUP_ALLOW_NO_KS=1 to record its absence explicitly")
    n, seq, h, cid, lsha, probs = ks.ledger_head(root)
    if probs or not h:
        raise SystemExit(f"backup refused: knowledge store ledger unreadable: {probs}")
    fmt = None
    try: fmt = json.loads((root / "STATE.json").read_text(encoding="utf-8")).get("format")
    except (OSError, ValueError): pass
    view = None
    try: view = json.loads((root / "views" / "current" / ".view.json").read_text(encoding="utf-8")).get("commit")
    except (OSError, ValueError): pass
    pin = ks.committed_pin(root)
    rows, src = ks.lfs_payloads(root)
    ptr = {"present": True, "format": fmt, "entries": n, "head_seq": seq, "head_hash": h, "last_commit": cid, "ledger_sha256": lsha,
           "view_commit": view, "pin": pin, "lfs": {"source": src, "payloads": [{"path": r, "sha256": o} for r, o in rows]},
           "verified": "ledger readable; " + ("working ledger == committed pin" if pin.get("ledger_matches_commit") else
                                              "no committed pin match (store ahead of git or git unavailable); seq+hash recorded")}
    if verify_lfs:
        rep = ks.check(root, lfs_hash=True)
        ptr["hydration_ok"] = rep["ok"]; ptr["hydration_problems"] = rep["problems"]
    return ptr


def _git_head():
    try:
        r = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(HERE.parent), capture_output=True, text=True, timeout=30)
        return r.stdout.strip() if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def collect(data):
    """[(rel, abs, kind)] of everything a backup takes from DATA."""
    data = Path(data); include_keys = os.environ.get("OPERATOR_BACKUP_INCLUDE_VAULT_KEYS") == "1"
    out, seen = [], set()

    def add(p):
        rel = p.relative_to(data).as_posix()
        if rel in seen or _skip(rel) or p.is_symlink() or not p.is_file(): return
        if _is_secret(rel, include_keys): return
        kind = "db" if rel.endswith(".db") else ("vault" if p.name in ("vault.bin", "vault.key") else "file")
        seen.add(rel); out.append((rel, p, kind))

    for p in sorted(data.glob("*.db")): add(p)
    sv = data / "secrets" / "vault.bin"
    if sv.is_file(): add(sv)
    if include_keys and (data / "secrets" / "vault.key").is_file(): add(data / "secrets" / "vault.key")
    for rel in FILE_SETS:
        src = data / rel
        if src.is_symlink() or not src.exists(): continue
        if src.is_file(): add(src); continue
        for root, dirs, files in os.walk(src, followlinks=False):
            dirs[:] = sorted(d for d in dirs if not os.path.islink(os.path.join(root, d)))
            for f in sorted(files): add(Path(root) / f)
    return out


def backup(data, out_dir, store=None):
    data, out_dir = Path(data), Path(out_dir)
    if not (data / "operator.db").is_file():
        raise SystemExit(f"backup refused: no operator.db in the data dir")
    allow_no_ks = os.environ.get("OPERATOR_BACKUP_ALLOW_NO_KS") == "1"
    ptr = ks_pointer(store, allow_missing=allow_no_ks, verify_lfs=os.environ.get("OPERATOR_BACKUP_VERIFY_KS") == "1")
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = time.strftime("%Y%m%d_%H%M%S") + f"_{int((time.time() % 1) * 1000):03d}"
    tmp = Path(tempfile.mkdtemp(prefix="opai_bk_"))
    try:
        man = {"format": FORMAT, "created": _now(), "files": {}, "databases": {}, "schemas": {}, "knowledge_store": ptr,
               "code": {"git_head": _git_head()}, "file_sets": FILE_SETS,
               "vault": {"files": [], "keys_included": os.environ.get("OPERATOR_BACKUP_INCLUDE_VAULT_KEYS") == "1",
                         "note": "vault.bin is ciphertext; without its vault.key (escrowed separately) the stored connections cannot be read"}}
        for rel, src, kind in collect(data):
            dst = tmp / rel; dst.parent.mkdir(parents=True, exist_ok=True)
            if kind == "db":
                a = sqlite3.connect(f"file:{src}?mode=ro", uri=True); b = sqlite3.connect(dst)
                try: a.backup(b)
                finally: b.close(); a.close()
                man["schemas"][rel] = schema_info(dst)
            else:
                shutil.copy2(src, dst)
            if kind == "vault": man["vault"]["files"].append(rel)
            sha = _sha(dst)
            man["files"][rel] = {"sha256": sha, "bytes": dst.stat().st_size, "kind": kind}
            if kind == "db": man["databases"][rel] = sha
        man["files_sha256"] = hashlib.sha256(json.dumps(man["files"], sort_keys=True).encode()).hexdigest()
        man["kb_index"] = _cache_index(data, out_dir)
        (tmp / "MANIFEST.json").write_text(json.dumps(man, indent=1), encoding="utf-8")
        arc = out_dir / f"data_{ts}.tgz"; part = out_dir / f".data_{ts}.tgz.part"
        old = os.umask(0o077)
        try:
            with tarfile.open(part, "w:gz") as t:
                t.add(tmp / "MANIFEST.json", arcname="./MANIFEST.json")
                for rel in sorted(man["files"]): t.add(tmp / rel, arcname="./" + rel)
        finally:
            os.umask(old)
        os.chmod(part, 0o600); os.replace(part, arc)
        return arc, man
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _cache_index(data, bk):
    """Unchanged behaviour: the newest derived search index is kept ONCE beside the archives (index_cache/), not inside them."""
    idx = sorted(glob.glob(os.path.join(str(data), "index_*.pkl")), key=os.path.getmtime)
    cached = None
    if idx:
        cache = os.path.join(str(bk), "index_cache"); os.makedirs(cache, exist_ok=True); name = os.path.basename(idx[-1]); dst = os.path.join(cache, name)
        if not (os.path.exists(dst) and os.path.getsize(dst) == os.path.getsize(idx[-1])):
            shutil.copy2(idx[-1], dst + ".part"); os.chmod(dst + ".part", 0o600); os.replace(dst + ".part", dst)
        for o in glob.glob(os.path.join(cache, "index_*.pkl")):
            if os.path.basename(o) != name: os.remove(o)
        cached = os.path.relpath(dst, str(bk))
    return {"newest": os.path.basename(idx[-1]) if idx else None, "cached": cached,
            "note": "derived; one copy in <backups>/index_cache (not inside the archive); rebuilt if missing or stale"}


# ------------------------------------------------------------------------------------------------------------------ verify
def unpack_and_verify(archive, dest):
    """Extract into `dest` and verify everything. Returns (manifest, problems)."""
    probs = []
    try:
        with tarfile.open(archive) as t:
            members = t.getmembers()
            for m in members:
                if not (m.isfile() or m.isdir()): probs.append(f"unsupported archive member {m.name}")
            try: t.extractall(dest, filter="data")
            except TypeError: t.extractall(dest)  # Python < 3.12 (the venv is 3.13; kept for older hosts)
    except (tarfile.TarError, OSError, EOFError) as e:
        return None, [f"archive unreadable: {type(e).__name__}: {e}"]
    mp = Path(dest) / "MANIFEST.json"
    if not mp.is_file(): return None, probs + ["no MANIFEST.json: legacy or foreign archive; refusing (no per-file hashes to verify)"]
    try: man = json.loads(mp.read_text(encoding="utf-8"))
    except ValueError: return None, probs + ["MANIFEST.json unreadable"]
    if man.get("format") != FORMAT or not isinstance(man.get("files"), dict):
        return man, probs + [f"archive format {man.get('format')!r} is not {FORMAT}: no per-file hashes; refusing a partial restore"]
    files = man["files"]
    if hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest() != man.get("files_sha256"):
        probs.append("manifest file list does not match its own checksum")
    if "operator.db" not in files: probs.append("archive has no operator.db")
    present = {p.relative_to(dest).as_posix() for p in Path(dest).rglob("*") if p.is_file()} - {"MANIFEST.json"}
    for rel in sorted(set(files) - present): probs.append(f"missing from archive: {rel}")
    for rel in sorted(present - set(files)): probs.append(f"not in manifest: {rel}")
    for rel in sorted(set(files) & present):
        p = Path(dest) / rel; meta = files[rel]
        if p.stat().st_size != meta.get("bytes") or _sha(p) != meta.get("sha256"):
            probs.append(f"hash mismatch: {rel}"); continue
        if meta.get("kind") == "db":
            c = None
            try:
                c = sqlite3.connect(f"file:{p}?mode=ro", uri=True); r = c.execute("PRAGMA integrity_check").fetchone()[0]
            except sqlite3.Error as e:
                r = str(e)
            finally:
                if c is not None: c.close()
            if r != "ok": probs.append(f"integrity_check {rel}: {r}")
    return man, probs


def ks_matches(man, store=None):
    """(ok, detail): the current knowledge store contains the backup's ledger head (same seq, same hash)."""
    ptr = man.get("knowledge_store") or {}
    if not ptr.get("present"): return None, "archive recorded no knowledge store"
    root = ks.store_root(store)
    got = ks.ledger_hash_at(root, ptr.get("head_seq"))
    if got is None: return False, f"current store has no ledger entry seq {ptr.get('head_seq')} (store missing or behind the backup)"
    if got != ptr.get("head_hash"): return False, f"current store diverged at seq {ptr.get('head_seq')}"
    return True, f"current store contains the backup's head seq {ptr.get('head_seq')}"


def _target_dbs(data):
    data = Path(data); out = set()
    for pat in ("*.db", "tenants/**/*.db", "domains/*.db"):
        for p in data.glob(pat):
            if p.is_file() and not _skip(p.name): out.add(p.relative_to(data).as_posix())
    return out


def restore(archive, data, check=False, keep_extra=False, allow_ks_mismatch=False, allow_no_ks=False, store=None, log=print):
    data = Path(data); ts = time.strftime("%Y%m%d_%H%M%S")
    tmp = Path(tempfile.mkdtemp(prefix="opai_restore_"))
    try:
        man, probs = unpack_and_verify(archive, tmp)
        ok_ks, why = (None, "") if man is None else ks_matches(man, store)
        if man is not None:
            if ok_ks is None and not allow_no_ks: probs.append(f"knowledge store reference: {why} (use --allow-no-ks to accept)")
            elif ok_ks is False and not allow_ks_mismatch: probs.append(f"knowledge store reference: {why} (hydrate the store first, or --allow-ks-mismatch)")
        if man is not None and not probs:
            extra = sorted(_target_dbs(data) - {r for r, m in man["files"].items() if m.get("kind") == "db"})
            if extra and not keep_extra:
                probs.append(f"target has {len(extra)} database(s) the archive does not contain (e.g. {extra[0]}); "
                             "restoring around them would leave a mixed state (restore into an empty data dir, or --keep-extra)")
        if man is not None:
            for rel, sc in sorted((man.get("schemas") or {}).items()):
                log(f"  {rel}: user_version={sc.get('user_version')} data_layer={sc.get('data_layer_versions') or {}} tables={len(sc.get('tables') or {})}")
        if probs:
            for p in probs: log(f"  REFUSED: {p}")
            log("verification FAILED; nothing restored")
            return 1
        log(f"  {len(man['files'])} file(s) verified (sha256 + size), databases integrity ok; {why}")
        if check:
            log("check only: nothing restored"); return 0
        # phase 1: stage every file next to its target and re-verify the staged copy
        staged = []
        try:
            for rel, meta in sorted(man["files"].items()):
                dst = data / rel; dst.parent.mkdir(parents=True, exist_ok=True)
                st = dst.with_name(dst.name + f".restoring_{ts}")
                shutil.copy2(tmp / rel, st); staged.append((rel, dst, st))
                if _sha(st) != meta["sha256"]: raise OSError(f"staged copy of {rel} does not verify")
        except Exception as e:
            for _, _, st in staged: st.unlink(missing_ok=True)
            log(f"  REFUSED: staging failed: {e}"); log("nothing restored"); return 1
        # phase 2: swap in, keeping the previous files; roll back on any failure
        done = []
        try:
            for rel, dst, st in staged:
                prev = dst.with_name(dst.name + f".pre_restore_{ts}")
                had = dst.exists()
                if had: shutil.copy2(dst, prev)
                if rel.endswith(".db"):
                    for sfx in ("-wal", "-shm"): Path(str(dst) + sfx).unlink(missing_ok=True)
                os.replace(st, dst); done.append((dst, prev if had else None))
        except Exception as e:
            for dst, prev in reversed(done):
                if prev is not None: shutil.copy2(prev, dst)
                else: dst.unlink(missing_ok=True)
            for _, _, st in staged: st.unlink(missing_ok=True)
            log(f"  swap failed ({e}); previous files put back"); return 1
        # warm start: the cached search index beside the archive (unchanged behaviour)
        ix = (man.get("kb_index") or {}).get("newest")
        src = Path(archive).resolve().parent / "index_cache" / (ix or "")
        if ix and src.is_file() and not (data / ix).exists():
            shutil.copy2(src, data / (ix + ".part")); os.replace(data / (ix + ".part"), data / ix); log(f"  search index restored from cache ({ix})")
        rec = {"restored": _now(), "archive": Path(archive).name, "files": len(staged), "previous_suffix": f".pre_restore_{ts}",
               "knowledge_store": why, "vault_keys_included": (man.get("vault") or {}).get("keys_included", False)}
        (data / "RESTORED_FROM.json").write_text(json.dumps(rec, indent=1), encoding="utf-8")
        log(f"{_now()} restored {archive} -> {data} ({len(staged)} files)")
        if man.get("vault", {}).get("files") and not rec["vault_keys_included"]:
            log("  note: vault files restored without their keys; put the escrowed vault.key files back (mode 600) or re-enter connections")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description="application state backup / verified restore")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("backup"); b.add_argument("--data", required=True); b.add_argument("--out", required=True); b.add_argument("--store")
    v = sub.add_parser("verify"); v.add_argument("archive")
    r = sub.add_parser("restore"); r.add_argument("archive"); r.add_argument("--data", required=True); r.add_argument("--store")
    r.add_argument("--check", action="store_true"); r.add_argument("--keep-extra", action="store_true")
    r.add_argument("--allow-ks-mismatch", action="store_true"); r.add_argument("--allow-no-ks", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "backup":
        arc, man = backup(a.data, a.out, a.store)
        print(f"{len(man['databases'])} database(s), {len(man['files']) - len(man['databases'])} other file(s); "
              f"knowledge store {'pinned at seq ' + str(man['knowledge_store'].get('head_seq')) if man['knowledge_store'].get('present') else 'ABSENT'}",
              file=sys.stderr)
        print(arc); return 0
    if a.cmd == "verify":
        with tempfile.TemporaryDirectory(prefix="opai_verify_") as d:
            man, probs = unpack_and_verify(a.archive, d)
        for p in probs: print("  BAD", p)
        print(f"{Path(a.archive).name}: {len((man or {}).get('files') or {})} file(s), {len(probs)} problem(s)")
        return 1 if probs else 0
    if not Path(a.archive).is_file(): print(f"no such backup: {a.archive}"); return 1
    return restore(a.archive, a.data, check=a.check, keep_extra=a.keep_extra, allow_ks_mismatch=a.allow_ks_mismatch,
                   allow_no_ks=a.allow_no_ks, store=a.store)


if __name__ == "__main__":
    sys.exit(main())
