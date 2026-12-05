"""Member web apps hosted on MBang AI itself (t936u, 4-5 Dec 2026): build by chat, private preview, edits by chat, publish to
https://mbangai.com/a/<slug>/ -- no outside hosting account, no domain purchase, no spend.

What runs here is never member code. The app is the validated spec (webapp_spec) served by the same engine as the private preview
(webapp_preview.handle: PBKDF2 password hashes, hashed bearer sessions, per-user rows, validated values, bound parameters) and the
generated front end (webapp_codegen.index_html, our own template, nonce script only). The generated Cloudflare Worker code stays
downloadable for members who want to host it elsewhere.

Storage: DATA_DIR/webapps/<slug>/ with meta.json (tenant, username, spec, published, history) and app.db (the app's own SQLite file,
capped at about 50 MB; 5,000 rows per table, 500 accounts per app for now). Every edit first copies the database and the spec into
versions/ (kept, never deleted), then migrates: new tables are created, new fields are added as columns; a removed field is hidden
from the app but its column and data are kept.

Who sees what: a draft is visible only to its builder (and the workspace owner / coach), exactly like a draft site (sites.draft_gate).
Published apps are public. Sign-in attempts are rate-limited per visitor per app."""
import json
import os
import re
import secrets
import shutil
import sqlite3
import threading
import time
from pathlib import Path

from . import webapp_codegen as G, webapp_preview as PV, webapp_spec as S

SLUG_RX = re.compile(r"^[a-f0-9]{12}$")
MAX_PAGES = 12800            # x 4 KB = ~50 MB per app
MAX_ROWS, MAX_USERS = 5000, 500
MAX_APPS_PER_MEMBER = 10
_L = threading.Lock()
_LOCKS = {}
_RATE = {}


class AppError(Exception):
    def __init__(self, msg, status=400): super().__init__(msg); self.status = status


def root():
    from . import config
    d = Path(config.DATA_DIR) / "webapps"; d.mkdir(parents=True, exist_ok=True); return d


def _lock(slug):
    with _L: return _LOCKS.setdefault(slug, threading.Lock())


class Hosted:
    """Duck-types webapp_preview.Preview for PV.handle (spec, lock, _c) with hosted-size limits."""
    max_rows, max_users, what = MAX_ROWS, MAX_USERS, "This app"
    full_msg = "This app's database is full for now. Ask in chat to raise the limit."

    def __init__(self, slug, meta):
        self.slug, self.meta, self.spec = slug, meta, meta["spec"]
        self.dir = root() / slug; self.db = self.dir / "app.db"; self.lock = _lock(slug)

    def _c(self):
        c = sqlite3.connect(str(self.db), timeout=10, isolation_level=None)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON"); c.execute("PRAGMA trusted_schema=OFF"); c.execute(f"PRAGMA max_page_count={MAX_PAGES}")
        return c

    @property
    def url(self): return f"/a/{self.slug}/"


def _save(slug, meta):
    d = root() / slug; tmp = d / "meta.json.tmp"
    tmp.write_text(json.dumps(meta, indent=1)); os.replace(tmp, d / "meta.json")


def get(slug):
    if not SLUG_RX.match(str(slug or "")): raise AppError("not found", 404)
    try: meta = json.loads((root() / slug / "meta.json").read_text())
    except (OSError, ValueError): raise AppError("not found", 404)
    if meta.get("archived"): raise AppError("not found", 404)
    return Hosted(slug, meta)


def mine(tenant, username):
    out = []
    for d in root().iterdir():
        try: m = json.loads((d / "meta.json").read_text())
        except (OSError, ValueError): continue
        if m.get("tenant") == tenant and m.get("username") == username and not m.get("archived"): out.append(Hosted(d.name, m))
    return sorted(out, key=lambda h: h.meta.get("updated") or h.meta.get("created") or 0, reverse=True)


def for_thread(tenant, username, tid):
    apps = mine(tenant, username)
    return next((a for a in apps if tid and a.meta.get("thread_id") == tid), None)


def create(tenant, username, spec, thread_id=None):
    spec = S.validate(spec)
    if len(mine(tenant, username)) >= MAX_APPS_PER_MEMBER: raise AppError(f"You have {MAX_APPS_PER_MEMBER} apps already. Take one offline first.")
    slug = secrets.token_hex(6)
    d = root() / slug; d.mkdir(mode=0o700); (d / "versions").mkdir()
    now = time.time()
    meta = {"slug": slug, "tenant": tenant, "username": username, "spec": spec, "published": False, "created": now, "updated": now,
            "thread_id": thread_id, "history": [{"at": now, "what": "built"}], "label": "Beta"}
    _save(slug, meta)
    h = Hosted(slug, meta)
    c = h._c()
    try: c.executescript(G.schema_sql(spec))
    finally: c.close()
    return h


def _backup(h, why):
    ts = time.strftime("%Y%m%d-%H%M%S") + f"-{secrets.token_hex(2)}"
    vd = h.dir / "versions"; vd.mkdir(exist_ok=True)
    (vd / f"spec-{ts}.json").write_text(json.dumps({"why": why, "spec": h.spec}))
    if h.db.exists():
        src = sqlite3.connect(str(h.db)); dst = sqlite3.connect(str(vd / f"app-{ts}.db"))
        try: src.backup(dst)
        finally: src.close(); dst.close()


