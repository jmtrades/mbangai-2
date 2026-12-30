"""Chat threads, projects, uploads (SPEC_MBANG_v2.md §12 rows 2-4). Zero AI.
Projects scope a student's threads AND their memory (workers.remember/recall use the project name), so one client's details
never appear in another project. Uploads are parsed locally: text/markdown/CSV/JSON as is, PDF with pdftotext, DOCX from its XML,
images (screenshots) with local OCR (rapidocr on CPU, scripts/ocr_image.py in its own venv). No paid AI, no network.
"What I read" is shown for every upload. Sharing a thread makes a read-only link token (internal; nothing is published)."""
import base64, csv, io, json, os, re, secrets, subprocess, time
from pathlib import Path
from . import db, config
from .runtime import scrub

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects(id INTEGER PRIMARY KEY, username TEXT, name TEXT, created REAL, UNIQUE(username, name));
CREATE TABLE IF NOT EXISTS threads(id INTEGER PRIMARY KEY, username TEXT, project TEXT DEFAULT 'general', title TEXT, source TEXT DEFAULT 'web',
  share_token TEXT, created REAL, updated REAL, archived INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY, thread_id INTEGER, role TEXT, text TEXT, run_id INTEGER, meta TEXT, created REAL);
CREATE TABLE IF NOT EXISTS uploads(id INTEGER PRIMARY KEY, username TEXT, thread_id INTEGER, name TEXT, mime TEXT, bytes INTEGER, path TEXT,
  text TEXT, method TEXT, words INTEGER, status TEXT, created REAL);
