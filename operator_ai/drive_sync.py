"""Row 25 Source sync: Google Drive folder > KB staging (22 Oct overnight order, workstream 3).
Flow (same code path for mock and real): list the folder > diff against what we already have (by file id + modifiedTime) >
fetch text (Docs exported as text/plain, text files as-is; other types skipped and listed) > screen each file with the content
policy and the guardrails > STAGE it with provenance=source_unconfirmed and licence=licence_pending. Staged files are not in the
index: promoting them is the owner's decision (one queue item per sync, internal, never sent anywhere).
Real adapter: read-only Drive v3 GETs with the token from the encrypted vault (drive.readonly). Without the key it raises
NeedsLogin with the exact login. The pitch demo uses MockDrive (fictional files); the real owner never sees mock files."""
from . import plurals as _pl
import hashlib, json, time
from . import db, connections, content_policy, guardrails
from .connectors import NeedsLogin

SCHEMA = """CREATE TABLE IF NOT EXISTS drive_staged(file_id TEXT PRIMARY KEY, name TEXT, mime TEXT, modified TEXT, sha TEXT, chars INTEGER,
  status TEXT, reason TEXT, provenance TEXT, licence TEXT, text TEXT, synced REAL, demo INTEGER DEFAULT 0)"""
def init(): db.x(SCHEMA)
TEXT_TYPES = {"application/vnd.google-apps.document": "export", "text/plain": "media", "text/markdown": "media", "text/csv": "media"}

class MockDrive:
    """Fictional folder for the pitch demo. No network."""
    name = "mock"
    FILES = [
        {"id": "mock-doc-1", "name": "Onboarding checklist (fictional)", "mimeType": "application/vnd.google-apps.document", "modifiedTime": "2026-10-20T09:00:00Z",
         "_text": "Week one: set up the tracker, write three openers, book one practice call. Report replies and booked calls at the check-in."},
        {"id": "mock-doc-2", "name": "Webinar notes (fictional)", "mimeType": "text/plain", "modifiedTime": "2026-10-21T10:00:00Z",
         "_text": "Open with the honest deal. Ask a question every five to ten minutes. Ask permission before the offer."},
        {"id": "mock-doc-3", "name": "Old sales script (fictional)", "mimeType": "application/vnd.google-apps.document", "modifiedTime": "2026-10-21T11:00:00Z",
         "_text": "Tell them we guarantee results in 30 days or their money back, and say the price is $5,000 up front."},
        {"id": "mock-img-4", "name": "Whiteboard photo (fictional).png", "mimeType": "image/png", "modifiedTime": "2026-10-21T12:00:00Z"},
    ]
    def list(self, folder_id): return [{k: v for k, v in f.items() if not k.startswith("_")} for f in self.FILES]
    def fetch(self, f): return next(x["_text"] for x in self.FILES if x["id"] == f["id"])


class LocalFolder:
    """Owner substitute for Drive (Junior, 23 Oct): sync text files from data/drive_inbox/ with no Google login.
    Same list > diff > fetch > screen > stage flow. Live Google Drive still available once the vault key is saved."""
    name = "local_folder"
    def __init__(self, root=None):
        from pathlib import Path
        from . import config
        self.root = Path(root) if root else Path(config.DATA_DIR) / "drive_inbox"
        self.root.mkdir(parents=True, exist_ok=True)
    def list(self, folder_id=None):
        out = []
        for f in sorted(self.root.iterdir()):
            if not f.is_file() or f.name.startswith("."): continue
            mime = "text/plain" if f.suffix.lower() in (".txt", ".md", ".csv", ".markdown") else "application/octet-stream"
            mtime = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(f.stat().st_mtime))
            out.append({"id": "local-" + f.name, "name": f.name, "mimeType": mime, "modifiedTime": mtime})
        return out
    def fetch(self, f):
        name = (f.get("name") or str(f.get("id", "")).replace("local-", "", 1))
        path = self.root / name
        return path.read_text(encoding="utf-8", errors="replace")[:400000] if path.exists() else ""

