"""Ingest /workspace/refs/mbang_all/ (READ-ONLY, written by Grok Bot) in the order its FOR_MBANG_AI.md asks. Local, zero AI calls.

Live (licence_status=owner, corpus owner_notes):
  sops_by_mbang.md          digest of the 4 MBang-signed SOPs (lines about our own outreach rules removed: internal, not teaching)
  /workspace/course/rulebook.md   243 course rules with lesson sources (handoff step 4; the internal header paragraph is dropped)
Live but OWNER ONLY (visibility=owner_only; Junior 21 Oct 10:59): 1to1_call_2026-10-20.md, the private 1-1 call notes. Never in
  the student/coach index, retrieval, citations or /api/source; only the owner endpoint /api/owner/notes returns it.
Held, NEVER live (licence_status=pending_junior_decision, corpus owner_pending):
  yt_*.md (5 breakdowns) + public/tx/*.raw.txt (4 transcripts): fetched via a public third-party transcript site
Recorded but not ingested (manifest status says why):
  mgo_sop_library_other.md  internal digest; the 25 full SOPs it covers are already live from /workspace/sops
  INDEX.md, FOR_MBANG_AI.md, gmail.md, public_presence.md, recommended_material.md, quote_check.tsv: process notes, not method
The 4 signed SOPs themselves are already live (/workspace/sops + /workspace/course); corpus.py tags them authorship=signed.
Idempotent: keyed on path + SHA-256; unchanged files are skipped. Usage: PYTHONPATH=. .venv/bin/python scripts/kb_ingest_mbang_all.py"""
import hashlib, json, os, re, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from operator_ai import config, kb_sources

SRC = Path(os.environ.get("OPERATOR_MBANG_ALL_DIR", "/workspace/refs/mbang_all"))
RULEBOOK = Path(os.environ.get("OPERATOR_RULEBOOK", str(config.COURSE_DIR / "rulebook.md")))
INTERNAL = re.compile(r"\bjunior\b|\bour (?:own )?rules\b|\bplaybook\b|\bgrok\b|\bwe drop\b|\bauthorship check\b|\bhow it fits\b", re.I)
YT_ID = re.compile(r"^yt_([A-Za-z0-9_-]{11})_")
SKIP = {"mgo_sop_library_other.md": "skipped_internal_digest_full_sops_already_live",
        "INDEX.md": "skipped_process_notes", "FOR_MBANG_AI.md": "skipped_process_notes", "gmail.md": "skipped_private_mail_notes",
        "public_presence.md": "skipped_process_notes", "recommended_material.md": "skipped_process_notes", "quote_check.tsv": "skipped_process_notes"}

def sha(b): return hashlib.sha256(b).hexdigest()

def plan():
    """(corpus, id, path, title, doc_type, status, cleaner) in handoff priority order."""
    out = []
    # 1. MBang's voice/method (YouTube): held, transcript-site copies
    for p in sorted(SRC.glob("yt_*.md")):
        vid = YT_ID.match(p.name).group(1) if YT_ID.match(p.name) else p.stem
        out.append(("owner_pending", f"bd-{vid}", p, f"YouTube breakdown {vid}", "breakdown", kb_sources.PENDING, None))
    for p in sorted((SRC / "public" / "tx").glob("*.raw.txt")):
        vid = p.name.split(".")[0]
        out.append(("owner_pending", f"tx-{vid}", p, f"YouTube transcript {vid} (transcript-site copy)", "video", kb_sources.PENDING, None))
    # 2. signed SOPs digest
    if (SRC / "sops_by_mbang.md").exists():
        out.append(("owner_notes", "signed-sops-digest", SRC / "sops_by_mbang.md", "Signed SOPs: key points", "notes", "ok", "digest"))
    # 4. course rulebook
    if RULEBOOK.exists():
        out.append(("owner_notes", "course-rulebook", RULEBOOK, "Programme rulebook", "notes", "ok", "rulebook"))
    # 1-1 call notes: live, but visibility=owner_only (Junior, 21 Oct 10:59): never in student/coach retrieval or UI
    if (SRC / "1to1_call_2026-10-20.md").exists():
        out.append(("owner_notes", "owner-1to1-call-2026-10-20", SRC / "1to1_call_2026-10-20.md", "1-1 call notes, 20 Oct (owner only)", "notes", "ok", "owner_only"))
    for name, why in SKIP.items():
        if (SRC / name).exists(): out.append(("owner_notes", f"skip-{Path(name).stem}", SRC / name, name, "notes", why, None))
    return out

def clean(text, how):
    lines = text.splitlines()
    if how == "rulebook":   # drop the internal build-notes header (everything before the first section)
        i = next((k for k, l in enumerate(lines) if l.startswith("## ")), 0); lines = ["# Programme rulebook", ""] + lines[i:]
    if how == "digest":
        lines = [l for l in lines if not INTERNAL.search(l)]
    return "\n".join(lines).strip() + "\n"

def run(dry=False):
    stats = {"new": 0, "changed": 0, "unchanged": 0, "by_status": {}}
    for cid in ("owner_notes", "owner_pending"):
        (Path(config.KB_DIR) / cid).mkdir(parents=True, exist_ok=True)
    state_p = Path(config.KB_DIR) / "owner_notes" / "state.json"
    try: state = json.loads(state_p.read_text())
    except (OSError, ValueError): state = {}
    manifests = {"owner_notes": [], "owner_pending": []}
    for cid, did, path, title, dtype, status, how in plan():
        raw = path.read_bytes(); key = f"{cid}:{did}"; h = sha(b"1|" + raw)
        stats["by_status"][status] = stats["by_status"].get(status, 0) + 1
        vis = "owner_only" if how == "owner_only" else "all"
        rec = dict(id=did, title=title, visibility=vis, source_path=str(path), doc_type=dtype, status=status, author="MBang",
                   licence_status=kb_sources.CORPORA[cid]["licence_status"], source=kb_sources.CORPORA[cid]["source"], url="", sha256=h)
        if status in ("ok", kb_sources.PENDING):
            fname = f"{did}.{h[:8]}.txt"
            text = clean(raw.decode("utf-8", "ignore"), how)
            rec.update(file=fname, words=len(text.split()), lines=text.count("\n"))
            prev = state.get(key)
            if prev == h and (Path(config.KB_DIR) / cid / fname).exists(): stats["unchanged"] += 1
            else:
                stats["changed" if prev else "new"] += 1
                if not dry: (Path(config.KB_DIR) / cid / fname).write_text(text, encoding="utf-8")
            state[key] = h
        rec["ingested"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        manifests[cid].append(rec)
    if not dry:
        for cid, recs in manifests.items():
            kb_sources.manifest_path(cid).write_text("".join(json.dumps(r) + "\n" for r in recs), encoding="utf-8")
        state_p.write_text(json.dumps(state, indent=1))
    stats["live_docs"] = sum(1 for r in manifests["owner_notes"] if r["status"] == "ok")
    stats["live_words"] = sum(r.get("words", 0) for r in manifests["owner_notes"] if r["status"] == "ok")
    stats["held_docs"] = len(manifests["owner_pending"]); stats["held_words"] = sum(r.get("words", 0) for r in manifests["owner_pending"])
    return stats

if __name__ == "__main__":
    print(json.dumps(run("--dry-run" in sys.argv)))
