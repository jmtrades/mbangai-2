"""MBang AI knowledge data center (datacenter-v1): a permanent, append-only, versioned store for every piece of
knowledge Operator AI reads (MBang course + SOPs + method layer + KB corpora + the Haynes paid library).

Guarantees (see /workspace/launch-e2e/KNOWLEDGE_STORE.md):
  * content-addressed blobs  blobs/<aa>/<sha256>   written once, 0444, ext4 immutable flag (chattr +i equivalent)
  * append-only ledger       ledger/ledger.jsonl   hash-chained JSON lines (seq, prev, h), ext4 append-only flag (+a)
  * derived SQLite index     index.sqlite          rebuildable from the ledger; triggers abort UPDATE/DELETE
  * read view                views/<commit>/ + views/current -> the only place the app reads knowledge from
  * no delete / no update API: a change is a new version that supersedes the old one; old versions stay retrievable
    (`get --ver N`, `history`). "withdraw" is itself a new ledger entry (a versioned hide), never a deletion.
  * redundancy: on-box replica (separate path), versioned tar packs mirrored to the persistent agent store,
    `verify` (integrity) and `restore-drill` (full rebuild from the mirror alone).
Stdlib only, so cron can run it with any python3.

CLI:  python -m operator_ai.knowledge_store {sync|ingest --source haynes <dir|manifest.jsonl>|import-legacy|verify|
      restore-drill|replicate|mirror|stats|history RID|get RID [--ver N]|reindex|seal|audit-authorship}
"""
import argparse, contextlib, datetime as dt, fcntl, hashlib, io, json, os, re, shutil, sqlite3, struct, subprocess, sys, tarfile, tempfile, time
from pathlib import Path

LIVE_ROOT = str(Path(__file__).resolve().parent.parent)   # this checkout, wherever it's deployed
def _env_path(name, default):
    """Blank counts as unset, same as config._env. Path("") would otherwise mean the current directory, and the store writes there."""
    return Path((os.environ.get(name) or "").strip() or default)
ROOT = _env_path("OPERATOR_KNOWLEDGE_STORE", f"{LIVE_ROOT}/data/knowledge_store")
REPLICA = _env_path("OPERATOR_KNOWLEDGE_REPLICA", "/var/lib/mbang-knowledge/replica")
MIRROR = _env_path("OPERATOR_KNOWLEDGE_MIRROR",
                   "/cursor/stores/store-06a394ba-a9d1-4489-969b-8604c9c7e63a/knowledge/datacenter")
PACK_MAX = int(os.environ.get("OPERATOR_KNOWLEDGE_PACK_MAX", str(48 * 1024 * 1024)))
# the agent-store mount refuses any single file over ~100MB (EINVAL), so a pack bigger than VOL_MAX is written as volumes:
# pNNN.tar (first VOL_MAX bytes) + pNNN.tar.v002, .v003 ...; the pack's sha256/size are over the volumes concatenated in order.
VOL_MAX = int(os.environ.get("OPERATOR_KNOWLEDGE_MIRROR_VOL_MAX", str(64 * 1024 * 1024)))

def mirror_expected():
    """This host is meant to have an off-box mirror: one is configured (OPERATOR_KNOWLEDGE_MIRROR) or the default mirror path exists.
    Only then is a missing mirror HEAD.json a problem; otherwise verify() reports it as a warning."""
    return bool((os.environ.get("OPERATOR_KNOWLEDGE_MIRROR") or "").strip() or MIRROR.exists())

def _vols(p):
    p = Path(p); return [p] + sorted(q for q in p.parent.glob(p.name + ".v[0-9][0-9][0-9]"))

def pack_size(p): return sum(q.stat().st_size for q in _vols(p))

def pack_sha(p):
    h = hashlib.sha256()
    for q in _vols(p):
        with open(q, "rb") as f:
            for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()
GENESIS = "0" * 64
FORMAT = "mbang-knowledge-store/1"

# ---- sync sources (the ONLY module allowed to know where the raw originals live; everything else reads views/current) ----
def _src(env, default): return _env_path(env, default)
def sources():
    return [
        dict(name="course", root=_src("OPERATOR_KS_COURSE_SRC", "/workspace/course"), view="course"),
        dict(name="sops", root=_src("OPERATOR_KS_SOPS_SRC", "/workspace/sops"), view="sops"),
        dict(name="method", root=_src("OPERATOR_KS_METHOD_SRC", f"{LIVE_ROOT}/operator_ai/method_data"), view="method"),
        dict(name="kb", root=_src("OPERATOR_KS_KB_SRC", f"{LIVE_ROOT}/data/kb"), view="kb"),
        # MBang's Kajabi portal notes/breakdowns + signed-SOP digests + 1:1 call notes (text only; frames/audio stay out)
        dict(name="refs", root=_src("OPERATOR_KS_REFS_SRC", "/workspace/refs"), view="refs"),
    ]
HAYNES_SRC = _src("OPERATOR_KS_HAYNES_SRC", "/workspace/haynes")
LEGACY_SRC = _src("OPERATOR_KS_LEGACY_SRC", f"{LIVE_ROOT}/data/knowledge_dataset")

TEXT_EXT = {".txt", ".md", ".json", ".jsonl", ".csv", ".vtt", ".srt", ".bak", ".rejected"}
def _want(spec, rel):
    p = Path(rel); ext = p.suffix.lower(); parts = p.parts
    if any(x.startswith(".") or x in ("__pycache__", "locks", "audio", "tmp") for x in parts): return False
    if rel.endswith((".lock", ".staging", ".tmp", ".part", ".pyc")): return False
    n = spec["name"]
    if n == "course":
        if len(parts) == 1: return ext in {".txt", ".md", ".json"}
        return parts[0] in ("transcripts", "summaries") and (ext in TEXT_EXT)
    if n == "method": return ext == ".json"
    if n == "refs": return (parts[0] in ("mbang_kajabi", "mbang_all") or parts[0].startswith("mbang_1to1")) and ext in TEXT_EXT
    return ext in TEXT_EXT

# ---- source / authorship tagging ----
# These headers are ATTRIBUTION only (who the title page says presented the text, which record the project signed). They are
# never authentication and never commercial rights: licence / provenance status lives in operator_ai/provenance.py.
SIGNED_BY_MBANG = {"cold_video_pitch", "show_rate_sales_guide", "mastering_vsls", "5_Point_Client_Retention_Strategy_SOP"}
BOOK_DIGESTS = {"boron_letters", "breakthrough_advertising", "cashvertising", "copywriting_secrets", "advanced_language_patterns"}
HAYNES_COURSE_PDFS = {"Hammer_Them_Ad_Strategy_SOP_1_", "Direct_Response_Ad_Creation_Framework_SOP", "Direct_Response_Ad_Creation_Framework_SOP_Expanded"}
MBANG_CORPORA = {"owner_public", "kajabi", "owner_notes", "owner_guest", "owner_pending", "owner_calls"}

# Evidence classes (authorship-v2). The old rule tagged ANY mention of "Haynes" in the first 200 KB as authorship, so an SOP
# that merely borrowed from him (sops/usp_creation.txt:9) was filed as his. Now only explicit evidence attributes a text:
#   (a) a title-page byline in the first TITLE_PAGE_LINES non-blank lines ("Presented by <name>", "by <name>", or a title line
#       that opens with a known author's name)                        -> attributed to that name
#   (b) the project's signature record (SIGNED_BY_MBANG)              -> mbang-signed
#   (c) a book digest (BOOK_DIGESTS)                                  -> third-party
#   (d) "Borrowed from ..." lines or body mentions                    -> library-sop, UNATTRIBUTED, with an `influences` list
#   (e) course PDFs keep their file-name rule (HAYNES_COURSE_PDFS)
TITLE_PAGE_LINES = 8
KNOWN_AUTHORS = (   # key, label, pattern a name must match to be that author
    ("haynes", "jeremy-haynes", re.compile(r"\bhaynes\b", re.I)),
    ("mbang", "mbang", re.compile(r"\bmbang\b", re.I)),
)
_BYLINE_RE = re.compile(r"^\W*(?:presented|written|created|authored|compiled|taught)?\s*by[:\s]+(?P<name>[^\n]{2,80}?)[\s.]*$", re.I)
_INFLUENCE_RE = re.compile(r"\b(?:borrowed|adapted|adopted|inspired|drawn)\s+from\b[:\s]*(?P<names>[^\n)]{2,200})", re.I)
_NAME_RE = re.compile(r"(?:[A-Z][\w.'’-]*\s?){1,4}")   # an influence is a proper name ("Eugene Schwartz"), not a clause
_TITLE_NAME_RE = re.compile(r"^\W*(?P<name>jeremy\s+haynes|(?:jo[eë]l\s+|daniel\s+)*mbang)\b", re.I)

def _haynes_marked(text): return bool(re.search(r"\bhaynes\b", text or "", re.I))   # kept for callers; no longer decides authorship

def _author_key(name):
    for key, label, rx in KNOWN_AUTHORS:
        if rx.search(name or ""): return key, label
    return None, None

def _split_names(blob):
    parts = re.split(r",|;|\band\b|&|/", blob or "")
    names = [re.sub(r"\s+", " ", x).strip(" .:-") for x in parts]
    return [n for n in names if n and _NAME_RE.fullmatch(n)]

def authorship_evidence(data, title_lines=TITLE_PAGE_LINES):
    """Read-only scan of one text. -> {"byline": {"name", "line", "how"}|None, "influences": [...], "body_mentions": [{"name","line"}...]}.
    Lines are 1-based over the first 200 KB; the title page is the first `title_lines` non-blank lines."""
    text = (data or b"")[:200000].decode("utf-8", "ignore").replace("\ufeff", "")
    lines = text.split("\n")
    byline = None; influences = []; mentions = []; seen_title = 0
    for i, raw in enumerate(lines, 1):
        line = raw.strip()
        if not line: continue
        m = _INFLUENCE_RE.search(line)
        if m:
            for n in _split_names(m.group("names")):
                if n not in influences: influences.append(n)
        on_title_page = seen_title < title_lines; seen_title += 1
        if on_title_page and byline is None and not m:
            b = _BYLINE_RE.match(line)
            if b: byline = {"name": b.group("name").strip(), "line": i, "how": "byline"}
            else:
                t = _TITLE_NAME_RE.match(line)
                if t: byline = {"name": t.group("name"), "line": i, "how": "title line"}
        if not on_title_page or m:
            for key, label, rx in KNOWN_AUTHORS:
                if rx.search(line) and len(mentions) < 50: mentions.append({"name": label, "line": i})
    return {"byline": byline, "influences": influences, "body_mentions": mentions}

