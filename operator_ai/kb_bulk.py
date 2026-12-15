"""Bulk import into the knowledge base: many URLs (or pasted documents) at once. Each one is fetched through the workspace's
SSRF guard, screened by the same content policy + guardrails as Drive sync, and STAGED. One owner-only approval item
("kb-import-change") covers the batch; nothing enters the knowledge base until the owner approves, and even then it goes
live at the next KB build (no rebuild is triggered here). In the demo workspace, approval is recorded but nothing is written.
Live URL fetches need live_web_read_enabled (OFF by default); the DEMO pages on demo.operator.local work without network."""
from . import plurals as _pl
import hashlib, json, time
from pathlib import Path
from . import db, drive_sync, workspace, settings

FIX = Path(__file__).parent / "fixtures" / "workspace"
DEMO_PAGES = {"/faq": "demo_faq.html", "/competitor-offer": "demo_web_page.html", "/hype": "demo_hype_page.html"}
MAX_BATCH = 50
SCHEMA = """CREATE TABLE IF NOT EXISTS kb_import(id INTEGER PRIMARY KEY, batch INTEGER, src TEXT, title TEXT, sha TEXT, words INTEGER,
            status TEXT, reason TEXT, text TEXT, created REAL, demo INTEGER, queue_id INTEGER)"""
def init(): db.x(SCHEMA)

def _demo():
    from . import live_ops
    return not live_ops.real()

def _fetch(url):
    u = workspace.check_url(url, resolve=False)
    if u.hostname == workspace.DEMO_HOST:
        f = DEMO_PAGES.get(u.path.rstrip("/") or "/")
        if not f: raise ValueError("no DEMO page at that path (try /faq, /competitor-offer, /hype)")
        return workspace._text((FIX / f).read_text())
    if settings.get("live_web_read_enabled", False) is not True:
        raise PermissionError("live URL import is OFF (owner switch live_web_read_enabled)")
    out = workspace.t_web_read(url, full=True); return out["title"], out["text"]

def import_batch(by, urls=(), docs=()):
    init()
    urls = [u.strip() for u in (urls or []) if isinstance(u, str) and u.strip()]
    docs = [d for d in (docs or []) if isinstance(d, dict) and isinstance(d.get("text"), str)]
    if not urls and not docs: raise ValueError("add at least one URL or document")
    if len(urls) + len(docs) > MAX_BATCH: raise ValueError(f"at most {MAX_BATCH} items per batch")
    demo = _demo(); batch = int(time.time() * 1000) % 10**10; rows = []
    seen = {r["sha"] for r in db.q("SELECT sha FROM kb_import WHERE status IN ('staged','approved')")}
    items = [("url", u, None) for u in dict.fromkeys(urls)] + [("doc", (d.get("title") or "Pasted document")[:150], d["text"][:200000]) for d in docs]
    for kind, src, text in items:
        title, status, reason = src, "staged", ""
        try:
            if kind == "url": title, text = _fetch(src); title = (title or src)[:150]
            text = (text or "").strip()
            if len(text.split()) < 30: status, reason = "skipped", "under 30 words"
            else:
                sha = hashlib.sha256(text.encode()).hexdigest()[:16]
                if sha in seen: status, reason = "skipped", "duplicate of something already staged or imported"
                else: status, reason = drive_sync.screen(text); seen.add(sha)
        except PermissionError as e: status, reason, text = "blocked", str(e), ""
        except ValueError as e: status, reason, text = "refused", str(e)[:200], ""
        except Exception as e: status, reason, text = "error", str(e)[:200], ""
        sha = hashlib.sha256((text or "").encode()).hexdigest()[:16]
        rid = db.x("INSERT INTO kb_import(batch,src,title,sha,words,status,reason,text,created,demo) VALUES(?,?,?,?,?,?,?,?,?,?)",
                   (batch, src, title, sha, len((text or "").split()), status, reason, text if status == "staged" else "", time.time(), int(demo)))
        rows.append({"id": rid, "src": src, "title": title, "words": len((text or "").split()), "status": status, "reason": reason})
    n = sum(r["status"] == "staged" for r in rows); qid = None
    if n:
        qid = db.enqueue(None, "kb_import", "kb-import-change", "internal", "owner", f"Bulk import: {_pl.n(n, 'item')} staged for the knowledge base",
                         "\n".join(f"- {r['title']} ({r['words']} words)" for r in rows if r["status"] == "staged") +
                         "\n\nApprove to add them to the owner notes collection (source unconfirmed, licence pending). They go live at the next "
                         "knowledge-base build. Held items stay out. Nothing is sent anywhere.", meta={"kb_import_batch": batch}, demo=demo)
        db.x("UPDATE kb_import SET queue_id=? WHERE batch=?", (qid, batch))
    db.audit(by, "kb_bulk_import", f"kb_import:{batch}", json.dumps({s: sum(r["status"] == s for r in rows) for s in {r["status"] for r in rows}}))
    return {"batch": batch, "queue_id": qid, "items": rows, "demo": demo,
            "counts": {s: sum(r["status"] == s for r in rows) for s in ("staged", "held", "skipped", "blocked", "refused", "error")}}

def apply(queue_row):
    """Called from the approval hook (owner only). Real workspace: write staged items to owner_notes (live at next build)."""
    init(); batch = (queue_row.get("meta") or {}).get("kb_import_batch")
    rows = db.q("SELECT * FROM kb_import WHERE batch=? AND status='staged'", (batch,))
    if _demo():
        db.x("UPDATE kb_import SET status='approved', reason='DEMO: approval recorded; nothing written to the knowledge base' WHERE batch=? AND status='staged'", (batch,))
        return f"DEMO: {_pl.n(len(rows), 'item')} approved; nothing written to the knowledge base"
    from . import console
    for r in rows:
        console.add_owner_doc(r["title"], r["text"], "owner")
        db.x("UPDATE kb_import SET status='approved', reason='added to owner notes; live at the next KB build' WHERE id=?", (r["id"],))
    return f"{_pl.n(len(rows), 'item')} added to owner notes; live at the next knowledge-base build"

def recent(limit=100):
    init()
    return [dict(r) for r in db.q("SELECT id,batch,src,title,words,status,reason,created,queue_id FROM kb_import WHERE COALESCE(demo,0)=? ORDER BY id DESC LIMIT ?",
                                  (int(_demo()), limit))]
