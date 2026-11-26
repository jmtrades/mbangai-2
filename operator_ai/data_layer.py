"""Permanent data layer (domains-v1): ONE catalog of every store the system runs on, schema versions + migrations, integrity checks,
and the facts the backup / retention / restore drill scripts use. See docs/DATA_LAYER.md.

CLI:  python -m operator_ai.data_layer catalog | check | migrate | manifest      (read-only except migrate/manifest)
Never reads or prints secrets: the secrets/ dir and *.key/*.pem/secrets.env are excluded everywhere."""
from __future__ import annotations
import glob, hashlib, json, os, sqlite3, sys, time
from pathlib import Path
from . import config

D = lambda *p: str(Path(config.DATA_DIR, *p))
# kind: sqlite | dir | file | corpus (external, read-only) | derived (rebuildable from other stores)
STORES = [
    {"id": "owner_db", "kind": "sqlite", "paths": [D("operator.db")], "holds": "owner workspace: users/members, leads, deliverables, chats, approvals, jobs, usage, settings",
     "backup": "yes", "rebuild": "restore only"},
    {"id": "tenant_dbs", "kind": "sqlite", "paths": [D("tenants", "**", "*.db")], "holds": "tenant registry + one database per client/buyer workspace (members, leads, deliverables, chats)",
     "backup": "yes", "rebuild": "restore only"},
    {"id": "domains", "kind": "sqlite", "paths": [D("domains", "registry.db")], "holds": "domain registry (sandbox + real), DNS records, acquisition events",
     "backup": "yes", "rebuild": "restore only"},
    {"id": "funnels", "kind": "dir", "paths": [D("sites")], "holds": "built funnels: site.json (copy, pages, domain), submissions.jsonl", "backup": "yes", "rebuild": "restore only"},
    {"id": "deliverable_files", "kind": "dir", "paths": [D("deliverable_files")], "holds": "files attached to deliverables", "backup": "yes", "rebuild": "restore only"},
    {"id": "uploads", "kind": "dir", "paths": [D("agent_uploads"), D("uploads")], "holds": "member uploads to the agent", "backup": "yes", "rebuild": "restore only"},
    {"id": "agent_memory", "kind": "dir", "paths": [D("agent_memory")], "holds": "agent memory state files (memory module owns the format)", "backup": "yes", "rebuild": "restore only"},
    {"id": "workspace_misc", "kind": "dir", "paths": [D("invites"), D("playbooks"), D("schedules"), D("video_ads")], "holds": "invites, playbooks, schedules, video ad specs",
     "backup": "yes", "rebuild": "restore only"},
    {"id": "kb_sources", "kind": "dir", "paths": [D("kb")], "holds": "ingested knowledge-base material (public/licensed corpora, owner notes); costly to recreate (transcription)",
     "backup": "yes", "rebuild": "re-ingest (slow, some sources may be gone)"},
    {"id": "knowledge_store", "kind": "dir", "paths": [str(config.KNOWLEDGE_STORE)], "holds": "permanent knowledge data center: append-only ledger + immutable "
     "content-addressed blobs; views/current is the ONLY place the app reads knowledge from (course, SOPs, method layer, KB, Haynes library)",
     "backup": "own redundancy: on-box replica + versioned packs on the persistent store (knowledge_store mirror/verify/restore-drill)",
     "rebuild": "python -m operator_ai.knowledge_store restore-drill --mirror <dir> --keep <out>"},
    {"id": "course_transcripts", "kind": "corpus", "paths": [str(config.TRANSCRIPTS_DIR)], "holds": "course transcripts (READ-ONLY source of truth, never written)",
     "backup": "yes (copy into the archive)", "rebuild": "original folder"},
    {"id": "sops", "kind": "corpus", "paths": [str(config.SOPS_DIR)], "holds": "SOPs (READ-ONLY source of truth, never written)", "backup": "yes (copy into the archive)", "rebuild": "original folder"},
    {"id": "kb_index", "kind": "derived", "paths": [D("index_*.ix1.npz"), D("index_*.pkl"), D("emb_*.npy")], "holds": "retrieval index (BM25 + embeddings) over course + SOPs + kb_sources",
     "backup": "no (manifest only)", "rebuild": "scripts/kb_build.py / index.get_index(rebuild=True)"},
]
EXCLUDE = ("secrets", ".key", ".pem", "secrets.env")

# ---------------------------------------------------------------- schema versions + migrations
# Stores own their CREATE TABLE IF NOT EXISTS (schema.py for app DBs). Versioned, forward-only changes are registered here and recorded in
# a _schema_version table inside each database, so a restored old backup is brought forward on the next `migrate`.
MIGRATIONS = {
    "domains": [(1, "initial registry", lambda c: None)],
    "app": [(1, "baseline: tables from schema.py", lambda c: None),
            (2, "leads.source index for funnel lead lookups", lambda c: c.execute("CREATE INDEX IF NOT EXISTS leads_source ON leads(source)") if _has(c, "leads") else None)],
}
def _has(c, table): return bool(c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone())