class RealDrive:
    """Read-only Drive v3. Only GET requests; nothing is written to the Drive."""
    name = "google-drive"
    def __init__(self):
        if not connections.has("drive"): raise NeedsLogin(connections.needs("drive"))
        self.c = connections.get("drive")
    def _get(self, url, params=None):
        import requests
        r = requests.get(url, params=params or {}, headers={"Authorization": f"Bearer {self.c['access_token']}"}, timeout=20)
        if r.status_code != 200: raise RuntimeError(f"Drive said HTTP {r.status_code}")
        return r
    def list(self, folder_id):
        out, tok = [], None
        while True:
            p = {"q": f"'{folder_id}' in parents and trashed=false", "fields": "nextPageToken,files(id,name,mimeType,modifiedTime)", "pageSize": 200}
            if tok: p["pageToken"] = tok
            j = self._get("https://www.googleapis.com/drive/v3/files", p).json(); out += j.get("files", []); tok = j.get("nextPageToken")
            if not tok or len(out) >= 2000: return out
    def fetch(self, f):
        how = TEXT_TYPES[f["mimeType"]]
        url = f"https://www.googleapis.com/drive/v3/files/{f['id']}" + ("/export" if how == "export" else "")
        return self._get(url, {"mimeType": "text/plain"} if how == "export" else {"alt": "media"}).text[:400000]

def adapter():
    from . import live_ops, connections
    if not live_ops.real(): return MockDrive()
    if connections.has("drive"): return RealDrive()
    return LocalFolder()   # owner without Google key: local inbox folder

def screen(text):
    """Content policy + guardrails. Drug promotion or any blocking guardrail (claims, guarantees, banned names) holds the file."""
    if content_policy.drug_promo(text): return "held", "content policy: drug promotion"
    cf = content_policy.flags(text)
    if cf: return "held", "content policy: " + ", ".join(sorted({r for r, _ in cf}))[:200]
    g = guardrails.check(text)
    if g["blocked"]: return "held", "guardrail: " + ", ".join(sorted({f["rule"] for f in g["flags"] if f["group"] != "review"}))[:200]
    return "staged", ""

def sync(by, folder_id=None, ad=None):
    from . import live_ops
    ad = ad or adapter(); demo = not live_ops.real()
    folder_id = folder_id or (connections.get("drive", "folder_id") if (not demo and connections.has("drive")) else ("mock-folder" if demo else "local-inbox"))
    files = ad.list(folder_id); res = {"listed": len(files), "new": 0, "changed": 0, "unchanged": 0, "staged": 0, "held": 0, "skipped": []}
    for f in files:
        if f.get("mimeType") not in TEXT_TYPES: res["skipped"].append({"name": f.get("name"), "why": f"type {f.get('mimeType')} not read (text and Google Docs only)"}); continue
        old = db.q("SELECT modified FROM drive_staged WHERE file_id=?", (f["id"],), one=True)
        if old and old["modified"] == f.get("modifiedTime"): res["unchanged"] += 1; continue
        res["changed" if old else "new"] += 1
        text = ad.fetch(f) or ""; status, why = screen(text)
        db.x("INSERT OR REPLACE INTO drive_staged VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
             (f["id"], f.get("name"), f["mimeType"], f.get("modifiedTime"), hashlib.sha256(text.encode()).hexdigest()[:16], len(text), status, why,
              "source_unconfirmed", "licence_pending", text if status == "staged" else "", time.time(), int(demo)))
        res[status] += 1
    if res["staged"]:
        db.enqueue(None, "studio", "kb-source review", "internal", "owner", f"Drive sync: {_pl.n(res['staged'], 'file')} staged for the knowledge base",
                   f"{_pl.n(res['staged'], 'file')} passed the content policy and guardrails and are staged (source_unconfirmed, licence_pending). "
                   f"{res['held']} held. Approve to promote them into the knowledge base at the next rebuild. Nothing is sent anywhere.", meta={"drive_sync": res}, demo=demo)
    db.audit(by, "drive_sync", f"drive:{ad.name}", json.dumps({k: v for k, v in res.items() if k != "skipped"}))
    return {**res, "adapter": ad.name}

def staged():
    from . import live_ops
    demo = not live_ops.real()
    return [{k: r[k] for k in ("file_id", "name", "mime", "modified", "chars", "status", "reason", "provenance", "licence")}
            for r in db.q("SELECT * FROM drive_staged WHERE COALESCE(demo,0)=? ORDER BY synced DESC LIMIT 200", (int(demo),))]
