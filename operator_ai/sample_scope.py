"""vslfunnel (t228u): builds made in the shared sample workspace are private to the visitor who made them and expire.

Every sample visitor signs in as the same example account, so without this one visitor's chats, deliverables and pages
were listed for every other visitor. Each sample session gets a visitor id (a hash of its session token, set by the
app middleware); anything a sample session creates is recorded here and is visible only to that visitor, for
OPERATOR_SAMPLE_BUILD_TTL_H hours (default 24). The seeded example content is never in this table, so it stays
visible to everyone and is never deleted. Outside the sample workspace this module does nothing."""
import contextvars, hashlib, os, time
from . import db, tenancy

SAMPLE_TID = "sample-studio"
SV = contextvars.ContextVar("opai_sample_visitor", default=None)
def ttl(): return float(os.environ.get("OPERATOR_SAMPLE_BUILD_TTL_H", "24") or 24) * 3600

def visitor_for(token): return hashlib.sha256(("opai-sample|" + (token or "")).encode()).hexdigest()[:16]
def in_sample():
    t = tenancy.current() or {}; return t.get("id") == SAMPLE_TID

def _init(): db.x("CREATE TABLE IF NOT EXISTS sample_owned(kind TEXT, ref TEXT, sv TEXT, created REAL, PRIMARY KEY(kind, ref))")

def own(kind, ref):
    """Record that the current sample visitor made this (thread / deliv / site). No-op outside the sample workspace."""
    if not in_sample(): return
    try: _init(); db.x("INSERT OR REPLACE INTO sample_owned(kind,ref,sv,created) VALUES(?,?,?,?)", (kind, str(ref), SV.get() or "", time.time()))
    except Exception: pass

def hidden(kind):
    """Refs of this kind the current visitor must not see: other visitors' builds, and anything past its expiry."""
    if not in_sample(): return set()
    try:
        _init(); me = SV.get() or "\0"
        return {r["ref"] for r in db.q("SELECT ref FROM sample_owned WHERE kind=? AND (sv<>? OR created<?)", (kind, me, time.time() - ttl()))}
    except Exception: return set()

def visible(kind, ref): return str(ref) not in hidden(kind)

def purge_expired():
    """Delete expired visitor builds in the sample workspace (seeded examples are never in sample_owned). Call inside it."""
    if not in_sample(): return 0
    _init(); cut = time.time() - ttl(); n = 0
    rows = db.q("SELECT kind, ref FROM sample_owned WHERE created<?", (cut,))
    for r in rows:
        try:
            if r["kind"] == "thread":
                db.x("DELETE FROM messages WHERE thread_id=?", (int(r["ref"]),)); db.x("DELETE FROM threads WHERE id=?", (int(r["ref"]),))
            elif r["kind"] == "deliv": db.x("DELETE FROM deliverables WHERE id=?", (int(r["ref"]),))
            elif r["kind"] == "site":
                import shutil
                from . import sites
                d = sites.root() / r["ref"]
                if d.is_dir() and r["ref"].isalnum(): shutil.rmtree(d, ignore_errors=True)
            db.x("DELETE FROM sample_owned WHERE kind=? AND ref=?", (r["kind"], r["ref"])); n += 1
        except Exception: pass
    return n
