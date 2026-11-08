#!/usr/bin/env python3
"""build1: the permanent, versioned, checksummed knowledge dataset.

  build   snapshot the sources into a NEW immutable version (only if they changed), then mirror it
  verify  re-hash every version in every location against its SHA256SUMS; write integrity.json (the owner
          command centre shows a red/amber alert from it)
  daily   verify, then build if the sources drifted, then verify again (what cron runs)

Sources (all read-only here; this script only ever reads them):
  transcripts  /workspace/course/transcripts       course lesson transcripts
  sops         /workspace/sops                      written SOPs
  method       <repo>/operator_ai/method_data/mbang_method.json   the method layer (frameworks + citations)
  haynes       <dataset>/slots/haynes/methods.jsonl  EMPTY slot, filled later with SUMMARISED methods + citations

Versions are never deleted or edited (files 0444). A rebuild only adds a version. Stdlib only.
Env: KD_ROOT (dataset dir), KD_MIRRORS (":"-separated mirror dirs), KD_TRANSCRIPTS, KD_SOPS, KD_METHOD."""
import datetime as dt, hashlib, json, os, re, shutil, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve()
REPO = HERE.parents[1] if (HERE.parents[1] / "operator_ai").is_dir() else Path("/workspace/operator-ai")
ROOT = Path(os.environ.get("KD_ROOT", "/workspace/operator-ai/data/knowledge_dataset"))
MIRRORS = [Path(p) for p in os.environ.get("KD_MIRRORS", "/cursor/stores/store-06a394ba-a9d1-4489-969b-8604c9c7e63a/knowledge").split(os.pathsep) if p]   # os.pathsep: on Windows ":" would split "C:\..." into a stray "C" mirror
SOURCES = {"transcripts": Path(os.environ.get("KD_TRANSCRIPTS", "/workspace/course/transcripts")),
           "sops": Path(os.environ.get("KD_SOPS", "/workspace/sops")),
           "method": Path(os.environ.get("KD_METHOD", str(REPO / "operator_ai" / "method_data" / "mbang_method.json")))}
TEXT_EXT = re.compile(r"\.(txt|md|json|jsonl|csv|srt|vtt)$", re.I)
HAYNES_MAX_SUMMARY = 1500      # chars per method summary
HAYNES_MAX_QUOTE_WORDS = 30    # a short attributed quote at most; never long verbatim copies
SCHEMA = 1

def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()

def now(): return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

HAYNES_README = """# Haynes slot (empty until filled)

This slot holds METHODS, not copies. Each line of methods.jsonl is one JSON object:

  {"id": "hx-001", "method": "short name", "summary": "<= 1500 chars, in our own words",
   "steps": ["..."], "when_to_use": "...", "tags": ["webinar"],
   "citation": {"title": "source title", "url": "https://...", "locator": "timestamp or page"},
   "quote": "optional, <= 30 words, attributed", "added_utc": "2026-11-03T12:00:00Z"}

Rules (verify fails the slot if any are broken):
- every row needs id, method, summary and citation.title (+ url or locator)
- summary <= 1500 chars; optional quote <= 30 words; no other verbatim text fields
- the assistant never claims to be the source's author; buyer workspaces never name them

Nothing has been fetched for this slot. Add rows to slots/haynes/methods.jsonl, then run:
  python3 rebuild.py build
"""

def _check_haynes(path):
    errs, n = [], 0
    if not path.is_file(): return 0, []
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip(): continue
        n += 1
        try: r = json.loads(line)
        except Exception: errs.append(f"line {i}: not JSON"); continue
        if not all(r.get(k) for k in ("id", "method", "summary")): errs.append(f"line {i}: needs id, method, summary")
        c = r.get("citation") or {}
        if not (isinstance(c, dict) and c.get("title") and (c.get("url") or c.get("locator"))): errs.append(f"line {i}: needs citation.title + url/locator")
        if len(str(r.get("summary") or "")) > HAYNES_MAX_SUMMARY: errs.append(f"line {i}: summary over {HAYNES_MAX_SUMMARY} chars")
        if len(str(r.get("quote") or "").split()) > HAYNES_MAX_QUOTE_WORDS: errs.append(f"line {i}: quote over {HAYNES_MAX_QUOTE_WORDS} words")
        extra = set(r) - {"id", "method", "summary", "steps", "when_to_use", "tags", "citation", "quote", "added_utc"}
        if extra: errs.append(f"line {i}: unexpected fields {sorted(extra)} (no verbatim dumps)")
    return n, errs

