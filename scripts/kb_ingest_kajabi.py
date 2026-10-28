"""Incremental, idempotent ingest of MBang's Kajabi library (SPEC_MBANG_v2.md section 3.3). Local only, zero AI calls.

Source (READ-ONLY, written by Grok Bot): /workspace/refs/mbang_kajabi/   (override: OPERATOR_KAJABI_DIR). I never touch the portal.
  videos/<slug>/transcript.md   timestamped transcript -> doc_type=video; cites "lesson title @ h:mm:ss"
  videos/<slug>/breakdown.md    per-video breakdown    -> doc_type=breakdown; cites the lesson title
  videos/<slug>/frames/         slide keyframes: NOT ingested; the folder path + count go into metadata
  transcripts_status.csv        only videos whose status is done are ingested. Until that file exists: folders that have a
                                transcript.md and no in-progress work/*.tmp
  videos.csv                    catalogue (product, category, index, title, post_url, wistia_id, duration) -> metadata
  learnings.md, assets/*.txt|*.md, sops/*.txt  -> doc_type=notes / asset / sop
  legacy flat files (transcript_<k>.md + lesson_<k>_*.md) from the first batch are still read until videos/ supersedes them
Dedup: SOPs already indexed from /workspace/sops (same Google Doc id) and assets whose text is already in the owner corpus
are recorded as duplicates, not indexed twice. A video with the same Wistia id as an old /workspace/course transcript
supersedes it at read time (corpus.list_documents).
Idempotent: keyed on relative path + SHA-256 of the file (and its paired files). Unchanged files are skipped; new or changed
ones are re-emitted as <id>.<hash8>.txt (+ .times.json), so a promoted snapshot keeps its pinned version until kb_build.py.
Usage: PYTHONPATH=. .venv/bin/python scripts/kb_ingest_kajabi.py [--dry-run]"""
import argparse, csv, hashlib, json, os, re, time
from pathlib import Path
from operator_ai import config, kb_sources, content_policy

SRC = Path(os.environ.get("OPERATOR_KAJABI_DIR", "/workspace/refs/mbang_kajabi"))
OUT = lambda: Path(config.KB_DIR) / "kajabi"
# paragraph stamps: "**[0:02:00]** text", "[00:02:00] text", "[02:00] text", "(1:02:03) text", "00:02:00 - text"
STAMP = re.compile(r"^\**[\[(]?(?:(\d{1,2}):)?(\d{1,2}):(\d\d)(?:\.\d+)?[\])]?\**\s*[-–:]?\s*(.*)$")
META = {"url": re.compile(r"^[-*\s]*(?:URL|Post URL):\**\s*(\S+)", re.M | re.I),
        "title": re.compile(r"^[-*\s]*(?:Exact title|Title|Lesson title|Lesson):\**\s*(.+)$", re.M | re.I),
        "category": re.compile(r"^[-*\s]*(?:Category|Section):\**\s*(.+)$", re.M | re.I),
        "product": re.compile(r"^[-*\s]*Product:\**\s*(.+)$", re.M | re.I),
        "wistia_id": re.compile(r"Wistia(?: media)?(?: ID)?:?\**\s*`?([a-z0-9]{10})\b", re.I),
        "duration": re.compile(r"(?:Length|Duration):?\**\s*([\d:]{4,8})", re.I)}
SCHEMA = "2"   # bump when the record format changes: every file is re-emitted once
DONE = {"done", "complete", "completed", "ok", "finished", "transcribed"}
TEXT_EXT = {".md", ".txt"}

def sha(*parts):
    h = hashlib.sha256()
    for p in parts: h.update(p if isinstance(p, bytes) else p.encode())
    return h.hexdigest()

def slugify(s): return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")

def stamp(line):
    m = STAMP.match(line.strip())
    if not m or not m.group(4) or (m.group(1) is None and not line.strip().startswith(("[", "(", "*"))): return None
    return int(m.group(1) or 0) * 3600 + int(m.group(2)) * 60 + int(m.group(3)), m.group(4).replace("**", "").strip()