def _sop_tag(stem, data):
    """Evidence-class tagging of one library SOP (see classes above). -> (source, authorship, extra)."""
    ev = authorship_evidence(data); extra = {}
    if ev["influences"]: extra["influences"] = ev["influences"]
    if ev["byline"]:
        extra["byline"] = ev["byline"]["name"]; extra["byline_line"] = ev["byline"]["line"]
    if stem in SIGNED_BY_MBANG:
        extra["authorship_evidence"] = "project signature record (SIGNED_BY_MBANG)" + (f"; {ev['byline']['how']} line {ev['byline']['line']}" if ev["byline"] else "; no byline in the body: unconfirmed, owner decision pending (docs/procedure_ledger/REVIEW_FINDINGS.md)")
        return "mbang", "mbang-signed", extra
    if stem in BOOK_DIGESTS:
        extra["authorship_evidence"] = "book digest (BOOK_DIGESTS)"
        return "third-party", "book-digest", extra
    if ev["byline"]:
        key, label = _author_key(ev["byline"]["name"]); where = f"{ev['byline']['how']} line {ev['byline']['line']}"
        extra["authorship_evidence"] = where
        if key == "haynes": return "library-sop-authored-by-haynes", f"jeremy-haynes ({where})", extra
        if key == "mbang": return "mbang", f"mbang ({where})", extra
        return "third-party", f"{ev['byline']['name']} ({where})", extra
    if ev["influences"]: extra["authorship_evidence"] = "no byline; influences named only"
    elif ev["body_mentions"]: extra["authorship_evidence"] = f"no byline; body mention line {ev['body_mentions'][0]['line']} is not authorship"
    else: extra["authorship_evidence"] = "no byline"
    return "library-sop", "programme-library-unattributed", extra

def tag(spec_name, rel, data, kbmeta=None):
    """-> (source, authorship, kind, title, cite-extra). source is one of: mbang | haynes | library-sop-authored-by-haynes |
    library-sop | third-party. Attribution only; see the evidence classes above."""
    stem = Path(rel).stem
    if spec_name == "course":
        if rel.startswith("transcripts/"): return "mbang", "mbang-course-transcript", "transcript", stem, {}
        if rel.startswith("summaries/"): return "mbang", "derived-summary-of-mbang-course", "summary", stem, {}
        if any(stem.startswith(h) for h in HAYNES_COURSE_PDFS):
            return "library-sop-authored-by-haynes", "jeremy-haynes (course PDF)", "sop", stem, {"authorship_evidence": "course PDF file name (HAYNES_COURSE_PDFS)"}
        if stem in SIGNED_BY_MBANG: return "mbang", "mbang-signed", "sop", stem, {"authorship_evidence": "project signature record (SIGNED_BY_MBANG)"}
        return "mbang", "mbang-course-material", "index" if stem in ("media_ids", "summarise_plan") else "course-doc", stem, {}
    if spec_name == "sops":
        if stem in ("INDEX", "ids"): return "mbang", "library-index", "index", stem, {}
        source, auth, extra = _sop_tag(stem, data)
        return source, auth, "sop", stem, extra
    if spec_name == "method": return "mbang", "method-layer (cited frameworks)", "method", stem, {}
    if spec_name == "refs":
        top = rel.split("/", 1)[0]
        kind = "breakdown" if stem == "breakdown" else "report" if "/reports/" in rel else "call-notes" if top.startswith("mbang_1to1") else "notes"
        return "mbang", f"mbang ({top})", kind, stem, {}
    if spec_name == "kb":
        cid = rel.split("/", 1)[0] if "/" in rel else ""
        m = kbmeta or {}
        if not cid or rel.endswith(("manifest.jsonl", "ACTIVE.json", "superseded.json")) or "/" not in rel:
            kind = "control"
        elif rel.endswith(".times.json"): kind = "timestamps"
        else: kind = m.get("doc_type") or "document"
        title = m.get("title") or stem
        extra = {k: m[k] for k in ("url", "wistia_id", "product", "section", "doc_type", "id") if m.get(k)}
        if cid in MBANG_CORPORA: return "mbang", f"mbang ({cid})", kind, title, extra
        if cid.startswith("ref_ads_funnels") or cid in ("haynes_library", LIBRARY_CORPUS, "ads_packs"): return "haynes", f"jeremy-haynes ({cid})", kind, title, extra
        if not cid: return "mbang", "kb-control", kind, title, extra
        return "third-party", f"{m.get('author') or 'third-party'} ({cid})", kind, title, extra
    return "unknown", "unknown", "document", stem, {}

# ---- small helpers ----
def now(): return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
def sha_bytes(b): return hashlib.sha256(b).hexdigest()
def sha_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()
def canon(d): return json.dumps(d, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
def entry_hash(e): return sha_bytes(canon({k: v for k, v in e.items() if k != "h"}).encode())
def log(msg, root=None):
    line = f"{now()} {msg}"; print(line, flush=True)
    try:
        (root or ROOT).mkdir(parents=True, exist_ok=True)
        with open((root or ROOT) / "store.log", "a") as f: f.write(line + "\n")
    except OSError: pass

# ---- ext4 flags (immutable / append-only) via sudo python ioctl (no chattr on this box) ----
_FLAGS_PY = r'''
import fcntl, os, struct, sys
GET, SET = 0x80086601, 0x40086602
op = sys.argv[1]; bit = {"i": 0x10, "a": 0x20}[op[1]]; bad = 0
for p in sys.stdin.read().split("\0"):
    if not p: continue
    try:
        fd = os.open(p, os.O_RDONLY | os.O_NOFOLLOW)
        try:
            cur = struct.unpack("i", fcntl.ioctl(fd, GET, b"\0" * 8)[:4])[0]
            new = cur | bit if op[0] == "+" else cur & ~bit
            if new != cur: fcntl.ioctl(fd, SET, struct.pack("i", new) + b"\0" * 4)
        finally: os.close(fd)
    except OSError as e: bad += 1; sys.stderr.write(f"{p}: {e}\n")
sys.exit(1 if bad else 0)
'''
def set_flag(paths, op="+i"):
    """Best effort. Returns True when the kernel flag is set; False -> files are still 0444 + hash-chain checked."""
    paths = [str(p) for p in paths]
    if not paths or os.environ.get("OPERATOR_KS_NO_FLAGS") == "1": return False
    try:
        r = subprocess.run(["sudo", "-n", "/usr/bin/python3", "-c", _FLAGS_PY, op], input="\0".join(paths).encode(),
                           capture_output=True, timeout=600)
        return r.returncode == 0
    except Exception: return False

def get_flags(p):
    try:
        fd = os.open(str(p), os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))   # Windows has no O_NOFOLLOW; the ext4 flags are Linux-only anyway (None there)
        try: return struct.unpack("i", fcntl.ioctl(fd, 0x80086601, b"\0" * 8)[:4])[0]
        finally: os.close(fd)
    except OSError: return None