def ensure_slot():
    s = ROOT / "slots" / "haynes"; s.mkdir(parents=True, exist_ok=True)
    (s / "README.md").write_text(HAYNES_README) if not (s / "README.md").exists() else None
    (s / "methods.jsonl").touch(exist_ok=True)
    return s

def _collect():
    """[(source, rel, abs)] of everything that goes in a version, sorted."""
    out = []
    for name in ("transcripts", "sops"):
        src = SOURCES[name]
        if not src.is_dir(): raise SystemExit(f"source missing: {name} ({src})")
        for p in sorted(src.rglob("*")):
            if p.is_file() and not p.is_symlink() and TEXT_EXT.search(p.name) and not any(x.startswith(".") for x in p.relative_to(src).parts):
                out.append((name, f"{name}/{p.relative_to(src).as_posix()}", p))   # "/" on every OS (Windows: no "\\" in listed paths)
    m = SOURCES["method"]
    if not m.is_file(): raise SystemExit(f"source missing: method ({m})")
    out.append(("method", "method/mbang_method.json", m))
    s = ensure_slot()
    out += [("haynes", "haynes/README.md", s / "README.md"), ("haynes", "haynes/methods.jsonl", s / "methods.jsonl")]
    return out

def _content_id(items):
    h = hashlib.sha256()
    for _, rel, p in items: h.update(rel.encode() + b"\0" + sha(p).encode() + b"\n")
    return h.hexdigest()

def current():
    c = ROOT / "CURRENT"
    return c.read_text().strip() if c.is_file() else None

def _title(p):
    try:
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            t = line.strip().lstrip("#").strip()
            if t: return t[:120]
    except Exception: pass
    return p.name

def build(force=False):
    items = _collect()
    n, errs = _check_haynes(ROOT / "slots" / "haynes" / "methods.jsonl")
    if errs: raise SystemExit("haynes slot fails its rules, not building:\n  " + "\n  ".join(errs[:20]))
    cid = _content_id(items); cur = current()
    if cur and not force:
        mf = ROOT / "versions" / cur / "MANIFEST.json"
        if mf.is_file() and json.loads(mf.read_text()).get("content_id") == cid:
            print(f"unchanged: {cur} already holds these sources"); mirror(); return cur
    vers = sorted((ROOT / "versions").glob("v*")) if (ROOT / "versions").is_dir() else []
    vid = f"v{len(vers) + 1:03d}-{dt.datetime.now(dt.timezone.utc):%Y%m%d}-{cid[:10]}"
    (ROOT / "versions").mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=".build-", dir=ROOT / "versions"))
    files, cat = [], []
    for source, rel, p in items:
        q = tmp / rel; q.parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(p, q)
        h = sha(q); b = q.stat().st_size
        files.append({"path": rel, "sha256": h, "bytes": b, "source": source})
        if source in ("transcripts", "sops"):
            txt = q.read_text(encoding="utf-8", errors="replace")
            cat.append({"id": hashlib.sha1(rel.encode()).hexdigest()[:12], "source": source, "path": rel, "title": _title(q), "words": len(txt.split()), "sha256": h})
    (tmp / "catalog.jsonl").write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in cat))
    try:
        meth = json.loads(SOURCES["method"].read_text()); fws = meth.get("frameworks") or []
        mstat = {"frameworks": len(fws), "citations": sum(len(f.get("cites") or f.get("sources") or []) for f in fws if isinstance(f, dict))}
    except Exception: mstat = {}
    by = {}
    for f in files: d = by.setdefault(f["source"], {"files": 0, "bytes": 0}); d["files"] += 1; d["bytes"] += f["bytes"]
    for extra in ("catalog.jsonl",):
        files.append({"path": extra, "sha256": sha(tmp / extra), "bytes": (tmp / extra).stat().st_size, "source": "derived"})
    shutil.copyfile(HERE, tmp / "rebuild.py"); files.append({"path": "rebuild.py", "sha256": sha(tmp / "rebuild.py"), "bytes": (tmp / "rebuild.py").stat().st_size, "source": "tool"})
    sums = "".join(f"{f['sha256']}  {f['path']}\n" for f in sorted(files, key=lambda x: x["path"]))
    (tmp / "SHA256SUMS").write_text(sums)
    man = {"dataset": "operator-ai knowledge dataset", "schema": SCHEMA, "version": vid, "created_utc": now(), "content_id": cid,
           "previous": cur, "sources": {k: str(v) for k, v in SOURCES.items()} | {"haynes": "slots/haynes/methods.jsonl"},
           "counts": by, "method": mstat, "haynes_rows": n, "files_total": len(files), "bytes_total": sum(f["bytes"] for f in files),
           "sha256sums_sha256": hashlib.sha256(sums.encode()).hexdigest(), "files": files,
           "notes": "Immutable snapshot. Never edit a version; rebuild adds a new one. Verify: python3 rebuild.py verify"}
    (tmp / "MANIFEST.json").write_text(json.dumps(man, indent=1, ensure_ascii=False))
    for p in tmp.rglob("*"):
        if p.is_file(): p.chmod(0o444)
    tmp.rename(ROOT / "versions" / vid)
    (ROOT / "CURRENT").write_text(vid + "\n")
    shutil.copyfile(HERE, ROOT / "rebuild.py")
    _readme()
    with open(ROOT / "versions.log", "a") as f: f.write(f"{now()} built {vid} content={cid[:16]} files={len(files)} bytes={man['bytes_total']}\n")
    print(f"built {vid}: {len(files)} files, {man['bytes_total']:,} bytes")
    mirror(); return vid

