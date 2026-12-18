#!/usr/bin/env python3
"""Full application-state backup and verified, all-or-nothing restore (Package 43). Called by scripts/backup.sh and
scripts/restore.sh; usable directly:

  python scripts/state_backup.py backup  --data DATA_DIR --out BACKUP_DIR
  python scripts/state_backup.py verify  ARCHIVE.tgz
  python scripts/state_backup.py restore ARCHIVE.tgz --data DATA_DIR [--check] [--keep-extra] [--allow-ks-mismatch] [--allow-no-ks]
  python scripts/state_backup.py keygen  --key-file KEY                     (optional archive encryption: new 32-byte key, mode 600)
  python scripts/state_backup.py encrypt ARCHIVE.tgz --key-file KEY [--out ARCHIVE.tgz.enc]
  python scripts/state_backup.py decrypt ARCHIVE.tgz.enc --key-file KEY --out ARCHIVE.tgz

What a backup holds (archive format operator-ai-backup/2, MANIFEST.json at the root):
  * every SQLite database: DATA/*.db, tenants/**/*.db, domains/*.db and any .db inside the file sets (online SQLite backup,
    consistent while the app runs), with its schema versions (PRAGMA user_version, the data_layer _schema_version rows,
    table -> columns, and a fingerprint of sqlite_master);
  * application state files: tenants/ (whole tree), the member-content file sets (sites, uploads, deliverables, ...),
    the authoritative AI ledger (ai_ledger/), webinars, settings, the file-based ad-safety state and audit log, media and
    voice usage counters, credit config, goal artifacts and the signup outbox;
  * vault files: every secrets/vault.bin and the encrypted platform Commas registration. The vault KEYS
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
import argparse, datetime as _dt, glob, hashlib, json, os, secrets, shutil, sqlite3, subprocess, sys, tarfile, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ks_hydration_check as ks  # noqa: E402

FORMAT = "operator-ai-backup/2"
FILE_SETS = ["sites", "deliverable_files", "agent_uploads", "uploads", "video_ads", "invites", "playbooks", "schedules", "agent_memory",
             "kb", "catalog", "creatives/live_jobs.json", "creatives/queue.json",
             "tenants", "domains", "ai_ledger", "webinars", "webinarrun", "settings",
             # file-based state read from the code's own paths: spend_guard._cfg_path / _global_audit (which rotates to .jsonl.1),
             # media_providers + media_video + voice usage counters, credits._cfg_path, goal_engine artifacts, signup_mail.outbox_path
             "ad_safety.json", "ad_safety_audit.jsonl", "ad_safety_audit.jsonl.1", "xai_image_usage.json", "xai_video_usage.json",
             "voice_usage.json", "credits_config.json", "goal_artifacts", "outbox"]
SKIP_SUFFIXES = ("-wal", "-shm", "-journal", ".part", ".pre_restore")
NEVER = (".pem", "secrets.env")


def _now(): return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")
def _sha(p): return ks.sha_file(p)


def _is_secret(rel, include_keys):
    """True when a file must not travel. vault.bin (ciphertext) travels; vault.key only on explicit opt-in."""
    name = rel.rsplit("/", 1)[-1]
    parts = rel.split("/")
    if name.endswith(NEVER): return True
    if name == "vault.bin" or rel == "secrets/commas-production.bin": return False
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
    for encrypted in ("vault.bin", "commas-production.bin"):
        add(data / "secrets" / encrypted)
    if include_keys and (data / "secrets" / "vault.key").is_file(): add(data / "secrets" / "vault.key")
    for rel in FILE_SETS:
        src = data / rel
        if src.is_symlink() or not src.exists(): continue
        if src.is_file(): add(src); continue
        for root, dirs, files in os.walk(src, followlinks=False):
            dirs[:] = sorted(d for d in dirs if not os.path.islink(os.path.join(root, d)))
            for f in sorted(files): add(Path(root) / f)
    return out


def backup(data, out_dir, store=None, ks_mode=None):
    data, out_dir = Path(data), Path(out_dir)
    if not (data / "operator.db").is_file():
        raise SystemExit(f"backup refused: no operator.db in the data dir")
    allow_no_ks = os.environ.get("OPERATOR_BACKUP_ALLOW_NO_KS") == "1"
    ptr = ks_pointer(store, allow_missing=allow_no_ks, verify_lfs=os.environ.get("OPERATOR_BACKUP_VERIFY_KS") == "1")
    ks_mode = ks_mode or os.environ.get("OPERATOR_BACKUP_KS", "reference")
    if ks_mode not in ("reference", "full"): raise SystemExit("backup refused: --ks must be reference or full")
    if ptr.get("present"): ptr["mirror"] = mirror_reconcile(ks.store_root(store))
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
        man["config"] = config_snapshot()
        if ks_mode == "full":
            sec, kfiles = ks_full_into(tmp, store)
            man["knowledge_store_full"] = sec; man["ks_files"] = kfiles
            man["ks_files_sha256"] = hashlib.sha256(json.dumps(kfiles, sort_keys=True).encode()).hexdigest()
        man["kb_index"] = _cache_index(data, out_dir)
        (tmp / "MANIFEST.json").write_text(json.dumps(man, indent=1), encoding="utf-8")
        arc = out_dir / f"data_{ts}.tgz"; part = out_dir / f".data_{ts}.tgz.part"
        old = os.umask(0o077)
        try:
            with tarfile.open(part, "w:gz") as t:
                t.add(tmp / "MANIFEST.json", arcname="./MANIFEST.json")
                for rel in sorted(man["files"]): t.add(tmp / rel, arcname="./" + rel)
                for rel in sorted(man.get("ks_files") or {}): t.add(tmp / "_knowledge_store" / rel, arcname="./_knowledge_store/" + rel)
        finally:
            os.umask(old)
        os.chmod(part, 0o600); os.replace(part, arc)
        return arc, man
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _cache_index(data, bk):
    """Unchanged behaviour: the newest derived search index is kept ONCE beside the archives (index_cache/), not inside them."""
    _pats = ("index_*.ix1.npz", "index_*.pkl")   # P0-08: the index cache is index_<sig>.ix1.npz; a legacy .pkl not converted yet still counts
    idx = sorted([p for g in _pats for p in glob.glob(os.path.join(str(data), g))], key=os.path.getmtime)
    cached = None
    if idx:
        cache = os.path.join(str(bk), "index_cache"); os.makedirs(cache, exist_ok=True); name = os.path.basename(idx[-1]); dst = os.path.join(cache, name)
        if not (os.path.exists(dst) and os.path.getsize(dst) == os.path.getsize(idx[-1])):
            shutil.copy2(idx[-1], dst + ".part"); os.chmod(dst + ".part", 0o600); os.replace(dst + ".part", dst)
        for o in [p for g in _pats for p in glob.glob(os.path.join(cache, g))]:
            if os.path.basename(o) != name: os.remove(o)
        cached = os.path.relpath(dst, str(bk))
    return {"newest": os.path.basename(idx[-1]) if idx else None, "cached": cached,
            "note": "derived; one copy in <backups>/index_cache (not inside the archive); rebuilt if missing or stale"}


# ------------------------------------------------------------------------------------------------------------------ verify
def _unsafe_member(m):
    """P2-18: why one archive member must never be extracted (None when it is a plain file or folder inside the archive root)."""
    name = str(m.name or "").replace("\\", "/")
    if not name or name.startswith("/") or (len(name) > 1 and name[1] == ":"): return f"absolute path in archive: {m.name}"
    if ".." in name.split("/"): return f"path escapes the restore folder: {m.name}"
    if not (m.isfile() or m.isdir()): return f"unsupported archive member (link or device): {m.name}"
    return None


def unpack_and_verify(archive, dest):
    """Extract into `dest` and verify everything. Returns (manifest, problems).
    P2-18: restore runs on uploaded archives, so every member is checked BEFORE anything is written: an absolute path, a ".."
    component, a symlink, hard link or device refuses the whole archive (nothing extracted). Extraction then also uses tarfile's
    "data" filter (Python 3.12+), which blocks the same things a second time."""
    probs = []
    try:
        with tarfile.open(archive) as t:
            members = t.getmembers()
            bad = [w for w in (_unsafe_member(m) for m in members) if w]
            if bad: return None, bad[:20] + ["refusing the whole archive: nothing was extracted"]
            try: t.extractall(dest, filter="data")
            except TypeError: t.extractall(dest, members=members)  # Python < 3.12: every member was checked above (files and folders only)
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
    ks_present = {r[len("_knowledge_store/"):] for r in present if r.startswith("_knowledge_store/")}
    present = {r for r in present if not r.startswith("_knowledge_store/")}
    kf = man.get("ks_files") or {}
    if kf or ks_present:
        if hashlib.sha256(json.dumps(kf, sort_keys=True).encode()).hexdigest() != man.get("ks_files_sha256"):
            probs.append("knowledge store file list does not match its own checksum")
        for rel in sorted(set(kf) - ks_present): probs.append(f"missing from archive: _knowledge_store/{rel}")
        for rel in sorted(ks_present - set(kf)): probs.append(f"not in manifest: _knowledge_store/{rel}")
        for rel in sorted(set(kf) & ks_present):
            q = Path(dest) / "_knowledge_store" / rel
            if q.stat().st_size != kf[rel].get("bytes") or _sha(q) != kf[rel].get("sha256"): probs.append(f"hash mismatch: _knowledge_store/{rel}")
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
    if not check:
        busy = app_holders(data)
        if busy:
            for b in busy: log(f"  REFUSED: {b}")
            log("restore refused: stop the app (every worker process) that uses this data directory, then run the restore again; nothing restored")
            return 2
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
        held = hold_inflight(data, log=log)
        rec = {"restored": _now(), "archive": Path(archive).name, "files": len(staged), "previous_suffix": f".pre_restore_{ts}",
               "knowledge_store": why, "vault_keys_included": (man.get("vault") or {}).get("keys_included", False), "held_in_flight": held,
               "config_names": len(((man.get("config") or {}).get("names") or []))}
        (data / "RESTORED_FROM.json").write_text(json.dumps(rec, indent=1), encoding="utf-8")
        log(f"{_now()} restored {archive} -> {data} ({len(staged)} files)")
        if man.get("vault", {}).get("files") and not rec["vault_keys_included"]:
            log("  note: vault files restored without their keys; put the escrowed vault.key files back (mode 600) or re-enter connections")
        if "ad_safety.json" in man["files"]:
            log("  note: the ad kill switch and caps (ad_safety.json) are back to their values at backup time; check them with scripts/ad_safety_cli.py status")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ======================================================================== section 17 additions (full-store DR, safety, rehearsal)
# * --ks full: the knowledge store CONTENT travels (ledger, content-addressed blobs, STATE.json, mirror pack log), not only its
#   reference. Views and index.sqlite are derived (rebuilt from ledger + blobs) and recorded by commit id only.
# * mirror/pack-log reconciliation is recorded in the manifest: a primary-only hash is not disaster recovery.
# * compatible configuration: OPERATOR_* names (values only for an allowlist of non-secret switches).
# * restore refuses while the app holds the target (leader lock held / database files open: on Windows the app's cached
#   SQLite connections keep the files open, so they cannot be swapped). Stop the app first.
# * after a restore, every external action that was IN FLIGHT at backup time is held as 'unknown' (the snapshot cannot know
#   whether the provider received it), so resumed workers never replay it; existing 'unknown' rows stay held.
# * rehearse: restore into an isolated fresh destination and verify, writing a JSON report.
CONFIG_VALUE_ALLOW = ("OPERATOR_ENV", "OPERATOR_ROLE", "OPERATOR_DEMO_MODE", "OPERATOR_DISABLE_LLM", "OPERATOR_LLM_MODEL", "OPERATOR_BRAND",
                      "OPERATOR_THREADS", "OPERATOR_LEADER", "OPERATOR_AGENT_SCHEDULES", "OPERATOR_READY_MIN_DISK_MB", "OPERATOR_READY_MIN_MEM_MB")
SECRET_HINTS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "PASS", "CREDENTIAL", "WEBHOOK")


def config_snapshot(env=None):
    env = os.environ if env is None else env
    names = sorted(k for k in env if k.startswith("OPERATOR_"))
    values = {k: env[k] for k in names if k in CONFIG_VALUE_ALLOW and not any(h in k for h in SECRET_HINTS)}
    return {"names": names, "values": values, "secret_values": "never included",
            "note": "restore does not apply configuration; compare names/values with the target host before starting the app"}


def _ks_files(root):
    """(rel, path) of the store content a full DR backup carries. Never follows symlinks or NTFS junctions (views/current)."""
    root = Path(root); out = []
    for rel in ("STATE.json", "mirror_log.jsonl", "ledger/ledger.jsonl"):
        p = root / rel
        if p.is_file(): out.append((rel, p))
    b = root / "blobs"
    if b.is_dir():
        for sub in sorted(b.iterdir()):
            if sub.name == "tmp" or not sub.is_dir() or sub.is_symlink() or getattr(os.path, "isjunction", lambda x: False)(str(sub)): continue
            for f in sorted(sub.iterdir()):
                if f.is_file() and not f.is_symlink(): out.append((f"blobs/{sub.name}/{f.name}", f))
    return out


def _ledger_blobs(ledger):
    need = set()
    try:
        with open(ledger, "rb") as f:
            for raw in f:
                if raw.strip():
                    try: e = json.loads(raw)
                    except ValueError: continue
                    if e.get("blob"): need.add(e["blob"])
    except OSError:
        pass
    return need


def mirror_reconcile(root, mirror=None):
    """Compare the primary's pack log with the mirror on disk (read-only). Returns {checked, problems, ...}; 'checked': False
    when the mirror is not reachable from this host (recorded honestly, never as a pass)."""
    root = Path(root); logf = root / "mirror_log.jsonl"
    rows = []
    if logf.is_file():
        for l in logf.read_text(encoding="utf-8", errors="replace").splitlines():
            try: rows.append(json.loads(l))
            except ValueError: pass
    packs = [r for r in rows if "pack" in r]; heads = [r for r in rows if "head" in r and "pack" not in r]
    out = {"pack_log_entries": len(packs), "last_pack": packs[-1]["pack"] if packs else None, "last_head": heads[-1].get("head") if heads else None}
    m = Path(mirror or os.environ.get("OPERATOR_KNOWLEDGE_MIRROR") or "")
    if not str(m) or str(m) == "." or not (m / "packs").is_dir():
        out.update(checked=False, problems=[], note="mirror not reachable from this host: pack log recorded, mirror NOT reconciled")
        return out
    probs = []
    for r in packs:
        p = m / "packs" / r["pack"]
        vols = [p] + sorted(p.parent.glob(p.name + ".v[0-9][0-9][0-9]")) if p.exists() else []
        if not vols: probs.append(f"mirror pack {r['pack']} missing"); continue
        mk = m / "packs" / (r["pack"] + ".sha256")
        if not mk.is_file() or mk.read_text().split()[0] != r.get("sha256"): probs.append(f"mirror pack {r['pack']} checksum file missing or different")
        elif sum(v.stat().st_size for v in vols) != r.get("size"): probs.append(f"mirror pack {r['pack']} size differs from the log")
    out.update(checked=True, problems=probs, mirror_packs_on_disk=len(list((m / "packs").glob("p*.tar"))))
    return out


def ks_full_into(tmp, store=None):
    """Copy the store content into the staging tree under _knowledge_store/. Returns the manifest section."""
    root = ks.store_root(store)
    if not (root / "ledger" / "ledger.jsonl").is_file():
        raise SystemExit("backup refused: --ks full needs a knowledge store ledger (OPERATOR_KNOWLEDGE_STORE)")
    files = {}
    for rel, src in _ks_files(root):
        dst = Path(tmp) / "_knowledge_store" / rel; dst.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(src, dst)
        files[rel] = {"sha256": _sha(dst), "bytes": dst.stat().st_size}
    need = _ledger_blobs(Path(tmp) / "_knowledge_store" / "ledger" / "ledger.jsonl")
    have = {rel.rsplit("/", 1)[-1] for rel in files if rel.startswith("blobs/")}
    views = sorted(p.name for p in (root / "views").iterdir() if p.name != "current") if (root / "views").is_dir() else []
    return {"mode": "full", "files": len(files), "blobs": len(have), "ledger_blobs_missing_at_backup": sorted(need - have)[:20],
            "views": views, "views_note": "derived: rebuilt from ledger + blobs (knowledge_store materialise); not copied",
            "mirror": mirror_reconcile(root)}, files


def app_holders(data):
    """Reasons the target data dir is in use by a running app ([] when free). Probes only; never takes a lock for longer."""
    data = Path(data); why = []
    lk = data / "run" / "leader.lock"
    if lk.is_file():
        try:
            import fcntl
            fd = os.open(str(lk), os.O_RDWR)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB); fcntl.flock(fd, fcntl.LOCK_UN)
            except OSError:
                why.append("the app's leader lock (run/leader.lock) is held by a running process")
            finally:
                os.close(fd)
        except ImportError:
            pass
    if sys.platform == "win32":
        for rel in sorted(_target_dbs(data)):
            p = data / rel; probe = p.with_name(p.name + f".holdprobe_{os.getpid()}")
            try:
                os.rename(p, probe)
            except PermissionError:
                why.append(f"{rel} is open in another process (Windows keeps a running app's cached SQLite connections open)")
                continue
            except OSError:
                continue
            os.rename(probe, p)
    return why


IN_FLIGHT = [   # (table, in-flight status, column to note the hold in)
    ("ex_actions", "running", "error"),
    ("ex_email_seq", "sending", "error"),
    ("meta_actions", "running", "error"),
]


def hold_inflight(data, log=print):
    """After a restore: external actions that were in flight when the backup was taken are held as 'unknown' (never replayed).
    spend_requests that were executing become 'interrupted' (spend_guard semantics). Returns {db: {table: n}}."""
    data = Path(data); out = {}
    note = json.dumps({"message": "Restored from a backup taken while this was in flight: it is unknown whether the provider received it.",
                       "fix": "Check the provider (reconcile/readback) before doing anything; it is never retried automatically.", "kind": "unknown"})
    for rel in sorted(_target_dbs(data)):
        c = sqlite3.connect(str(data / rel))
        try:
            tabs = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            res = {}
            for t, st, col in IN_FLIGHT:
                if t not in tabs: continue
                cols = {r[1] for r in c.execute(f"PRAGMA table_info('{t}')")}
                if "status" not in cols: continue
                if col in cols: n = c.execute(f"UPDATE {t} SET status='unknown', {col}=? WHERE status=?", (note if t != "ex_email_seq" else "restored_in_flight_unknown", st)).rowcount
                else: n = c.execute(f"UPDATE {t} SET status='unknown' WHERE status=?", (st,)).rowcount
                if n: res[t] = n
            if "spend_requests" in tabs:
                n = c.execute("UPDATE spend_requests SET status='interrupted', error='restored from a backup taken mid-run; outcome unknown' WHERE status='executing'").rowcount
                if n: res["spend_requests"] = n
            if res and "audit" in tabs:
                c.execute("INSERT INTO audit(ts, actor, action, target, detail) VALUES(?,?,?,?,?)",
                          (time.time(), "restore", "restore_held_in_flight", rel, json.dumps(res)))
            c.commit()
            if res: out[rel] = res; log(f"  held in-flight actions as unknown in {rel}: {res}")
        finally:
            c.close()
    return out


def restore_ks(tmp_unpacked, ks_dest, man, log=print):
    """Restore the full knowledge store content into an EMPTY destination (never over an existing store). Returns problems."""
    sec = (man.get("knowledge_store_full") or {}); files = man.get("ks_files") or {}
    if not files: return ["archive has no full knowledge store (backup was made with --ks reference)"]
    dest = Path(ks_dest)
    if dest.exists() and any(dest.iterdir()): return [f"knowledge store destination {dest} is not empty: refusing to overwrite a store"]
    probs = []
    for rel, meta in sorted(files.items()):
        src = Path(tmp_unpacked) / "_knowledge_store" / rel
        if not src.is_file() or _sha(src) != meta["sha256"]: probs.append(f"knowledge store file {rel} missing or changed"); continue
    if probs: return probs
    for rel in sorted(files):
        dst = dest / rel; dst.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(Path(tmp_unpacked) / "_knowledge_store" / rel, dst)
    for rel in [r for r in files if r.startswith("blobs/")]:
        if _sha(dest / rel) != rel.rsplit("/", 1)[-1]: probs.append(f"blob {rel} content does not match its address")
    n, seq, h, cid, lsha, lp = ks.ledger_head(dest)
    ptr = man.get("knowledge_store") or {}
    if lp or seq != ptr.get("head_seq") or h != ptr.get("head_hash"): probs.append(f"restored ledger head seq={seq} differs from the backup pointer {ptr.get('head_seq')}")
    missing = _ledger_blobs(dest / "ledger" / "ledger.jsonl") - {r.rsplit("/", 1)[-1] for r in files if r.startswith("blobs/")}
    if missing: probs.append(f"{len(missing)} ledger blob(s) missing from the restored store")
    if not probs: log(f"  knowledge store restored into {dest}: {n} ledger entries, head seq {seq}, {sec.get('blobs')} blobs verified")
    return probs


def rehearse(archive, dest_root, store=None, log=print):
    """Restore into an isolated fresh destination (dest_root/data + dest_root/knowledge_store) and verify. Writes
    dest_root/rehearsal.json. Never touches the live data dir or the live store. Returns (ok, report)."""
    dest_root = Path(dest_root)
    if dest_root.exists() and any(dest_root.iterdir()): raise SystemExit(f"rehearsal refused: {dest_root} is not empty (use a fresh isolated directory)")
    data = dest_root / "data"; data.mkdir(parents=True)
    rep = {"archive": Path(archive).name, "started": _now(), "destination": str(dest_root), "checks": []}
    t_start = time.monotonic(); backup_created = None
    def ok(name, cond, detail=""): rep["checks"].append({"check": name, "ok": bool(cond), "detail": str(detail)[:400]}); return cond
    with tempfile.TemporaryDirectory(prefix="opai_rehearse_") as tmp:
        man, probs = unpack_and_verify(archive, tmp)
        ok("archive verifies (per-file sha256, db integrity)", man is not None and not probs, probs[:5])
        backup_created = (man or {}).get("created")
        full = bool(man and man.get("ks_files"))
        rep["knowledge_store_mode"] = "full" if full else "reference"
        if full:
            kp = restore_ks(tmp, dest_root / "knowledge_store", man, log=log)
            ok("knowledge store content restored and verified (ledger head, blob addresses)", not kp, kp[:5])
            rep["mirror"] = (man.get("knowledge_store_full") or {}).get("mirror")
            ok("mirror/pack log reconciled at backup time", (rep["mirror"] or {}).get("checked") and not (rep["mirror"] or {}).get("problems"),
               (rep["mirror"] or {}).get("note") or (rep["mirror"] or {}).get("problems"))
        else:
            ok("knowledge store content included", False, "reference-only archive: disaster recovery also needs the store content (--ks full)")
    store_for_restore = (dest_root / "knowledge_store") if full else store
    rc = restore(archive, data, store=store_for_restore, allow_no_ks=not full and store is None, log=log)
    ok("application state restored into the isolated destination", rc == 0, f"exit {rc}")
    held = json.loads((data / "RESTORED_FROM.json").read_text(encoding="utf-8")).get("held_in_flight") if (data / "RESTORED_FROM.json").is_file() else None
    rep["held_in_flight"] = held
    for rel in sorted(_target_dbs(data)):
        c = sqlite3.connect(f"file:{data / rel}?mode=ro", uri=True)
        try: ok(f"integrity {rel}", c.execute("PRAGMA integrity_check").fetchone()[0] == "ok")
        finally: c.close()
    if full:   # views are derived and not in the archive: recovery isn't proven until one can be rebuilt from what was restored
        try:
            root = str(Path(__file__).resolve().parent.parent)
            if root not in sys.path: sys.path.insert(0, root)
            from operator_ai.knowledge_store import Store
            view = Store(dest_root / "knowledge_store").build_view()
            ok("knowledge view rebuilt from the restored store", view is not None and (Path(view) / ".complete").exists(), view)
        except Exception as e:
            ok("knowledge view rebuilt from the restored store", False, f"{type(e).__name__}: {e}")
    rep["rto_seconds"] = round(time.monotonic() - t_start, 3)   # measured on this machine and this archive; not a production objective
    try:
        import datetime as _dt
        rep["rpo_seconds"] = round(max(0.0, _dt.datetime.now(_dt.timezone.utc).timestamp() - _dt.datetime.fromisoformat(str(backup_created).replace("Z", "+00:00")).timestamp()), 3)
    except (TypeError, ValueError): rep["rpo_seconds"] = None
    rep["measured_note"] = "rto_seconds: this rehearsal's elapsed time. rpo_seconds: age of this archive at the end of the rehearsal. Neither is a promise about production."
    rep["finished"] = _now()
    blocking = [c for c in rep["checks"] if not c["ok"] and not c["check"].startswith("mirror")]
    rep["ok"] = not blocking
    rep["full_disaster_recovery"] = rep["ok"] and full and all(c["ok"] for c in rep["checks"])
    (dest_root / "rehearsal.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    return rep["ok"], rep


# ------------------------------------------------------------------------------------- optional archive encryption (gap 3)
# AES-256-GCM from the locked `cryptography` package, streamed because a --ks full archive does not fit in memory. File layout:
# magic, 96-bit random nonce, ciphertext, 128-bit tag; the magic is authenticated as associated data. Decryption writes to a .part file
# and only renames it after the tag verifies, so unauthenticated plaintext is never left under the final name. The archive pipeline
# (retention, restore drill, restore) keeps reading plain data_*.tgz: decrypt first. Key custody is not solved here: losing the key
# loses the archive, so it must be escrowed away from the archives.
ENC_MAGIC = b"OPAIBK1\n"
ENC_CHUNK = 1 << 20
ENC_TAG = 16
ENC_MAX_BYTES = 2 ** 36 - 32     # GCM's limit for one key + nonce


def _archive_key(key_file):
    try: key = Path(key_file).read_bytes()
    except OSError as e: raise SystemExit(f"archive key unreadable: {type(e).__name__}")
    if len(key) != 32: raise SystemExit("archive key must be exactly 32 bytes (scripts/state_backup.py keygen)")
    return key


def _private_create(path):
    """A new file only this user can read; never replaces an existing one."""
    return os.fdopen(os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600), "wb")


def keygen(key_file):
    try:
        with _private_create(key_file) as f: f.write(secrets.token_bytes(32))
    except FileExistsError:
        raise SystemExit("keygen refused: that key file already exists (replacing it would orphan every archive it encrypted)")
    return Path(key_file)


def encrypt_archive(src, dst, key_file):
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    src, dst = Path(src), Path(dst)
    if Path(key_file).resolve().parent == dst.resolve().parent:
        raise SystemExit("encrypt refused: keep the key file outside the directory that holds the encrypted archives")
    if dst.exists(): raise SystemExit(f"encrypt refused: {dst.name} already exists")
    if src.stat().st_size > ENC_MAX_BYTES: raise SystemExit("encrypt refused: archive is larger than AES-GCM allows for one nonce")
    key = _archive_key(key_file); nonce = secrets.token_bytes(12)
    enc = Cipher(algorithms.AES(key), modes.GCM(nonce)).encryptor(); enc.authenticate_additional_data(ENC_MAGIC)
    part = dst.with_name(dst.name + ".part")
    try:
        with open(src, "rb") as r, _private_create(part) as w:
            w.write(ENC_MAGIC + nonce)
            while chunk := r.read(ENC_CHUNK): w.write(enc.update(chunk))
            w.write(enc.finalize()); w.write(enc.tag)
        os.replace(part, dst)
    finally:
        part.unlink(missing_ok=True)
    return dst


def decrypt_archive(src, dst, key_file):
    """Returns the plain archive path, or raises SystemExit (wrong key, tampering, truncation) leaving nothing at dst."""
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    src, dst = Path(src), Path(dst)
    if dst.exists(): raise SystemExit(f"decrypt refused: {dst.name} already exists")
    key = _archive_key(key_file); size = src.stat().st_size; head = len(ENC_MAGIC) + 12
    if size < head + ENC_TAG: raise SystemExit("decrypt refused: not an encrypted archive, or truncated")
    part = dst.with_name(dst.name + ".part")
    try:
        with open(src, "rb") as r:
            if r.read(len(ENC_MAGIC)) != ENC_MAGIC: raise SystemExit("decrypt refused: not an encrypted archive")
            nonce = r.read(12); r.seek(size - ENC_TAG); tag = r.read(ENC_TAG); r.seek(head)
            dec = Cipher(algorithms.AES(key), modes.GCM(nonce, tag)).decryptor(); dec.authenticate_additional_data(ENC_MAGIC)
            left = size - head - ENC_TAG
            with _private_create(part) as w:
                while left > 0:
                    chunk = r.read(min(ENC_CHUNK, left))
                    if not chunk: raise SystemExit("decrypt refused: truncated archive")
                    left -= len(chunk); w.write(dec.update(chunk))
                try: w.write(dec.finalize())
                except InvalidTag: raise SystemExit("decrypt refused: wrong key, or the archive was changed or truncated")
        os.replace(part, dst)
    finally:
        part.unlink(missing_ok=True)
    return dst


def main(argv=None):
    ap = argparse.ArgumentParser(description="application state backup / verified restore")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("backup"); b.add_argument("--data", required=True); b.add_argument("--out", required=True); b.add_argument("--store")
    b.add_argument("--ks", choices=("reference", "full"), default=None, help="full = carry the knowledge store content (DR); default reference")
    h = sub.add_parser("rehearse"); h.add_argument("archive"); h.add_argument("--dest", required=True); h.add_argument("--store")
    v = sub.add_parser("verify"); v.add_argument("archive")
    r = sub.add_parser("restore"); r.add_argument("archive"); r.add_argument("--data", required=True); r.add_argument("--store")
    r.add_argument("--check", action="store_true"); r.add_argument("--keep-extra", action="store_true")
    r.add_argument("--allow-ks-mismatch", action="store_true"); r.add_argument("--allow-no-ks", action="store_true")
    g = sub.add_parser("keygen"); g.add_argument("--key-file", required=True)
    e = sub.add_parser("encrypt"); e.add_argument("archive"); e.add_argument("--key-file", required=True); e.add_argument("--out")
    d = sub.add_parser("decrypt"); d.add_argument("archive"); d.add_argument("--key-file", required=True); d.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "keygen":
        print(keygen(a.key_file)); return 0
    if a.cmd == "backup":
        arc, man = backup(a.data, a.out, a.store, ks_mode=a.ks)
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
    if a.cmd == "encrypt":
        print(encrypt_archive(a.archive, a.out or (a.archive + ".enc"), a.key_file)); return 0
    if a.cmd == "decrypt":
        print(decrypt_archive(a.archive, a.out, a.key_file)); return 0
    if a.cmd == "rehearse":
        ok, rep = rehearse(a.archive, a.dest, store=a.store)
        for c in rep["checks"]: print(("  ok   " if c["ok"] else "  FAIL ") + c["check"] + (f": {c['detail']}" if not c["ok"] else ""))
        print(f"rehearsal {'PASSED' if ok else 'FAILED'}; full disaster recovery proven: {rep['full_disaster_recovery']}; report {Path(a.dest) / 'rehearsal.json'}")
        return 0 if ok else 1
    return restore(a.archive, a.data, check=a.check, keep_extra=a.keep_extra, allow_ks_mismatch=a.allow_ks_mismatch,
                   allow_no_ks=a.allow_no_ks, store=a.store)


if __name__ == "__main__":
    sys.exit(main())