# ---- the store ----
class Store:
    def __init__(self, root=None):
        self.root = Path(root or ROOT)
        self.blobs = self.root / "blobs"; self.ledger = self.root / "ledger" / "ledger.jsonl"
        self.db_path = self.root / "index.sqlite"; self.views = self.root / "views"
        self._db = None; self._new_blobs = []

    # -- layout --
    def init(self):
        for d in (self.blobs, self.ledger.parent, self.views, self.root / "locks", self.blobs / "tmp"): d.mkdir(parents=True, exist_ok=True)
        if not self.ledger.exists():
            self.ledger.touch(); os.chmod(self.ledger, 0o644)
            set_flag([self.ledger], "+a")
        st = self.root / "STATE.json"
        if not st.exists(): st.write_text(json.dumps({"format": FORMAT, "created": now(), "root": str(self.root)}, indent=1))
        return self

    @contextlib.contextmanager
    def lock(self):
        (self.root / "locks").mkdir(parents=True, exist_ok=True)
        with open(self.root / "locks" / "write.lock", "w") as f:
            fcntl.flock(f, fcntl.LOCK_EX); yield

    # -- index (derived, rebuildable) --
    SCHEMA = """
    create table if not exists entries(seq integer primary key, ts text, op text, h text, prev text, body text);
    create table if not exists records(seq integer primary key, rid text, ver integer, blob text, bytes integer, source text,
        authorship text, kind text, title text, view text, status text, supersedes integer, mtime real, origin text, cite text, meta text, batch text);
    create index if not exists records_rid on records(rid, ver);
    create index if not exists records_blob on records(blob);
    create table if not exists commits(seq integer primary key, id text, ts text, root text, n_put integer, records_total integer, by_source text, note text);
    create trigger if not exists no_upd_entries before update on entries begin select raise(abort, 'append-only'); end;
    create trigger if not exists no_del_entries before delete on entries begin select raise(abort, 'append-only'); end;
    create trigger if not exists no_upd_records before update on records begin select raise(abort, 'append-only'); end;
    create trigger if not exists no_del_records before delete on records begin select raise(abort, 'append-only'); end;
    create trigger if not exists no_upd_commits before update on commits begin select raise(abort, 'append-only'); end;
    create trigger if not exists no_del_commits before delete on commits begin select raise(abort, 'append-only'); end;
    """
    def db(self):
        if self._db is None:
            self._db = sqlite3.connect(str(self.db_path), timeout=60); self._db.executescript(self.SCHEMA)
            self._catch_up()
        return self._db

    def _index_entry(self, c, e):
        c.execute("insert into entries values(?,?,?,?,?,?)", (e["seq"], e["ts"], e["op"], e["h"], e["prev"], canon(e)))
        if e["op"] == "put":
            c.execute("insert into records values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (e["seq"], e["rid"], e["ver"], e["blob"], e["bytes"],
                      e["source"], e.get("authorship"), e.get("kind"), e.get("title"), e.get("view"), e.get("status", "ok"),
                      e.get("supersedes"), e.get("mtime"), e.get("origin"), canon(e.get("cite") or {}), canon(e.get("meta") or {}), e.get("batch")))
        elif e["op"] == "commit":
            c.execute("insert into commits values(?,?,?,?,?,?,?,?)", (e["seq"], e["id"], e["ts"], e["root"], e["n_put"], e["records_total"],
                      canon(e.get("by_source") or {}), e.get("note")))

    def _catch_up(self):
        c = self._db; last = c.execute("select coalesce(max(seq),0) from entries").fetchone()[0]
        for e in self.read_ledger():
            if e["seq"] > last: self._index_entry(c, e)
        c.commit()

    def reindex(self):
        if self._db: self._db.close(); self._db = None
        tmp = self.db_path.with_suffix(".rebuild")
        if tmp.exists(): tmp.unlink()
        c = sqlite3.connect(str(tmp)); c.executescript(self.SCHEMA)
        for e in self.read_ledger(): self._index_entry(c, e)
        c.commit(); c.close(); os.replace(tmp, self.db_path)
        return self.db()

    # -- ledger --
    def read_ledger(self, path=None):
        p = Path(path or self.ledger)
        if not p.exists(): return
        with open(p, encoding="utf-8") as f:
            for line in f:
                if line.strip(): yield json.loads(line)

    def head(self):
        c = self.db(); r = c.execute("select seq, h from entries order by seq desc limit 1").fetchone()
        return (r[0], r[1]) if r else (0, GENESIS)

    def _append(self, entries):
        """Append a batch of entries (already chained) to the ledger with one write + fsync, then index them."""
        data = "".join(canon(e) + "\n" for e in entries).encode()
        fd = os.open(self.ledger, os.O_WRONLY | os.O_APPEND)
        try: os.write(fd, data); os.fsync(fd)
        finally: os.close(fd)
        c = self.db()
        for e in entries: self._index_entry(c, e)
        c.commit()

    # -- blobs --
    def blob_path(self, h): return self.blobs / h[:2] / h

    def put_blob(self, data):
        h = sha_bytes(data); p = self.blob_path(h)
        if p.exists(): return h, False
        p.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.blobs / "tmp")
        with os.fdopen(fd, "wb") as f: f.write(data); f.flush(); os.fsync(f.fileno())
        os.chmod(tmp, 0o444); os.replace(tmp, p); self._new_blobs.append(p)
        return h, True

    def read_blob(self, h):
        b = self.blob_path(h).read_bytes()
        if sha_bytes(b) != h: raise IOError(f"blob {h} corrupt")
        return b

    def seal(self, all_blobs=False):
        paths = list(self.blobs.glob("??/*")) if all_blobs else self._new_blobs
        ok = set_flag(paths, "+i") if paths else True
        self._new_blobs = []
        return ok

    # -- records --
    def current(self, rid):
        r = self.db().execute("select seq, ver, blob, status, view, mtime from records where rid=? order by ver desc limit 1", (rid,)).fetchone()
        return dict(zip(("seq", "ver", "blob", "status", "view", "mtime"), r)) if r else None

    def current_all(self, include_withdrawn=False):
        q = """select r.* from records r join (select rid, max(ver) v from records group by rid) m on r.rid=m.rid and r.ver=m.v"""
        cols = [d[1] for d in self.db().execute("pragma table_info(records)")]
        rows = [dict(zip(cols, r)) for r in self.db().execute(q)]
        return rows if include_withdrawn else [r for r in rows if r["status"] == "ok"]

    def history(self, rid):
        cols = [d[1] for d in self.db().execute("pragma table_info(records)")]
        return [dict(zip(cols, r)) for r in self.db().execute("select * from records where rid=? order by ver", (rid,))]

    def get(self, rid, ver=None):
        h = self.history(rid)
        if not h: raise KeyError(rid)
        r = h[-1] if ver is None else next(x for x in h if x["ver"] == int(ver))
        return r, self.read_blob(r["blob"])

    def stage(self, batch, rid, data, *, source, authorship, kind, title, view, origin="", mtime=None, cite=None, meta=None, status="ok", force=False):
        """Queue a new version of rid if its content/status/view changed (or force: e.g. a visual record whose frame list changed while
        its text did not). Returns True when something was queued."""
        pend = next((e for e in reversed(batch) if e.get("rid") == rid), None)
        cur = pend or self.current(rid)
        h, _ = self.put_blob(data)
        if cur and cur["blob"] == h and cur.get("status", "ok") == status and cur.get("view") == view and not (force and not pend): return False
        batch.append(dict(op="put", rid=rid, ver=(cur["ver"] + 1) if cur else 1, blob=h, bytes=len(data), source=source,
                          authorship=authorship, kind=kind, title=title, view=view, status=status, supersedes=cur["ver"] if cur else None,
                          mtime=mtime, origin=origin, cite=cite or {}, meta=meta or {}))
        return True

    def commit(self, batch, note=""):
        """Chain + append the staged puts and a commit entry. Never rewrites anything that is already in the ledger."""
        if not batch: return None
        self.seal()
        seq, prev = self.head(); bid = f"b{seq + 1:07d}"; out = []
        for e in batch:
            seq += 1; e = dict(e, seq=seq, ts=now(), prev=prev, batch=bid); e["h"] = entry_hash(e); prev = e["h"]; out.append(e)
        self._append(out)
        cur = self.current_all(include_withdrawn=True)
        root = sha_bytes("\n".join(f"{r['rid']} {r['ver']} {r['blob']} {r['status']}" for r in sorted(cur, key=lambda r: r["rid"])).encode())
        by = {}
        for r in cur:
            if r["status"] == "ok": by[r["source"]] = by.get(r["source"], 0) + 1
        seq += 1
        c = dict(op="commit", seq=seq, ts=now(), prev=prev, id=f"c{seq:07d}", root=root, n_put=len(out),
                 records_total=sum(by.values()), by_source=by, note=note)
        c["h"] = entry_hash(c); self._append([c])
        log(f"commit {c['id']} +{len(out)} versions; {c['records_total']} live records {by} ({note})", self.root)
        return c

    # -- views --
    def build_view(self, commit_id=None):
        """Materialise views/<commit>/ (current, non-withdrawn records at their view paths, original mtimes) and swap views/current."""
        cm = self.db().execute("select id from commits order by seq desc limit 1").fetchone()
        if not cm: return None
        cid = commit_id or cm[0]; dst = self.views / cid
        if (dst / ".complete").exists(): self._point_current(cid); return dst
        prev = (self.views / "current").resolve() if (self.views / "current").exists() else None
        prev_hash = {}
        if prev and (prev / ".view.json").exists():
            prev_hash = json.loads((prev / ".view.json").read_text()).get("files", {})
        tmp = self.views / f".{cid}.building"
        if tmp.exists(): shutil.rmtree(tmp)
        tmp.mkdir(parents=True); files = {}
        for r in self.current_all():
            if not r["view"]: continue
            rel = r["view"]; out = tmp / rel; out.parent.mkdir(parents=True, exist_ok=True)
            if prev and prev_hash.get(rel) == r["blob"] and (prev / rel).exists():
                os.link(prev / rel, out)                       # unchanged file: hard link to the previous view (same inode)
            else:
                shutil.copyfile(self.blob_path(r["blob"]), out); os.chmod(out, 0o444)
                if r["mtime"]: os.utime(out, (r["mtime"], r["mtime"]))
            files[rel] = r["blob"]
        (tmp / ".view.json").write_text(json.dumps({"commit": cid, "built": now(), "files": files}, sort_keys=True))
        (tmp / ".complete").write_text(cid)
        os.replace(tmp, dst); self._point_current(cid)
        return dst

    def _point_current(self, cid):
        link = self.views / "current"; tmp = self.views / ".current.tmp"
        if tmp.is_symlink() or tmp.is_junction() or tmp.exists(): tmp.unlink()
        if os.name != "nt":
            os.symlink(cid, tmp); os.replace(tmp, link); return
        # Windows: creating a symlink needs SeCreateSymbolicLinkPrivilege (WinError 1314 for a normal account); a directory
        # junction is the unprivileged equivalent (absolute target). MoveFileEx cannot replace an existing directory link, so
        # the old link (never its target) is removed first; readers retry on the brief gap.
        try: os.symlink(cid, tmp, target_is_directory=True)
        except OSError:
            import _winapi; _winapi.CreateJunction(str((self.views / cid).resolve()), str(tmp))
        if link.is_symlink() or link.is_junction(): link.unlink()
        os.replace(tmp, link)

    def prune_views(self, keep=3):
        """Views are disposable caches (the ledger + blobs are the truth): keep the newest few for running readers."""
        vs = sorted([p for p in self.views.iterdir() if p.is_dir() and p.name.startswith("c") and (p / ".complete").exists()])
        cur = (self.views / "current").resolve().name if (self.views / "current").exists() else None
        for p in vs[:-keep]:
            if p.name != cur: shutil.rmtree(p, ignore_errors=True)

# ---------------------------------------------------------------- sync: originals -> store (read-only on the originals)
def _kb_meta(kbroot):
    """{corpus/file: manifest row} so KB documents keep title/url/author/wistia citations."""
    out = {}
    for man in Path(kbroot).glob("*/manifest.jsonl"):
        cid = man.parent.name
        for line in man.read_text(encoding="utf-8", errors="ignore").splitlines():
            try: m = json.loads(line)
            except ValueError: continue
            if m.get("file"): out[f"{cid}/{m['file']}"] = m
    return out

def _course_titles(course_root):
    try: rows = json.loads((Path(course_root) / "media_ids.json").read_text())
    except (OSError, ValueError): return {}
    out = {}
    for r in rows if isinstance(rows, list) else []:
        for k in ("wistia_id", "id", "media_id", "hashed_id"):
            if r.get(k): out[str(r[k])] = r; break
    return out