def _readme():
    (ROOT / "README.md").write_text(f"""# Knowledge dataset (permanent, versioned, checksummed)

- CURRENT names the live version; versions/<id>/ are immutable snapshots (files 0444), never deleted.
- Each version: MANIFEST.json (counts, sources, sha256 of every file), SHA256SUMS, catalog.jsonl,
  transcripts/, sops/, method/mbang_method.json, haynes/ (empty slot until filled), rebuild.py.
- Mirrors: {', '.join(str(m) for m in MIRRORS)}
- Rebuild: python3 rebuild.py build   (adds a version only if sources changed)
- Verify:  python3 rebuild.py verify  (re-hashes every version in every location -> integrity.json)
- Daily:   cron runs `rebuild.py daily`; failures show as an alert in the owner command centre.
- Haynes slot: slots/haynes/ (see its README: summarised methods + citations only).
""")

def mirror():
    """Mirror = one tar per version + its sha256 (the store filesystem is slow and has no rename/chmod, so few big files;
    the .sha256 is written last and marks the copy complete)."""
    import tarfile
    for m in MIRRORS:
        try:
            m.mkdir(parents=True, exist_ok=True)
            for v in sorted((ROOT / "versions").glob("v*")):
                tarp, mark = m / f"{v.name}.tar", m / f"{v.name}.tar.sha256"
                if mark.is_file() and tarp.is_file(): continue
                with tempfile.NamedTemporaryFile(suffix=".tar", delete=False) as tf: local = Path(tf.name)
                with tarfile.open(local, "w") as t:
                    for f in sorted(v.rglob("*")):
                        if f.is_file(): t.add(f, arcname=f"{v.name}/{f.relative_to(v)}", recursive=False)
                h = sha(local); shutil.copyfile(local, tarp); local.unlink()
                if sha(tarp) != h: raise OSError(f"{tarp.name}: copy hash mismatch")
                shutil.copyfile(v / "MANIFEST.json", m / f"{v.name}.MANIFEST.json")
                mark.write_text(f"{h}  {tarp.name}\n")
            for f in ("CURRENT", "README.md", "rebuild.py", "versions.log"):
                if (ROOT / f).is_file(): shutil.copyfile(ROOT / f, m / f)
            s = m / "slots" / "haynes"; s.mkdir(parents=True, exist_ok=True)
            for f in ("README.md", "methods.jsonl"): shutil.copyfile(ROOT / "slots" / "haynes" / f, s / f)
        except Exception as e: print(f"mirror {m} failed: {type(e).__name__}: {e}")

def _verify_mirror(base):
    """Re-hash each version tar, then every member against the SHA256SUMS inside it."""
    import tarfile
    res = {"location": str(base), "ok": True, "versions": 0, "files": 0, "bytes": 0, "problems": [], "format": "tar per version"}
    cur = (base / "CURRENT").read_text().strip() if (base / "CURRENT").is_file() else None
    res["current"] = cur
    if not cur: res["ok"] = False; res["problems"].append("no CURRENT"); return res
    for mark in sorted(base.glob("v*.tar.sha256")):
        res["versions"] += 1; tarp = base / mark.name[:-7]; name = tarp.name[:-4]
        if not tarp.is_file() or sha(tarp) != mark.read_text().split()[0]: res["ok"] = False; res["problems"].append(f"{tarp.name}: missing or checksum mismatch"); continue
        res["bytes"] += tarp.stat().st_size
        with tarfile.open(tarp) as t:
            mem = {x.name[len(name) + 1:]: x for x in t.getmembers() if x.isfile()}
            sums = t.extractfile(mem["SHA256SUMS"]).read().decode() if "SHA256SUMS" in mem else ""
            if not sums: res["ok"] = False; res["problems"].append(f"{name}: no SHA256SUMS"); continue
            for line in sums.splitlines():
                h, _, rel = line.partition("  ")
                if rel not in mem or hashlib.sha256(t.extractfile(mem[rel]).read()).hexdigest() != h: res["ok"] = False; res["problems"].append(f"{name}: bad {rel}")
                else: res["files"] += 1
    if not (base / f"{cur}.tar.sha256").is_file(): res["ok"] = False; res["problems"].append(f"CURRENT {cur} not mirrored")
    return res