"""
MAX_BYTES = 10 * 1024 * 1024
OCR_PY = os.environ.get("OPERATOR_OCR_PY", "/srv/operator-ai/ocr-venv/bin/python")   # audit 596 item 29: the Shape A path (deploy/.env.template), not a dev box's home; a missing path = "OCR not available"
ROOT = Path(__file__).resolve().parent.parent

from .display_clip import clip

def init():
    for s in SCHEMA.strip().split(";"):
        if s.strip(): db.x(s)
    try: db.x("ALTER TABLE threads ADD COLUMN test INTEGER DEFAULT 0")   # 1 = created by a test/sweep script: left out of the numbers summary
    except Exception: pass
    for col, typ in (("pending_url", "TEXT"), ("awaiting_consent", "INTEGER DEFAULT 0")):
        try: db.x(f"ALTER TABLE threads ADD COLUMN {col} {typ}")
        except Exception: pass


def ensure_consent_columns():
    """Idempotent. The pending recording URL lives on the thread, not in the last few messages."""
    for col, typ in (("pending_url", "TEXT"), ("awaiting_consent", "INTEGER DEFAULT 0")):
        try: db.x(f"ALTER TABLE threads ADD COLUMN {col} {typ}")
        except Exception: pass


def set_pending_consent(tid, url):
    if not tid:
        return
    ensure_consent_columns()
    db.x("UPDATE threads SET pending_url=?, awaiting_consent=1 WHERE id=?", ((url or "")[:2000], tid))


def clear_pending_consent(tid):
    if not tid:
        return
    ensure_consent_columns()
    try: db.x("UPDATE threads SET pending_url=NULL, awaiting_consent=0 WHERE id=?", (tid,))
    except Exception: pass


def pending_consent(tid):
    if not tid:
        return None
    ensure_consent_columns()
    try: row = db.q("SELECT pending_url, awaiting_consent FROM threads WHERE id=?", (tid,), one=True)
    except Exception: return None
    if not row or not row.get("awaiting_consent"):
        return None
    url = str(row.get("pending_url") or "").strip()
    return url or None

def _dir():
    d = Path(config.DATA_DIR) / "uploads"; d.mkdir(parents=True, exist_ok=True); return d

# ---------- projects ----------
def projects(username):
    rows = db.q("SELECT name FROM projects WHERE username=? ORDER BY id", (username,))
    names = ["general"] + [r["name"] for r in rows if r["name"] != "general"]
    return [{"name": n, "threads": (db.q("SELECT COUNT(*) n FROM threads WHERE username=? AND project=? AND archived=0", (username, n), one=True) or {}).get("n", 0),
             "memories": (db.q("SELECT COUNT(*) n FROM memories WHERE subject=? AND project=?", (username, n), one=True) or {}).get("n", 0)} for n in names]

def create_project(username, name):
    name = re.sub(r"[^\w \-&.]", "", scrub(name or "")).strip()[:60]
    if not name: raise ValueError("project needs a name")
    db.x("INSERT OR IGNORE INTO projects(username,name,created) VALUES(?,?,?)", (username, name, time.time())); return name

# ---------- threads ----------
def create(user, title="New chat", project="general", source="web"):
    t = time.time()
    tid = db.x("INSERT INTO threads(username,project,title,source,created,updated) VALUES(?,?,?,?,?,?)", (user["username"], project or "general", clip(scrub(title),120), source, t, t))
    from . import sample_scope; sample_scope.own("thread", tid)   # shared sample workspace: private to this visitor, expires
    return tid

def get(tid, user):
    t = db.q("SELECT * FROM threads WHERE id=?", (tid,), one=True)
    if not t or (t["username"] != user["username"] and user["role"] not in ("owner", "coach")): raise PermissionError("not your thread")
    return t

def scoped(rows, client_id=None):
    """Any client history makes a title private to that client, even after removal."""
    if not rows: return []
    if len(rows) > 500:
        return [r for i in range(0, len(rows), 500) for r in scoped(rows[i:i+500], client_id)]
    ids = [r["id"] for r in rows]
    marks = ",".join("?" for _ in ids)
    scopes = {}
    for r in db.q(f"SELECT DISTINCT thread_id, coalesce(json_extract(meta,'$.chat_client'),json_extract(meta,'$.client_id'),json_extract(meta,'$.for_client')) AS cid FROM messages WHERE thread_id IN ({marks}) AND json_valid(meta) AND cid IS NOT NULL", ids):
        if r["cid"]: scopes.setdefault(r["thread_id"], set()).add(str(r["cid"]))
    from . import settings
    settings._init()
    for r in db.q(f"SELECT k,v FROM settings WHERE k IN ({marks})", ["agent_for_client:"+str(i) for i in ids]):
        cid = json.loads(r["v"])
        if cid: scopes.setdefault(int(r["k"].split(":")[-1]),set()).add(str(cid))
    return [r for r in rows if scopes.get(r["id"],set()) == ({str(client_id)} if client_id else set())]


def list_threads(user, project=None, q=""):
    sql, a = "SELECT * FROM threads WHERE username=? AND archived=0", [user["username"]]
    if project: sql += " AND project=?"; a.append(project)
    if q: sql += " AND (title LIKE ? OR id IN (SELECT thread_id FROM messages WHERE text LIKE ?))"; a += [f"%{q}%", f"%{q}%"]
    # an empty "New chat" left behind for more than 10 minutes is clutter, not history
    sql += " AND (id IN (SELECT thread_id FROM messages) OR updated > ?)"; a.append(time.time() - 600)
    sql += " AND COALESCE(test,0)=0"   # QA audit D15: the same rule as the main chat list (agent.list_threads): test/sweep chats are never listed
    from . import workers as _wk
    return [r for r in scoped(db.q(sql + " ORDER BY updated DESC" + ("" if q else " LIMIT 200"), a)) if not _wk.is_test_row(r["title"])]

def add_message(tid, role, text, run_id=None, meta=None):
    mid = db.x("INSERT INTO messages(thread_id,role,text,run_id,meta,created) VALUES(?,?,?,?,?,?)", (tid, role, scrub(text or "")[:20000], run_id, json.dumps(meta or {}, default=str), time.time()))
    db.x("UPDATE threads SET updated=? WHERE id=?", (time.time(), tid)); return mid

def _shown(tid, r, answer):
    """The answer as the reader sees it (coach.display); the run keeps what it was built from."""
    from . import tenancy
    from .agents import coach
    t = db.q("SELECT u.role FROM threads t LEFT JOIN users u ON u.username=t.username WHERE t.id=?", (tid,), one=True)
    q = db.q("SELECT text FROM messages WHERE thread_id=? AND id<? AND role='user' ORDER BY id DESC LIMIT 1", (tid, r["id"]), one=True)
    return coach.display(answer, member=tenancy.is_client() or bool(t and t["role"] == "student"), question=(q or {}).get("text") or "")

def messages(tid):
    rows = db.q("SELECT * FROM messages WHERE thread_id=? ORDER BY id", (tid,))
    for r in rows:
        r["meta"] = json.loads(r["meta"] or "{}")
        if r["run_id"] and r["role"] == "assistant" and not r["text"]:
            run = db.q("SELECT status, output FROM runs WHERE id=?", (r["run_id"],), one=True)
            if run and run["status"] != "running" and run["output"]:
                o = json.loads(run["output"]); r["text"] = _shown(tid, r, o.get("answer", "")); r["meta"].update(citations=o.get("citations"), covered=o.get("covered"),
                    label=(o.get("replayed") or {}).get("label") or o.get("budget_note"),
                    **({"files": o["files"], "file_title": o.get("title")} if o.get("files") else {}))
                db.x("UPDATE messages SET text=?, meta=? WHERE id=?", (r["text"], json.dumps(r["meta"], default=str), r["id"]))
            else: r["pending"] = True
    return rows

def auto_title(tid, first):
    t = db.q("SELECT title FROM threads WHERE id=?", (tid,), one=True)
    if t and t["title"] in ("New chat", ""): db.x("UPDATE threads SET title=? WHERE id=?", (_title(scrub(re.sub(r"\s+", " ", first)).strip()) or "New chat", tid))

def _title(t, n=60):
    """v5 P2-1: a chat title is cut at a word, with an ellipsis, never through the middle of one."""
    if len(t) <= n: return t
    cut = t[:n].rsplit(" ", 1)[0].rstrip(" ,.;:-") if " " in t[:n] else t[:n - 1]
    return cut + "\u2026"

def rename(tid, user, title): get(tid, user); db.x("UPDATE threads SET title=? WHERE id=?", (clip(scrub(title),120), tid))
def move(tid, user, project): get(tid, user); db.x("UPDATE threads SET project=? WHERE id=?", (project or "general", tid))
def archive(tid, user): get(tid, user); db.x("UPDATE threads SET archived=1 WHERE id=?", (tid,))
def share(tid, user):
    t = get(tid, user); tok = t["share_token"] or secrets.token_urlsafe(12)
    db.x("UPDATE threads SET share_token=? WHERE id=?", (tok, tid)); db.audit(user["username"], "thread_shared", f"thread:{tid}", "internal read-only link"); return tok
def shared(tok):
    t = db.q("SELECT id, title, project, created FROM threads WHERE share_token=? AND archived=0", (tok,), one=True)
    if not t: return None
    from .member_face import presentation   # v8 18d: the same display scrub as the chat's own share link, so an old saved answer names no source or provider
    return {**t, "title": presentation(t["title"]), "messages": [{**{k: m[k] for k in ("role", "text", "created")}, **({} if m["role"] in ("user", "student") else {"text": presentation(m["text"], reply=True)})} for m in messages(t["id"])]}

# ---------- uploads ----------
DOCX_MAX_XML = 40 * 1024 * 1024
def _docx(b):
    from . import docx_text
    return docx_text.read(b, cap=DOCX_MAX_XML)[0].strip("\n")

def _ocr(path):
    if not Path(OCR_PY).exists(): return None, "ocr_unavailable"
    try:
        p = subprocess.run(["nice", "-n", "10", OCR_PY, str(ROOT / "scripts" / "ocr_image.py"), str(path)], capture_output=True, text=True, timeout=120)
        return "\n".join(json.loads(p.stdout.strip().splitlines()[-1])["lines"]), "ocr_local"
    except Exception as e: return None, f"ocr_failed ({type(e).__name__})"

def parse(name, data):
    ext = Path(name).suffix.lower()
    if ext in (".txt", ".md", ".srt", ".vtt", ".html", ".htm"):
        t = data.decode("utf8", "ignore")
        if ext in (".html", ".htm"): t = re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(script|style).*?</\1>", "", t))
        if ext in (".srt", ".vtt"): t = "\n".join(l for l in t.splitlines() if l.strip() and not re.match(r"^(\d+|WEBVTT|[\d:.,]+ --> [\d:.,]+.*)$", l.strip()))
        return t, "text"
    if ext == ".json": return json.dumps(json.loads(data.decode("utf8", "ignore")), indent=1)[:200000], "json"
    if ext == ".csv":
        rows = list(csv.reader(io.StringIO(data.decode("utf8", "ignore")))); return "\n".join(" | ".join(r) for r in rows[:2000]), "csv"
    if ext == ".pdf":
        p = subprocess.run(["pdftotext", "-layout", "-", "-"], input=data, capture_output=True, timeout=60); return p.stdout.decode("utf8", "ignore"), "pdftotext"
    if ext == ".docx": return _docx(data), "docx"
    if ext in (".png", ".jpg", ".jpeg", ".webp", ".bmp"):
        f = _dir() / f"ocr_{secrets.token_hex(6)}{ext}"; f.write_bytes(data)
        try: return _ocr(f)
        finally: f.unlink(missing_ok=True)
    return None, "unsupported"

def upload(user, name, b64, thread_id=None):
    if not isinstance(name, (str, type(None))) or not isinstance(b64, (str, bytes, type(None))): raise ValueError("the file name and its data must be text")   # audit 596 item 21
    name = re.sub(r"[^\w.\- ]", "_", Path(name or "file").name)[:120]
    data = base64.b64decode(b64 or "", validate=False)
    if not data: raise ValueError("empty file")
    if len(data) > MAX_BYTES: raise ValueError("files are limited to 10 MB")
    if thread_id: get(thread_id, user)
    from . import upload_guard
    upload_guard.check(data)   # a listed malware signature: ValueError -> 400, nothing parsed, stored or shown back
    text, method = parse(name, data)
    if method not in ("json", "csv"):
        from .clean_text import decode
        text = decode(text)   # A5
    upload_guard.check(text)
    text = scrub(re.sub(r"[ \t]+\n", "\n", text or "")).strip()[:100000] if text else ""
    status = "ok" if text else ("unsupported" if method == "unsupported" else "no_text")
    uid = db.x("INSERT INTO uploads(username,thread_id,name,mime,bytes,path,text,method,words,status,created) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
               (user["username"], thread_id, name, Path(name).suffix.lower(), len(data), None, text, method, len(text.split()), status, time.time()))
    db.audit(user["username"], "upload_parsed", f"upload:{uid}", f"{name} {method} {status}")
    return read_receipt(uid)

def read_receipt(uid):
    u = db.q("SELECT * FROM uploads WHERE id=?", (uid,), one=True)
    lines = [l for l in (u["text"] or "").splitlines() if l.strip()]
    return {"id": uid, "name": u["name"], "bytes": u["bytes"], "method": u["method"], "status": u["status"], "words": u["words"],
            "what_i_read": {"lines": len(lines), "first_lines": lines[:6], "note": {"ocr_local": "Text read from the image with local OCR (no AI).",
                            "ocr_unavailable": "Local OCR isn't installed on this server.", "unsupported": "This file type isn't supported yet."}.get(u["method"], "")}}

def upload_text(uid, user):
    u = db.q("SELECT * FROM uploads WHERE id=?", (uid,), one=True)
    if not u or (u["username"] != user["username"] and user["role"] not in ("owner", "coach")): raise PermissionError("not your file")
    return u
