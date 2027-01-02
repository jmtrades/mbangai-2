"""Per-member long-term memory (agentic-v1, 1 Nov). Durable rows in the member's OWN workspace database (db.path() is bound to the
tenant for every request), never expiring, filtered by username as well, so one member never sees another's. Kinds:
  fact / preference / goal / progress  - things about the member's business ("remember…" or picked up automatically from what they say)
  coaching      - a short summary of each coaching answer (question + gist + lessons cited)
  deliverable   - each thing built for them (title + link)
  conversation  - one rolling summary per chat, so a new chat can recall past ones
Retrieval: block(user, text) returns a bounded, relevance-ranked prompt block (facts + goals + matching past chats/coaching/deliverables).
Auto-save: after_turn(turn) runs when a chat turn finishes. Zero AI: rule-based extraction, no extra spend. Nothing here is sent anywhere.
Privacy: the member can list, edit and delete any row (api_agent /api/mbang/agent/memory*). Secrets (keys, passwords, card numbers) are refused.
pkg20 (durability): every row carries provenance (source, thread, timestamp, key, version, lineage); a correction (same key, or edit) writes a new
version and keeps the old one marked superseded (never recalled); delete removes the whole lineage and leaves a tombstone for the key so a
write still in flight from a long turn is cancelled (save() checks tombstone()); per-member row/byte caps prune the oldest low-value rows with an
audit line, never goals or corrections; context_for() returns the block plus the ids it used so generators can log provenance."""
from . import plurals as _pl
import json, logging, re, threading, time
from . import db

_LOG = logging.getLogger("operator_ai.member_memory")

class SecretRefused(ValueError):
    """save() refused key / password / card-like text. A ValueError, so every existing caller that catches ValueError is unchanged."""

KINDS = ("fact", "preference", "goal", "progress", "coaching", "deliverable", "conversation", "recommendation")   # fix4: recommendation = worked money/metric advice (advice_math)
ABOUT = ("fact", "preference", "goal", "progress")
LIMITS = {"fact": 300, "preference": 100, "goal": 50, "progress": 200, "coaching": 300, "deliverable": 500, "conversation": 500, "recommendation": 50}
# pkg20: resource caps per member (live rows / bytes of text). Oldest LOW-VALUE rows go first (conversation summaries, then coaching,
# deliverables, progress, facts/preferences); goals and corrections (a row that superseded an earlier version, or an edit) are never pruned.
ROW_CAP, BYTE_CAP, VERSIONS_KEPT = 2000, 600_000, 5
VALUE = {"conversation": 0, "coaching": 1, "deliverable": 2, "progress": 3, "fact": 4, "preference": 4, "recommendation": 5, "goal": 6}
PROTECTED_KINDS = ("goal",)
MEMBER_SAID = ("fact", "preference", "goal", "progress")   # kinds taken from the member's own words; the rest (chat recaps, coaching, deliverables, advice) quote what the assistant wrote
TOMBSTONE_TTL = 900.0             # seconds a deletion keeps cancelling automatic writes for that key (a long research/agent turn)
EXPLICIT_SOURCES = ("remembered", "added", "edited", "manual", "your feedback")   # the member said it in so many words: overrides a tombstone and clears it
_READY, _RL = set(), threading.Lock()
SCHEMA = ["CREATE TABLE IF NOT EXISTS member_memory(id INTEGER PRIMARY KEY, username TEXT NOT NULL, kind TEXT NOT NULL, key TEXT, text TEXT NOT NULL, "
          "source TEXT, thread_id INTEGER, created REAL, updated REAL)",
          "CREATE INDEX IF NOT EXISTS member_memory_uk ON member_memory(username, kind, updated)",
          # pkg20: versions. lineage = id of the first version; superseded_by points at the newer version (old row kept as history);
          # prov = JSON provenance of the write (edited_from / corrected_from, who, when).
          "CREATE TABLE IF NOT EXISTS member_memory_tombstones(username TEXT NOT NULL, kind TEXT NOT NULL, key TEXT NOT NULL, at REAL NOT NULL, PRIMARY KEY(username, kind, key))",
          "CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, ts REAL, actor TEXT, action TEXT, target TEXT, detail TEXT)"]
_COLS = (("version", "INTEGER DEFAULT 1"), ("lineage", "INTEGER"), ("superseded_by", "INTEGER"), ("superseded_at", "REAL"), ("prov", "TEXT"),
         ("archived", "REAL"), ("archived_why", "TEXT"))   # t988u: archived rows are kept (never deleted) but no longer live
LIVE = "superseded_by IS NULL AND archived IS NULL"
PASTED_SOURCE = "pasted"   # t988u: a conversation summary of a chat where the member pasted someone else's words (a call, an email, an ad under review)

def is_pasted(txt, tools=()):
    """A message that carries someone else's words (their copy under review, a lead's details, a call transcript): never facts about the member."""
    txt = txt or ""
    if re.match(r"^\s*(?:please\s+)?(?:review|critique|rate|score|audit|check|give me feedback on|qualify|rewrite|edit|improve)\b", txt, re.I) or \
            "[Attached " in txt or len(txt) > 1500:
        return True
    if set(tools or ()) & {"review_call", "review_work", "convo_audit", "copy_check", "ad_check", "deep_review"}: return True
    if len(re.findall(r"(?m)^\s*[A-Z][\w .'-]{0,24}:\s+\S", txt)) >= 3: return True
    try:
        from . import agent as _ag
        return bool(_ag.looks_like_transcript(txt) or _ag.call_route(_ag.route_norm(txt)) or _ag.work_route(_ag.route_norm(txt)))
    except Exception:
        return False

def _norm(t): return re.sub(r"\s+", " ", re.sub(r"[^\w$£€%]+", " ", str(t or "").lower())).strip()

def archive_pasted():
    """t988u one-off (and idempotent) clean-up: auto-saved facts / preferences / goals / progress that were lifted out of a pasted call,
    email or ad ('Our programme is 12 weeks, it's $3,000', 'I run a yoga studio, about 60 members') are archived: the row is kept with
    archived=<when> and archived_why='pasted_review', and it stops being used in answers. Conversation summaries of those chats are marked
    source='pasted' (still listed, never used as context for an answer). Nothing is deleted. Returns (facts archived, summaries marked)."""
    n_f = n_c = 0; now = time.time(); cache = {}
    def pasted_msgs(tid):
        if tid not in cache:
            out = []
            try:
                for m in db.q("SELECT text FROM messages WHERE thread_id=? AND role='user'", (tid,)):
                    t = m.get("text") or ""
                    if not t or not is_pasted(t): continue
                    head, _, body = t.partition("\n")
                    strong = is_pasted(t, ()) and (len(t) > 1500 or "[Attached " in t or len(re.findall(r"(?m)^\s*[A-Z][\w .'-]{0,24}:\s+\S", t)) >= 3
                                                  or re.match(r"^\s*(?:please\s+)?(?:review|critique|rate|score|audit|check|give me feedback on)\b", t, re.I))
                    # only the pasted part counts: a fact the member typed in the request line itself ("how did my call go? I sell a $3k offer") stays
                    out.append(t if strong else body if len(body.split()) >= 15 else "")
            except Exception: pass
            cache[tid] = [x for x in out if x]
        return cache[tid]
    rows = db.q(f"SELECT id, kind, text, thread_id FROM member_memory WHERE source='auto' AND thread_id IS NOT NULL AND kind IN ({','.join('?' * len(ABOUT))}) AND {LIVE}", ABOUT)
    for r in rows:
        f = _norm(r["text"])
        if len(f) >= 6 and any(f in _norm(m) for m in pasted_msgs(r["thread_id"])):
            db.x("UPDATE member_memory SET archived=?, archived_why='pasted_review' WHERE id=?", (now, r["id"])); n_f += 1
    for r in db.q(f"SELECT id, thread_id FROM member_memory WHERE kind='conversation' AND source='auto' AND thread_id IS NOT NULL AND {LIVE}"):
        if pasted_msgs(r["thread_id"]):
            db.x("UPDATE member_memory SET source=? WHERE id=?", (PASTED_SOURCE, r["id"])); n_c += 1
    return n_f, n_c

