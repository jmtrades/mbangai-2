"""g21 (GA-42) and U-07: erase a person's data for real, write a receipt, and keep only a salted hash so they are never contacted again.

Two entry points:
  erase_contact(user, email=, phone=)   a workspace owner/admin erases ONE contact everywhere in their workspace: leads, queue, flows,
                                        lifecycle, uploads (rows and files), lead-magnet captures, CRM mirror rows, memory files and the
                                        workspace's own wipe snapshots. Kept tables (team logins, settings, audit, billing, credits) are
                                        redacted in place ("[erased]") instead of deleted, so the books and the audit trail still add up.
  complete_delete(user, code)           the platform owner completes a member's account-deletion request once its 7-day cancel window is
                                        over: the workspace folder (database, files, snapshots, any earlier moved copy) is deleted, its
                                        registry rows go, the member's addresses are erased from the platform database except billing and
                                        credit rows, and the request turns 'deleted' with a receipt reference.

Both store only sha256(salt + kind + canonical value) in `erased_contacts`, never the address itself. is_erased() is checked by
action_safety.never_contact (every approved send) and lifecycle.consent (every channel), so future sends to that person are suppressed.
The salt is per box (OPERATOR_ERASE_SALT, else a 0600 file beside the platform database), so a hash can't be reversed from the
database alone. Nothing here sends anything or calls an outside service."""
import hashlib, json, os, re, secrets, shutil, time, uuid
from pathlib import Path

from . import config, db

ERASED = "[erased]"
SELF_TABLES = {"erased_contacts", "erase_receipts", "data_deletion_requests", "sqlite_sequence"}
REDACT_TABLES = {"users", "sessions", "settings", "connections", "audit", "usage_events", "ex_actions", "join_codes", "invites"}
REDACT_PREFIX = ("credit_", "oauth", "tenant", "billing")
PLATFORM_KEEP_PREFIX = ("billing", "credit_")     # payment records stay as they are when a whole workspace is deleted
TEXT_EXT = {".json", ".jsonl", ".txt", ".csv", ".md", ".html", ".log"}
OWNER_SCOPES = ("agent_memory", "notifications", "schedules", "playbooks", "office_dismissed", "uploads", "brand_kits", "deck_design", "creative_sets", "research_runs", "momentum")
_ET = "CREATE TABLE IF NOT EXISTS erased_contacts(hash TEXT PRIMARY KEY, kind TEXT, code TEXT, created REAL)"
_RT = "CREATE TABLE IF NOT EXISTS erase_receipts(code TEXT PRIMARY KEY, kind TEXT, subject_hash TEXT, detail TEXT, by TEXT, created REAL)"
ERASE_PHRASE = "ERASE"


# ---------------------------------------------------------------- canonical values + salted hash
def _salt():
    s = os.environ.get("OPERATOR_ERASE_SALT", "")
    if s: return s
    p = Path(config.DATA_DIR) / ".erase_salt"
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(secrets.token_hex(32))
        try: os.chmod(p, 0o600)
        except OSError: pass
    return p.read_text().strip()

def canon_email(e):
    e = (e or "").strip().lower()
    if not re.fullmatch(r"[^\s@<>,;\"']+@[^\s@<>,;\"']+\.[^\s@<>,;\"']+", e): return ""
    from .action_safety import _canon
    return _canon(e)

def canon_phone(p):
    d = re.sub(r"\D", "", str(p or ""))
    if d.startswith("00"): d = d[2:]
    return d[-10:] if len(d) >= 9 else ""

def canon_profile(u):
    """next-da246 F-18: a public profile URL or @handle in one form ('instagram.com/fitjo'), so an erased prospect is never re-added."""
    s = str(u or "").strip().lower()
    if not s: return ""
    if s.startswith("@"): return s[1:]
    s = re.sub(r"^https?://", "", s); s = re.sub(r"^(?:www\.|m\.)", "", s)
    return s.split("?")[0].split("#")[0].rstrip("/")

def hash_of(kind, value):
    v = canon_email(value) if kind == "email" else canon_profile(value) if kind == "profile" else canon_phone(value)
    return hashlib.sha256(f"{_salt()}|{kind}|{v}".encode()).hexdigest() if v else ""

_PHONE_RX = re.compile(r"\+?\d[\d\s().\-]{7,}\d")
_EMAIL_RX = re.compile(r"[^\s<>,;:\"'()\[\]{}]+@[^\s<>,;:\"'()\[\]{}]+\.[A-Za-z]{2,}")