def meta_from(text):
    head = "\n".join(text.splitlines()[:60])
    m = {k: (rx.search(head).group(1).strip().strip("*`") if rx.search(head) else "") for k, rx in META.items()}
    if not m["title"]:
        t = re.search(r"^#\s*(?:Transcript(?:\s+\w+)?:\s*|Lesson(?:\s+\w+)?:\s*|Breakdown:\s*)?(.+)$", head, re.M)
        m["title"] = t.group(1).strip() if t and not re.match(r"^(Lesson|Transcript)\s+\w+$", t.group(1).strip()) else ""
    pm = re.search(r"/products/([^/]+)/", m["url"])
    if pm and not m["product"]: m["product"] = pm.group(1)
    m["section"] = m.pop("category").split(",")[0].strip()
    return {k: v for k, v in m.items() if v}

def catalogue():
    """videos.csv -> list of rows (product, category, index, title, post_url, wistia_id, duration)."""
    p = SRC / "videos.csv"
    if not p.exists(): return []
    with open(p, newline="", encoding="utf-8", errors="ignore") as f: return [{k.strip(): (v or "").strip() for k, v in r.items() if k} for r in csv.DictReader(f)]

def match_row(slug, rows, text_meta):
    """Catalogue row for a video folder: Wistia id first, then the title part of the slug (<prefix>_<nn>_<title-slug>)."""
    if text_meta.get("wistia_id"):
        for r in rows:
            if r.get("wistia_id") == text_meta["wistia_id"]: return r
    t = slugify(re.sub(r"^[a-z]+_\d+_", "", slug))
    if len(t) < 6: return None
    def ok(r):
        rs = slugify(r.get("title"))
        n = min(len(t), len(rs), 40)
        return n >= 6 and rs[:n] == t[:n]
    hits = [r for r in rows if ok(r)]
    if len(hits) > 1:   # same title in two products: use the number in the slug
        num = (re.match(r"^[a-z]+_(\d+)_", slug) or [None, ""])[1].lstrip("0")
        hits = [r for r in hits if r.get("index") == num] or hits
    return hits[0] if hits else None

def status_map():
    """transcripts_status.csv -> {slug or wistia id: status}; column names matched loosely."""
    p = SRC / "transcripts_status.csv"
    if not p.exists(): return None
    out = {}
    with open(p, newline="", encoding="utf-8", errors="ignore") as f:
        for row in csv.DictReader(f):
            row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
            st = next((row[k] for k in row if "status" in k), "").lower()
            for k in ("slug", "folder", "dir", "video", "video_slug", "wistia_id", "id", "name"):
                if row.get(k): out[row[k].rstrip("/").rsplit("/", 1)[-1]] = st
    return out

def video_done(d, stmap):
    if stmap is not None: return stmap.get(d.name, "") in DONE
    if not (d / "transcript.md").exists(): return False
    return not ((d / "work").exists() and any((d / "work").glob("*.tmp")))

def discover():
    """Yield (kind, relpath, path, deps, video_dir)."""
    stmap = status_map(); vdir = SRC / "videos"
    if vdir.exists():
        for d in sorted(x for x in vdir.iterdir() if x.is_dir()):
            if not video_done(d, stmap): continue
            if content_policy.is_excluded(path=str(d)): continue   # e.g. weekly_20 (operator_ai/content_policy.py): never ingested
            tr, bd = d / "transcript.md", d / "breakdown.md"
            if tr.exists(): yield "video", str(tr.relative_to(SRC)), tr, [bd] if bd.exists() else [], d
            if bd.exists(): yield "breakdown", str(bd.relative_to(SRC)), bd, [tr] if tr.exists() else [], d
    if (SRC / "sops").exists():
        for p in sorted((SRC / "sops").glob("*.txt")):
            if p.name != "ids.txt": yield "sop", str(p.relative_to(SRC)), p, [], None
    if (SRC / "assets").exists():
        for p in sorted((SRC / "assets").rglob("*")):
            if p.is_file() and p.suffix.lower() in TEXT_EXT: yield "asset", str(p.relative_to(SRC)), p, [], None
    if (SRC / "learnings.md").exists(): yield "notes", "learnings.md", SRC / "learnings.md", [], None
    lessons = {re.match(r"lesson_([A-Za-z0-9]+)", p.name).group(1): p for p in SRC.glob("lesson_*.md")}
    for p in sorted(SRC.glob("transcript_*.md")):
        key = p.stem.split("_", 1)[1]
        yield "video", p.name, p, [lessons[key]] if key in lessons else [], None