def _secret(t):
    from .agent_memory import SECRETY
    if SECRETY.search(t or ""): return True
    for raw in re.findall(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)", t or ""):
        digits = list(map(int, re.sub(r"\D", "", raw)[::-1]))
        total = sum(d if i % 2 == 0 else d*2 - (9 if d > 4 else 0) for i,d in enumerate(digits))
        if total % 10 == 0: return True
    return False


def _audit(user, action, target="", detail=""):
    """Audit line in the member's own workspace database. Never carries memory text (a refused secret must not land in the log)."""
    try: db.audit(user, "memory." + action, target, detail)
    except Exception: pass

def ensure():
    p = str(db.path())
    if p in _READY: return
    with _RL:
        if p in _READY: return
        for s in SCHEMA: db.x(s)
        have = {r["name"] for r in db.q("PRAGMA table_info(member_memory)")}
        for c, typ in _COLS:
            if c not in have: db.x(f"ALTER TABLE member_memory ADD COLUMN {c} {typ}")
        db.x("UPDATE member_memory SET lineage=id WHERE lineage IS NULL")
        db.x("UPDATE member_memory SET version=1 WHERE version IS NULL")
        db.x("CREATE INDEX IF NOT EXISTS member_memory_lin ON member_memory(username, lineage)")
        try:   # t988u: one-off archive of facts lifted from pasted reviews before batch 11 (marker row so it runs once per workspace database)
            db.x("CREATE TABLE IF NOT EXISTS member_memory_migrations(name TEXT PRIMARY KEY, at REAL, detail TEXT)")
            if db.q("SELECT 1 FROM sqlite_master WHERE type='table' AND name='messages'", one=True) and \
                    not db.q("SELECT 1 FROM member_memory_migrations WHERE name='archive_pasted_v1'", one=True):   # chats not set up yet: try again next process
                nf, nc = archive_pasted()
                db.x("INSERT OR IGNORE INTO member_memory_migrations(name, at, detail) VALUES('archive_pasted_v1', ?, ?)", (time.time(), json.dumps({"facts": nf, "summaries": nc})))
                _LOG.info("member_memory archive_pasted_v1: %d facts archived, %d chat summaries marked pasted", nf, nc)
        except Exception:
            _LOG.exception("member_memory archive_pasted_v1 failed (nothing deleted)")
        _READY.add(p)

def _migrate(user):
    """One-time import of the old per-user JSON notes (agent_memory) into the database; the JSON is renamed, never deleted."""
    try:
        from . import agent_memory
        f = agent_memory._p(user)
        if not f.exists(): return
        for x in json.loads(f.read_text() or "[]"):
            if x.get("fact"): _insert(user, "fact", x["fact"], "remembered", None, at=x.get("at"))
        f.rename(f.with_suffix(".json.migrated"))
    except Exception: pass

def _clean(t, n=400):
    text = re.sub(r"\s+", " ", str(t or "")).strip()
    if len(text) <= n:
        return text
    boundary = text.rfind(" ", 0, n)
    return text[:boundary].rstrip() + "…" if boundary > 0 else "…"


def plain_title(text):
    from . import member_face
    text = re.sub(r"\s*\(\[open it\]\([^)]+\)\)", "", str(text or ""), flags=re.I)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"(?:https?://|/(?:sites|s|api)/)\S+|\[S\d*.*$|[*\x60]", "", re.sub(r"(?m)^#{1,6}\s+", "", text))
    text = re.sub(r"(?i)\bprogramme\b","plan",member_face.presentation(text))
    return text.strip()
# Policy placeholders / template slots ("[rewrite without an outcome claim]", "[Proof: ...]", "[your niche]") are never member facts.
PLACEHOLDER = re.compile(r"\[(?:rewrite\b[^\[\]\n]*|proof:[^\[\]\n]*|(?:your|insert|add|enter|client|business|name|niche|price|offer|placeholder|tbd|todo|x)\b[^\[\]\n]{0,60})\](?!\()", re.I)
SAVED_ONLY = "Saved."
def echo(t):
    """A member's own saved line, shown back without any result/outcome clause (so the claim filter never turns it into a placeholder)."""
    from . import mbang
    t = str(t or "")
    m = re.match(r"^([\w ']{1,40}:)\s*(.*)$", t, re.S); lead, body = (m.group(1), m.group(2)) if m else ("", t)
    if not mbang._outcome(t): out = t
    else:
        keep = [c for c in re.split(r",(?!\d{3}(?!\d))\s*|;\s*", body) if c.strip() and not mbang._outcome(c)]
        out = ((lead + " " if lead else "") + ", ".join(keep)) if keep else None
    if out is not None and _guard_keeps(out): return out
    return (lead[:-1] + " (saved)") if lead else SAVED_ONLY

def _guard_keeps(line):
    """15 Dec round: "I sell a programme that is guaranteed to earn you $10,000 a month to busy dads" came back as "I sell a programme
    that is to to busy dads": the reply guard cut the promise out of the middle of the echoed line. A line the guard would change is
    not echoed at all (the caller shows "(saved)")."""
    try:
        from . import agent as _ag
        a = re.sub(r"\s+", " ", str(_ag.safe(line) or "")).strip(); b = re.sub(r"\s+", " ", str(line)).strip()
        return a == b
    except Exception:
        return True

def placeholder_only(t):
    """True when, after removing template slots and a leading 'Label:', fewer than two real words are left."""
    rest = PLACEHOLDER.sub("", str(t or "")).strip()
    rest = re.sub(r"^[\s\-*>]*(?:\*\*)?[\w /]{1,40}:(?:\*\*)?", "", rest)
    return len(rest.strip(" -:;,.*").split()) < 2
def scrub(t):
    """Remove template slots; None if nothing real is left."""
    if not PLACEHOLDER.search(str(t or "")): return t
    if placeholder_only(t): return None
    return re.sub(r"\s{2,}", " ", PLACEHOLDER.sub("", t)).strip(" ;,")
def _prov(r):
    try: extra = json.loads(r.get("prov") or "{}") if isinstance(r.get("prov"), str) else (r.get("prov") or {})
    except Exception: extra = {}
    return {"source": r.get("source"), "thread": r.get("thread_id"), "timestamp": r.get("updated") or r.get("created"), "key": r.get("key"),
            "version": r.get("version") or 1, "lineage": r.get("lineage") or r.get("id"), "superseded_by": r.get("superseded_by"), **extra}
def _row(r): return {"id": r["id"], "kind": r["kind"], "text": r["text"], "fact": r["text"], "source": r["source"], "thread_id": r["thread_id"],
                     "at": r["updated"] or r["created"], "created": r["created"], "key": r.get("key"), "version": r.get("version") or 1,
                     "lineage": r.get("lineage") or r["id"], "superseded_by": r.get("superseded_by"), "provenance": _prov(r)}

def _head(user, kind, key):
    """The live row for (user, kind, key), or None."""
    return db.q(f"SELECT * FROM member_memory WHERE username=? AND kind=? AND key=? AND {LIVE} ORDER BY version DESC, id DESC LIMIT 1", (user, kind, key), one=True)