def sync(store=None, only=None, withdraw_guard=0.9, withdraw_max=20):
    st = (store or Store()).init(); total = 0
    with st.lock():
        for spec in sources():
            if only and spec["name"] not in only: continue
            root = spec["root"]
            if not root.exists(): log(f"sync {spec['name']}: source {root} missing, skipped (nothing withdrawn)", st.root); continue
            batch = []; seen = set()
            kbmeta = _kb_meta(root) if spec["name"] == "kb" else {}
            titles = _course_titles(root) if spec["name"] == "course" else {}
            for p in sorted(root.rglob("*")):
                if not p.is_file() or p.is_symlink(): continue
                rel = p.relative_to(root).as_posix()
                if not _want(spec, rel): continue
                rid = f"{spec['name']}:{rel}"; seen.add(rid); stt = p.stat()
                cur = st.current(rid)
                if cur and cur["status"] == "ok" and cur["mtime"] == stt.st_mtime and st.db().execute(
                        "select bytes from records where seq=?", (cur["seq"],)).fetchone()[0] == stt.st_size: continue
                data = p.read_bytes()
                source, auth, kind, title, extra = tag(spec["name"], rel, data, kbmeta.get(rel))
                cite = {"file": f"{spec['view']}/{rel}", "original": str(p), "locator": "line numbers (file stored byte-for-byte)", **extra}
                if spec["name"] == "course" and rel.startswith("transcripts/"):
                    t = titles.get(Path(rel).stem.split(".")[0]) or {}
                    if t: cite.update({k: t[k] for k in ("product", "title", "section", "module", "url") if t.get(k)}); title = t.get("title") or title
                    cite["wistia_id"] = Path(rel).stem.split(".")[0]
                st.stage(batch, rid, data, source=source, authorship=auth, kind=kind, title=title, view=f"{spec['view']}/{rel}",
                         origin=str(p), mtime=stt.st_mtime, cite=cite)
            # guarded auto-withdraw: only when the source is clearly intact (>=90% still present) and few files vanished
            gone = [r for r in st.current_all() if r["rid"].startswith(spec["name"] + ":") and r["rid"] not in seen]
            have = len(seen)
            if gone and have >= withdraw_guard * (have + len(gone)) and len(gone) <= withdraw_max:
                for r in gone:
                    old = st.history(r["rid"])[-1]
                    st.stage(batch, r["rid"], st.read_blob(old["blob"]), source=old["source"], authorship=old["authorship"], kind=old["kind"],
                             title=old["title"], view=old["view"], origin=old["origin"], mtime=old["mtime"], cite=json.loads(old["cite"]),
                             meta={"reason": "original removed at source; content retained"}, status="withdrawn")
            elif gone:
                log(f"sync {spec['name']}: {len(gone)} records missing at source; NOT withdrawn (guard)", st.root)
            if batch: st.commit(batch, note=f"sync {spec['name']}"); total += len(batch)
        if HAYNES_SRC.exists() and (not only or "haynes" in only):
            total += ingest_haynes(HAYNES_SRC, st, locked=True)
        st.build_view(); st.prune_views()
    return total

# ---------------------------------------------------------------- Haynes paid library ingest
def _safe(s): return re.sub(r"[^A-Za-z0-9._-]+", "_", s or "")[:80].strip("_") or "x"

LIBRARY_CORPUS = "ads_library"   # neutral corpus id / view dir for the Haynes paid library (product slugs are hashed too)
def _lib_slug(slug): return "m" + hashlib.sha1((slug or "x").encode()).hexdigest()[:8]

def _haynes_items(src):
    """Yield dicts {rid, path|text, kind, title, cite} from the crawler dir (manifest.db) or a manifest.jsonl."""
    src = Path(src)
    if src.is_file() and src.suffix == ".jsonl":
        base = src.parent
        for line in src.read_text(encoding="utf-8").splitlines():
            if not line.strip(): continue
            m = json.loads(line); i = str(m["id"])
            k = {"video": "video-transcript", "transcript": "video-transcript", "video-transcript": "video-transcript",
                 "doc": "download-text", "download": "download-text", "download-text": "download-text"}.get(m.get("kind") or "lesson", "lesson")
            yield dict(rid=f"haynes:{ {'video-transcript': 'video', 'download-text': 'doc'}.get(k, 'lesson') }:{i}",
                       path=(base / m["text_file"]) if m.get("text_file") else None, text=m.get("text"), kind=k, title=m.get("lesson") or m.get("title") or i,
                       slug=_safe(m.get("product")), cite={k: m[k] for k in ("product", "module", "lesson", "url", "timestamps", "locator") if m.get(k)})
        return
    db = sqlite3.connect(f"file:{src / 'manifest.db'}?mode=ro", uri=True, timeout=30)
    prods = {r[0]: r[1] for r in db.execute("select slug, title from products")}
    cats = {r[0]: r[1] for r in db.execute("select cat_id, title from cats")}
    tabs = {r[0] for r in db.execute("select name from sqlite_master where type='table'")}
    base = "https://jeremy-haynes.mykajabi.com"
    posts = {}
    for pid, slug, cat, title, url, ord_, status, wist in db.execute(
            "select post_id, slug, cat_id, title, url, ord, page_status, wistia from posts"):
        c = dict(product_slug=slug, product=prods.get(slug) or slug, module_id=cat, module=cats.get(cat) or "", lesson=title, lesson_id=pid,
                 order=ord_, url=base + url if url and url.startswith("/") else url)
        posts[str(pid)] = (c, wist)
        tp = src / "text" / "pages" / f"{pid}.txt"
        if status == "ok" and tp.exists():
            yield dict(rid=f"haynes:lesson:{pid}", path=tp, kind="lesson", title=title, slug=_safe(slug), cite=dict(c, locator="lesson page text, line numbers"))
        rp = src / "raw" / "posts" / f"{pid}.html.gz"
        if rp.exists():
            yield dict(rid=f"haynes:raw:{pid}", path=rp, kind="raw-html", title=title, slug=_safe(slug), cite=dict(c, locator="raw lesson page (gzip HTML)"), noview=True)
        for w in json.loads(wist or "[]"):
            vp = src / "text" / "transcripts" / f"{w}.txt"
            if vp.exists():
                yield dict(rid=f"haynes:video:{w}", path=vp, kind="video-transcript", title=title, slug=_safe(slug),
                           cite=dict(c, wistia_id=w, locator="video transcript (timestamps as in file)"))
    if "docs" in tabs:
        for key, pid, kind, url, status, path in db.execute("select doc_key, post_id, kind, url, status, path from docs"):
            h = hashlib.sha1(key.encode()).hexdigest()[:12]; tp = src / "text" / "docs" / f"{h}.txt"
            c = dict(posts.get(str(pid), ({},))[0], doc_url=url, doc_kind=kind)
            if tp.exists():
                yield dict(rid=f"haynes:doc:{h}", path=tp, kind="download-text", title=f"{c.get('lesson', '')} (download)", slug=_safe(c.get("product_slug")),
                           cite=dict(c, locator="extracted text of the lesson download"))
            if path and (src / path).exists() and (src / path).is_file():
                yield dict(rid=f"haynes:docraw:{h}", path=src / path, kind="download-raw", title=c.get("lesson", ""), slug=_safe(c.get("product_slug")),
                           cite=dict(c, locator="original download file"), noview=True)
    db.close()

LIBRARY_DOC_KINDS = ("lesson", "video-transcript", "download-text", "video-visual")
# visual ingest (operator_ai/visual_knowledge.py): trees it must never write to, and where the pack's image paths point
VISUAL_FORBIDDEN = ("/workspace/course", "/workspace/sops", "/workspace/operator-ai", "/workspace/growthops", "/workspace/haynes",
                    "/workspace/review/ship-fixes")
VISUAL_TREE = "/workspace/haynes/visual/"

def stage_library_manifest(st, batch):
    """Regenerate the ads-library manifest for the read view (kb_sources reads it; live only after kb_build promotes it). Visual-note
    records (kind video-visual, CLAUDE_VISUAL_PROMPT 16 Nov) are listed as doc_type "visual" with their wistia_id; their key-frame
    stills (kind visual-frame, view=None) are blobs only and never manifest documents."""
    pend = {e["rid"]: e for e in batch if str(e.get("rid", "")).startswith("haynes:")}
    rows = []
    recs = {r["rid"]: r for r in st.current_all() if r["rid"].startswith("haynes:")}
    for rid, e in pend.items(): recs[rid] = dict(e, cite=canon(e["cite"]), status=e.get("status", "ok"))
    for rid, r in sorted(recs.items()):
        if not r.get("view") or r["kind"] not in LIBRARY_DOC_KINDS or r.get("status", "ok") != "ok": continue
        cite = json.loads(r["cite"]) if isinstance(r["cite"], str) else r["cite"]
        row = dict(id=rid.split(":", 1)[1].replace(":", "-"), file=r["view"].split("/", 2)[2], status="ok", title=r["title"],
                   doc_type={"video-transcript": "video", "video-visual": "visual"}.get(r["kind"], "lesson"), url=cite.get("url", ""),
                   product=cite.get("product", ""), section=cite.get("module", ""), words=int(r["bytes"] / 6))
        if r["kind"] == "video-visual" and cite.get("wistia_id"): row["wistia_id"] = cite["wistia_id"]
        rows.append(row)
    return st.stage(batch, "haynes:manifest", "".join(json.dumps(r) + "\n" for r in rows).encode(), source="haynes", authorship="generated",
                    kind="control", title=f"{LIBRARY_CORPUS} manifest", view=f"kb/{LIBRARY_CORPUS}/manifest.jsonl", origin="generated")

def ingest_haynes(src, store=None, locked=False):
    st = (store or Store()).init(); batch = []
    ctx = contextlib.nullcontext() if locked else st.lock()
    with ctx:
        for it in _haynes_items(src):
            p = it.get("path")
            data = p.read_bytes() if p else (it.get("text") or "").encode()
            if not data.strip() or (it["kind"] in ("lesson", "video-transcript", "download-text") and len(data.decode("utf-8", "ignore").split()) < 5):
                continue
            cur = st.current(it["rid"])
            name = f"{it['rid'].split(':', 1)[1].replace(':', '_')}.txt"
            view = None if it.get("noview") else f"kb/{LIBRARY_CORPUS}/{_lib_slug(it['slug'])}/{name}"
            if cur and p and cur["mtime"] == p.stat().st_mtime and (cur.get("view") or None) == view: continue   # moved view = new version
            st.stage(batch, it["rid"], data, source="haynes", authorship="jeremy-haynes (paid course library, Junior's member access)",
                     kind=it["kind"], title=it["title"], view=view, origin=str(p or src), mtime=p.stat().st_mtime if p else None,
                     cite=dict(it["cite"], file=view or ""))
        if batch:
            stage_library_manifest(st, batch)
            st.commit(batch, note=f"ingest haynes {src}")
            if not locked: st.build_view()
        n = len(batch)
    log(f"ingest haynes {src}: {n} new versions", st.root)
    return n