def existing_sop_ids():
    out = set()
    try:
        for line in (config.SOPS_DIR / "ids.txt").read_text().splitlines():
            p = line.split()
            if len(p) >= 2: out.add(p[-1].rsplit("/", 1)[-1][:8])
    except OSError: pass
    return out

_OWNER_SHINGLES = None
def _shingles(text, n=6):
    w = re.findall(r"[a-z0-9]+", text.lower()); return {" ".join(w[i:i + n]) for i in range(0, max(0, len(w) - n), 3)}
def already_in_owner_corpus(text):
    """True when >=70% of the text's 6-word shingles are already in a course/SOP doc (e.g. the Hammer Them PDF text)."""
    global _OWNER_SHINGLES
    if _OWNER_SHINGLES is None:
        from operator_ai import corpus
        _OWNER_SHINGLES = set()
        for d in corpus.list_documents(include_kb=False):
            if d["kind"] == "sop": _OWNER_SHINGLES |= _shingles(open(d["path"], errors="ignore").read())
    s = _shingles(text)
    return bool(s) and len(s & _OWNER_SHINGLES) / len(s) >= 0.7

def emit(kind, rel, p, deps, sop_ids, d, rows):
    text = p.read_text(encoding="utf-8", errors="ignore")
    meta = {}
    for t in [x.read_text(encoding="utf-8", errors="ignore") for x in deps] + [text]:   # this file's own header wins
        meta.update(meta_from(t))
    if d is not None or kind == "video":
        row = match_row(d.name if d is not None else p.stem, rows, meta)
        if row:
            meta.setdefault("wistia_id", row.get("wistia_id", "")); meta.setdefault("url", row.get("post_url", ""))
            meta["title"] = row.get("title") or meta.get("title", ""); meta["section"] = row.get("category") or meta.get("section", "")
            meta["product"] = row.get("product") or meta.get("product", ""); meta.setdefault("duration", row.get("duration", ""))
            meta["lesson_index"] = row.get("index", "")
    if d is not None:
        fr = d / "frames"
        meta.update(slug=d.name, frames=str(fr) if fr.exists() else "", frames_count=sum(1 for _ in fr.iterdir()) if fr.exists() else 0)
        meta.setdefault("title", re.sub(r"^[a-z]+_\d+_", "", d.name).replace("-", " ").capitalize())
    lines, times = [], []
    lesson = meta.get("wistia_id") or (d.name if d is not None else slugify(p.stem))
    if kind == "video":
        for l in text.splitlines():
            st = stamp(l)
            if st: times.append(st[0]); lines.append(st[1])
        if not lines: lines = [l.strip() for l in text.splitlines() if l.strip() and not l.startswith("#")]
        did = lesson
    elif kind == "sop":
        stem, _, gid = p.stem.rpartition("__")
        if gid and gid[:8] in sop_ids: return dict(id="sop-" + p.stem, status="duplicate_of_sop", note="same Google Doc already indexed from /workspace/sops")
        lines = [re.sub(r"\s+", " ", l).strip() for l in text.splitlines() if l.strip()]
        meta.update(title=(stem or p.stem).replace("_", " ").strip().title(), section="Resources & SOPs", product="MGO Resources & SOPs")
        did = "sop-" + (stem or p.stem)
    else:
        lines = [l.rstrip() for l in text.splitlines() if l.strip()]
        did = {"breakdown": "bd-" + lesson, "asset": "asset-" + slugify(p.stem), "notes": "notes-learnings"}[kind]
        if kind == "asset":
            if already_in_owner_corpus(text): return dict(id=did, status="duplicate_of_owner_doc")
            meta["title"] = re.sub(r"^res\d+\s+", "", p.stem.replace("_", " ")).strip().title()
        if kind == "notes": meta["title"] = "Programme learnings (Kajabi notes)"
    words = sum(len(l.split()) for l in lines)
    if words < 100: return dict(id=did, status="too_short", words=words)
    h8 = sha(text)[:8]; fn = f"{did}.{h8}.txt"
    (OUT() / fn).write_text("\n".join(lines) + "\n", encoding="utf-8")
    if times and len(times) == len(lines): (OUT() / f"{did}.{h8}.times.json").write_text(json.dumps(times))
    return dict(id=did, status="ok", file=fn, words=words, lines=len(lines), doc_type=kind, title=meta.get("title") or did,
                url=meta.get("url", ""), section=meta.get("section", ""), product=meta.get("product", ""),
                wistia_id=meta.get("wistia_id", "") if kind == "video" else "", lesson_id=lesson, duration=meta.get("duration", ""),
                lesson_index=meta.get("lesson_index", ""), timestamps=bool(times), slug=meta.get("slug", ""),
                frames=meta.get("frames", ""), frames_count=meta.get("frames_count", 0))

