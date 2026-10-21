"""Incremental, idempotent ingest of MBang's Kajabi material (SPEC_MBANG_v2.md section 3.3). Local only, zero AI calls.

Source (READ-ONLY, written by Grok Bot): /workspace/refs/mbang_kajabi/  (override: OPERATOR_KAJABI_DIR)
  transcripts  any .md with "**[h:mm:ss]**" paragraph stamps (transcript_A.md, videos/*.md, transcripts/*.md)
  metadata     "- URL:", "- Exact title:", "- Category:", "Wistia media ID:" lines, in the same file or a paired lesson_<key>*.md
  breakdowns   videos/*.md without stamps, learnings.md                -> doc_type=breakdown
  SOP docs     sops/*.txt (Google Doc exports, <name>__<docid8>.txt)    -> doc_type=sop; skipped when the same Google Doc
               is already in /workspace/sops (duplicate_of_sop), so nothing is indexed twice
Keyed on (relative path + SHA-256 of the content it depends on): unchanged files are skipped, new/changed ones are re-emitted
as <id>.<hash8>.txt (+ .times.json), so a promoted snapshot keeps reading its pinned version until kb_build promotes again.
Usage: PYTHONPATH=. .venv/bin/python scripts/kb_ingest_kajabi.py [--dry-run]"""
import argparse, hashlib, json, os, re, time
from pathlib import Path
from operator_ai import config, kb_sources

SRC = Path(os.environ.get("OPERATOR_KAJABI_DIR", "/workspace/refs/mbang_kajabi"))
OUT = lambda: Path(config.KB_DIR) / "kajabi"
STAMP = re.compile(r"^\*\*\[(\d+):(\d\d):(\d\d)\]\*\*\s*(.*)$")
META = {"url": re.compile(r"^-?\s*URL:\s*(\S+)", re.M), "title": re.compile(r"^-?\s*Exact title:\s*(.+)$", re.M),
        "category": re.compile(r"^-?\s*Category:\s*(.+)$", re.M), "wistia_id": re.compile(r"Wistia media ID:\s*([a-z0-9]{10})", re.I),
        "duration": re.compile(r"Length\s+([\d:]+)")}
SKIP_DIRS = {"chunks", "audio", "frames"}

def sha(*parts):
    h = hashlib.sha256()
    for p in parts: h.update(p if isinstance(p, bytes) else p.encode())
    return h.hexdigest()

def meta_from(text):
    m = {k: (rx.search(text).group(1).strip() if rx.search(text) else "") for k, rx in META.items()}
    if not m["title"]:
        t = re.search(r"^#\s*(?:Transcript\s+\w+:\s*|Lesson\s+\w+:\s*)?(.+)$", text, re.M); m["title"] = t.group(1).strip() if t else ""
    pm = re.search(r"/products/([^/]+)/", m["url"]); m["product"] = pm.group(1) if pm else ""
    m["section"] = m["category"].split(",")[0].strip() if m["category"] else ""
    return m

def existing_sop_ids():
    out = set()
    try:
        for line in (config.SOPS_DIR / "ids.txt").read_text().splitlines():
            p = line.split()
            if len(p) >= 2: out.add(p[-1].rsplit("/", 1)[-1][:8])
    except OSError: pass
    return out

def discover():
    """Yield (kind, relpath, path, extra_dep_paths)."""
    files = [p for p in SRC.rglob("*") if p.is_file() and not (set(p.relative_to(SRC).parts[:-1]) & SKIP_DIRS)]
    lessons = {re.match(r"lesson_([A-Za-z0-9]+)", p.name).group(1): p for p in files if p.name.startswith("lesson_") and p.suffix == ".md"}
    for p in sorted(files):
        rel = str(p.relative_to(SRC))
        if p.suffix == ".txt" and p.parent.name == "sops" and p.name not in ("ids.txt",):
            yield "sop", rel, p, []
        elif p.suffix == ".md":
            head = p.read_text(encoding="utf-8", errors="ignore")
            if any(STAMP.match(l.strip()) for l in head.splitlines()[:80]):
                key = re.match(r"transcript_([A-Za-z0-9]+)", p.stem)
                dep = [lessons[key.group(1)]] if key and key.group(1) in lessons else []
                yield "video", rel, p, dep
            elif p.parent.name == "videos" or p.name == "learnings.md":
                yield "breakdown", rel, p, []
            # lesson_*.md / toc.md / resources_sop.md: metadata only (used for pairing), not indexed

