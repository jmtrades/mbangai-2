"""LAUNCH_TODAY L-02 (sweep E-07 / NEW-17): template-fallback text never reaches a member's deliverable or anything outbound.

When the AI couldn't write a piece, the roles used to prepend "Template fallback (AI unavailable)..." and save / queue the result. A
member's Offer builder deliverable and a prospect follow-up draft carried it. Now:
- check(text) names why a text must not be saved or queued (fallback text, an empty body, lorem / TODO filler), else None;
- mbang.save refuses a member deliverable that carries fallback text (NoDraft -> the chat step says it didn't finish, nothing saved);
- db.enqueue refuses any queue item that carries it (not queued, audited);
- clean_existing() moves rows already stored with it out of the member's view (reversible: the originals are kept in
  fallback_quarantine) and voids the charge of the run that made them.
Unfilled slots are NOT refused at the queue: drafts deliberately hold a marked slot back for the member to fill before approval
(claim_check / CONTENT_HOLE), and the approval step blocks them."""
from . import plurals as _pl
import json
import re
import time

NO_DRAFT = "I couldn't write this one just now, so nothing was saved and you weren't charged for it. Ask again in a minute."

_FALLBACK = re.compile(r"template fallback|\(ai unavailable\)|ai couldn'?t write this one|assembled from the template material", re.I)
_FILLER = re.compile(r"\blorem ipsum\b|\bTODO\b|\bTBD:|\bFIXME\b")


REMOVED = "This draft couldn't be written, so it was removed. Nothing was sent."


class NoDraft(Exception):
    """The AI couldn't write it and a template must not stand in for it."""


def is_fallback(text):
    return bool(_FALLBACK.search(text or ""))


def check(text):
    """Why this text must not be saved for a member or queued to go out, or None when it may."""
    t = text or ""
    if not t.strip(): return "empty"
    if is_fallback(t): return "fallback"
    if _FILLER.search(t): return "filler"
    return None


def _ensure():
    from . import db
    db.x("CREATE TABLE IF NOT EXISTS fallback_quarantine(id INTEGER PRIMARY KEY, tbl TEXT, row_id INTEGER, data TEXT, ts REAL, UNIQUE(tbl, row_id))")


def clean_existing():
    """One-off, idempotent, reversible: stored deliverables and queue cards with fallback text leave the member's view; the run's
    charge is voided. Returns counts. restore() puts them back."""
    from . import db
    _ensure(); now = time.time(); out = {"deliverables": 0, "queue": 0, "refunded": 0, "runs": 0}
    # C-04: every wording the old fallbacks used, in any status (a rejected card still shows its body)
    pats = ("%(AI unavailable)%", "%AI couldn't write this one%", "%assembled from the template material%", "%Template fallback%")
    anyof = lambda col: "(" + " OR ".join(f"{col} LIKE ?" for _ in pats) + ")"
    try: rows = db.q("SELECT * FROM deliverables WHERE " + anyof("markdown"), pats)
    except Exception: rows = []
    for r in rows:
        if not db.xn("INSERT OR IGNORE INTO fallback_quarantine(tbl, row_id, data, ts) VALUES('deliverables',?,?,?)", (r["id"], json.dumps(dict(r), default=str), now)): continue
        db.x("DELETE FROM deliverables WHERE id=?", (r["id"],)); out["deliverables"] += 1
        if r.get("run_id"): out["refunded"] += _void_run_charge(r["run_id"], r.get("owner"))
        db.audit("system", "fallback_deliverable_removed", f"deliverable:{r['id']}", "L-02: template fallback text, kept in fallback_quarantine")
    try: qs = db.q("SELECT * FROM queue WHERE " + anyof("body") + " AND COALESCE(body,'')!=?", pats + (REMOVED,))
    except Exception: qs = []
    for r in qs:
        db.x("INSERT OR IGNORE INTO fallback_quarantine(tbl, row_id, data, ts) VALUES('queue',?,?,?)", (r["id"], json.dumps(dict(r), default=str), now))
        if r.get("status") in ("pending", "blocked_guardrail", None):
            db.x("UPDATE queue SET status='rejected', decided=?, decided_by='system', note='could not be drafted', body=? WHERE id=?", (now, REMOVED, r["id"]))
        else:   # already decided: keep its status and who decided it, only the body goes
            db.x("UPDATE queue SET body=? WHERE id=?", (REMOVED, r["id"]))
        out["queue"] += 1
        db.audit("system", "fallback_queue_removed", f"queue:{r['id']}", "L-02/C-04: template fallback text")
    out["runs"] = _clean_runs()
    return out