def _supersede(user, old, text, source, tid, now, prov=None):
    """Write version n+1 of `old` and mark `old` superseded (kept, never returned by list_/relevant/block). -> new id."""
    v = (old.get("version") or 1) + 1
    lin = old.get("lineage") or old["id"]
    p = {"corrected_from": old["id"], **(prov or {})}
    nid = db.x("INSERT INTO member_memory(username,kind,key,text,source,thread_id,created,updated,version,lineage,prov) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
               (user, old["kind"], old.get("key"), text, source, tid if tid is not None else old.get("thread_id"), now, now, v, lin, json.dumps(p)))
    db.x("UPDATE member_memory SET superseded_by=?, superseded_at=? WHERE id=? AND username=?", (nid, now, old["id"], user))
    # bounded history per lineage: the oldest superseded versions beyond VERSIONS_KEPT go, with an audit line
    gone = db.q("SELECT id FROM member_memory WHERE username=? AND lineage=? AND superseded_by IS NOT NULL ORDER BY version DESC, id DESC LIMIT -1 OFFSET ?",
                (user, lin, VERSIONS_KEPT))
    if gone:
        db.x(f"DELETE FROM member_memory WHERE username=? AND id IN ({','.join('?' * len(gone))})", (user, *[g["id"] for g in gone]))
        _audit(user, "prune_versions", f"lineage:{lin}", f"{_pl.n(len(gone), 'old version')} beyond {VERSIONS_KEPT} removed")
    return nid

def _insert(user, kind, text, source, tid, key=None, at=None):
    now = at or time.time()
    old = _head(user, kind, key) if key else None
    if old:
        nid = _supersede(user, old, text, source, tid, now)
    else:
        nid = db.x("INSERT INTO member_memory(username,kind,key,text,source,thread_id,created,updated,version,prov) VALUES(?,?,?,?,?,?,?,?,1,NULL)", (user, kind, key, text, source, tid, now, now))
        db.x("UPDATE member_memory SET lineage=id WHERE id=?", (nid,))
    _cap(user, kind)
    return nid

def _protected(r):
    """Goals and corrections (a later version, or an explicit edit) are never pruned by the caps."""
    return r["kind"] in PROTECTED_KINDS or (r.get("version") or 1) > 1 or r.get("source") == "edited"

def _prune(user, rows, why):
    if not rows: return 0
    ids = [r["id"] for r in rows]
    ph = ','.join('?' * len(ids))
    db.x(f"DELETE FROM member_memory WHERE username=? AND (id IN ({ph}) OR lineage IN ({ph}))", (user, *ids, *ids))
    kinds = {}
    for r in rows: kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
    _audit(user, "prune", why, json.dumps({"removed": len(ids), "kinds": kinds, "oldest": min(r["updated"] or 0 for r in rows), "protected_kept": True}))
    return len(ids)

def _cap(user, kind=None):
    """Per-kind newest-N, then the per-member row and byte caps. Oldest lowest-value live rows go first; goals and corrections stay."""
    if kind:
        lim = LIMITS.get(kind, 300)
        rows = db.q(f"SELECT id, kind, updated, version, source FROM member_memory WHERE username=? AND kind=? AND {LIVE} ORDER BY updated DESC, id DESC", (user, kind))
        if len(rows) > lim:
            extra = [r for r in rows[lim:] if not _protected(r)]
            _prune(user, extra, f"kind-cap:{kind}>{lim}")
    rows = db.q(f"SELECT id, kind, updated, version, source, length(text) n FROM member_memory WHERE username=? AND {LIVE}", (user,))
    total, nbytes = len(rows), sum(r["n"] or 0 for r in rows)
    if total <= ROW_CAP and nbytes <= BYTE_CAP: return 0
    cands = sorted((r for r in rows if not _protected(r)), key=lambda r: (VALUE.get(r["kind"], 3), r["updated"] or 0, r["id"]))
    gone = []
    for r in cands:
        if total <= ROW_CAP and nbytes <= BYTE_CAP: break
        gone.append(r); total -= 1; nbytes -= r["n"] or 0
    return _prune(user, gone, f"member-cap rows>{ROW_CAP} or bytes>{BYTE_CAP}")

# ---------------- tombstones: a deletion cancels writes still in flight for that key ----------------
def _tomb(user, kind, key, now=None):
    now = now or time.time()
    db.x("INSERT OR REPLACE INTO member_memory_tombstones(username,kind,key,at) VALUES(?,?,?,?)", (user, kind, key, now))

def tombstone(user, key, kind=None):
    """When was (user, key) deleted, if within TOMBSTONE_TTL? -> timestamp or None. save() checks this so a long research/agent turn that
    started before the member deleted the fact cannot write it back. Expired tombstones are swept."""
    if not user or not key: return None
    ensure(); now = time.time()
    db.x("DELETE FROM member_memory_tombstones WHERE at < ?", (now - TOMBSTONE_TTL,))
    if kind: r = db.q("SELECT at FROM member_memory_tombstones WHERE username=? AND kind=? AND key=?", (user, kind, key), one=True)
    else: r = db.q("SELECT max(at) at FROM member_memory_tombstones WHERE username=? AND key=?", (user, key), one=True)
    return r["at"] if r and r["at"] else None

def _untomb(user, kind, key): db.x("DELETE FROM member_memory_tombstones WHERE username=? AND kind=? AND key=?", (user, kind, key))

from contextvars import ContextVar
SAVED = ContextVar("memory_saved", default=False)


def save(user, kind, text, source="chat", tid=None, key=None, started=None):
    row = _save(user, kind, text, source, tid, key, started)
    if row and kind in MEMBER_SAID: SAVED.set(True)
    return row


def _save(user, kind, text, source="chat", tid=None, key=None, started=None):
    """Add or (when the same key already exists: 'my niche', one summary per chat) correct a memory: the new version wins, the old row is
    kept with a superseded marker. Returns the row id, or None when nothing was stored (template slot, or the key was deleted while this
    turn was running: `started` = when the turn began). Key/password-like text is refused (ValueError) with an audit line."""
    from . import member_context
    if member_context.PRIVATE_TURN.get(): return None
    if not user or kind not in KINDS: raise ValueError("Unknown memory type.")
    ensure(); _migrate(user)
    if source == "auto":
        if re.search(r"(?i)\b(?:video|image) render failed\b", text or ""):
            return None
        if kind == "deliverable":
            text = plain_title(_shown(text))
            if not text:
                return None
    text = _clean(text, 600 if kind in ("conversation", "coaching") else 300)
    text = scrub(text)
    if text is None: return None   # a policy placeholder / template slot, not something the member said
    if len(text) < 3: raise ValueError("Nothing to remember.")
    if _secret(text):
        _audit(user, "refused_secret", kind, json.dumps({"source": source, "thread": tid, "key": key, "len": len(text)}))
        raise SecretRefused("I don't store passwords, keys, card numbers or codes. Keep those in your password manager.")
    now = time.time()
    if kind in ("fact", "goal") and key:
        from .chat_capture import canonical, CORE
        if key.startswith("onboard:") or key == "goal_90d":
            key = canonical(key)
        plain = canonical(key)
        if plain in CORE:
            # Reuse the existing lineage (including tombstones) across both modes.
            other = plain if key != plain else "my " + plain
            if not _head(user,kind,key) and (_head(user,kind,other) or tombstone(user,other,kind)):
                key = other
    if key:
        if key == "goal":
            from .memory_facts import storage_key
            key = storage_key(text) or key
            # Move a legacy qualified head out of the default slot before replacing it.
            old = _head(user, kind, key)
            if key == "goal" and old and (storage_key(old["text"]) or key) != key:
                db.x("UPDATE member_memory SET key=? WHERE id=? AND username=?", (storage_key(old["text"]), old["id"], user))
        ts = tombstone(user, key, kind)
        if ts and (source not in EXPLICIT_SOURCES or (started and started < ts)):
            _audit(user, "write_cancelled", f"{kind}:{key}", json.dumps({"source": source, "thread": tid, "deleted_at": ts, "started": started}))
            return None
        if ts: _untomb(user, kind, key)   # the member said it again explicitly: that beats the deletion
        old = _head(user, kind, key)
        if old:
            if old["text"].lower() == text.lower():
                db.x("UPDATE member_memory SET updated=?, source=?, thread_id=COALESCE(?, thread_id) WHERE id=? AND username=?", (now, source, tid, old["id"], user)); return old["id"]
            nid = _supersede(user, old, text, source, tid, now); _cap(user, kind); return nid
    dup = db.q(f"SELECT id FROM member_memory WHERE username=? AND kind=? AND lower(text)=lower(?) AND {LIVE} LIMIT 1", (user, kind, text), one=True)
    if dup:
        db.x("UPDATE member_memory SET updated=? WHERE id=? AND username=?", (now, dup["id"], user)); return dup["id"]
    return _insert(user, kind, text, source, tid, key)