def _cols(c, table):
    return {r["name"]: r for r in c.execute(f'PRAGMA table_info("{table}")').fetchall()}


def _add_col_sql(table, f):
    t = G.SQL_TYPE.get(f["type"], "TEXT")
    chk = ""
    if f["type"] == "boolean": chk = f' CHECK ("{f["name"]}" IN (0, 1))'
    elif f["type"] == "choice": chk = f' CHECK ("{f["name"]}" IN ({", ".join(G._q(o) for o in f["options"])}))'
    elif t == "TEXT": chk = f' CHECK (length("{f["name"]}") <= {G.MAX_LEN.get(f["type"], G.TEXT_MAX)})'
    return f'ALTER TABLE "{table}" ADD COLUMN "{f["name"]}" {t}{chk}'   # required is enforced by the app (old rows have no value)


def _rebuild_nullable(c, table, keep_required):
    """A hidden column that was NOT NULL would block new rows: rebuild the table with it nullable, keeping every row."""
    info = c.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
    cols = _cols(c, table)
    hidden = [n for n, r in cols.items() if r["notnull"] and n not in keep_required and n not in ("id", "owner_id", "created_at")]
    if not hidden or not info: return
    sql = info["sql"]
    for n in hidden: sql = re.sub(rf'("{re.escape(n)}" \w+) NOT NULL', r"\1", sql)
    tmp = f"{table}__rebuild"
    sql = sql.replace(f'CREATE TABLE "{table}"', f'CREATE TABLE "{tmp}"', 1).replace(f"CREATE TABLE IF NOT EXISTS \"{table}\"", f'CREATE TABLE "{tmp}"', 1)
    names = ", ".join(f'"{n}"' for n in cols)
    c.execute("PRAGMA foreign_keys=OFF")
    c.execute("BEGIN")
    try:
        c.execute(sql); c.execute(f'INSERT INTO "{tmp}" ({names}) SELECT {names} FROM "{table}"')
        c.execute(f'DROP TABLE "{table}"'); c.execute(f'ALTER TABLE "{tmp}" RENAME TO "{table}"')
        c.execute(f'CREATE INDEX IF NOT EXISTS "{table}_owner" ON "{table}"(owner_id, id)')
        c.execute("COMMIT")
    except Exception:
        c.execute("ROLLBACK"); raise
    finally: c.execute("PRAGMA foreign_keys=ON")


def update_spec(h, new_spec, what):
    """Validate, back up, migrate the live database, save. Returns the updated Hosted."""
    new = S.validate(new_spec)
    old = {e["name"]: e for e in h.spec["entities"]}
    for e in new["entities"]:
        o = old.get(e["name"])
        if not o: continue
        of = {f["name"]: f for f in o["fields"]}
        for f in e["fields"]:
            if f["name"] in of and of[f["name"]]["type"] != f["type"]:
                raise AppError(f"Changing the type of '{f['label']}' isn't supported yet. Add a new field instead and I'll keep the old one's data.")
    with h.lock:
        _backup(h, what)
        c = h._c()
        try:
            for e in new["entities"]:
                if e["name"] not in old:
                    c.executescript(G.schema_sql({**new, "entities": [e]}))
                    continue
                have = _cols(c, e["name"])
                for f in e["fields"]:
                    if f["name"] not in have:
                        c.execute(_add_col_sql(e["name"], f))
                        if f["unique"]: c.execute(f'CREATE UNIQUE INDEX IF NOT EXISTS "{e["name"]}_{f["name"]}_u" ON "{e["name"]}"("{f["name"]}")')
                _rebuild_nullable(c, e["name"], {f["name"] for f in e["fields"] if f["required"]})
        finally: c.close()
        h.meta["spec"] = new; h.spec = new
        h.meta["updated"] = time.time(); h.meta.setdefault("history", []).append({"at": h.meta["updated"], "what": what[:200]})
        _save(h.slug, h.meta)
    return h


def set_published(h, on):
    with h.lock:
        h.meta["published"] = bool(on); h.meta["updated"] = time.time()
        h.meta.setdefault("history", []).append({"at": h.meta["updated"], "what": "published" if on else "taken offline"})
        _save(h.slug, h.meta)
    return h


def rate_ok(slug, ip, limit=20, window=600):
    now = time.time(); k = (slug, ip or "?")
    with _L:
        q = [t for t in _RATE.get(k, []) if now - t < window]
        if len(q) >= limit: _RATE[k] = q; return False
        q.append(now); _RATE[k] = q
        if len(_RATE) > 20000: _RATE.clear()
    return True


def summary(h):
    parts = []
    for e in h.spec["entities"]:
        parts.append(f"**{e['label']}**: " + ", ".join(f["label"] + (" (required)" if f["required"] else "") for f in e["fields"]))
    return "\n".join(f"- {p}" for p in parts)


def public(h, base=""):
    return {"slug": h.slug, "name": h.spec["name"], "url": base + h.url, "published": bool(h.meta.get("published")),
            "tables": [e["label"] for e in h.spec["entities"]], "label": "Beta"}
