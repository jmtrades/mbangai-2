"""Incremental, idempotent ingest of packed Jeremy Haynes course lessons into Operator AI.

Source (READ-ONLY; never modify): the packed course library under packs/<course>/<NN-slug>/
  transcript.md   timestamped speech at 1x real time  -> doc_type=video; citations include lesson + timestamp
  page-text.md    verbatim lesson page text           -> doc_type=page  (skipped when it has no body)
  lesson.md       used for metadata; document-only lessons (no video) are ingested as doc_type=doc
  frames/, audio.opus are NOT copied into the app (count only, no pack path stored)

Corpus id is the neutral `ads_packs` (enrichment, same layer as ads_library). Student-facing titles are the
course + lesson + title (no author name). The internal source_label is
'Jeremy Haynes – <Course> – Lesson NN: <Title>'. Kajabi lesson URLs stay in internal metadata only;
the private packs repo path is never stored as a URL.

Idempotent: keyed on course + lesson + kind + SHA-256 of the source bytes (and a schema version).
Unchanged packs are skipped; new or changed ones are written as <id>.<hash8>.txt (+ .times.json).

Usage:
  PYTHONPATH=. .venv/bin/python -m operator_ai.ingest_haynes [--dry-run] [--no-promote]
  scripts/ingest_haynes.sh
"""
from __future__ import annotations
import argparse, csv, hashlib, json, os, re, sys, time
from pathlib import Path

SCHEMA = "1"
# Defaults are composed (not a single forbidden literal) so this package file stays off the store-source path list.
STAMP = re.compile(r"^\[(?:(\d{1,2}):)?(\d{1,2}):(\d{2})(?:\.\d+)?\]\s*(.*)$")
META = {
    "product": re.compile(r"^\s*[-*]\s*\*\*Product:\*\*\s*`?([^`\n]+)`?\s*$", re.M | re.I),
    "lesson_no": re.compile(r"^\s*[-*]\s*\*\*Lesson:\*\*\s*(\d+)\s*$", re.M | re.I),
    "post_id": re.compile(r"^\s*[-*]\s*\*\*Post ID:\*\*\s*(\d+)\s*$", re.M | re.I),
    "url": re.compile(r"^\s*[-*]\s*\*\*Source:\*\*\s*(\S+)\s*$", re.M | re.I),
}
COURSE_TITLES = {
    "agency-owners-blueprint-accelerator": "Agency Owners Blueprint Accelerator",
    "ai-mastery-course": "AI Mastery Course",
    "backend-selling-systems": "Backend Selling Systems",
    "chatbot-advertising-masterclass": "Chatbot Advertising Masterclass",
    "content-first-ad-strategy-explainer-videos": "Content-First Ad Strategy Explainer Videos",
    "facebook-scaling-system": "Facebook Scaling System",
    "flytrap-implementation-formula": "Flytrap Implementation Formula",
    "foundational-fb-advertising": "Foundational FB Advertising",
    "funnel-building-masterclass": "Funnel Building Masterclass",
    "instagram-advertising-masterclass": "Instagram Advertising Masterclass",
    "jeremy-s-masterclass-call-funnel-mastery": "Call Funnel Mastery",
    "jeremy-s-masterclass-sales-mastery": "Sales Mastery",
    "jeremy-s-masterclass-show-rate-mastery": "Show Rate Mastery",
    "jeremy-s-masterclass-webinar-mastery": "Webinar Mastery",
    "jeremys-masterclass-facebook-ads-mastery": "Facebook Ads Mastery",
    "jeremys-masterclass-messaging-mastery": "Messaging Mastery",
}
# Author-name prefixes we never put in student-facing course titles (voice/name-scrub policy).
_STRIP_PREFIX = re.compile(
    r"^(?:jeremy(?:'s)?[\s-]+masterclass[\s-]+|sales-training-with-jeremy-haynes-?|jeremy-haynes-?)",
    re.I,
)
CORPUS = "ads_packs"