def list_(user, kinds=None, limit=500):
    """Live rows only: superseded versions and deleted rows never come back."""
    ensure(); _migrate(user)
    kinds = [k for k in (kinds or KINDS) if k in KINDS]
    rows = db.q(f"SELECT * FROM member_memory WHERE username=? AND kind IN ({','.join('?' * len(kinds))}) AND {LIVE} ORDER BY updated DESC, id DESC LIMIT ?", (user, *kinds, limit))
    out = []
    seen_coaching = set()
    seen_fields = set()
    from .chat_capture import canonical
    for r in rows:   # never surface a template slot (rows saved before the save-time filter)
        if r["source"] == "auto" and r["kind"] in ABOUT and (scenario(r["text"]) or task_prompt(r["text"])): continue
        x = _row(r); t = scrub(x["text"])
        if t is None: continue
        if x.get("source") == "auto":
            if re.search(r"(?i)\b(?:video|image) render failed\b", t):
                continue
            t = plain_title(_shown(t))
            if re.fullmatch(r"dl:\d+", x.get("key") or ""):
                x["link"] = "#/deliverables?id=" + x["key"][3:]
            if x["kind"] == "coaching":
                from . import display_request as _dr
                t = _dr.coaching_note(clean_summary(t))
                thread = x.get("thread_id")
                # Keep the clean question from pre-thread history. Newer chats
                # already have a conversation row to carry the question.
                if thread and t.startswith("Coaching (") and len(t.partition(" Gist: ")[2]) < 20: continue
                if thread and thread in seen_coaching: continue
                seen_coaching.add(thread)   # v5 P0-6: notes saved earlier lose source labels and cut-off fragments when read
            if x["kind"] in ("conversation", "coaching"): t = _own_words(clean_summary(t))
            if not t.strip(): continue
        if x["key"] and x["kind"] in ("fact", "goal"):
            field = (x["kind"], canonical(x["key"]))
            if field in seen_fields: continue
            seen_fields.add(field)
        x["text"] = x["fact"] = t; out.append(x)
    return out

_ANSWERED = re.compile(r";\s*I answered:\s*(?P<a>.*)$", re.S)
def _own_words(t):
    """Item 7: a saved recap keeps no "the material doesn't cover it" line (in any language), provider name or status label. Old rows are cleaned here."""
    from . import display_request, provider_scrub, source_net
    m = _ANSWERED.search(t); head, a = (t[:m.start()], m["a"]) if m else (t, "")
    clean = lambda s: provider_scrub.scrub(source_net.clean(s)) if s.strip() else ""
    a = clean(" ".join(s for s in re.split(r"(?<=[.!?])\s+", a) if not display_request.status(s))).strip()
    if not m: return clean(head).strip()
    return clean(head).strip() + (f"; I answered: {a}" if re.search(r"\w{2}", a) else "")

def _recap(t):
    """The line shown to the member for one earlier chat: what they asked, never our raw reply."""
    return _ANSWERED.sub("", t).strip()

def history(user, mid):
    """Every version in the lineage of `mid` (oldest first), superseded ones marked, so a correction can be audited. Only the owner's rows."""
    ensure(); r = db.q("SELECT lineage FROM member_memory WHERE id=? AND username=?", (mid, user), one=True)
    if not r: return []
    rows = db.q("SELECT * FROM member_memory WHERE username=? AND lineage=? ORDER BY version, id", (user, r["lineage"] or mid))
    return [{**_row(x), "superseded": x.get("superseded_by") is not None} for x in rows]

def get(user, mid):
    ensure(); r = db.q("SELECT * FROM member_memory WHERE id=? AND username=?", (mid, user), one=True)
    return _row(r) if r else None

def edit(user, mid, text):
    """The member's correction: a new version (provenance: edited_from=mid, source='edited') supersedes the live head of that lineage.
    Returns the new row, or None for someone else's / a missing row."""
    ensure()
    cur = db.q("SELECT * FROM member_memory WHERE id=? AND username=?", (mid, user), one=True)
    if not cur: return None   # someone else's (or a missing) row: same answer either way
    text = _clean(text, 600)
    if PLACEHOLDER.search(text): raise ValueError("That reads like a template slot, not something to remember. Write it in your own words.")
    if len(text) < 3: raise ValueError("Nothing to remember.")
    if _secret(text):
        _audit(user, "refused_secret", f"edit:{mid}", json.dumps({"len": len(text)}))
        raise ValueError("I don't store passwords, keys, card numbers or codes.")
    head = db.q(f"SELECT * FROM member_memory WHERE username=? AND lineage=? AND {LIVE} ORDER BY version DESC, id DESC LIMIT 1", (user, cur["lineage"] or cur["id"]), one=True) or cur
    now = time.time()
    if cur.get("key"): _untomb(user, cur["kind"], cur["key"])
    nid = _supersede(user, head, text, "edited", None, now, prov={"edited_from": mid, "edited_at": now, "by": user})
    _audit(user, "edit", f"{cur['kind']}:{nid}", json.dumps({"from": mid, "lineage": cur.get("lineage") or cur["id"]}))
    return get(user, nid)

def retire(user, ids, nid):
    """These older lines are replaced by `nid`: kept as its earlier versions, so they are never used again and are deleted with it."""
    new = db.q("SELECT id, lineage FROM member_memory WHERE id=? AND username=?", (nid, user), one=True)
    if not new: return
    now = time.time()
    for i in ids:
        if i != nid: db.x(f"UPDATE member_memory SET superseded_by=?, superseded_at=?, lineage=? WHERE id=? AND username=? AND {LIVE}", (nid, now, new["lineage"] or nid, i, user))

def delete(user, mid):
    """Remove the whole lineage of `mid` (every version) and leave a tombstone for its key, so a write still in flight for that key is
    cancelled. True when something of the member's was deleted."""
    ensure()
    cur = db.q("SELECT id, kind, key, lineage, text FROM member_memory WHERE id=? AND username=?", (mid, user), one=True)
    if not cur: return False
    lin = cur["lineage"] or cur["id"]; now = time.time()
    from .memory_facts import storage_key

    def identity(row):
        key = row["key"]
        if not key or key == "goal":
            key = storage_key(row["text"]) or key
        return row["kind"], key

    rows = db.q("SELECT id, kind, key, text FROM member_memory WHERE username=? AND (lineage=? OR id=?)", (user, lin, mid))
    ids = [r["id"] for r in rows if identity(r) == identity(cur)]
    n = len(ids)
    db.x("DELETE FROM member_memory WHERE username=? AND id IN (" + ",".join("?" * n) + ")", (user, *ids))
    if cur.get("key"): _tomb(user, cur["kind"], cur["key"], now)
    _audit(user, "delete", f"{cur['kind']}:{mid}", json.dumps({"versions": n, "key": cur.get("key")}))
    return True

def delete_all(user, kinds=None):
    ensure(); n = len(list_(user, kinds, 100000))
    kinds = [k for k in (kinds or KINDS) if k in KINDS]
    ph = ','.join('?' * len(kinds)); now = time.time()
    for r in db.q(f"SELECT DISTINCT kind, key FROM member_memory WHERE username=? AND kind IN ({ph}) AND key IS NOT NULL", (user, *kinds)): _tomb(user, r["kind"], r["key"], now)
    db.x(f"DELETE FROM member_memory WHERE username=? AND kind IN ({ph})", (user, *kinds))
    _audit(user, "delete_all", ",".join(kinds), json.dumps({"removed": n}))
    return n