def _init():
    db.x(_ET); db.x(_RT)

def _suppress(kind, value, code):
    h = hash_of(kind, value)
    if h: db.x("INSERT OR IGNORE INTO erased_contacts VALUES(?,?,?,?)", (h, kind, code, time.time()))
    return h

def is_profile_erased(url_or_handle, strict=False):
    """F-18: True when this public profile (URL or handle) was erased / suppressed in this workspace or on the platform.
    strict=True (NEW-04, lead insert path) raises instead of answering False when the check itself fails."""
    h = hash_of("profile", url_or_handle)
    if not h: return False
    try:
        _init(); return bool(db.q("SELECT 1 FROM erased_contacts WHERE hash=?", (h,), one=True))
    except Exception:
        if strict: raise
        return False

def suppress_profile(url_or_handle, code="prospect-optout"):
    """F-18: never add this public profile as a lead again (a prospect's opt-out or erasure)."""
    _init(); return _suppress("profile", url_or_handle, code)

def is_erased(value):
    """True when any email or phone in `value` was erased in this workspace or on the platform. Fails open only on a missing table."""
    s = str(value or ""); hs = set()
    for e in _EMAIL_RX.findall(s) or ([s] if "@" in s else []):
        h = hash_of("email", e)
        if h: hs.add(h)
    if not hs:
        for p in _PHONE_RX.findall(s) or [s]:
            h = hash_of("phone", p)
            if h: hs.add(h)
    if not hs: return False
    marks = ",".join("?" * len(hs))
    paths = [db.path()] + ([db.DB] if Path(db.path()) != Path(db.DB) else [])
    for p in paths:
        try:
            with db.use(p):
                if db.q(f"SELECT 1 FROM erased_contacts WHERE hash IN ({marks}) LIMIT 1", tuple(hs), one=True): return True
        except Exception: continue
    return False


# ---------------------------------------------------------------- the scan: find and remove every copy in the bound database
class _Match:
    def __init__(self, emails, phones):
        self.emails = {canon_email(e) for e in emails if canon_email(e)}
        self.raw_emails = {(e or "").strip().lower() for e in emails if canon_email(e)}
        self.phones = {canon_phone(p) for p in phones if canon_phone(p)}

    def needles(self):   # SQL prefilter (cheap), then hit() decides
        n = set(self.raw_emails) | {e.split("@")[1] for e in self.emails}
        n |= {p[-4:] for p in self.phones}
        return sorted(n)

    def hit(self, v):
        if v is None or isinstance(v, (int, float, bytes)): return False
        s = str(v)
        if self.emails and "@" in s:
            if any(canon_email(e) in self.emails for e in _EMAIL_RX.findall(s)): return True
        if self.phones:
            if any(canon_phone(p) in self.phones for p in _PHONE_RX.findall(s)): return True
            if canon_phone(s) in self.phones and re.fullmatch(r"[\d\s+().\-]+", s.strip()): return True
        return False

    def redact(self, s):
        s = _EMAIL_RX.sub(lambda m: ERASED if canon_email(m.group(0)) in self.emails else m.group(0), s)
        return _PHONE_RX.sub(lambda m: ERASED if canon_phone(m.group(0)) in self.phones else m.group(0), s)


def _tables():
    return [r["name"] for r in db.q("SELECT name FROM sqlite_master WHERE type='table'") if not r["name"].startswith("sqlite_")
            and r["name"] not in SELF_TABLES]

def _scan(match, redact_tables, redact_prefix, skip_prefix=(), apply=True):
    """-> {"deleted": {table: n}, "redacted": {table: n}, "files": [paths of deleted upload files]} for the bound database."""
    out = {"deleted": {}, "redacted": {}, "files": []}
    needles = match.needles()
    if not needles: return out
    for t in _tables():
        if t.startswith(skip_prefix) if skip_prefix else False: continue
        try: cols = [c["name"] for c in db.q(f'PRAGMA table_info("{t}")')]
        except Exception: continue
        if not cols: continue
        where = " OR ".join(f'lower(CAST("{c}" AS TEXT)) LIKE ?' for c in cols for _ in needles)
        args = tuple(f"%{n}%" for _c in cols for n in needles)
        try: rows = db.q(f'SELECT rowid AS __rid, * FROM "{t}" WHERE {where}', args)
        except Exception: continue
        keep = t in redact_tables or t.startswith(redact_prefix)
        for r in rows:
            hit = [c for c in cols if match.hit(r.get(c))]
            if not hit: continue
            if not apply:
                out["deleted" if not keep else "redacted"][t] = out["deleted" if not keep else "redacted"].get(t, 0) + 1; continue
            if keep:
                sets = {c: match.redact(str(r[c])) for c in hit}
                db.x(f'UPDATE "{t}" SET ' + ", ".join(f'"{c}"=?' for c in sets) + " WHERE rowid=?", (*sets.values(), r["__rid"]))
                out["redacted"][t] = out["redacted"].get(t, 0) + 1
            else:
                if t == "uploads" and r.get("path"):
                    out["files"].append(str(r["path"]))
                db.x(f'DELETE FROM "{t}" WHERE rowid=?', (r["__rid"],))
                out["deleted"][t] = out["deleted"].get(t, 0) + 1
    return out