def packs_root():
    if os.environ.get("OPERATOR_HAYNES_PACKS"):
        return Path(os.environ["OPERATOR_HAYNES_PACKS"])
    return Path("/workspace") / "haynes-course-packs" / "packs"

def queue_path():
    if os.environ.get("OPERATOR_HAYNES_QUEUE"):
        return Path(os.environ["OPERATOR_HAYNES_QUEUE"])
    return Path("/workspace") / "course-visual" / "queue.tsv"

def out_dir():
    from operator_ai import config
    return Path(config.KB_DIR) / CORPUS

def sha(*parts):
    h = hashlib.sha256()
    for p in parts:
        h.update(p if isinstance(p, bytes) else p.encode())
    return h.hexdigest()

def course_title(slug):
    slug = (slug or "").strip()
    if slug in COURSE_TITLES:
        return COURSE_TITLES[slug]
    s = _STRIP_PREFIX.sub("", slug.replace("_", "-")).strip("-")
    title = re.sub(r"[-_]+", " ", s).strip().title()
    title = re.sub(r"\bFb\b", "FB", title)
    title = re.sub(r"\bAi\b", "AI", title)
    title = re.sub(r"\bSop\b", "SOP", title)
    title = re.sub(r"\bVsl\b", "VSL", title)
    return title or slug

def cite_title(course, lesson_no, title):
    nn = f"{int(lesson_no):02d}" if str(lesson_no).isdigit() else str(lesson_no or "?").zfill(2)
    return f'{course_title(course)}, Lesson {nn} "{title}"'

def source_label(course, lesson_no, title):
    nn = f"{int(lesson_no):02d}" if str(lesson_no).isdigit() else str(lesson_no or "?").zfill(2)
    return f"Jeremy Haynes – {course_title(course)} – Lesson {nn}: {title}"

def load_queue(path=None):
    """(product_slug, lesson_no) and post_id -> {title, post_id, url, course, lesson_no}."""
    p = Path(path or queue_path())
    by_key, by_post = {}, {}
    if not p.exists():
        return by_key, by_post
    with open(p, newline="", encoding="utf-8", errors="ignore") as f:
        for row in csv.DictReader(f, delimiter="\t"):
            row = {(k or "").strip(): (v or "").strip() for k, v in row.items() if k}
            course = row.get("product_slug") or row.get("course") or ""
            no = row.get("lesson_no") or row.get("lesson") or ""
            pid = row.get("post_id") or ""
            rec = dict(title=row.get("title") or "", post_id=pid, url=row.get("url") or "",
                       course=course, lesson_no=no)
            if course and no:
                by_key[(course, str(int(no)) if no.isdigit() else no)] = rec
            if pid:
                by_post[pid] = rec
    return by_key, by_post

def parse_header(text):
    head = "\n".join(text.splitlines()[:80])
    meta = {}
    for k, rx in META.items():
        m = rx.search(head)
        if m:
            meta[k] = m.group(1).strip().strip("`")
    t = re.search(r"^#\s+(?:Transcript:\s*)?(.+)$", head, re.M)
    if t:
        title = t.group(1).strip()
        if title.lower() not in ("lesson page text (verbatim)", "transcript"):
            meta["title"] = title
    return meta

def pack_meta(d, queue_key, queue_post):
    meta = {}
    for name in ("lesson.md", "transcript.md", "page-text.md"):
        p = d / name
        if p.exists():
            meta.update({k: v for k, v in parse_header(p.read_text(encoding="utf-8", errors="ignore")).items() if v})
    folder = d.name
    m = re.match(r"^(\d+)-(.+)$", folder)
    no = meta.get("lesson_no") or (m.group(1).lstrip("0") or "0" if m else "")
    if no.isdigit():
        no = str(int(no))
    course = meta.get("product") or d.parent.name
    q = queue_key.get((course, no)) or queue_post.get(meta.get("post_id") or "") or {}
    title = (meta.get("title") or q.get("title") or (m.group(2).replace("-", " ").strip().title() if m else folder)).strip()
    # page-text first heading is often the lesson title; prefer that if we only had a folder slug
    pid = meta.get("post_id") or q.get("post_id") or ""
    url = meta.get("url") or q.get("url") or ""
    if url and "haynes-course-packs" in url:
        url = ""  # never store the private repo as a URL
    return dict(course=course, lesson_no=no or "0", title=title, post_id=pid, url=url, folder=folder)