# ---------------- auto-save: rule-based, zero AI ----------------
_TOPIC = r"(niche|offer|price|pricing|close rate|closing rate|show rate|conversion rate|audience|market|business|company|brand|budget|ad budget|revenue|mrr|" \
         r"monthly revenue|goal|target|ideal client|client|clients|team|time zone|timezone|biggest problem|bottleneck|lead source|traffic source|website|product|service|programme|program|course)"
R_MY = re.compile(r"\b(?:my|our)\s+(?:main\s+|current\s+|monthly\s+|average\s+)?" + _TOPIC + r"\b\s*(?:is|are|=|:|'s|sits at|is about|is around)\s+[^.?!\n]{2,160}", re.I)
R_IAM = re.compile(r"\b(?:i|we)\s+(?:sell|help|coach|run|own|work with|serve|teach|offer|charge|am an?|'m an?|are an?)\s+[^.?!\n]{3,160}", re.I)
R_PREF = re.compile(r"\b(?:i|we)\s+(?:prefer|like|love|hate|don't like|do not like|want you to|always want|never want)\s+[^.?!\n]{3,160}|\b(?:please\s+)?(?:always|never)\s+(?:use|write|call|send|say|include|keep)\s+[^.?!\n]{3,160}", re.I)
R_GOAL = re.compile(r"\b(?:my|our)\s+(?:main\s+|big\s+|\d+[- ]day\s+)?goal\s+(?:is|for)\s+[^.?!\n]{3,160}|\b(?:i|we)\s+(?:want to|need to|plan to|am aiming to|'m aiming to|aim to)\s+(?:hit|reach|get to|make|close|book|sign|grow|scale|launch)\s+[^.?!\n]{3,160}", re.I)
R_PROG = re.compile(
    r"\b(?:i|we)\s+(?:just\s+|finally\s+)?(?:booked|closed|signed|hit|made|launched|landed|got|finished|completed)\s+"
    r"(?=[^.?!\n]{0,80}(?:[£€$]\d|\b(?:sales?|customers?|calls?|contracts?|clients?|deals?|leads?|revenue|"
    r"targets?|webinars?|campaigns?|launch|funnels?|course|offer|project|milestone|goals?|bookings?)\b))[^.?!\n]{3,160}", re.I)
_Q = re.compile(r"^\s*(?:what|how|why|can|could|should|would|do|does|is|are|which|who|when|where|tell me|give me|show me|make|build|write|create|draft|review|find)\b", re.I)

# t984u: "if 25% of my calls close how many calls do i need to book a month to hit my goal" (no "?") was saved as the member's goal and replaced the real one
_QMID = re.compile(r"\b(?:how (?:many|much|often|long)|what (?:do|should|would|if)|should i|can i|could i|do i need|would i)\b", re.I)

def _sentences(t):
    t = re.sub(r"\[Attached[^\]]*\][\s\S]*", "", t or "")
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", t) if 6 < len(s.strip()) < 260]

_EXAMPLE = re.compile(r"\b(?:hypothetical(?:ly)?|for (?:example|instance)|as an example|(?:test|sample|example) (?:scenario|brief|case)|suppose (?:i|we)|imagine (?:i|we))\b", re.I)
_THIRD_PARTY = re.compile(r"\b(?:(?:my|our|a|this|the) (?:new |potential )?(?:client|prospect)(?:['’]s)?\b|(?:for|about) (?:a |my |our )?prospect\b)", re.I)


def scenario(text):
    return bool(_THIRD_PARTY.search(text or "") or _EXAMPLE.search(text or ""))


# v5 P2-1: "DEMO TEST: Write a 3-step outreach sequence ... always include a CTA" was saved as a standing preference
_TASK_LABEL = re.compile(r"^\s*(?:(?:demo|test|qa|sample|task|prompt|brief|request)\b[\s:#\d-]*)+(?:[:\-\u2013]\s*)", re.I)
_TASK_VERB = re.compile(r"^\s*(?:please\s+)?(?:write|build|create|make|draft|design|generate|give|produce|plan|review|analy[sz]e|summari[sz]e)\b", re.I)
def task_prompt(text):
    """A labelled test or task prompt: something to do once, never a fact or a preference."""
    m = _TASK_LABEL.match(text or "")
    return bool(m and (re.match(r"\s*(?:demo|qa)?\s*test\b", m.group(0), re.I) or _TASK_VERB.match((text or "")[m.end():])))


def extract(text, user=None):
    """First-party durable statements only. Apply the same rules to the regex fallback."""
    from .chat_capture import addressed_to, eligible
    if not eligible(text) or addressed_to(text) not in {"", "me", "my business", "our business"}: return []
    out = []
    if not text or len(text) > 4000 or scenario(text) or _TASK_LABEL.match(text): return out
    if re.search(r"(?i)\b(?:out of ideas|brainstorm(?:ing)?|(?:I am|I'm|we are|we're|team is) stuck)\b|(?:^|[,.!]\s*)help\b", text):
        return out
    from .chat_capture import facts
    structured = facts(text)
    out.extend(("preference" if k.startswith("pref:") else "fact", v, k) for k,v in structured.items())
    if task_prompt(text): return out
    style_only = None
    for s in _sentences(text):
        if structured and facts(s): continue
        if s.endswith("?") or _Q.match(s) or _QMID.search(s) or _secret(s): continue
        from . import memory_facts as _mf
        goal = _mf.GOAL_SCOPE.match(s)
        if goal and len(s[goal.end():].strip()) >= 3:
            from . import whose_fact
            # A named scope in "my goal for X is ..." belongs to this goal.
            # Keep the client boundary for a known CRM subject or a client's own goal.
            subject = whose_fact.owner(user, s)
            if not subject or (goal["scope"] and subject[0].startswith("name:")
                               and not re.search(r"(?i)\b(?:client|customer|prospect|student)\b", goal["scope"])):
                frag = _clean(s.rstrip(" .,;:!"), 240)
                out.append(("goal", frag[0].upper() + frag[1:], _mf.storage_key(frag)))
            continue
        for kind, rx in (("goal", R_GOAL), ("progress", R_PROG), ("preference", R_PREF), ("fact", R_MY), ("fact", R_IAM)):
            m = rx.search(s)
            if not m: continue
            if kind == "goal":   # A6.1: "we want to hit £427K with this for Acme" is Acme's target
                from . import whose_fact
                if whose_fact.owner(user, s): break
            frag = _clean(m.group(0).rstrip(" ,;:"), 240)
            key = None
            if kind == "fact" and rx is R_MY:   # the same key as a fact the member asked to remember, so one replaces the other
                from . import memory_facts as _mf
                key = _mf.storage_key(frag) or "my " + _mf.norm(m.group(1))
            if kind == "goal":
                from . import memory_facts as _mf
                key = _mf.storage_key(frag) or "goal"
            out.append((kind, frag[0].upper() + frag[1:], key)); break
        else:
            # upgrade round D: a standing writing rule said plainly ("Keep it short.", "No emojis please.") in a message that asks for nothing.
            # In a message that also asks for something ("write a post. keep it short") it is an instruction for that one piece, not a rule for ever.
            if style_only is None:
                try:
                    from . import member_style as _ms
                    style_only = _ms.enabled() and not any(x.endswith("?") or _Q.match(x) or _QMID.search(x) for x in _sentences(text))
                except Exception: style_only = False
            if style_only and _ms.is_rule(s): out.append(("preference", _clean(s.rstrip(" .,;:!"), 240), None))
    return out[:6]