def _file_roots():
    """Folders of the bound workspace that hold its files. A client workspace: its own tenant folder. The owner workspace: only the
    named per-workspace scopes (never data/knowledge_store or anything else under the data dir)."""
    p = Path(db.path()); root = Path(config.DATA_DIR)
    if p.parent.resolve() != root.resolve(): return [p.parent]
    return [root / s for s in OWNER_SCOPES if (root / s).exists()]

def _scan_files(match, apply=True):
    n = 0
    for base in _file_roots():
        for f in base.rglob("*"):
            if not f.is_file() or f.suffix.lower() not in TEXT_EXT or "knowledge_store" in f.parts: continue
            try: s = f.read_bytes().decode("utf-8")
            except Exception: continue
            if not match.hit(s): continue
            n += 1
            if apply:
                if f.suffix.lower() in (".csv", ".jsonl", ".log"):   # one record per line: drop the lines about this person
                    s = "".join(l for l in s.splitlines(True) if not match.hit(l))
                else: s = match.redact(s)
                f.write_bytes(s.encode("utf-8"))
    return n

def _snapshots():
    p = Path(db.path()); root = Path(config.DATA_DIR)
    if p.parent.resolve() == root.resolve(): return []
    return sorted((p.parent / "wipe_backups").glob("*.db"))

def _receipt(kind, subject_hash, detail, by):
    code = "ER" + uuid.uuid4().hex[:10].upper()
    db.x("INSERT INTO erase_receipts VALUES(?,?,?,?,?,?)", (code, kind, subject_hash, json.dumps(detail, sort_keys=True), str(by)[:80], time.time()))
    return code


# ---------------------------------------------------------------- g21: erase one contact everywhere in this workspace
def erase_contact(user, email=None, phone=None, confirm=None):
    if (user or {}).get("role") not in ("owner", "admin"): raise PermissionError("Only the workspace owner or an admin can erase a contact.")
    if (confirm or "").strip().upper() != ERASE_PHRASE: raise ValueError(f'Type "{ERASE_PHRASE}" to confirm. This can\'t be undone.')
    e, p = canon_email(email), canon_phone(phone)
    if email and not e: raise ValueError("That email address doesn't look right.")
    if phone and not p: raise ValueError("That phone number doesn't look right.")
    if not (e or p): raise ValueError("Give the contact's email address or phone number.")
    _init()
    match = _Match([email] if e else [], [phone] if p else [])
    res = _scan(match, REDACT_TABLES, REDACT_PREFIX)
    files = 0
    for f in res["files"]:
        fp = Path(f)
        if any(str(fp.resolve()).startswith(str(r.resolve())) for r in _file_roots()) and fp.exists(): fp.unlink(); files += 1
    edited = _scan_files(match)
    snaps = 0
    for s in _snapshots():
        with db.use(s):
            r2 = _scan(match, REDACT_TABLES, REDACT_PREFIX)
        if r2["deleted"] or r2["redacted"]: snaps += 1
    left = _scan(match, REDACT_TABLES, REDACT_PREFIX, apply=False)
    left_n = sum(left["deleted"].values()) + sum(left["redacted"].values()) + _scan_files(match, apply=False)
    code = "ER" + uuid.uuid4().hex[:10].upper()
    hs = [h for h in (_suppress("email", email, code) if e else "", _suppress("phone", phone, code) if p else "") if h]
    detail = {"deleted": res["deleted"], "redacted": res["redacted"], "upload_files_deleted": files, "files_edited": edited,
              "snapshots_cleaned": snaps, "left_after_erase": left_n, "suppressed": len(hs)}
    db.x("INSERT INTO erase_receipts VALUES(?,?,?,?,?,?)", (code, "contact", hs[0] if hs else "", json.dumps(detail, sort_keys=True),
                                                         str(user.get("username"))[:80], time.time()))
    db.audit(user.get("username"), "contact_erased", f"receipt:{code}", f"{sum(res['deleted'].values())} rows deleted, "
             f"{sum(res['redacted'].values())} redacted, {files + edited} files; suppression hash kept")
    rows = sum(res["deleted"].values())
    return {"erased": True, "receipt": code, "verified": left_n == 0, **detail,
            "message": f"Erased. {rows} record{'s' if rows != 1 else ''} removed and {sum(res['redacted'].values())} log or settings "
                       f"entr{'ies' if sum(res['redacted'].values()) != 1 else 'y'} blanked. Only a one-way code is kept so they're never "
                       f"contacted again. Receipt {code}."}