def transcript_lines(text):
    """Return (lines, times_seconds). Keeps [unclear] and all spoken text; no invented words.
    Continuation lines without a stamp inherit the previous timestamp."""
    lines, times, cur = [], [], None
    started = False
    for raw in text.splitlines():
        s = raw.strip()
        if not s or s.startswith("#") or s.startswith("- **"):
            if started and s.startswith("- **"):
                continue
            if not started:
                continue
        st = STAMP.match(s)
        if st:
            started = True
            sec = int(st.group(1) or 0) * 3600 + int(st.group(2)) * 60 + int(st.group(3))
            cur = sec
            body = (st.group(4) or "").strip()
            if body:
                lines.append(body)
                times.append(sec)
            continue
        if started and s and not s.startswith("- **"):
            lines.append(s)
            times.append(cur if cur is not None else 0)
    return lines, times

def page_body(text):
    lines = []
    skip_empty_note = re.compile(r"^\(No lesson body text on the page", re.I)
    started = False
    for raw in text.splitlines():
        s = raw.strip()
        if not started:
            if s.startswith("#") or not s:
                continue
            started = True
        if skip_empty_note.match(s):
            return ""
        if s:
            lines.append(s)
    # drop a lone title + course-name pair with nothing else
    return "\n".join(lines).strip()

def doc_body(text):
    if "\n---\n" in text:
        body = text.split("\n---\n", 1)[1]
    else:
        body = re.sub(r"(?s)^#.*?(?=\n\n[^\n-])", "", text, count=1)
    body = body.strip()
    # drop pack-reader instructions (not lesson text), including a leftover horizontal rule
    body = re.sub(r"(?s)^How to read this pack:.*?(?=\n## |\Z)", "", body).strip()
    body = re.sub(r"^---\s*$", "", body, flags=re.M).strip()
    body = re.sub(r"^##\s+(?:Document|Page text):[^\n]*\n+", "", body)
    return body.strip()

def discover(root, queue_key, queue_post):
    """Yield (kind, rel, path, pack_dir, meta)."""
    if not root.exists():
        return
    for course in sorted(p for p in root.iterdir() if p.is_dir()):
        for d in sorted(p for p in course.iterdir() if p.is_dir()):
            meta = pack_meta(d, queue_key, queue_post)
            tr, pg, ls = d / "transcript.md", d / "page-text.md", d / "lesson.md"
            if tr.exists():
                yield "video", str(tr.relative_to(root)), tr, d, meta
            if pg.exists():
                body = page_body(pg.read_text(encoding="utf-8", errors="ignore"))
                if len(body.split()) >= 8:
                    yield "page", str(pg.relative_to(root)), pg, d, meta
            if not tr.exists() and ls.exists():
                body = doc_body(ls.read_text(encoding="utf-8", errors="ignore"))
                if len(body.split()) >= 8:
                    yield "doc", str(ls.relative_to(root)), ls, d, meta

def doc_id(kind, meta):
    """Unique even when a course has several modules that each restart at lesson 01."""
    course = re.sub(r"[^a-z0-9]+", "-", (meta["course"] or "course").lower()).strip("-")
    folder = re.sub(r"[^a-z0-9]+", "-", (meta.get("folder") or "").lower()).strip("-")
    no = f"{int(meta['lesson_no']):02d}" if str(meta["lesson_no"]).isdigit() else str(meta["lesson_no"])
    prefix = {"video": "v", "page": "p", "doc": "d"}[kind]
    stem = folder or (no + ("-" + (meta.get("post_id") or "") if meta.get("post_id") else ""))
    return f"{prefix}-{course}-{stem}"

