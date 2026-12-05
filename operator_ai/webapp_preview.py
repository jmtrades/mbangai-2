"""Web app builder: a private local preview of a generated app, so the member can sign up, add, edit and delete records before
anything is hosted.

Isolation (the web container is shared and memory is tight):
- Each preview gets its OWN SQLite file in a fresh temp directory (tempfile.mkdtemp, mode 0700) under the system temp dir or
  OPERATOR_WEBAPP_PREVIEW_DIR. It refuses any location inside the app's DATA_DIR, so it can never open or write the main database.
- The file is capped (PRAGMA max_page_count -> about 4 MB), rows per table are capped, the connection runs with trusted_schema=OFF
  and foreign keys ON, and only the generated schema ever runs on it. Identifiers come from the validated spec; values are bound.
- A preview belongs to the workspace that made it (other workspaces get 404), expires after PREVIEW_TTL seconds, and the whole
  temp dir is removed on expiry, on delete, and when the per-workspace / global caps evict the oldest.
- The API mirrors src/worker.js exactly (same routes, validation, PBKDF2 password hashes, hashed bearer sessions), so what the member
  tries here is what gets published. tests/test_webapps_domains.py runs the real worker.js against the same cases to keep them in step."""
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import sqlite3
import tempfile
import threading
import time
from pathlib import Path

from . import webapp_codegen as G, webapp_spec as S

PREVIEW_TTL = 45 * 60
PER_TENANT, GLOBAL_MAX = 3, 24
MAX_PAGES, MAX_ROWS = 1000, 1000          # 1000 x 4 KB pages; 1000 rows per table
ITERATIONS = G.PBKDF2_ITERATIONS
RX = {"email": re.compile(r"^[^\s@]{1,64}@[^\s@]{1,190}\.[^\s@]{2,}$"), "url": re.compile(r"^https?://[^\s<>\"]{1,1990}$"),
      "phone": re.compile(r"^[+0-9 ().-]{5,30}$"), "date": re.compile(r"^\d{4}-\d{2}-\d{2}$"),
      "datetime": re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?(\.\d{1,3})?(Z|[+-]\d{2}:\d{2})?$")}
_L = threading.Lock()
_P = {}


class PreviewError(Exception):
    def __init__(self, msg, status=400): super().__init__(msg); self.status = status


def _root():
    base = Path(os.environ.get("OPERATOR_WEBAPP_PREVIEW_DIR") or tempfile.gettempdir()).resolve()
    try:
        from .config import DATA_DIR
        data = Path(DATA_DIR).resolve()
        if base == data or data in base.parents: raise PreviewError("Preview storage can't live inside the app's data directory.", 500)
    except ImportError: pass
    return base


class Preview:
    def __init__(self, tenant, spec):
        self.id = secrets.token_hex(12)
        self.tenant, self.spec, self.created = tenant, spec, time.time()
        self.dir = Path(tempfile.mkdtemp(prefix="mbang-webapp-preview-", dir=str(_root())))
        os.chmod(self.dir, 0o700)
        self.db = self.dir / "app.db"
        self.lock = threading.Lock()
        c = self._c()
        try: c.executescript(G.schema_sql(spec))
        finally: c.close()

    def _c(self):
        c = sqlite3.connect(str(self.db), timeout=5, isolation_level=None)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON"); c.execute("PRAGMA trusted_schema=OFF"); c.execute(f"PRAGMA max_page_count={MAX_PAGES}")
        return c

    def close(self): shutil.rmtree(self.dir, ignore_errors=True)


def _sweep(now=None):
    now = now or time.time()
    for pid, p in list(_P.items()):
        if now - p.created > PREVIEW_TTL: _P.pop(pid, None); p.close()


def create(tenant, spec):
    spec = S.validate(spec)
    with _L:
        _sweep()
        mine = sorted((p for p in _P.values() if p.tenant == tenant), key=lambda p: p.created)
        while len(mine) >= PER_TENANT: old = mine.pop(0); _P.pop(old.id, None); old.close()
        while len(_P) >= GLOBAL_MAX:
            old = min(_P.values(), key=lambda p: p.created); _P.pop(old.id, None); old.close()
        p = Preview(tenant, spec); _P[p.id] = p
    return p


def get(tenant, pid):
    with _L:
        _sweep()
        p = _P.get(str(pid or ""))
    if not p or not hmac.compare_digest(p.tenant, tenant): raise PreviewError("That preview has ended. Start a new one.", 404)
    return p


def delete(tenant, pid):
    p = get(tenant, pid)
    with _L: _P.pop(p.id, None)
    p.close()
    return True


def public(p):
    return {"id": p.id, "name": p.spec["name"], "expires_in": max(0, int(PREVIEW_TTL - (time.time() - p.created))),
            "url": f"/api/mbang/webapps/previews/{p.id}/", "api": f"/api/mbang/webapps/previews/{p.id}/api",
            "label": "Preview (Beta): private to you, runs on a temporary test database and is deleted after 45 minutes."}


# ------------------------------------------------------------------ the API (mirror of src/worker.js)
def _sha(s): return hashlib.sha256(s.encode()).hexdigest()

def _pbkdf2(pw, salt_hex, it): return hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt_hex), it, 32).hex()