def _versions(c):
    if not _has(c, "_schema_version"): return {}
    return {r[0]: r[1] for r in c.execute("SELECT store, version FROM _schema_version")}

def migrate_db(path, store):
    c = sqlite3.connect(path, timeout=30); done = []
    try:
        c.execute("CREATE TABLE IF NOT EXISTS _schema_version(store TEXT PRIMARY KEY, version INTEGER, applied REAL)")
        cur = _versions(c).get(store, 0)
        for v, why, fn in MIGRATIONS[store]:
            if v > cur:
                with c:
                    fn(c); c.execute("INSERT OR REPLACE INTO _schema_version(store,version,applied) VALUES(?,?,?)", (store, v, time.time()))
                done.append(f"{store} v{v}: {why}")
    finally: c.close()
    return done

def app_dbs():
    out = [D("operator.db")] + sorted(glob.glob(D("tenants", "**", "*.db"), recursive=True))
    return [p for p in out if os.path.exists(p)]

def migrate():
    log = []
    for p in app_dbs(): log += [f"{os.path.relpath(p, config.DATA_DIR)}: {x}" for x in migrate_db(p, "app")]
    rp = D("domains", "registry.db")
    if os.path.exists(rp): log += [f"domains/registry.db: {x}" for x in migrate_db(rp, "domains")]
    return log

# ---------------------------------------------------------------- inventory + integrity
def _files(pattern):
    out = []
    for p in glob.glob(pattern, recursive=True):
        if os.path.isdir(p):
            for r, ds, fs in os.walk(p):
                ds[:] = [d for d in ds if d != "secrets"]
                out += [os.path.join(r, f) for f in fs if not f.endswith(EXCLUDE)]
        elif not p.endswith(EXCLUDE): out.append(p)
    return out

def _sqlite_info(p, quick=True):
    try:
        c = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=10)
        try:
            ok = c.execute("PRAGMA quick_check" if quick else "PRAGMA integrity_check").fetchone()[0]
            tabs = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
            counts = {t: c.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in tabs if t in ("users", "leads", "deliverables", "domain_registry", "tenants", "messages", "chats", "approvals")}
            return {"integrity": ok, "tables": len(tabs), "rows": counts, "versions": _versions(c)}
        finally: c.close()
    except Exception as e: return {"integrity": f"error: {type(e).__name__}: {e}"}

def _policy_excluded(stem):
    """Why a course transcript is deliberately kept out of the index (content_policy.py, Junior's 21 Oct exclusions), or ''."""
    from . import content_policy as P
    if stem in P.EXCLUDED: return "excluded whole: " + P.EXCLUDED[stem]
    if stem in getattr(P, "SEGMENTS", {}):
        return "has excluded segments but this course copy has no timestamps, so policy drops the whole copy (" + "; ".join(r[2] for r in P.SEGMENTS[stem]) + ")"
    return ""

def kb_status():
    try:
        from . import index
        ix = index.get_index()
        chunks = getattr(ix, "chunks", None) or []
        g = lambda ch, k: ch.get(k) if isinstance(ch, dict) else getattr(ch, k, None)
        docs = {g(ch, "doc_id") for ch in chunks}
        corp = {}
        for ch in chunks: k = g(ch, "corpus") or "?"; corp[k] = corp.get(k, 0) + 1
        tr, sp = str(config.TRANSCRIPTS_DIR), str(config.SOPS_DIR)
        course_docs = {g(ch, "doc_id") for ch in chunks if str(g(ch, "path") or "").startswith(tr)}
        sop_docs = {g(ch, "doc_id") for ch in chunks if str(g(ch, "path") or "").startswith(sp)}
        course_all = {g(ch, "doc_id") for ch in chunks if g(ch, "corpus") in ("course", "kajabi")}
        tx_files = {os.path.basename(f).split(".")[0] for f in _files(tr)}   # transcripts are indexed from the course dir or their Kajabi copy (same media id)
        tx_indexed = {os.path.basename(str(g(ch, "path") or "")).split(".")[0] for ch in chunks if g(ch, "corpus") in ("course", "kajabi")}
        return {"ok": bool(chunks), "chunks": len(chunks), "docs": len(docs), "course_transcript_docs": len(course_docs), "course_docs_all": len(course_all),
                "transcript_files": len(tx_files), "transcripts_missing": sorted(x for x in tx_files - tx_indexed if not _policy_excluded(x)), "transcripts_excluded_by_policy": {x: _policy_excluded(x) for x in sorted(tx_files - tx_indexed) if _policy_excluded(x)},
                "sops_missing": sorted({os.path.basename(f) for f in _files(sp) if f.endswith(".txt")} - {os.path.basename(str(g(ch, "path"))) for ch in chunks if str(g(ch, "path") or "").startswith(sp)}), "transcript_files_indexed": len(tx_files & tx_indexed), "sop_docs": len(sop_docs), "by_corpus_chunks": corp, "signature": index.signature()}
    except Exception as e: return {"ok": False, "error": f"{type(e).__name__}: {e}"}