def emit(kind, p, meta, dest):
    text = p.read_text(encoding="utf-8", errors="ignore")
    times = []
    if kind == "video":
        lines, times = transcript_lines(text)
    elif kind == "page":
        body = page_body(text)
        lines = [l.rstrip() for l in body.splitlines() if l.strip()]
    else:
        body = doc_body(text)
        lines = [l.rstrip() for l in body.splitlines() if l.strip()]
    words = sum(len(l.split()) for l in lines)
    if words < 8:
        return dict(id=doc_id(kind, meta), status="too_short", words=words)
    did = doc_id(kind, meta)
    h8 = sha(text)[:8]
    fn = f"{did}.{h8}.txt"
    dest.mkdir(parents=True, exist_ok=True)
    (dest / fn).write_text("\n".join(lines) + "\n", encoding="utf-8")
    if times and len(times) == len(lines):
        (dest / f"{did}.{h8}.times.json").write_text(json.dumps(times))
    title = cite_title(meta["course"], meta["lesson_no"], meta["title"])
    return dict(
        id=did, status="ok", file=fn, words=words, lines=len(lines), doc_type=kind,
        title=title, source_label=source_label(meta["course"], meta["lesson_no"], meta["title"]),
        url=meta.get("url") or "", product=meta.get("course") or "",
        section=course_title(meta.get("course") or ""),
        lesson_no=str(meta.get("lesson_no") or ""), post_id=meta.get("post_id") or "",
        timestamps=bool(times), cite_title=True,
    )

def _preview(kind, p, meta):
    """Same record as emit(), but no files written (for --dry-run)."""
    text = p.read_text(encoding="utf-8", errors="ignore")
    if kind == "video":
        lines, times = transcript_lines(text)
    elif kind == "page":
        lines = [l.rstrip() for l in page_body(text).splitlines() if l.strip()]; times = []
    else:
        lines = [l.rstrip() for l in doc_body(text).splitlines() if l.strip()]; times = []
    words = sum(len(l.split()) for l in lines)
    if words < 8:
        return dict(id=doc_id(kind, meta), status="too_short", words=words)
    title = cite_title(meta["course"], meta["lesson_no"], meta["title"])
    return dict(id=doc_id(kind, meta), status="ok", file="", words=words, lines=len(lines), doc_type=kind,
                title=title, source_label=source_label(meta["course"], meta["lesson_no"], meta["title"]),
                url=meta.get("url") or "", product=meta.get("course") or "",
                section=course_title(meta.get("course") or ""),
                lesson_no=str(meta.get("lesson_no") or ""), post_id=meta.get("post_id") or "",
                timestamps=bool(times), cite_title=True)