# ---------------------------------------------------------------- legacy knowledge_dataset (v001) = first version in the store
def import_legacy(store=None, src=None):
    st = (store or Store()).init(); src = Path(src or LEGACY_SRC); batch = []
    with st.lock():
        for vdir in sorted((src / "versions").glob("v*")):
            man = json.loads((vdir / "MANIFEST.json").read_text()) if (vdir / "MANIFEST.json").exists() else {}
            files = {f.get("path"): f for f in man.get("files", [])} if isinstance(man.get("files"), list) else {}
            for p in sorted(vdir.rglob("*")):
                if not p.is_file(): continue
                rel = p.relative_to(vdir).as_posix(); f = files.get(rel, {}); data = p.read_bytes()
                top = rel.split("/", 1)[0]
                if top == "sops": src_tag, auth = tag("sops", rel.split("/", 1)[1], data)[:2]
                elif top == "haynes": src_tag, auth = "haynes", "knowledge_dataset haynes slot"
                else: src_tag, auth = "mbang", f"knowledge_dataset {top or 'control'}"
                st.stage(batch, f"legacy:{vdir.name}/{rel}", data, source=src_tag, authorship=auth,
                         kind="legacy", title=rel, view=None, origin=str(p), mtime=p.stat().st_mtime,
                         cite={"dataset_version": vdir.name, "file": rel, "v001_sha256_match": (f.get("sha256") == sha_bytes(data)) if f else None})
        for p in sorted((src / "slots").rglob("*")) if (src / "slots").exists() else []:
            if p.is_file():
                st.stage(batch, f"legacy:slots/{p.relative_to(src / 'slots').as_posix()}", p.read_bytes(), source="haynes", authorship="knowledge_dataset slot",
                         kind="legacy", title=p.name, view=None, origin=str(p), mtime=p.stat().st_mtime, cite={"file": str(p)})
        c = st.commit(batch, note="import knowledge_dataset (history: first version)") if batch else None
    return c

# ---------------------------------------------------------------- redundancy: on-box replica + mirror packs
def replicate(store=None, dest=None):
    st = (store or Store()).init(); dest = Path(dest or REPLICA)
    try: dest.mkdir(parents=True, exist_ok=True)
    except PermissionError:
        subprocess.run(["sudo", "-n", "mkdir", "-p", str(dest)], check=False)
        subprocess.run(["sudo", "-n", "chown", "-R", f"{os.getuid()}:{os.getgid()}", str(dest.parent)], check=False)
    rep = Store(dest); (dest / "ledger").mkdir(parents=True, exist_ok=True); (dest / "blobs" / "tmp").mkdir(parents=True, exist_ok=True)
    if not rep.ledger.exists(): rep.ledger.touch(); set_flag([rep.ledger], "+a")
    with st.lock():
        have = sum(1 for _ in rep.read_ledger())
        new = [e for e in st.read_ledger() if e["seq"] > have]
        rep_prev = GENESIS
        if have:
            *_, last = rep.read_ledger(); rep_prev = last["h"]
        if new and new[0]["prev"] != rep_prev: raise RuntimeError("replica ledger diverged from primary; refusing to append")
        added = []
        for e in new:
            if e["op"] == "put":
                q = rep.blob_path(e["blob"])
                if not q.exists():
                    q.parent.mkdir(parents=True, exist_ok=True); tmp = rep.blobs / "tmp" / e["blob"]
                    shutil.copyfile(st.blob_path(e["blob"]), tmp)
                    if sha_file(tmp) != e["blob"]: raise IOError(f"copy of {e['blob']} corrupt")
                    os.chmod(tmp, 0o444); os.replace(tmp, q); added.append(q)
        if new:
            fd = os.open(rep.ledger, os.O_WRONLY | os.O_APPEND)
            try: os.write(fd, "".join(canon(e) + "\n" for e in new).encode()); os.fsync(fd)
            finally: os.close(fd)
        set_flag(added, "+i")
    log(f"replica {dest}: +{len(new)} entries, +{len(added)} blobs", st.root)
    return len(new)

def _mirror_log(st): return st.root / "mirror_log.jsonl"

def mirror_log(st):
    f = _mirror_log(st)
    return [json.loads(l) for l in f.read_text().splitlines() if l.strip()] if f.exists() else []