def _their_figures(reply, said):
    """A6.1: a recap of our own answer keeps no money figure the member didn't type. Saved, it came back in a later chat as if it were theirs.
    B8: the same goes for a rate or a count of calls, leads or sales, so an example number never turns into their number."""
    from . import example_numbers, whose_fact
    from .turn_evidence import magnitude
    have = {v for t in said for _, v in whose_fact.figures(t)}
    typed = {magnitude(n) for t in said for n in re.findall(r"\d[\d,]*(?:\.\d+)?", t or "")}
    return " ".join(s for s in re.split(r"(?<=[.!?])\s+|\n+", reply or "") if all(v in have for _, v in whose_fact.figures(s))
                    and not example_numbers._made_up(s, lambda n: magnitude(n) in typed))


def clean_summary(text):
    text = re.sub(r"(?i)\b(?:then tell the most similar\s+)?(?:Takeaways|General best practice|General advice)\s*:\s*[;:.]*\s*", "", text)
    return text.strip(" ;:")


def _summary(turn):
    msgs = db.q("SELECT role, text, meta FROM messages WHERE thread_id=? ORDER BY id", (turn.tid,))
    from . import member_context
    msgs = [m for m in msgs if member_context.usable_message(json.loads(m["meta"] or "{}"))]
    personal = [m for m in msgs if member_context.same_client(json.loads(m["meta"] or "{}"), None)]
    mixed = len(personal) != len(msgs)
    msgs = [m for m in personal if not scenario(m["text"])]
    us = [m["text"] for m in msgs if m["role"] == "user" and m["text"]]
    title = (db.q("SELECT title FROM threads WHERE id=?", (turn.tid,), one=True) or {}).get("title") or "Chat"
    if mixed or scenario(title): title = "Chat"
    first = _clean(re.sub(r"\[Attached[^\]]*\][\s\S]*", "", us[0] if us else turn.user_text or ""), 140)
    last = _clean(re.sub(r"\[Attached[^\]]*\][\s\S]*", "", us[-1] if us else turn.user_text or ""), 140)   # v5 P2-1: the member's own latest words
    from . import member_face
    who = (getattr(turn, "user", None) or {}).get("username")
    saved = [r["text"] for r in list_(who, MEMBER_SAID, 200)] if who else []
    reply = _clean(_their_figures(member_face.presentation(turn.text or ""), us + saved), 480)
    reply = clean_summary(reply)
    d = time.strftime("%d %b %Y", time.localtime())
    s = f"Chat \"{_clean(title, 60)}\" ({d}, {len(us)} message{'s' if len(us) != 1 else ''} from you): you asked \"{first}\""
    if last and last != first: s += f"; latest: \"{last}\""
    if reply and not re.match(r"^\W*(?:undefined|null|NaN|None|\[object Object\])?\W*$", reply): s += f"; I answered: {reply}"
    return _own_words(s)

def after_turn(turn, status="done"):
    """Called when a chat turn finishes (agent.Turn.finish). Never raises.
    Audit 596 item 35: a turn whose text reads like a password, key or card number used to end in a printed traceback, because the
    chat summary (which quotes the member) was refused by save() and nothing caught it here. Every automatic save below now goes
    through _auto(): a refused one is skipped (nothing secret-like is stored; save() has already written its audit line) and the
    turn logs ONE line naming the kinds skipped and the chat, never the text."""
    from . import member_context
    if member_context.PRIVATE_TURN.get(): return
    refused = []
    def _auto(user, kind, text, source="auto", tid=None, key=None):
        if kind == "deliverable" and scoped: source = PASTED_SOURCE
        try: return save(user, kind, text, source, tid, key)
        except SecretRefused: refused.append(kind)
        except ValueError: pass   # nothing worth keeping (too short): same as before for the extracted facts
        return None
    try:
        u = (turn.user or {}).get("username") if isinstance(turn.user, dict) else None
        if not u or status == "stopped" or not getattr(turn, "tid", None): return
        from . import member_context
        if member_context.FOR_CLIENT.get() or getattr(turn, "discard_context", False): return
        txt = getattr(turn, "user_text", "") or ""
        from . import chat_capture
        if scenario(txt) or chat_capture.NOT_OWN.search(txt) or chat_capture.private(turn.tid, txt) or any(
                chat_capture.NO_SAVE_MEMORY.search(line) for line in member_context.THREAD_SAID.get()):
            return
        if re.match(r"^\s*(?:remember|forget)\b", txt, re.I): return   # explicit memory commands are handled by agent_memory
        evs = getattr(turn, "events", []) or []
        tools = {e.get("tool") for e in evs if e.get("tool")}
        # A request about a named offer belongs in Past Chats and the Library. Keep
        # those links discoverable without making them evidence for another chat.
        scoped = bool(getattr(turn,"scoped_draft",False) or re.search(
            r"\b(?:draft|write|create|build|rewrite|critique|generate|brainstorm|make me|review this|design|"
            r"for (?:my |this |a )?(?:client|prospect)|give me \d+ (?:short )?(?:hooks?|headlines?))\b",txt,re.I))
        pasted = scoped or is_pasted(txt, tools)
        extracted = [] if is_pasted(txt, tools) else extract(txt, u)
        if extracted:
            for kind, t, key in extracted:
                if key in getattr(turn, "captured_keys", set()): continue
                if not scoped or key and (key.startswith("pref:") or key in ("price","offer","audience","tools","location","budget")):
                    _auto(u, kind, t, "auto", turn.tid, key)
        if "coach" in tools and turn.text and not scoped:
            from . import member_face, display_request as _dr
            gist = _dr.gist(clean_summary(member_face.presentation(turn.text)))
            if len(gist) >= 20:
                _auto(u, "coaching", f"Coaching ({time.strftime('%d %b %Y')}): you asked \"{_clean(txt, 140)}\". Gist: {gist}",
                      "auto", turn.tid, key=f"coach:{turn.tid}")
        for e in evs:
            if e.get("t") == "deliverable" and e.get("id"):
                _auto(u, "deliverable", f"{_clean(e.get('title') or (str(e.get('skill') or 'deliverable').replace('_', ' ').title()), 90)}",
                     "auto", turn.tid, key=f"dl:{e['id']}"); continue
            if e.get("t") != "card": continue
            if e.get("kind") == "site" and isinstance(e.get("site"), dict):
                s = e["site"]; link = ((s.get("published") or {}).get("url")) or s.get("url") or s.get("preview") or (f"/sites/{s['slug']}" if s.get("slug") else "")
                label = "Landing page" if s.get("kind")=="vsl" and "landing" in str((s.get("pages") or [{}])[0]).lower() else s.get("kind") or "Page"
                _auto(u, "deliverable", f"{label}: {_clean(s.get('title') or s.get('name') or s.get('slug') or 'funnel page', 80)} {link}".strip(), "auto", turn.tid,
                     key="site:" + str(s.get("slug") or link))
            elif e.get("kind") in ("creative_set", "deck_design") and e.get("id"):   # upgrade round D: the new builders write to memory too
                what = "Ad creative set" if e["kind"] == "creative_set" else "Slide deck design"
                _auto(u, "deliverable", f"{what}: {_clean(e.get('title') or what, 90)}", "auto", turn.tid, key=f"{e['kind']}:{e['id']}")
            elif e.get("kind") == "brand_kit":
                _auto(u, "deliverable", "Brand kit saved" + (f" for {_clean(e.get('client'), 60)}" if e.get("client") else "") + " (colours, fonts, logo, voice)", "auto", turn.tid, key="brand_kit:" + str(e.get("client") or "me"))
            elif e.get("kind") == "review":
                _auto(u, "deliverable", f"Review of your {e.get('type_label') or 'work'}: " + (f"score {e.get('score')}/100" if e.get("score") is not None else "no score (too little shown to check)") + f". {_clean(e.get('summary'), 160)}", "auto", turn.tid)
        # A memory read must not create a second copy of a fact that survives its deletion.
        from . import agent
        if not scoped and not tools and not extracted and not _secret(txt):
            return
        if agent.RECALL.search(txt) or any(e.get("kind") == "memory" and e.get("title") != "Saved to your memory" for e in evs):
            return
        _auto(u, "conversation", _recap(_summary(turn)), PASTED_SOURCE if pasted and not getattr(turn,"att_kinds",None) else "auto", turn.tid, key=f"thread:{turn.tid}")
    except Exception:
        import traceback; traceback.print_exc()   # a real fault (not a refused secret) still shows itself
    finally:
        if refused:
            try: _LOG.warning("after_turn: %d automatic memory save(s) skipped for chat %s (secret-like text, nothing stored): %s",
                           len(refused), getattr(turn, "tid", None), ", ".join(sorted(set(refused))))
            except Exception: pass