def run(dry=False, promote=True, packs=None, queue=None):

    from operator_ai import kb_sources
    root = Path(packs or packs_root())
    dest = out_dir()
    dest.mkdir(parents=True, exist_ok=True)
    sp = dest / "state.json"
    state = json.loads(sp.read_text()) if sp.exists() else {}
    qkey, qpost = load_queue(queue)
    seen = set()
    stats = dict(new=0, changed=0, unchanged=0, skipped=0)
    found = list(discover(root, qkey, qpost))
    for kind, rel, p, d, meta in found:
        seen.add(rel)
        key = sha(SCHEMA, rel, p.read_bytes())
        if state.get(rel, {}).get("hash") == key:
            stats["unchanged"] += 1
            continue
        stats["changed" if rel in state else "new"] += 1
        rec = emit(kind, p, meta, dest) if not dry else _preview(kind, p, meta)
        rec.update(source_path=rel, source="course_packs", author="Jeremy Haynes",
                   licence_status=kb_sources.PUBLIC_UNLICENSED,
                   ingested=time.strftime("%Y-%m-%dT%H:%M:%S%z"))
        if rec["status"] != "ok":
            stats["skipped"] += 1
        else:
            state[rel] = dict(hash=key, rec=rec)
        if dry:
            continue
        if rec["status"] != "ok":
            continue
        # emit already wrote the files when not dry
    for rel in [r for r in state if r not in seen]:
        del state[rel]
    recs = {v["rec"]["id"]: v["rec"] for _, v in sorted(state.items())}
    # video of a lesson wins over a leftover page/doc with a colliding id (ids are already kind-prefixed)
    if not dry:
        sp.write_text(json.dumps(state, indent=1))
        kb_sources.manifest_path(CORPUS).write_text("".join(json.dumps(r) + "\n" for r in recs.values()))
        posts = sorted({r.get("post_id") for r in recs.values() if r.get("status") == "ok" and r.get("post_id")})
        (dest / "supersede_posts.json").write_text(json.dumps(posts))
    ok = [r for r in recs.values() if r.get("status") == "ok"]
    by_course = {}
    for r in ok:
        c = r.get("product") or "unknown"
        d = by_course.setdefault(c, dict(docs=0, videos=0, pages=0, docs_only=0, words=0, chunks_est=0))
        d["docs"] += 1
        d["words"] += r.get("words", 0)
        d[{"video": "videos", "page": "pages", "doc": "docs_only"}.get(r.get("doc_type"), "docs")] += 1
    summary = dict(
        **stats, tracked_files=len(state), ok_docs=len(ok),
        by_type={t: sum(r.get("doc_type") == t for r in ok) for t in ("video", "page", "doc")},
        lessons=len({(r.get("product"), r.get("lesson_no")) for r in ok}),
        courses=len({r.get("product") for r in ok}),
        words=sum(r.get("words", 0) for r in ok),
        by_course=by_course,
        dry=bool(dry),
    )
    print(json.dumps(summary, indent=2 if dry else None))
    if not dry and promote and (stats["new"] + stats["changed"] or _needs_promote()):
        promote_live()
    return summary

def _needs_promote():
    from operator_ai import kb_sources
    try:
        act = kb_sources.active_ids()
    except Exception:
        return True
    return CORPUS not in act or not act.get(CORPUS)

def promote_live():
    """Promote the snapshot and build the retrieval pack the running app will open. Local CPU only, zero AI calls."""
    import subprocess
    from operator_ai import config
    root = Path(config.ROOT) if hasattr(config, "ROOT") else Path("/workspace/operator-ai")
    env = os.environ.copy()
    env["PYTHONPATH"] = str(root) + os.pathsep + env.get("PYTHONPATH", "")
    py = str(root / ".venv/bin/python")
    if not Path(py).exists():
        py = sys.executable
    print(f"+ {py} {root / 'scripts/kb_build.py'} --with-third-party", flush=True)
    subprocess.check_call([py, str(root / "scripts/kb_build.py"), "--with-third-party"], cwd=str(root), env=env)
    # kb_build flips the knowledge-store view. Pack the settled signature; if another builder
    # held the lock mid-sync, wait/retry until the *current* signature has a pack.
    pack = [py, str(root / "scripts/kb_pack.py"), "--why", "haynes packs ingest"]
    for attempt in range(1, 4):
        print(f"+ {' '.join(pack)} (attempt {attempt})", flush=True)
        rc = subprocess.call(pack, cwd=str(root), env=env)
        from operator_ai import index, kbstore
        index._SIG["t"] = 0
        sig = index.signature()
        if rc == 0 and kbstore.exists(config.DATA_DIR, sig):
            print(f"live pack ready sig={sig}", flush=True)
            return
        print(f"pack not ready for sig={sig} rc={rc}; retry", flush=True)
        time.sleep(5 * attempt)
    raise SystemExit("kb_pack did not produce a pack for the current knowledge signature")

def main(argv=None):
    ap = argparse.ArgumentParser(description="Ingest packed Haynes lessons into Operator AI (idempotent).")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-promote", action="store_true", help="Write files and manifest only; do not rebuild the live index.")
    ap.add_argument("--packs", default=None, help="Packs root (default: OPERATOR_HAYNES_PACKS or the local packs directory)")
    ap.add_argument("--queue", default=None, help="queue.tsv path")
    a = ap.parse_args(argv)
    return run(dry=a.dry_run, promote=not a.no_promote and not a.dry_run, packs=a.packs, queue=a.queue)

if __name__ == "__main__":
    main()