def catalog(deep=False):
    out = []
    for s in STORES:
        files = [f for p in s["paths"] for f in _files(p)]
        row = {k: s[k] for k in ("id", "kind", "holds", "backup", "rebuild")}
        row.update(paths=[os.path.relpath(p, config.DATA_DIR) if p.startswith(str(config.DATA_DIR)) else p for p in s["paths"]], files=len(files),
                   bytes=sum(os.path.getsize(f) for f in files if os.path.exists(f)), exists=bool(files))
        if s["kind"] == "sqlite": row["databases"] = {os.path.relpath(f, config.DATA_DIR): _sqlite_info(f, quick=not deep) for f in files if f.endswith(".db")}
        if s["kind"] == "corpus": row["writable_by_app"] = False
        out.append(row)
    return out

def check(deep=False, kb=True):
    """Integrity of every store. ok=False on any bad DB, a missing required store, a corpus that changed under us, or an unloadable KB index."""
    cat = catalog(deep); problems = []; warnings = []
    for r in cat:
        for name, info in (r.get("databases") or {}).items():
            if info.get("integrity") != "ok": problems.append(f"{name}: {info.get('integrity')}")
        if r["id"] in ("owner_db", "course_transcripts", "sops") and not r["exists"]: problems.append(f"{r['id']}: missing")
    man = Path(D("catalog", "corpus_manifest.json"))
    if man.exists():
        old = json.loads(man.read_text()); now = corpus_manifest()
        for k in ("course_transcripts", "sops"):
            if old.get(k, {}).get("sha") != now[k]["sha"]: problems.append(f"{k}: changed since manifest ({old.get(k, {}).get('files')} -> {now[k]['files']} files); read-only source edited?")
    ks = kb_status() if kb else {"skipped": True}
    if kb and not ks.get("ok"): problems.append(f"kb_index: {ks.get('error') or 'empty'}")
    if kb and ks.get("ok") and ks.get("transcript_files") and ks["transcript_files_indexed"] < ks["transcript_files"]:
        warnings.append(f"kb_index: {ks['transcript_files_indexed']}/{ks['transcript_files']} course transcripts are in the index; "
                        f"excluded by content policy (by design): {', '.join(ks.get('transcripts_excluded_by_policy', {}))}; unexplained gaps: {', '.join(ks.get('transcripts_missing', [])[:10]) or 'none'}")
    if kb and ks.get("ok") and ks.get("sop_docs", 0) < len([f for f in _files(str(config.SOPS_DIR)) if f.endswith(".txt")]):
        warnings.append(f"kb_index: {ks['sop_docs']} SOP documents are in the index; not indexed: {', '.join(ks.get('sops_missing', [])[:10])}")
    return {"ok": not problems, "problems": problems, "warnings": warnings, "stores": cat, "kb": ks, "at": time.time()}

def corpus_manifest():
    out = {}
    for sid, root in (("course_transcripts", config.TRANSCRIPTS_DIR), ("sops", config.SOPS_DIR)):
        h = hashlib.sha256(); n = 0
        for f in sorted(_files(str(root))):
            h.update(os.path.relpath(f, root).encode())
            with open(f, "rb") as fh: h.update(hashlib.sha256(fh.read()).digest())
            n += 1
        out[sid] = {"root": str(root), "files": n, "sha": h.hexdigest()}
    return out

def write_manifest():
    p = Path(D("catalog")); p.mkdir(parents=True, exist_ok=True)
    m = {**corpus_manifest(), "written": time.time()}
    (p / "corpus_manifest.json").write_text(json.dumps(m, indent=1)); return m

if __name__ == "__main__":
    cmd = (sys.argv[1:] or ["catalog"])[0]
    if cmd == "catalog": print(json.dumps(catalog(), indent=1, default=str))
    elif cmd == "check":
        r = check(deep="--deep" in sys.argv, kb="--no-kb" not in sys.argv)
        print(json.dumps({k: r[k] for k in ("ok", "problems", "warnings", "kb")}, indent=1, default=str)); sys.exit(0 if r["ok"] else 1)
    elif cmd == "migrate": print("\n".join(migrate()) or "up to date")
    elif cmd == "manifest": print(json.dumps(write_manifest(), indent=1))