# ---------------- retrieval ----------------
def _score(q, t):
    from .agent_memory import _toks
    return len(q & set(_toks(t)))

def relevant(user, text, kinds, k=4, exclude_tid=None, min_hits=1):
    from .agent_memory import _toks
    q = set(_toks(text))
    from . import memory_facts
    rows = [r for r in memory_facts.newest(memory_facts.own(list_(user, kinds, 800)[::-1]))[::-1] if not (exclude_tid and r["thread_id"] == exclude_tid and r["kind"] == "conversation")
            and r.get("source") != PASTED_SOURCE]   # t988u: a chat about someone else's pasted words is never context for an answer
    rows = [{**r, "text": _recap(r["text"])} if r["kind"] == "conversation" else r for r in rows]
    sc = [(_score(q, r["text"]), r) for r in rows] if q else []
    sc = [x for x in sc if x[0] >= min_hits]
    sc.sort(key=lambda x: (-x[0], -x[1]["at"]))
    from . import turn_evidence, whose_fact
    proof = turn_evidence.CURRENT.get(); other = proof.foreign if proof is not None else whose_fact.foreign(user)
    return [{**r, "text": whose_fact.redact(r["text"], other)} if other else r for _, r in sc[:k]]

RULES_LIMIT = 600   # chars of the prompt budget reserved for the member's own standing rules (opt-outs / limits)
def constraints(user, limit=8):
    """The member's OWN standing rules: live fact / preference / goal / progress rows that rule something out or cap it ('never text leads',
    'I don't do cold calls', 'max ad budget £50/day'), newest first, with provenance. Strictly this username in the bound workspace
    database (list_ filters by username; db.path() is the tenant's). These go into every generation prompt and are protected clauses for
    the meaning guard (meaning_guard.honour), so a generated answer never recommends what the member ruled out."""
    if not user: return []
    from .client_memory import active_facts
    scoped = active_facts(user)
    if scoped is not None:
        from . import meaning_guard
        return [{"id": k, "text": v, "kind": "fact", "provenance": "client"} for k, v in scoped.items()
                if meaning_guard.is_constraint(v)][:limit]
    try:
        from . import meaning_guard as _mg
        rows = [r for r in list_(user, ABOUT, 400) if _mg.is_constraint(r["text"])]
    except Exception:
        return []
    return [{"id": r["id"], "text": r["text"], "kind": r["kind"], "provenance": r["provenance"]} for r in rows[:limit]]

# live 300 (b03ed11a): the saved "What feels stuck: people register but don't show up" was put into every prompt, so "why are my ads not
# converting", "which offer should I lead with" and "what can you do" were all answered about show rate. A saved PROBLEM line reaches a
# prompt only when the question is about what is stuck / what to fix, or shares two or more of its own words.
_PROBLEM = re.compile(r"^\s*(?:what(?:'s|\s+is)?\s+(?:feels?\s+)?(?:stuck|broken|not\s+working|holding\s+(?:me|us|you)\s+back)|"
                      r"(?:my|our|your|the)?\s*(?:biggest\s+|main\s+|current\s+)?(?:bottleneck|challenge|struggle|problem|stuck\s+point|sticking\s+point))\s*[:\-–]", re.I)
_WANTS_PROBLEM = re.compile(r"\b(?:bottleneck|stuck|what\s+should\s+i\s+(?:fix|focus|work|do)|what(?:'s|\s+is)\s+(?:my\s+)?(?:next|priority|biggest|main)|where\s+(?:do|should)\s+i\s+start|"
                            r"what\s+(?:do\s+i|to)\s+(?:fix|do)\s+(?:first|next)|plan\s+my|what'?s\s+holding|biggest\s+(?:problem|issue|challenge)|diagnos\w+)\b", re.I)
_GENERIC = {"people", "person", "clients", "client", "leads", "lead", "customers", "business", "getting", "enough", "more", "much", "many", "they", "them", "their", "dont", "don't",
            "cant", "can't", "that", "this", "with", "from", "have", "need", "want", "just", "really", "still", "month", "week", "time", "work", "working", "good", "make", "making"}


def bears_on(fact, question):
    """False only for a saved problem line that the question is not about."""
    f = str(fact or "")
    if not _PROBLEM.match(f): return True
    q = str(question or "")
    if _WANTS_PROBLEM.search(q): return True
    try:
        from .agent_memory import _toks
        shared = set(_toks(q)) & set(_toks(re.split(r"[:\-–]", f, maxsplit=1)[-1]))
        plain = lambda s: {w[:-1] if len(w) > 4 and w.endswith("s") else w for w in re.findall(r"[a-z']{4,}", s.lower())} - _GENERIC
        return len(shared) >= 2 or bool(plain(q) & plain(f.split(":", 1)[-1]))   # "how do i improve my show rate" is about the saved no-show problem
    except Exception: return True