_RUN_NOTE = __import__("re").compile(r"Template(?:\s+fallback)?\s*\(AI unavailable\)\.?\s*", __import__("re").I)
_RUN_GHL = "CRM hand-off needs GHL agency or sub-account admin login"
def _clean_runs():
    """C-04: stored run outputs (the webinar run plan shows its notes) lose the fallback note and the GHL login line. Text only;
    the rest of the output is untouched. Idempotent."""
    from . import db
    n = 0
    try: rs = db.q("SELECT id, output FROM runs WHERE output LIKE ? OR output LIKE ?", ("%(AI unavailable)%", f"%{_RUN_GHL}%"))
    except Exception: rs = []
    for r in rs:
        o = r.get("output") or ""
        new = _RUN_NOTE.sub("", o).replace(_RUN_GHL, "Connect your CRM to hand off attendees.")
        if new != o:
            db.x("UPDATE runs SET output=? WHERE id=?", (new, r["id"])); n += 1
    return n


def _void_run_charge(run_id, username):
    """Refund what the run that produced a fallback was charged (one ledger row per run, ref = run id). Returns credits refunded."""
    from . import db
    try:   # called once per quarantined row (the quarantine insert is the idempotency key), so a refund is never given twice
        from . import credits
        rows = db.q("SELECT amount FROM credit_ledger WHERE ref=? AND amount<0 AND kind NOT IN ('grant','no_charge','adjust','refund')", (str(run_id),))
        total = round(-sum(float(r["amount"] or 0) for r in rows), 2)
        if total > 0: credits.grant(total, by="system", why=f"Credits given back: a draft that couldn't be written (run {run_id})")
        return total
    except Exception:
        return 0


def restore(tbl, row_id):
    """Undo clean_existing for one row (owner tooling)."""
    from . import db
    _ensure()
    r = db.q("SELECT data FROM fallback_quarantine WHERE tbl=? AND row_id=?", (tbl, row_id), one=True)
    if not r: return False
    d = json.loads(r["data"])
    if tbl == "deliverables":
        cols = list(d); db.x(f"INSERT OR REPLACE INTO deliverables({','.join(cols)}) VALUES({','.join('?' * len(cols))})", tuple(d[c] for c in cols))
    elif tbl == "queue":
        db.x("UPDATE queue SET status=?, decided=NULL, decided_by=NULL, note=NULL, body=? WHERE id=?", (d.get("status") or "pending", d.get("body"), row_id))
    db.x("DELETE FROM fallback_quarantine WHERE tbl=? AND row_id=?", (tbl, row_id))
    return True


def clean_all():
    """clean_existing in every workspace database (startup, background thread). Idempotent."""
    from . import db, tenancy
    from .agent_schedules import _contexts
    total = {"deliverables": 0, "queue": 0, "refunded": 0, "runs": 0}
    errs = {}
    for kind, c in _contexts():
        try:
            with (db.use(c) if kind == "db" else tenancy.use(c)):
                for k, v in clean_existing().items(): total[k] = total.get(k, 0) + v   # t984u: clean_existing also returns "runs"; the missing key raised KeyError per workspace at every start
        except Exception as e:
            errs[type(e).__name__] = errs.get(type(e).__name__, 0) + 1
    _note_errors(errs)
    return total


CLEAN_ERR_EVERY_S = 86400


def _note_errors(errs):
    """t985u: this job runs at every start (several deploys an hour) over every workspace, and wrote one audit row per workspace per
    start: dozens of 'Fallback Clean Error / KeyError' rows in a minute. Now ONE row per run, naming how many workspaces failed, and
    not again within a day for the same error. Never raises."""
    if not errs: return False
    from . import db
    detail = ", ".join(f"{k} x{v}" for k, v in sorted(errs.items())); kinds = ",".join(sorted(errs))
    try:
        if db.q("SELECT 1 FROM audit WHERE action='fallback_clean_error' AND target=? AND ts>? LIMIT 1", (kinds, time.time() - CLEAN_ERR_EVERY_S), one=True):
            return False
        db.audit("system", "fallback_clean_error", kinds, f"{_pl.n(sum(errs.values()), 'workspace')}: {detail}"); return True
    except Exception: return False