def _log_pack(st, rec):
    f = _mirror_log(st); new = not f.exists()
    fd = os.open(f, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try: os.write(fd, (canon(rec) + "\n").encode()); os.fsync(fd)
    finally: os.close(fd)
    if new: set_flag([f], "+a")

def _pack_range(name):
    a = name.split(".")[0].split("-"); return int(a[0][1:]), int(a[1]), int(a[2])

def _pack_ledger(p):
    """The ledger.jsonl segment inside a (possibly multi-volume) mirror pack, as parsed entries."""
    vols = _vols(p); tmp = None
    try:
        if len(vols) > 1:
            fd, tmp = tempfile.mkstemp(prefix="ks_pack_", suffix=".tar"); os.close(fd)
            with open(tmp, "wb") as w:
                for q in vols:
                    with open(q, "rb") as f: shutil.copyfileobj(f, w, 1 << 20)
        with tarfile.open(tmp or p) as tf:
            m = tf.extractfile("ledger.jsonl")
            return [json.loads(l) for l in m.read().decode().splitlines() if l.strip()] if m else []
    finally:
        if tmp: os.unlink(tmp)

def _adoptable(st, dest, name, logd):
    """B17: True when an unlogged complete pack continues the pack log exactly (next number, next seq), its content hashes to its
    .sha256 and its ledger segment is the primary's entries for that range. Otherwise a short reason (for an actionable message)."""
    try: n, a, b = _pack_range(name)
    except (ValueError, IndexError): return "its name is not a pack name"
    last = _pack_range(logd[-1]["pack"]) if logd else (0, 0, 0)
    if n != last[0] + 1 or a != last[2] + 1: return f"it does not continue the log (log ends at pack {last[0]}, seq {last[2]})"
    p = Path(dest) / "packs" / name; mk = Path(str(p) + ".sha256")
    try:
        if pack_sha(p) != mk.read_text().split()[0]: return "its content does not match its .sha256 (corrupt or rewritten)"
        seg = _pack_ledger(p)
    except Exception as e: return f"it cannot be read ({type(e).__name__})"
    if not seg or seg[0]["seq"] != a or seg[-1]["seq"] != b: return "its ledger segment does not cover the range in its name"
    prim = {e["seq"]: e["h"] for e in st.read_ledger() if a <= e["seq"] <= b}
    if any(prim.get(e["seq"]) != e["h"] for e in seg): return "its ledger entries differ from the primary ledger"
    return True

def mirror_check(st, dest=None, deep=False, entries_n=None, warnings=None):
    """Append-only check of the mirror against the primary's pack log: every logged pack present with the same sha256, no extra or
    rewritten packs, numbering and ledger ranges contiguous from seq 1, HEAD.json never older than the last HEAD written (logged).
    Returns a list of problems; a HEAD merely lagging the packs (interrupted run) goes to `warnings`."""
    dest = Path(dest or MIRROR); probs = []; logh = mirror_log(st); logd = [r for r in logh if "pack" in r]
    if not logd: return probs
    on_disk = {p.name: p for p in (dest / "packs").glob("p*.tar")}
    exp_n, exp_from = 1, 1
    for r in logd:
        n, a, b = _pack_range(r["pack"])
        if n != exp_n or a != exp_from: probs.append(f"mirror log not contiguous at {r['pack']}"); break
        exp_n, exp_from = n + 1, b + 1
    for r in logd:
        p = on_disk.get(r["pack"]); mk = dest / "packs" / (r["pack"] + ".sha256")
        if p is None: probs.append(f"mirror pack {r['pack']} DELETED (logged {r['at']})"); continue
        if not mk.exists() or mk.read_text().split()[0] != r["sha256"]: probs.append(f"mirror pack {r['pack']} checksum file missing/rewritten")
        elif pack_size(p) != r["size"] or (deep and pack_sha(p) != r["sha256"]): probs.append(f"mirror pack {r['pack']} REWRITTEN (sha256/size differs from log)")
    logged = {r["pack"] for r in logd}
    extra = sorted(n for n in on_disk if n not in logged and (dest / "packs" / (n + ".sha256")).exists())
    # B17: a complete pack written by a mirror run that stopped before logging it (the earlier p000028-... failure) is not corruption.
    # It is adoptable when it continues the log exactly, its .sha256 matches and its ledger segment equals the primary's entries.
    while extra and _adoptable(st, dest, extra[0], logd) is True:
        a = extra.pop(0)
        if warnings is not None:
            warnings.append(f"mirror pack {a} is complete but missing from the primary pack log (an interrupted mirror run); it matches the "
                            "primary ledger, and the next `python -m operator_ai.knowledge_store mirror` adopts it")
        logd = logd + [{"pack": a, **dict(zip(("n", "from", "to"), _pack_range(a)))}]
        break   # adopt at most the one pack that continues the log; any further extras are problems below
    for n in extra:
        why = _adoptable(st, dest, n, logd)
        probs.append(f"mirror pack {n} is on the mirror but not in the primary's pack log (mirror_log.jsonl): {why}. Fix: if the primary "
                     f"ledger is right, move the pack and its .sha256/.index aside (rename to {n}.orphan-<date>) and re-run "
                     "`python -m operator_ai.knowledge_store mirror`; never delete it before the restore drill passes")
    hdf = dest / "HEAD.json"; heads = [r for r in logh if "head" in r]
    if hdf.exists():
        hd = json.loads(hdf.read_text())
        if heads and (hd["seq"] < heads[-1]["head"] or hd["packs"] < heads[-1]["packs"]):
            probs.append(f"mirror HEAD.json regressed (seq {hd['seq']} / {hd['packs']} packs < last written {heads[-1]['head']} / {heads[-1]['packs']})")
        elif hd["packs"] < len(logd) and warnings is not None:   # packs shipped, HEAD not yet rewritten: an interrupted run, finished next time
            warnings.append(f"mirror HEAD.json behind the pack log ({hd['packs']} < {len(logd)} packs): interrupted mirror run, next run completes it")
    else: probs.append("mirror HEAD.json missing")
    return probs

def _alert(st, problems, where):
    """Push a problem into integrity.json now (the command centre's red alert) without waiting for the daily verify."""
    f = st.root / "integrity.json"
    try: r = json.loads(f.read_text())
    except Exception: r = {"problems": [], "warnings": []}
    r.update(ok=False, checked=now(), problems=[f"{where}: {x}" for x in problems] + [x for x in r.get("problems", []) if not x.startswith(where)])
    f.write_text(json.dumps(r, indent=1))
    with open(st.root / "integrity.log", "a") as fh: fh.write(canon({"checked": r["checked"], "ok": False, "problems": r["problems"]}) + "\n")

def mirror(store=None, dest=None):
    """Incremental versioned packs on the persistent agent store: packs/pNNNNNN-<from>-<to>.tar (new blobs + ledger segment),
    then <pack>.sha256 (written last = pack complete), then HEAD.json. Existing packs are never rewritten."""
    st = (store or Store()).init(); dest = Path(dest or MIRROR); (dest / "packs").mkdir(parents=True, exist_ok=True)
    with st.lock():
        logged0 = {r["pack"] for r in mirror_log(st) if "pack" in r}
        for p in sorted((dest / "packs").glob("p*.tar")):   # an INCOMPLETE leftover (no .sha256, never logged): kept aside, never overwritten
            if not Path(str(p) + ".sha256").exists() and p.name not in logged0:
                ts = int(time.time())
                for q in _vols(p): q.rename(q.with_name(f"{q.name}.partial-{ts}"))
        packs = sorted(p for p in (dest / "packs").glob("p*.tar") if Path(str(p) + ".sha256").exists())
        if not mirror_log(st):   # first run with the pack log: adopt the existing complete packs (deep-checked) once
            for p in packs:
                d = pack_sha(p)
                if d != Path(str(p) + ".sha256").read_text().split()[0]:
                    _alert(st, [f"mirror pack {p.name} corrupt (sha256 differs from its .sha256)"], "mirror"); raise IOError(f"mirror pack {p.name} corrupt; not adopting")
                n_, a_, b_ = _pack_range(p.name)
                _log_pack(st, {"pack": p.name, "sha256": d, "size": pack_size(p), "from": a_, "to": b_, "at": now(), "adopted": True})
            if (dest / "HEAD.json").exists():
                hd0 = json.loads((dest / "HEAD.json").read_text()); _log_pack(st, {"head": hd0["seq"], "packs": hd0["packs"], "at": now(), "adopted": True})
        lg = [r for r in mirror_log(st) if "pack" in r]
        for p in packs:   # B17: a complete pack an interrupted run wrote but never logged is adopted once, after the full check
            if p.name in {r["pack"] for r in lg}: continue
            if _adoptable(st, dest, p.name, lg) is not True: break
            n_, a_, b_ = _pack_range(p.name)
            rec = {"pack": p.name, "sha256": pack_sha(p), "size": pack_size(p), "from": a_, "to": b_, "at": now(), "recovered": "interrupted run"}
            _log_pack(st, rec); lg.append(rec); log(f"mirror: adopted interrupted pack {p.name}", st.root)
        probs = mirror_check(st, dest, warnings=[])
        if probs:   # never paper over a deleted/rewritten pack by writing new ones on top: alert and stop
            _alert(st, probs, "mirror"); raise RuntimeError("mirror append-only check failed: " + "; ".join(probs)[:400])
        last = int(packs[-1].name.split("-")[2].split(".")[0]) if packs else 0
        entries = [e for e in st.read_ledger() if e["seq"] > last]
        mirrored = set()
        for p in packs:   # blobs already shipped (names only; contents are verified by the restore drill)
            idx = Path(str(p) + ".index")
            if idx.exists(): mirrored.update(idx.read_text().split())
        n = len(packs); made = 0; i = 0
        while i < len(entries):
            seg = []; blobs = []; size = 0
            while i < len(entries):
                e = entries[i]; seg.append(e); i += 1
                if e["op"] == "put" and e["blob"] not in mirrored:
                    mirrored.add(e["blob"]); blobs.append(e["blob"]); size += e["bytes"]
                if size >= PACK_MAX: break          # packs split at any entry: the chain continues across packs
            n += 1; name = f"p{n:06d}-{seg[0]['seq']:09d}-{seg[-1]['seq']:09d}.tar"
            local = st.root / "tmp_pack.tar"
            with tarfile.open(local, "w") as tf:
                led = "".join(canon(e) + "\n" for e in seg).encode()
                ti = tarfile.TarInfo("ledger.jsonl"); ti.size = len(led); ti.mtime = int(time.time()); tf.addfile(ti, io.BytesIO(led))
                for h in blobs: tf.add(st.blob_path(h), arcname=f"blobs/{h[:2]}/{h}")
            digest = sha_file(local); target = dest / "packs" / name
            vnames = [name] + [f"{name}.v{k:03d}" for k in range(2, -(-local.stat().st_size // VOL_MAX) + 1)]
            if any((dest / "packs" / v).exists() for v in vnames):
                raise RuntimeError(f"mirror pack {name} already exists; refusing to overwrite")
            with open(local, "rb") as src_:
                for k, v in enumerate(vnames):
                    chunk = src_.read(VOL_MAX) if len(vnames) > 1 else None
                    for attempt in range(4):
                        try:
                            vt = dest / "packs" / v
                            if vt.exists():   # a refused write can leave an empty/partial file: keep it aside, never overwrite
                                vt.rename(vt.with_name(f"{v}.partial-{int(time.time())}"))
                            with open(vt, "xb") as out_:
                                if chunk is None: shutil.copyfileobj(src_, out_, 1 << 20)
                                else: out_.write(chunk)
                                out_.flush()
                            break
                        except OSError as ex:   # the agent-store mount can refuse a burst: back off and retry
                            if isinstance(ex, FileExistsError) or attempt == 3: raise
                            if chunk is None: src_.seek(0)
                            time.sleep(5 * (attempt + 1))
            if pack_sha(target) != digest: raise IOError(f"mirror copy of {name} corrupt")
            for suffix, body in ((".index", "\n".join(blobs)), (".sha256", f"{digest}  {name}\n")):   # .sha256 last = pack complete
                q = dest / "packs" / (name + suffix)
                if q.exists() and q.read_text() != body: raise RuntimeError(f"mirror {q.name} exists with different content; refusing to overwrite")
                if not q.exists():
                    with open(q, "x") as fh: fh.write(body)
            _log_pack(st, {"pack": name, "sha256": digest, "size": pack_size(target), "volumes": len(vnames), "from": seg[0]["seq"], "to": seg[-1]["seq"], "at": now(), "blobs": len(blobs)})
            local.unlink(); made += 1
        seq, h = st.head()
        (dest / "HEAD.json").write_text(json.dumps({"format": FORMAT, "seq": seq, "h": h, "packs": n, "updated": now(),
                                                    "restore": "python3 -m operator_ai.knowledge_store restore-drill --mirror <this dir>"}, indent=1))
        _log_pack(st, {"head": seq, "packs": n, "at": now()})
        rd = dest / "README.md"
        if not rd.exists():
            rd.write_text("MBang AI knowledge data center: mirror packs. Each packs/pNNNNNN-<fromseq>-<toseq>.tar holds a ledger segment\n"
                          "(hash-chained JSON lines) and the content blobs first referenced in it. A pack is complete only when its\n"
                          ".sha256 exists. Rebuild: python3 -m operator_ai.knowledge_store restore-drill --mirror <dir> --keep <out>.\n")
    log(f"mirror {dest}: +{made} packs (head seq {seq})", st.root)
    return made

# ---------------------------------------------------------------- verification
def verify_chain(entries):
    prev = GENESIS; n = 0
    for n, e in enumerate(entries, 1):
        if e["seq"] != n: return False, f"seq gap at {n} (got {e['seq']})", n
        if e["prev"] != prev: return False, f"broken chain at seq {n}", n
        if entry_hash(e) != e["h"]: return False, f"entry {n} hash mismatch (tampered)", n
        prev = e["h"]
    return True, "ok", n

def verify(store=None, deep=True, write=True):
    st = (store or Store()).init(); problems = []; warn = []; t0 = time.time()
    entries = list(st.read_ledger())
    ok, msg, n = verify_chain(entries)
    if not ok: problems.append(f"ledger: {msg}")
    blobs = {e["blob"]: e["bytes"] for e in entries if e["op"] == "put"}
    missing = [h for h in blobs if not st.blob_path(h).exists()]
    if missing: problems.append(f"{len(missing)} blobs missing (e.g. {missing[0][:12]})")
    bad = []
    if deep:
        for h in blobs:
            p = st.blob_path(h)
            if p.exists() and sha_file(p) != h: bad.append(h)
    if bad: problems.append(f"{len(bad)} blobs corrupt (e.g. {bad[0][:12]})")
    flag = get_flags(st.ledger); imm = sum(1 for h in list(blobs)[:200] if (get_flags(st.blob_path(h)) or 0) & 0x10)
    if flag is None or not flag & 0x20: warn.append("ledger is not append-only flagged (+a)")
    if blobs and imm < min(200, len(blobs)): warn.append(f"only {imm}/{min(200, len(blobs))} sampled blobs carry the immutable flag")
    try:
        c = st.db(); ix = c.execute("select count(*) from entries").fetchone()[0]
        if ix != len(entries): problems.append(f"sqlite index has {ix} entries, ledger {len(entries)} (run reindex)")
    except sqlite3.Error as e: problems.append(f"sqlite index unreadable: {e} (run reindex)")
    # read view == current records
    vdir = st.views / "current"; vbad = 0; vcount = 0
    if vdir.exists() and (vdir / ".view.json").exists():
        files = json.loads((vdir / ".view.json").read_text())["files"]
        cur = {r["view"]: r["blob"] for r in st.current_all() if r["view"]}
        if files != cur: warn.append("read view is older than the ledger head (rebuild with sync)")
        for rel, h in files.items():
            vcount += 1; p = vdir / rel
            if not p.exists() or (deep and sha_file(p) != h): vbad += 1
        if vbad: problems.append(f"{vbad} read-view files missing/changed")
    else: problems.append("no read view (views/current)")
    # replica
    rep = {"path": str(REPLICA)}
    if (REPLICA / "ledger" / "ledger.jsonl").exists() and Path(st.root) == ROOT:
        rl = list(Store(REPLICA).read_ledger()); rok, rmsg, rn = verify_chain(rl)
        rep.update(entries=rn, chain=rmsg)
        if not rok: problems.append(f"replica: {rmsg}")
        elif rl and entries and rl[-1]["h"] != entries[rn - 1]["h"]: problems.append("replica diverged from primary")
        rmiss = [h for h in {e["blob"] for e in rl if e["op"] == "put"} if not Store(REPLICA).blob_path(h).exists()]
        if rmiss: problems.append(f"replica: {len(rmiss)} blobs missing")
        if rn < n: warn.append(f"replica behind by {n - rn} entries")
    elif Path(st.root) == ROOT: warn.append("no replica yet")
    # mirror
    mir = {"path": str(MIRROR)}
    if (MIRROR / "HEAD.json").exists() and Path(st.root) == ROOT:
        hd = json.loads((MIRROR / "HEAD.json").read_text()); mir.update(seq=hd["seq"], packs=hd["packs"], updated=hd["updated"])
        byseq = {e["seq"]: e["h"] for e in entries}
        if byseq.get(hd["seq"]) != hd["h"]: problems.append("mirror head does not match the primary ledger")
        packs = sorted((MIRROR / "packs").glob("p*.tar"))
        for p in packs:
            mk = Path(str(p) + ".sha256")
            if not mk.exists(): warn.append(f"mirror pack {p.name} incomplete (no .sha256)"); continue
            if deep and pack_sha(p) != mk.read_text().split()[0]: problems.append(f"mirror pack {p.name} corrupt")
        if len([p for p in packs if Path(str(p) + ".sha256").exists()]) != hd["packs"]: problems.append("mirror pack count != HEAD.json")
        if hd["seq"] < n: warn.append(f"mirror behind by {n - hd['seq']} entries")
        mp = mirror_check(st, MIRROR, deep=deep, warnings=warn); problems += mp; mir["append_only"] = "ok" if not mp else "VIOLATED"
        if not mirror_log(st): warn.append("mirror pack log not started yet (next mirror run adopts the existing packs)")
    elif Path(st.root) == ROOT:
        # P9 addendum O3: a host with no off-box mirror configured (Render: OPERATOR_KNOWLEDGE_MIRROR unset, the dev-box default path
        # absent) is not a corrupt store. Integrity then covers the primary (ledger chain, blobs, index, read view); the missing mirror
        # is a warning. A host that DOES configure a mirror and lacks its HEAD.json still fails.
        if mirror_expected(): problems.append("no mirror HEAD.json")
        else: warn.append("no off-box mirror configured on this host (OPERATOR_KNOWLEDGE_MIRROR unset): integrity covers the primary store only")
    stats_ = stats(st)
    res = {"ok": not problems, "checked": now(), "seconds": round(time.time() - t0, 1), "deep": deep, "entries": n, "blobs": len(blobs),
           "blob_bytes": sum(blobs.values()), "view_files": vcount, "problems": problems, "warnings": warn, "replica": rep, "mirror": mir,
           "records_by_source": stats_["by_source"], "head": entries[-1]["h"] if entries else GENESIS}
    if write:
        (st.root / "integrity.json").write_text(json.dumps(res, indent=1))
        with open(st.root / "integrity.log", "a") as f: f.write(canon({k: res[k] for k in ("checked", "ok", "entries", "blobs", "problems", "warnings")}) + "\n")
    return res

def restore_drill(mirror_dir=None, keep=None, store=None, write=True):
    """Rebuild the whole store from the mirror packs ALONE (no access to the primary's blobs/ledger), then compare."""
    mirror_dir = Path(mirror_dir or MIRROR); st = store or Store(); t0 = time.time()
    tmp_dir = os.environ.get("OPERATOR_KS_TMP") or ("/workspace/tmp" if os.path.isdir("/workspace/tmp") else tempfile.gettempdir())   # box default, else the system temp dir
    out = Path(keep) if keep else Path(tempfile.mkdtemp(prefix="ks_restore_", dir=tmp_dir))
    rs = Store(out); (out / "ledger").mkdir(parents=True, exist_ok=True); (out / "blobs").mkdir(parents=True, exist_ok=True)
    problems = []; nblob = 0
    if not [p for p in (mirror_dir / "packs").glob("p*.tar") if Path(str(p) + ".sha256").exists()]:   # B17: nothing restored is a failure, never a pass
        problems.append(f"no complete mirror packs under {mirror_dir}/packs: nothing to restore from (set OPERATOR_KNOWLEDGE_MIRROR, or run the seed drill)")
    with open(rs.ledger, "wb") as led:
        for p in sorted((mirror_dir / "packs").glob("p*.tar")):
            mk = Path(str(p) + ".sha256")
            if not mk.exists(): continue
            if pack_sha(p) != mk.read_text().split()[0]: problems.append(f"{p.name}: pack hash mismatch"); continue
            vols = _vols(p)
            if len(vols) > 1:   # reassemble a multi-volume pack
                whole = out / "tmp_pack.tar"
                with open(whole, "wb") as w:
                    for q in vols:
                        with open(q, "rb") as f: shutil.copyfileobj(f, w, 1 << 20)
            else: whole = p
            with tarfile.open(whole) as tf:
                for m in tf.getmembers():
                    data = tf.extractfile(m).read()
                    if m.name == "ledger.jsonl": led.write(data)
                    elif m.name.startswith("blobs/"):
                        h = m.name.rsplit("/", 1)[1]
                        if sha_bytes(data) != h: problems.append(f"{m.name}: blob hash mismatch"); continue
                        q = rs.blob_path(h); q.parent.mkdir(parents=True, exist_ok=True); q.write_bytes(data); nblob += 1
    os.environ.setdefault("OPERATOR_KS_NO_FLAGS", "1")
    entries = list(rs.read_ledger()); ok, msg, n = verify_chain(entries)
    if not ok: problems.append(f"restored ledger: {msg}")
    miss = [e["blob"] for e in entries if e["op"] == "put" and not rs.blob_path(e["blob"]).exists()]
    if miss: problems.append(f"{len(miss)} blobs referenced but not in the mirror")
    rs.reindex(); view = rs.build_view() if not problems else None
    # compare with the primary at the restored head
    prim = {e["seq"]: e for e in st.read_ledger()}
    cmp_ = {}
    if entries:
        last_commit = next((e for e in reversed(entries) if e["op"] == "commit"), None)
        if prim.get(n, {}).get("h") != entries[-1]["h"]: problems.append("restored head != primary ledger at the same seq")
        pc = st.db().execute("select root, records_total from commits where id=?", (last_commit["id"],)).fetchone() if last_commit else None
        rc = rs.db().execute("select root, records_total from commits where id=?", (last_commit["id"],)).fetchone() if last_commit else None
        cmp_ = {"commit": last_commit and last_commit["id"], "root_match": pc == rc, "records": rc and rc[1]}
        if pc != rc: problems.append("commit root hash differs from the primary")
        if view:
            pv = st.views / last_commit["id"] / ".view.json"
            rv = json.loads((view / ".view.json").read_text())["files"]
            cmp_["view_files"] = len(rv)
            if pv.exists():
                same = json.loads(pv.read_text())["files"] == rv; cmp_["view_match"] = same
                if not same: problems.append("rebuilt view differs from the primary view")
            bad = sum(1 for rel, h in rv.items() if sha_file(view / rel) != h)
            if bad: problems.append(f"{bad} rebuilt view files do not hash to their blobs")
    res = {"ok": not problems, "ran": now(), "seconds": round(time.time() - t0, 1), "mirror": str(mirror_dir), "source": "mirror", "entries": n,
           "blobs_restored": nblob, "compare": cmp_, "problems": problems, "restored_to": str(out) if keep else "(temp dir, removed)"}
    if not keep: shutil.rmtree(out, ignore_errors=True)
    if write:
        (st.root / "restore_drill.json").write_text(json.dumps(res, indent=1))
    return res

def _rm_scratch(p):
    """Remove a drill's scratch store. View files are written read-only, which Windows refuses to unlink: make them writable first."""
    import stat
    def again(fn, path, _exc):
        try: os.chmod(path, stat.S_IWRITE | stat.S_IREAD); fn(path)
        except OSError: pass
    shutil.rmtree(p, onexc=again) if sys.version_info >= (3, 12) else shutil.rmtree(p, onerror=again)

def restore_drill_from_store(source_root, keep=None, store=None, write=True, tmp_dir=None):
    """B17: a drill on a host with no off-box mirror (Render). Rebuild a fresh store in an ISOLATED temp dir from a separate copy of the
    store (the image seed, OPERATOR_KS_SEED, default /opt/knowledge_store): ledger copied, every referenced blob copied and re-hashed,
    chain verified, index rebuilt, read view built, then the restored head/commit/view compared with the primary. It is a data
    rebuild only: no app process, no queue, no outgoing action (no effect replay). The primary store is only read."""
    src = Store(Path(source_root)); st = store or Store(); t0 = time.time(); problems = []
    tmp_dir = tmp_dir or os.environ.get("OPERATOR_KS_TMP") or tempfile.gettempdir()
    out = Path(keep) if keep else Path(tempfile.mkdtemp(prefix="ks_restore_", dir=tmp_dir))
    rs = Store(out); (out / "ledger").mkdir(parents=True, exist_ok=True); (out / "blobs").mkdir(parents=True, exist_ok=True)
    nblob = 0; n = 0; cmp_ = {}
    try:
        if not src.ledger.exists(): problems.append(f"no ledger in the drill source {source_root}")
        else:
            shutil.copyfile(src.ledger, rs.ledger)
            entries = list(rs.read_ledger()); ok, msg, n = verify_chain(entries)
            if not ok: problems.append(f"restored ledger: {msg}")
            for h in sorted({e["blob"] for e in entries if e["op"] == "put"}):
                sp = src.blob_path(h)
                if not sp.exists(): problems.append(f"blob {h[:12]} missing from the drill source"); continue
                q = rs.blob_path(h); q.parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(sp, q)
                if sha_file(q) != h: problems.append(f"blob {h[:12]} does not hash to its address"); continue
                nblob += 1
            os.environ.setdefault("OPERATOR_KS_NO_FLAGS", "1")
            rs.reindex(); view = rs.build_view() if not problems else None
            prim = {e["seq"]: e["h"] for e in st.read_ledger()}
            if entries:
                if prim.get(n) != entries[-1]["h"]: problems.append("restored head is not in the primary ledger (the primary diverged from the drill source)")
                last_commit = next((e for e in reversed(entries) if e["op"] == "commit"), None)
                if last_commit:
                    pc = st.db().execute("select root, records_total from commits where id=?", (last_commit["id"],)).fetchone()
                    rc = rs.db().execute("select root, records_total from commits where id=?", (last_commit["id"],)).fetchone()
                    cmp_ = {"commit": last_commit["id"], "root_match": pc == rc, "records": rc and rc[1]}
                    if pc != rc: problems.append("commit root hash differs from the primary")
                    if view:
                        rv = json.loads((Path(view) / ".view.json").read_text())["files"]; cmp_["view_files"] = len(rv)
                        bad = sum(1 for rel, h in rv.items() if sha_file(Path(view) / rel) != h)
                        if bad: problems.append(f"{bad} rebuilt view files do not hash to their blobs")
            else: problems.append("the drill source ledger is empty: nothing was restored")
    except Exception as e:
        problems.append(f"drill stopped: {type(e).__name__}: {str(e)[:160]}")
    res = {"ok": not problems, "ran": now(), "seconds": round(time.time() - t0, 1), "source": "store copy", "source_root": str(source_root),
           "entries": n, "blobs_restored": nblob, "compare": cmp_, "problems": problems, "effects_replayed": False,
           "restored_to": str(out) if keep else "(temp dir, removed)"}
    if rs._db is not None: rs._db.close(); rs._db = None
    if not keep: _rm_scratch(out)
    if write: (st.root / "restore_drill.json").write_text(json.dumps(res, indent=1))
    return res

def drill_auto(store=None, write=True):
    """B17: the weekly drill the in-app upkeep runs. Mirror reachable -> rebuild from the mirror packs alone. Otherwise the image seed
    (OPERATOR_KS_SEED, default /opt/knowledge_store) when it is a different directory from the primary. Neither -> an honest failure."""
    st = store or Store()
    if (MIRROR / "HEAD.json").exists(): return restore_drill(MIRROR, None, st, write=write)
    seed = Path(os.environ.get("OPERATOR_KS_SEED") or "/opt/knowledge_store")
    if seed.is_dir() and (seed / "ledger" / "ledger.jsonl").exists() and seed.resolve() != Path(st.root).resolve():
        return restore_drill_from_store(seed, None, st, write=write)
    res = {"ok": False, "ran": now(), "source": None, "problems": ["no drill source on this host: no mirror (OPERATOR_KNOWLEDGE_MIRROR) and no separate "
           "seed copy (OPERATOR_KS_SEED). Set one of them; the drill never restores from the primary onto itself"]}
    if write: (st.root / "restore_drill.json").write_text(json.dumps(res, indent=1))
    return res

# ---------------------------------------------------------------- reporting
_CUR = "join (select rid, max(ver) v from records group by rid) m on r.rid=m.rid and r.ver=m.v"
def stats(store=None):
    st = (store or Store()).init(); c = st.db(); by = {}
    for src, n, b in c.execute("""select r.source, count(*), sum(r.bytes) from records r join (select rid, max(ver) v from records group by rid) m
                                  on r.rid=m.rid and r.ver=m.v where r.status='ok' group by r.source"""):
        by[src] = {"records": n, "bytes": b}
    for src, nb, bb in c.execute("select source, count(distinct blob), 0 from records group by source"):
        by.setdefault(src, {"records": 0, "bytes": 0})["blobs"] = nb
    layers = {}
    for layer, src, n, b in c.execute(f"""select substr(r.rid, 1, instr(r.rid, ':') - 1), r.source, count(*), sum(r.bytes) from records r
                                  {_CUR} where r.status='ok' group by 1, 2"""):
        layers.setdefault(layer, {})[src] = {"records": n, "bytes": b}
    seq, h = st.head()
    tot_blobs = c.execute("select count(distinct blob), coalesce(sum(bytes),0) from (select blob, max(bytes) bytes from records group by blob)").fetchone()
    return {"root": str(st.root), "head_seq": seq, "head": h, "versions": c.execute("select count(*) from records").fetchone()[0],
            "records_live": c.execute("""select count(*) from records r join (select rid, max(ver) v from records group by rid) m
                                         on r.rid=m.rid and r.ver=m.v where r.status='ok'""").fetchone()[0],
            "commits": c.execute("select count(*) from commits").fetchone()[0], "blobs": tot_blobs[0], "blob_bytes": tot_blobs[1], "by_source": by, "by_layer": layers,
            "withdrawn": c.execute(f"select count(*) from records r {_CUR} where r.status!='ok'").fetchone()[0],
            "haynes_lessons": c.execute("select count(distinct rid) from records where rid like 'haynes:lesson:%'").fetchone()[0],
            "haynes_videos": c.execute("select count(distinct rid) from records where rid like 'haynes:video:%'").fetchone()[0],
            "haynes_docs": c.execute("select count(distinct rid) from records where rid like 'haynes:doc:%'").fetchone()[0],
            "haynes_raw_pages": c.execute("select count(distinct rid) from records where rid like 'haynes:raw:%'").fetchone()[0]}

def view_root(): return ROOT / "views" / "current"

def display_path(p, *, outside_view=None):
    """Citation path for a read-view file: 'course/transcripts/x.txt' rather than the store's internal location."""
    s = str(p).replace(os.sep, "/") if os.sep != "/" else str(p); marker = "/views/current/"   # Windows: '\' separators
    if marker in s: return s.split(marker, 1)[1]
    m = re.search(r"/views/c\d+/(.*)$", s)
    if m:
        return m.group(1)
    # Resolve the caller's display label before the legacy workspace prefix is stripped.
    if outside_view is not None and Path(s).is_absolute():
        return outside_view
    return s.replace("/workspace/", "")

def audit_authorship(view_dir=None, index_path=None):
    """Read-only audit: re-derive the authorship tag of every SOP in the hydrated view and compare it with what the index stores.
    -> [{rid, file, stored_source, stored_authorship, derived_source, derived_authorship, evidence, drift, authorship_drift}].
    drift = the stored `source` class differs from the one the evidence rules derive now. Writes nothing."""
    view_dir = Path(view_dir) if view_dir else view_root() / "sops"
    index_path = Path(index_path) if index_path else ROOT / "index.sqlite"
    stored = {}
    if index_path.exists():
        c = sqlite3.connect(f"file:{index_path.as_posix()}?mode=ro", uri=True)
        try:
            for rid, src, auth in c.execute("select rid, source, authorship from records where rid like 'sops:%' and seq in "
                                            "(select max(seq) from records where rid like 'sops:%' group by rid)"):
                stored[rid] = (src, auth)
        finally: c.close()
    rows = []
    for p in sorted(view_dir.iterdir()) if view_dir.is_dir() else []:
        if not p.is_file() or p.suffix.lower() not in TEXT_EXT: continue
        rid = f"sops:{p.name}"; src, auth, kind, title, extra = tag("sops", p.name, p.read_bytes())
        s_src, s_auth = stored.get(rid, (None, None))
        rows.append({"rid": rid, "file": p.name, "stored_source": s_src, "stored_authorship": s_auth, "derived_source": src,
                     "derived_authorship": auth, "evidence": extra, "drift": s_src is not None and s_src != src,
                     "authorship_drift": s_auth is not None and s_auth != auth})
    return rows

def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m operator_ai.knowledge_store")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sync"); s.add_argument("--only", nargs="*")
    s = sub.add_parser("ingest"); s.add_argument("--source", required=True, choices=["haynes", "haynes-visual"]); s.add_argument("path")
    s.add_argument("--frames-root", help="haynes-visual: where /workspace/haynes/visual/ lives on this machine")
    s.add_argument("--ingest-checkout", action="store_true", help="haynes-visual: allow the primary store (dedicated ingest checkout only)")
    s.add_argument("--dry-run", action="store_true", help="haynes-visual: report only, write nothing")
    sub.add_parser("import-legacy"); sub.add_parser("replicate"); sub.add_parser("mirror"); sub.add_parser("stats"); sub.add_parser("reindex")
    s = sub.add_parser("seal"); s.add_argument("--all", action="store_true")
    s = sub.add_parser("verify"); s.add_argument("--quick", action="store_true")
    s = sub.add_parser("restore-drill"); s.add_argument("--mirror"); s.add_argument("--keep"); s.add_argument("--from-store", help="B17: rebuild from this store copy (seed) instead of mirror packs")
    s.add_argument("--auto", action="store_true", help="B17: mirror if reachable, else the image seed (what the in-app upkeep runs weekly)")
    s = sub.add_parser("history"); s.add_argument("rid")
    s = sub.add_parser("get"); s.add_argument("rid"); s.add_argument("--ver")
    s = sub.add_parser("daily", help="sync + replicate + mirror + verify (cron)")
    s = sub.add_parser("audit-authorship", help="read-only: re-derive SOP authorship tags from the view and report drift vs the index")
    s.add_argument("--view"); s.add_argument("--index")
    a = ap.parse_args(argv)
    if a.cmd == "audit-authorship":   # before Store().init(): this command must not write anything to the store
        rows = audit_authorship(a.view, a.index); print(json.dumps({"rows": rows, "drift": [r["file"] for r in rows if r["drift"]]}, indent=1)); return 0
    if a.cmd == "ingest" and a.source == "haynes-visual":   # before Store().init(): the guard decides whether this store may be written
        from . import visual_knowledge
        r = visual_knowledge.ingest_haynes_visual(a.path, Store(), frames_root=a.frames_root, allow_primary=a.ingest_checkout, dry_run=a.dry_run)
        print(json.dumps(r, indent=1)); return 0 if r.get("ok") else 2
    st = Store().init()
    if a.cmd == "sync": print(json.dumps({"new_versions": sync(st, a.only)}))
    elif a.cmd == "ingest":
        n = ingest_haynes(a.path, st); print(json.dumps({"new_versions": n, **{k: v for k, v in stats(st).items() if k.startswith("haynes")}}))
    elif a.cmd == "import-legacy": c = import_legacy(st); st.build_view(); print(json.dumps(c and {k: c[k] for k in ("id", "n_put")}))
    elif a.cmd == "replicate": print(replicate(st))
    elif a.cmd == "mirror": print(mirror(st))
    elif a.cmd == "stats": print(json.dumps(stats(st), indent=1))
    elif a.cmd == "reindex": st.reindex(); print("ok")
    elif a.cmd == "seal": print(st.seal(all_blobs=a.all) if a.all else set_flag(list(st.blobs.glob("??/*")), "+i"))
    elif a.cmd == "verify":
        r = verify(st, deep=not a.quick); print(json.dumps(r, indent=1)); return 0 if r["ok"] else 2
    elif a.cmd == "restore-drill":
        r = (drill_auto(st) if a.auto else restore_drill_from_store(a.from_store, a.keep, st) if a.from_store else restore_drill(a.mirror, a.keep, st))
        print(json.dumps(r, indent=1)); return 0 if r["ok"] else 2
    elif a.cmd == "history":
        for r in st.history(a.rid): print(json.dumps({k: r[k] for k in ("ver", "blob", "bytes", "status", "seq", "batch", "view")}))
    elif a.cmd == "get":
        r, b = st.get(a.rid, a.ver); sys.stdout.buffer.write(b)
    elif a.cmd == "daily":
        errs = []
        for name, fn in (("sync", sync), ("replicate", replicate), ("mirror", mirror)):
            try: fn(st)
            except Exception as e: errs.append(f"{name} failed: {type(e).__name__}: {e}"[:300])
        r = verify(st)
        if errs:   # a failed step is an integrity alert too (command centre reads integrity.json)
            r["ok"] = False; r["problems"] = errs + r["problems"]; (st.root / "integrity.json").write_text(json.dumps(r, indent=1))
        print(json.dumps({k: r[k] for k in ("ok", "problems", "warnings")})); return 0 if r["ok"] else 2
    return 0

if __name__ == "__main__":
    sys.exit(main())