def context_for(user, text, tid=None, limit=1600):
    """Profile-to-generator interface: {'block': <same text block() returns>, 'ids': [row ids the block used], 'constraints': [rule texts],
    'provenance': [{id, kind, source, timestamp, version}]} so a generator can log which memories shaped an answer. Only live rows (never
    superseded or deleted) of THIS member are ever used. The member's standing rules (constraints()) always come first, within RULES_LIMIT,
    whatever the message is about; the rest is relevance-ranked within `limit`. '' / [] when there's nothing."""
    empty = {"block": "", "ids": []}   # nothing to use: same shape as before (callers read constraints / provenance with .get)
    try:
        if not user: return empty
        rules, rn, rule_rows = [], 0, []
        for c in constraints(user):
            l = f"- [{c['kind']} #{c['id']}] {c['text'][:200]}"
            if rn + len(l) > min(RULES_LIMIT, limit): break
            rules.append((c["id"], l)); rule_rows.append(c); rn += len(l) + 1
        from . import member_context
        if member_context.FOR_CLIENT.get() or scenario(text):
            if not rules: return empty
            return {"block": "MEMBER RULES (standing limits only):\n" + "\n".join(l for _, l in rules),
                    "ids": [i for i, _ in rules], "constraints": [r["text"] for r in rule_rows], "provenance": rule_rows}
        rule_ids = {i for i, _ in rules}
        about = [r for r in relevant(user, text, ABOUT, k=6) if r["id"] not in rule_ids]
        goals = [r for r in list_(user, ["goal"], 4) if r not in about and r["id"] not in rule_ids]
        prefs = [r for r in list_(user, ["preference"], 6) if r not in about and r["id"] not in rule_ids]   # preferences apply to everything
        about, goals, prefs = [[r for r in rs if bears_on(r["text"], text)] for rs in (about, goals, prefs)]   # live 300: a saved problem never steers an unrelated answer
        from . import offer_scope
        past = relevant(user, text, ["conversation", "deliverable"], k=3, exclude_tid=tid, min_hits=2)
        past = [r for r in past if offer_scope.related_history(text, r["text"])]
        from .chat_capture import CORE, canonical
        core = [r for r in list_(user, ["fact"]) if canonical(r["key"]) in CORE and r["id"] not in rule_ids][:6]
        about = core + [r for r in about if r not in core]
        if offer_scope.unrelated(text):
            about, goals, prefs, past = [], [], [], []
        elif offer_scope.specific(text):
            about, goals, prefs, past = [[r for r in rows if offer_scope.matches_topic(text, r["text"])]
                                         for rows in (about, goals, prefs, past)]
        from . import member_context, chat_capture
        overrides = {} if offer_scope.unrelated(text) else chat_capture.thread_overrides(text)
        if offer_scope.specific(text):
            overrides = {k: v for k, v in overrides.items() if offer_scope.matches_topic(text, v)}
        if overrides:
            def superseded(row):
                if canonical(row["key"]) in overrides:
                    return True
                # Older explicit remembers can predate canonical schedule keys.
                return "pref:schedule" in overrides and "pref:schedule" in chat_capture.facts(row["text"])
            stale = {r["id"] for r in list_(user, ABOUT, 400) if superseded(r)}
            rules = [(i, line) for i, line in rules if i not in stale]
            rule_rows = [r for r in rule_rows if r["id"] not in stale]
            about, prefs = [[r for r in rows if r["id"] not in stale] for rows in (about, prefs)]
            past = []
        told = [(0, "Current thread overrides older memory: " + v) for v in overrides.values()] + [(r["id"], f"- [{r['kind']}] {r['text']}") for r in about + goals + prefs]
        earlier = [(r["id"], f"- [past {r['kind']}, {time.strftime('%d %b', time.localtime(r['at']))}] {r['text']}") for r in past]
        if not told and not earlier and not rules: return empty
        def fit(ls, n0):
            out, n = [], n0
            for i, l in ls:
                if n + len(l) > limit: break
                out.append((i, l)); n += len(l) + 1
            return out, n
        t_out, n = fit(told, rn); e_out, _ = fit(earlier, n)
        # fix3: past coaching gists are the ASSISTANT's earlier advice, not facts the member gave. Labelled apart, so answers stop saying
        # "from what you told me before, your offer is priced by working backwards..." (that was our own earlier answer).
        parts = []
        if rules: parts.append("MEMBER RULES (this member's own standing opt-outs and limits, from their saved memory; always honour them: never suggest, "
                               "draft or plan anything they rule out, and never exceed a cap they set):\n" + "\n".join(l for _, l in rules))
        if t_out: parts.append("MEMBER MEMORY (what this member told you in earlier chats; true for them; use their exact figures; when you rely on one of "
                               "these say 'from what you told me before' at most once; never invent memories. Answer the question that was asked: use a memory only "
                               "where it bears directly on that question, and never turn the answer towards a saved problem or goal the member didn't ask about):\n" + "\n".join(l for _, l in t_out))
        if e_out: parts.append("EARLIER CHATS (context only: advice YOU gave or things you built before. Never present these as something the member told you, "
                               "don't repeat that advice unless asked; mention a past build only if it helps. The niche or audience named in a past build or chat "
                               "was for that one request only: it is NOT the member's own business, which comes from their profile and MEMBER MEMORY):\n" + "\n".join(l for _, l in e_out))
        used = rules + t_out + e_out
        rows = {r["id"]: r for r in rule_rows + about + goals + prefs + past}
        prov = [{"id": i, "kind": rows[i].get("kind"), **{k: (rows[i].get("provenance") or {}).get(k) for k in ("source", "timestamp", "version", "thread")}}
                for i, _ in used if i in rows]
        return {"block": "\n\n".join(parts), "ids": [i for i, _ in used], "constraints": [c["text"] for c in rule_rows], "provenance": prov}
    except Exception:
        return empty

def block(user, text, tid=None, limit=1600):
    """Bounded prompt block: what the member told us (facts, preferences, goals, progress), plus the past chats, coaching and deliverables
    that match this message. '' when there's nothing. Each line is tagged so the model can say where it came from."""
    return context_for(user, text, tid, limit)["block"]

LAST_TIME = re.compile(r"\b(?:what did (?:we|i) (?:talk|chat) about|last (?:time|chat|session)|(?:our|my) (?:past|previous|last|earlier) (?:chats?|conversations?|sessions?)|what (?:do|did) you remember(?: about me)?|what have we (?:done|worked on))\b", re.I)
_DL_REF = re.compile(r"\s*\(deliverable #(\d+), /api/[^)\n]{0,40}?/deliverables/\d+\)")
def _shown(text):
    """14 Dec real-user round: "what did we do last time" listed each saved piece with its raw address, which the name scrub then broke
    ("/api/the programme/deliverables/12"), and a review with nothing to score read "score None/100". The member gets a link that opens
    the piece, and the plain words for an unscored review (rows saved before this fix included)."""
    t = _DL_REF.sub(lambda m: f" ([open it](#/deliverables?id={m.group(1)}))", str(text or ""))
    return t.replace("score None/100", "no score (too little shown to check)")

_SUBJECT = re.compile(r"\b(?:remember|know|recall|have|got|saved|talk(?:ed)?|chat(?:ted)?|discuss(?:ed)?|sa(?:y|id)|do(?:ne)?|time|decid\w+|agree\w*)\b[^?.!\n]{0,40}?\b(?:about|on|regarding|for|with)\s+(?P<s>[^?.!\n]{2,80})", re.I)
_NO_SUBJECT = re.compile(r"^(?:me|us|it|this|that|them|here|you|my\s+business|our\s+business|last\s+time|today|yesterday|(?:my|our)\s+(?:last|past|previous|earlier)\b.*)\W*(?:please|again|so far)?\W*$", re.I)
def subject(text):
    """What a "what do you remember about ..." question is about, or "" when it is about everything."""
    m = _SUBJECT.search(str(text or "")); s = re.sub(r"\s+", " ", m["s"]).strip() if m else ""
    s = re.sub(r"\s*\b(?:last|this|the\s+other)\s+(?:time|week|month|chat|session|day)\b|\s*\b(?:yesterday|today|before|earlier|again|please)\b", "", s, flags=re.I).strip()
    return "" if not s or _NO_SUBJECT.match(s) else s

def recall_answer(user, tid=None, text=""):
    """`text`: the question. One about a named subject is answered with what is saved about that subject and nothing else (item 7)."""
    from . import memory_facts
    from .agent_memory import _toks, items
    from .client_memory import active_facts
    scoped = active_facts(user)
    if scoped is not None:
        return "\n".join(scoped.values()) or "No facts saved for this client yet."
    want = subject(text); q = set(_toks(want)) if want else set()
    fits = lambda r: not q or len(q & set(_toks(_recap(r["text"])))) >= max(1, (len(q) + 1) // 2)
    n = lambda k: 200 if q else k
    conv = [r for r in list_(user, ["conversation"], n(6)) if r["thread_id"] != tid and fits(r)][:4]
    about = [r for r in memory_facts.own(items(user))[::-1] if fits(r)][:8]
    coach = [r for r in list_(user, ["coaching"], n(2)) if fits(r)][:2]; dls = [r for r in list_(user, ["deliverable"], n(4)) if fits(r)][:4]
    recs = [r for r in list_(user, ["recommendation"], n(3)) if fits(r)][:3]
    if not (conv or about or coach or dls or recs): return f"I don't have anything saved about {want}." if q else None
    parts = []
    if about: parts.append("**What you've told me:**\n" + "\n".join(f"- {echo(r['text'])}" for r in about))
    if conv: parts.append("**Our recent chats:**\n" + "\n".join(f"- {_recap(r['text'])}" for r in conv))
    if coach: parts.append("**Recent coaching:**\n" + "\n".join(f"- {r['text']}" for r in coach))
    if dls:
        # Chat renders labelled links. Home and the memory list get plain text and the link separately.
        items = [f"- {_shown(r['text'])}" + (f" [open it]({r['link']})" if r.get("link") else "") for r in dls]
        parts.append("**Things I've built for you:**\n" + "\n".join(items))
    if recs: parts.append("**My recommendations for you:**\n" + "\n".join(f"- {r['text']}" for r in recs))
    return "\n\n".join(parts) + "\n\nYou can see, edit or delete any of this in your memory settings (Office > Memory)."