def run(dry=False):
    OUT().mkdir(parents=True, exist_ok=True)
    sp = OUT() / "state.json"
    state = json.loads(sp.read_text()) if sp.exists() else {}
    sop_ids, rows = existing_sop_ids(), catalogue(); seen = set(); stats = dict(new=0, changed=0, unchanged=0, skipped=0)
    found = list(discover())
    # a legacy flat transcript is dropped once the same lesson exists under videos/
    vid_dirs = {f[4].name for f in found if f[4] is not None}
    for rel in [r for r in state if content_policy.is_excluded(path=r) or content_policy.is_excluded(doc_id=(state[r].get('rec') or {}).get('id', ''), url=(state[r].get('rec') or {}).get('url', ''))]:
        del state[rel]                                    # purge anything excluded after it was ingested
    for kind, rel, p, deps, vd in found:
        seen.add(rel)
        key = sha(SCHEMA, rel, p.read_bytes(), *[x.read_bytes() for x in deps])
        if state.get(rel, {}).get("hash") == key: stats["unchanged"] += 1; continue
        stats["changed" if rel in state else "new"] += 1
        if dry: continue
        rec = emit(kind, rel, p, deps, sop_ids, vd, rows)
        rec.update(source_path=rel, source="kajabi", author="MBang", licence_status=kb_sources.OWNER, ingested=time.strftime("%Y-%m-%dT%H:%M:%S%z"))
        if rec["status"] != "ok": stats["skipped"] += 1
        state[rel] = dict(hash=key, rec=rec)
    for rel in [r for r in state if r not in seen]: del state[rel]   # removed at source -> leaves the manifest (pinned file stays)
    recs = {}
    for rel, v in sorted(state.items(), key=lambda kv: (kv[0].startswith("videos/"), kv[0])):   # videos/ beats legacy flat files
        recs[v["rec"]["id"]] = v["rec"]
    if not dry:
        sp.write_text(json.dumps(state, indent=1))
        kb_sources.manifest_path("kajabi").write_text("".join(json.dumps(r) + "\n" for r in recs.values()))
    ok = [r for r in recs.values() if r.get("status") == "ok"]
    print(json.dumps(dict(**stats, tracked_files=len(state), ok_docs=len(ok),
                          by_type={t: sum(r["doc_type"] == t for r in ok) for t in ("video", "breakdown", "sop", "asset", "notes")},
                          lessons_with_transcript=len({r.get("lesson_id") for r in ok if r["doc_type"] == "video"}), catalogue_videos=len(rows),
                          words=sum(r["words"] for r in ok), duplicates=sum(r["status"].startswith("duplicate") for r in recs.values()))))

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--dry-run", action="store_true"); run(ap.parse_args().dry_run)