def hash_password(pw):
    salt = secrets.token_hex(16); return f"pbkdf2_sha256${ITERATIONS}${salt}${_pbkdf2(pw, salt, ITERATIONS)}"

def check_password(pw, stored):
    try: alg, it, salt, want = str(stored).split("$")
    except ValueError: return False
    return alg == "pbkdf2_sha256" and hmac.compare_digest(_pbkdf2(pw, salt, int(it)), want)


def _clean(model, body, partial):
    out = {}
    for f in model["fields"]:
        has = f["name"] in body
        v = body.get(f["name"]) if has else None
        if v == "" and f["type"] not in ("text", "longtext"): v = None
        if v is None:
            if f["required"] and (not partial or has): raise PreviewError(f"{f['label']} is required.")
            if has: out[f["name"]] = None
            continue
        t = f["type"]
        if t == "integer":
            if isinstance(v, bool) or not isinstance(v, int): raise PreviewError(f"{f['label']} must be a whole number.")
        elif t in ("number", "money"):
            if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or v in (float("inf"), float("-inf")): raise PreviewError(f"{f['label']} must be a number.")
        elif t == "boolean":
            if not isinstance(v, bool): raise PreviewError(f"{f['label']} must be true or false.")
            v = 1 if v else 0
        elif t == "choice":
            if v not in f["options"]: raise PreviewError(f"{f['label']} must be one of: {', '.join(f['options'])}.")
        else:
            if not isinstance(v, str): raise PreviewError(f"{f['label']} must be text.")
            v = v.strip()
            if len(v) > G.MAX_LEN.get(t, G.TEXT_MAX): raise PreviewError(f"{f['label']} is too long.")
            if t in RX and not RX[t].match(v): raise PreviewError(f"{f['label']} isn't a valid {t}.")
            if f["required"] and not v: raise PreviewError(f"{f['label']} is required.")
        out[f["name"]] = v
    return out


def _bearer(auth):
    m = re.match(r"^Bearer ([a-f0-9]{64})$", str(auth or ""))
    return m.group(1) if m else None


def _user(c, auth):
    tok = _bearer(auth)
    if not tok: return None
    r = c.execute("SELECT u.id, u.email FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=? AND s.expires_at>?",
                  (_sha(tok), int(time.time()))).fetchone()
    return dict(r) if r else None


def _session(c, uid):
    tok = secrets.token_hex(32)
    c.execute("INSERT INTO sessions(token_hash, user_id, expires_at) VALUES (?,?,?)", (_sha(tok), uid, int(time.time()) + G.SESSION_DAYS * 86400))
    return tok


def _auth(c, method, action, auth, body, max_users=50, what="A preview"):
    if action == "me":
        u = _user(c, auth); return (200, {"user": u}) if u else (401, {"error": "Sign in first."})
    if method != "POST": return 405, {"error": "Use POST."}
    if action == "logout":
        tok = _bearer(auth)
        if tok: c.execute("DELETE FROM sessions WHERE token_hash=?", (_sha(tok),))
        return 200, {"ok": True}
    email = str(body.get("email") or "").strip().lower(); pw = str(body.get("password") or "")
    if not RX["email"].match(email): return 400, {"error": "Enter a valid email."}
    if action == "signup":
        if len(pw) < 10 or len(pw) > 200: return 400, {"error": "Use a password of at least 10 characters."}
        if c.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone(): return 409, {"error": "That email already has an account. Sign in instead."}
        if c.execute("SELECT COUNT(*) FROM users").fetchone()[0] >= max_users: return 400, {"error": f"{what} holds up to {max_users} accounts for now."}
        uid = c.execute("INSERT INTO users(email, pw_hash) VALUES (?,?)", (email, hash_password(pw))).lastrowid
        return 201, {"token": _session(c, uid), "user": {"id": uid, "email": email}}
    if action == "login":
        u = c.execute("SELECT id, email, pw_hash FROM users WHERE email=?", (email,)).fetchone()
        if not u or not check_password(pw, u["pw_hash"]): return 401, {"error": "Email or password is wrong."}
        return 200, {"token": _session(c, u["id"]), "user": {"id": u["id"], "email": u["email"]}}
    return 404, {"error": "Not found."}


def _int(v, d):
    try: return int(str(v))
    except (TypeError, ValueError): return d