def receipts(limit=100):
    _init()
    return [{"code": r["code"], "kind": r["kind"], "by": r["by"], "at": r["created"], **json.loads(r["detail"] or "{}")}
            for r in db.q("SELECT * FROM erase_receipts ORDER BY created DESC LIMIT ?", (int(limit),))]


# ---------------------------------------------------------------- U-07: complete a member's account-deletion request
def _member_addresses(tid):
    from . import tenancy
    emails, phones = set(), set()
    for r in tenancy.reg_exec("SELECT username FROM logins WHERE tid=?", (tid,)):
        if canon_email(r["username"]): emails.add(r["username"].lower())
    t = tenancy.get(tid)
    if t:
        try:
            with tenancy.use(tid):
                for r in db.q("SELECT username FROM users"):
                    if canon_email(r["username"]): emails.add(r["username"].lower())
                for k in ("owner_phone", "business_phone", "phone"):
                    try:
                        from . import settings
                        v = settings.get(k, "")
                        if canon_phone(v): phones.add(str(v))
                    except Exception: pass
        except Exception: pass
    return sorted(emails), sorted(phones)

def _user_tables(c):
    """Tables of a raw sqlite connection, without full-text-search shadow tables (they follow their virtual table)."""
    rows = c.execute("SELECT name, sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()
    virt = [n for n, s in rows if (s or "").upper().startswith("CREATE VIRTUAL")]
    return [n for n, _s in rows if not any(n != v and n.startswith(v + "_") for v in virt)]

def _empty_leftovers(d):
    """A folder that couldn't be removed (a file still open elsewhere): empty every table of each database left in it, overwrite and
    delete every other file. -> number of files that still hold data (0 = nothing readable is left)."""
    import sqlite3
    held = 0
    for f in sorted(d.rglob("*")):
        if not f.is_file() or f.name.endswith(("-wal", "-shm", "-journal")): continue   # sqlite's own side files: emptied by the checkpoint
        if f.suffix == ".db":
            try:
                c = sqlite3.connect(str(f), timeout=10)
                for n in _user_tables(c):
                    try: c.execute(f'DELETE FROM "{n}"')
                    except Exception: held += 1
                c.commit(); c.execute("PRAGMA wal_checkpoint(TRUNCATE)"); c.execute("VACUUM"); c.close()
            except Exception: held += 1; continue
            try: f.unlink()
            except OSError: pass
        else:
            try: f.write_bytes(b""); f.unlink()
            except OSError:
                if f.stat().st_size: held += 1
    return held

def _folder_left(d):
    import sqlite3
    if not d.exists(): return 0
    n = 0
    for f in d.rglob("*"):
        if not f.is_file(): continue
        if f.suffix == ".db":
            try:
                c = sqlite3.connect(str(f), timeout=10)
                for t in _user_tables(c):
                    if c.execute(f'SELECT 1 FROM "{t}" LIMIT 1').fetchone(): n += 1; break
                c.close()
            except Exception: n += 1
        elif f.stat().st_size and not f.name.endswith(("-wal", "-shm")): n += 1
    return n

def complete_delete(user, code, confirm=None):
    """Platform owner only (the route checks). Runs only for a pending in-app request whose cancel window is over."""
    from . import office, tenancy
    code = (code or "").strip().upper()
    if (confirm or "").strip().upper() != code: raise ValueError(f"Type the reference ({code}) to confirm. This can't be undone.")
    with db.use(db.DB):
        db.x(office._DDR); _init()
        r = db.q("SELECT * FROM data_deletion_requests WHERE code=? AND source='workspace_owner'", (code,), one=True)
    if not r: raise KeyError("No such deletion request.")
    if r["status"] != "pending": raise ValueError(f"This request is already {r['status']}.")
    if time.time() < float(r["created"]) + office.CANCEL_DAYS * 86400:
        raise ValueError(f"The member can still cancel until {office.pending_delete(r['subject'])['cancel_until']} (UK time). Erase after that.")
    tid = r["subject"]; t = tenancy.get(tid)
    if t and (t.get("kind") != "client" or t.get("legacy")): raise PermissionError("Only a member workspace can be erased.")
    emails, phones = _member_addresses(tid)
    rcode = "ER" + uuid.uuid4().hex[:10].upper()
    with db.use(db.DB):
        hs = [h for h in [*(_suppress("email", e, rcode) for e in emails), *(_suppress("phone", p, rcode) for p in phones)] if h]
    # 1. the workspace folder: database, files, uploads, wipe snapshots; and any copy an earlier remove() moved aside
    if t: tenancy.suspend(tid, by=user.get("username", "owner"))
    folders = 0
    src = tenancy.root() / tid
    for d in [src, *sorted((tenancy.root() / ".removed").glob(f"{tid}-*"))]:
        if d.exists():
            try: db.drop_cached(d)
            except Exception: pass
            shutil.rmtree(d, ignore_errors=True); folders += 1
            if d.exists(): _empty_leftovers(d)   # Windows: another thread still has the database open
    # 2. the registry: sign-in names, sign-ups, marks, the tenant row (name blanked in the removed list)
    with tenancy._lock:
        import contextlib
        with contextlib.closing(tenancy._reg()) as c:
            tenancy._reg_buyers(c); n_logins = c.execute("DELETE FROM logins WHERE tid=?", (tid,)).rowcount
            for sql in ("DELETE FROM signups WHERE tid=?", "DELETE FROM programme_marks WHERE tid=?", "DELETE FROM test_marks WHERE tid=?",
                        "DELETE FROM pending_signups WHERE tid=?", "DELETE FROM tenants WHERE id=?"):
                try: c.execute(sql, (tid,))
                except Exception: pass
            c.execute("CREATE TABLE IF NOT EXISTS removed_tenants(id TEXT, name TEXT, removed_at REAL, by TEXT, moved_to TEXT)")
            c.execute("UPDATE removed_tenants SET name=?, moved_to='' WHERE id=?", (ERASED, tid))
            c.execute("INSERT INTO removed_tenants VALUES(?,?,?,?,?)", (tid, ERASED, time.time(), str(user.get("username"))[:80], ""))
            for e in emails:
                for tbl, col in (("access_requests", "email"), ("pending_signups", "email_lower")):
                    try: c.execute(f"DELETE FROM {tbl} WHERE lower({col})=?", (e,))
                    except Exception: pass
            c.commit()
    # 3. the platform database: everything about these addresses except billing / credit records
    with db.use(db.DB):
        match = _Match(emails, phones)
        res = _scan(match, REDACT_TABLES, ("oauth", "tenant"), skip_prefix=PLATFORM_KEEP_PREFIX)
        left = _scan(match, REDACT_TABLES, ("oauth", "tenant"), skip_prefix=PLATFORM_KEEP_PREFIX, apply=False)
        left_n = sum(left["deleted"].values()) + sum(left["redacted"].values())
        detail = {"workspace_folders_deleted": folders, "logins_removed": n_logins, "platform_deleted": res["deleted"],
                  "platform_redacted": res["redacted"], "suppressed": len(hs), "kept": "billing and credit records",
                  "left_after_erase": left_n + _folder_left(src), "request": code}
        db.x("INSERT INTO erase_receipts VALUES(?,?,?,?,?,?)", (rcode, "workspace", hs[0] if hs else "", json.dumps(detail, sort_keys=True),
                                                             str(user.get("username"))[:80], time.time()))
        db.x("UPDATE data_deletion_requests SET status='deleted', done=?, detail=detail || ' | erased, receipt ' || ? WHERE code=?",
             (time.time(), rcode, code))
        db.audit(user.get("username", "owner"), "account_deleted", f"tenant:{tid}", f"request {code}, receipt {rcode}")
    return {"deleted": True, "code": code, "receipt": rcode, "verified": detail["left_after_erase"] == 0, **detail,
            "message": f"Workspace erased (request {code}). Receipt {rcode}. Billing and credit records are kept; only a one-way code "
                       f"of the member's addresses remains so they're never contacted again."}

def receipt_for_request(code):
    with db.use(db.DB):
        try: _init(); r = db.q("SELECT code FROM erase_receipts WHERE detail LIKE ?", (f'%"request": "{(code or "").strip().upper()}"%',), one=True)
        except Exception: return None
    return r["code"] if r else None