def emit(kind, rel, p, deps, sop_ids):
    text = p.read_text(encoding="utf-8", errors="ignore")
    meta = meta_from(text)
    for d in deps:
        dm = meta_from(d.read_text(encoding="utf-8", errors="ignore"))
        meta.update({k: v for k, v in dm.items() if v and (not meta.get(k) or k in ("url", "category", "section", "product"))})
    lines, times = [], []
    if kind == "video":
        for l in text.splitlines():
            m = STAMP.match(l.strip())
            if m: times.append(int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3))); lines.append(m.group(4))
        did = meta["wistia_id"] or re.sub(r"[^a-z0-9]+", "-", p.stem.lower())
    elif kind == "sop":
        stem, _, gid = p.stem.rpartition("__")
        if gid and gid[:8] in sop_ids: return dict(id="sop-" + p.stem, status="duplicate_of_sop", note="same Google Doc already indexed from /workspace/sops")
        lines = [re.sub(r"\s+", " ", l).strip() for l in text.splitlines() if l.strip()]
        meta["title"] = (stem or p.stem).replace("_", " ").strip().title(); meta["section"] = meta["section"] or "Resources & SOPs"
        meta["product"] = meta["product"] or "mgo-resources-sop-s"
        did = "sop-" + (stem or p.stem)
    else:
        lines = [l for l in text.splitlines() if l.strip()]
        did = "notes-" + re.sub(r"[^a-z0-9]+", "-", p.stem.lower())
    words = sum(len(l.split()) for l in lines)
    if words < 100: return dict(id=did, status="too_short", words=words)
    h8 = sha(text, *[d.read_text(errors="ignore") for d in deps])[:8]
    fn = f"{did}.{h8}.txt"
    (OUT() / fn).write_text("\n".join(lines) + "\n", encoding="utf-8")
    if times: (OUT() / f"{did}.{h8}.times.json").write_text(json.dumps(times))
    return dict(id=did, status="ok", file=fn, words=words, lines=len(lines), doc_type=kind, title=meta["title"] or did,
                url=meta["url"], section=meta["section"], product=meta["product"], wistia_id=meta["wistia_id"],
                duration=meta["duration"], timestamps=bool(times))

def run(dry=False):
    OUT().mkdir(parents=True, exist_ok=True)
    sp = OUT() / "state.json"
    state = json.loads(sp.read_text()) if sp.exists() else {}
    sop_ids = existing_sop_ids(); seen = set(); stats = dict(new=0, changed=0, unchanged=0, skipped=0)
    for kind, rel, p, deps in discover():
        seen.add(rel)
        key = sha(rel, p.read_bytes(), *[d.read_bytes() for d in deps])
        if state.get(rel, {}).get("hash") == key: stats["unchanged"] += 1; continue
        stats["changed" if rel in state else "new"] += 1
        if dry: continue
        rec = emit(kind, rel, p, deps, sop_ids)
        rec.update(source_path=rel, source="kajabi", author="MBang", licence_status=kb_sources.OWNER,
                   ingested=time.strftime("%Y-%m-%dT%H:%M:%S%z"))
        if rec["status"] != "ok": stats["skipped"] += 1
        state[rel] = dict(hash=key, rec=rec)
    for rel in [r for r in state if r not in seen]:   # source file removed -> drop from manifest (old pinned file stays for live snapshot)
        del state[rel]
    if not dry:
        sp.write_text(json.dumps(state, indent=1))
        recs = {}
        for v in state.values(): recs[v["rec"]["id"]] = v["rec"]   # one record per doc id (last wins)
        kb_sources.manifest_path("kajabi").write_text("".join(json.dumps(r) + "\n" for r in recs.values()))
    ok = [v["rec"] for v in state.values() if v["rec"].get("status") == "ok"]
    print(json.dumps(dict(**stats, total_tracked=len(state), ok_docs=len(ok), by_type={t: sum(r["doc_type"] == t for r in ok) for t in ("video", "breakdown", "sop")},
                          words=sum(r["words"] for r in ok), duplicates_of_existing_sops=sum(v["rec"]["status"] == "duplicate_of_sop" for v in state.values()))))

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--dry-run", action="store_true"); run(ap.parse_args().dry_run)