def _crud(c, spec, method, entity, rid, auth, body, query, max_rows=MAX_ROWS, what="A preview"):
    e = next(x for x in spec["entities"] if x["name"] == entity)
    cols = [f["name"] for f in e["fields"]]
    sel = ", ".join(f'"{x}"' for x in ["id", *cols, "created_at", "updated_at"])
    u = _user(c, auth)
    if not u and not (method == "GET" and e["public_read"]): return 401, {"error": "Sign in first."}
    own, args = (" AND owner_id=?", [u["id"]]) if u else ("", [])
    if method == "GET" and rid is None:
        limit = min(max(_int(query.get("limit"), 50) or 50, 1), 100); offset = max(_int(query.get("offset"), 0), 0)
        rows = c.execute(f'SELECT {sel} FROM "{entity}" WHERE 1=1{own} ORDER BY id DESC LIMIT ? OFFSET ?', (*args, limit, offset)).fetchall()
        return 200, {"items": [dict(r) for r in rows], "limit": limit, "offset": offset}
    if method == "GET":
        r = c.execute(f'SELECT {sel} FROM "{entity}" WHERE id=?{own}', (rid, *args)).fetchone()
        return (200, dict(r)) if r else (404, {"error": "Not found."})
    if not u: return 401, {"error": "Sign in first."}
    if method == "POST" and rid is None:
        if c.execute(f'SELECT COUNT(*) FROM "{entity}"').fetchone()[0] >= max_rows: return 400, {"error": f"{what} table holds up to {max_rows} rows for now."}
        d = _clean(e, body, False); ks = list(d)
        names = "".join(', "%s"' % k for k in ks)
        sql = f'INSERT INTO "{entity}" (owner_id{names}) VALUES (?{", ?" * len(ks)})'
        new = c.execute(sql, (u["id"], *[d[k] for k in ks])).lastrowid
        return 201, dict(c.execute(f'SELECT {sel} FROM "{entity}" WHERE id=?', (new,)).fetchone())
    if method in ("PUT", "PATCH") and rid is not None:
        d = _clean(e, body, method == "PATCH"); ks = list(d)
        if not ks: return 400, {"error": "Nothing to change."}
        sets = ", ".join('"%s"=?' % k for k in ks)
        sql = f'UPDATE "{entity}" SET {sets}, updated_at=' + "strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE id=? AND owner_id=?"
        if not c.execute(sql, (*[d[k] for k in ks], rid, u["id"])).rowcount: return 404, {"error": "Not found."}
        return 200, dict(c.execute(f'SELECT {sel} FROM "{entity}" WHERE id=?', (rid,)).fetchone())
    if method == "DELETE" and rid is not None:
        n = c.execute(f'DELETE FROM "{entity}" WHERE id=? AND owner_id=?', (rid, u["id"])).rowcount
        return (200, {"ok": True}) if n else (404, {"error": "Not found."})
    return 405, {"error": "Method not allowed."}


def handle(p, method, path, auth=None, body=None, query=None):
    """One API call against the preview. path is everything after /api (e.g. 'auth/login', 'client/3'). Returns (status, json)."""
    method = str(method or "GET").upper(); query = query or {}
    parts = [x for x in str(path or "").split("/") if x]
    if body is not None and not isinstance(body, dict): return 400, {"error": "Send a JSON object."}
    body = body or {}
    if len(json.dumps(body)) > 200000: return 400, {"error": "That request is too large."}
    models = {e["name"] for e in p.spec["entities"]}
    with p.lock:
        c = p._c()
        try:
            if parts == ["model"]: return 200, {"model": G._js_model(p.spec), "auth": p.spec["auth"]}
            if len(parts) == 2 and parts[0] == "auth": return _auth(c, method, parts[1], auth, body, getattr(p, "max_users", 50), getattr(p, "what", "A preview"))
            if not parts or parts[0] not in models or len(parts) > 2: return 404, {"error": "Not found."}
            rid = None
            if len(parts) == 2:
                if not re.match(r"^[1-9][0-9]{0,15}$", parts[1]): return 404, {"error": "Not found."}
                rid = int(parts[1])
            return _crud(c, p.spec, method, parts[0], rid, auth, body, query, getattr(p, "max_rows", MAX_ROWS), getattr(p, "what", "A preview"))
        except PreviewError as e: return e.status, {"error": str(e)}
        except sqlite3.IntegrityError as e:
            return (409, {"error": "That value is already used."}) if "UNIQUE" in str(e) else (400, {"error": "That value isn't allowed."})
        except sqlite3.OperationalError as e:
            if "full" in str(e).lower(): return 400, {"error": getattr(p, "full_msg", "The preview database is full. Start a new preview.")}
            return 500, {"error": "Something went wrong."}
        finally: c.close()