def _verify_dir(base):
    res = {"location": str(base), "ok": True, "versions": 0, "files": 0, "bytes": 0, "problems": []}
    cur = (base / "CURRENT").read_text().strip() if (base / "CURRENT").is_file() else None
    if not cur: res["ok"] = False; res["problems"].append("no CURRENT"); return res
    if not (base / "versions" / cur / "MANIFEST.json").is_file(): res["ok"] = False; res["problems"].append(f"CURRENT {cur} missing")
    for v in sorted((base / "versions").glob("v*")):
        res["versions"] += 1
        sums = v / "SHA256SUMS"
        try:
            man = json.loads((v / "MANIFEST.json").read_text()); txt = sums.read_text()
        except Exception as e: res["ok"] = False; res["problems"].append(f"{v.name}: unreadable manifest/sums ({type(e).__name__})"); continue
        if hashlib.sha256(txt.encode()).hexdigest() != man.get("sha256sums_sha256"): res["ok"] = False; res["problems"].append(f"{v.name}: SHA256SUMS does not match MANIFEST")
        listed = set()
        for line in txt.splitlines():
            h, _, rel = line.partition("  "); listed.add(rel); p = v / rel
            if not p.is_file(): res["ok"] = False; res["problems"].append(f"{v.name}: missing {rel}"); continue
            if sha(p) != h: res["ok"] = False; res["problems"].append(f"{v.name}: checksum mismatch {rel}")
            res["files"] += 1; res["bytes"] += p.stat().st_size
        extra = {p.relative_to(v).as_posix() for p in v.rglob("*") if p.is_file()} - listed - {"SHA256SUMS", "MANIFEST.json"}
        if extra: res["ok"] = False; res["problems"].append(f"{v.name}: {len(extra)} unlisted file(s)")
    res["current"] = cur
    return res

def verify(write=True):
    locs = [_verify_dir(ROOT)] + [_verify_mirror(m) for m in MIRRORS]
    try: drift = _content_id(_collect()) != json.loads((ROOT / "versions" / current() / "MANIFEST.json").read_text()).get("content_id")
    except SystemExit as e: drift = None; locs[0]["problems"].append(str(e))
    except Exception: drift = None
    n, herrs = _check_haynes(ROOT / "slots" / "haynes" / "methods.jsonl")
    same = len({l.get("current") for l in locs}) == 1
    ok = all(l["ok"] for l in locs) and same and not herrs
    out = {"at": now(), "ok": ok, "current": current(), "locations": locs, "mirrors_in_sync": same, "sources_changed": drift,
           "haynes_rows": n, "haynes_problems": herrs[:20]}
    if write:
        (ROOT / "integrity.json").write_text(json.dumps(out, indent=1))
        with open(ROOT / "integrity.log", "a") as f: f.write(f"{out['at']} ok={ok} current={out['current']} drift={drift} " + "; ".join(p for l in locs for p in l["problems"])[:500] + "\n")
    return out

def main(argv):
    cmd = (argv[1] if len(argv) > 1 else "verify")
    ROOT.mkdir(parents=True, exist_ok=True)
    if cmd == "build": build(force="--force" in argv)
    elif cmd == "daily":
        v = verify()
        if v.get("sources_changed") or not current(): build()
        mirror(); v = verify()
    elif cmd == "verify": v = verify()
    else: raise SystemExit(__doc__)
    if cmd != "build":
        print(json.dumps({k: v[k] for k in ("at", "ok", "current", "mirrors_in_sync", "sources_changed", "haynes_rows")}))
        print("\n".join(f"  {l['location']}: ok={l['ok']} versions={l['versions']} files={l['files']} bytes={l['bytes']:,} {'; '.join(l['problems'][:3])}" for l in v["locations"]))
        return 0 if v["ok"] else 2
    return 0

if __name__ == "__main__": sys.exit(main(sys.argv))
