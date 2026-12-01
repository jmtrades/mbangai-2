"""agentichard-v1: one safety layer for every flow that DOES something for a member (approvals, deliveries, bookings, publishes,
follow-ups, schedules, agent tools).

* Typed errors: ActionError(code, message, status, retry) -> {"detail", "code", "retry"} (plain words, never a stack trace,
  never an exception class name or provider text shown to a member; the detail goes to the audit log / errors.jsonl only).
* Confirmations: confirm(row) says exactly what happened, what's waiting for approval and what happens next.
* Graceful recovery: safe_deliver() never lets a delivery failure escape. The approved draft is kept, the queue item is marked
  delivery_failed (saved state), the owner gets an in-app alert, and POST /api/queue/{id}/retry-delivery tries it once more.
* once(key): an atomic "run this side effect at most once" claim, shared by the 3 workers (SQLite primary key).
* Idempotency-Key: every mutating /api/ and /t/ request may carry one; a repeat returns the first answer (see app._idem_mw).
Nothing here sends anything: deliveries still go through the existing per-channel gates (mock unless every live gate is open)."""
from . import swallowed as _sw   # audit 596beae5 item 31: swallowed exceptions on outbound paths are logged
import hashlib, json, re, time
from . import db

class ActionError(Exception):
    """A planned, explainable failure of an action. `message` is member-safe; `internal` is for logs only."""
    def __init__(self, code, message, status=400, retry=False, internal=""):
        super().__init__(message); self.code, self.message, self.status, self.retry, self.internal = code, message, status, retry, internal
    def body(self): return {"detail": self.message, "code": self.code, "retry": self.retry}

# ---------------------------------------------------------------- once(): at-most-once side effects across workers
ONCE = "CREATE TABLE IF NOT EXISTS action_once(key TEXT PRIMARY KEY, at REAL, by TEXT)"
def once(key, by="system"):
    """True exactly once per key in this workspace DB (atomic INSERT OR IGNORE); False for every repeat."""
    db.x(ONCE)
    return db.xn("INSERT OR IGNORE INTO action_once(key, at, by) VALUES(?,?,?)", (str(key)[:200], time.time(), str(by)[:60])) == 1

# ---------------------------------------------------------------- member-safe error text
_PLAIN = [(re.compile(r"timed? ?out|timeout", re.I), "the service took too long to answer", True),
          (re.compile(r"\b(?:401|403)\b|unauthori[sz]ed|forbidden|invalid (?:token|key)|expired token", re.I), "the connected account refused it (its sign-in may have expired)", False),
          (re.compile(r"\b429\b|rate.?limit|too many", re.I), "the service is busy right now", True),
          (re.compile(r"\b5\d\d\b|unavailable|connection|refused|reset by peer|network|dns", re.I), "the service couldn't be reached", True),
          (re.compile(r"guardrail|blocked", re.I), "the safety check held it", False),
          (re.compile(r"no .*keys|not connected|missing|vault", re.I), "that channel isn't connected yet", False)]
def plain(exc):
    """(reason, retryable) in plain words for any exception; never the class name, a path, a token or provider text."""
    t = f"{type(exc).__name__} {exc}"
    if isinstance(exc, ActionError): return exc.message, exc.retry
    if type(exc).__name__ == "ProviderError" and getattr(exc, "plain", None):   # S13: the provider's definite answer, already plain and safe to show
        return str(exc.text).rstrip("."), bool(exc.retry)
    if isinstance(exc, ValueError) and str(exc).startswith("GoHighLevel ") and "so nothing was" in str(exc): return str(exc).rstrip("."), False   # S12
    for rx, why, retry in _PLAIN:
        if rx.search(t): return why, retry
    return "something went wrong while doing it", True

def _meta(row):
    m = row.get("meta")
    if isinstance(m, str):
        try: m = json.loads(m or "{}")
        except Exception: m = {}
    return dict(m or {})

# ---------------------------------------------------------------- safe delivery + retry
# ---------------------------------------------------------------- never-contact: addresses nothing may ever be sent to
_ADDR = re.compile(r"[^\s<>,;\"']+@[^\s<>,;\"']+")
def _canon(e):
    e = (e or "").strip().lower(); u, _, d = e.partition("@")
    return f"{u.split('+')[0].replace('.', '') if d in ('gmail.com', 'googlemail.com') else u.split('+')[0]}@{'gmail.com' if d == 'googlemail.com' else d}"
def never_contact(addr):
    """True when any address in `addr` is on the box-wide never-contact list (owner's own addresses), the workspace's
    never-invite list or the email suppression list. Fails closed: a broken settings read still blocks the fixed list."""
    found = {_canon(a) for a in _ADDR.findall(str(addr or ""))}
    if not found: return False
    from .live.gcal import NEVER_INVITE
    bad = {_canon(a) for a in NEVER_INVITE}
    try:
        from . import settings
        bad |= {_canon(a) for a in [*(settings.get("calendar_blocked_attendees", []) or []), *(settings.get("ex_email_suppress", []) or [])] if "@" in str(a)}
    except Exception: _sw.note("action_safety.never_contact")
    if found & bad: return True
    try:   # g21: a contact erased from this workspace (or a deleted member) stays suppressed by its salted hash
        from .erasure import is_erased
        return any(is_erased(a) for a in found)
    except Exception: _sw.note("action_safety.never_contact"); return False

def safe_deliver(row, fn, label, by="owner"):
    """Run an approved item's delivery once. Success -> delivery text; failure -> saved state + owner alert + plain message."""
    qid = row["id"]; m = _meta(row)
    try:
        if never_contact(row.get("recipient")):   # agentichard H7: even an approved item never reaches a never-contact address
            raise ActionError("never_contact", "that address is on your never-contact list, so it was not sent", 409, retry=False)
        out = fn(row)
        m.pop("delivery_failed", None)
        if isinstance(out, dict):   # an explicit outcome (delivery_bridge): only sent=True is recorded as contact; the rest is delivery_held
            from .delivery_bridge import record
            record(m, out); txt = str(out.get("text") or "")
        else:
            txt = str(out); m["delivery"] = {"ok": True, "at": time.time(), "text": txt[:300]}
        db.x("UPDATE queue SET meta=? WHERE id=?", (json.dumps(m), qid))
        db.audit(by, "delivery_done" if not isinstance(out, dict) or out.get("sent") else "delivery_held", f"queue:{qid}", f"{label}: {txt[:160]}")
        if isinstance(out, dict): return {"ok": True, "text": txt, "sent": bool(out.get("sent")), "state": out.get("state")}
        return {"ok": True, "text": txt}
    except Exception as e:
        why, retry = plain(e)
        f = m.get("delivery_failed") or {}; f = {"at": time.time(), "reason": why, "retry": retry, "attempts": int(f.get("attempts", 0)) + 1, "label": label}
        m["delivery_failed"] = f
        db.x("UPDATE queue SET meta=? WHERE id=?", (json.dumps(m), qid))
        db.audit(by, "delivery_failed", f"queue:{qid}", f"{label}: {type(e).__name__}: {str(e)[:200]}")   # internal detail: audit only
        try:
            from . import notifications
            notifications.add(by or "owner", f"Not delivered: {(row.get('subject') or label)[:80]}", href="/queue", kind="alert",
                              body=f"{why.capitalize()}. Your approved draft is saved" + ("; tap Retry on the card." if retry else "; fix the connection, then tap Retry."))
        except Exception: _sw.note("action_safety.safe_deliver")
        return {"ok": False, "text": f"NOT SENT: {why}. Your approved draft is saved" + (", tap Retry to try again." if retry else "; trying again as it is won't help."),
                "reason": why, "retry": retry, "attempts": f["attempts"]}

MAX_RETRIES = 5
def retry_allowed(row):
    m = _meta(row); f = m.get("delivery_failed")
    if row.get("status") != "approved": raise ActionError("not_approved", "Only an approved item can be retried. Nothing was sent.", 409)
    if not f: raise ActionError("nothing_to_retry", "This item didn't fail, so there's nothing to retry. Nothing was sent again.", 409)
    if f.get("retry") is False:   # agentichard H9: a permanent refusal (never-contact, guardrail, bad address) is not retried
        raise ActionError("not_retryable", f"This can't be retried: {f.get('reason') or 'it was refused for safety'}. Nothing was sent.", 409, retry=False)
    if int(f.get("attempts", 0)) >= MAX_RETRIES:
        raise ActionError("retry_limit", f"This failed {MAX_RETRIES} times, so I've stopped retrying. The draft is saved; check the connection or send it yourself.", 409)
    return True

# ---------------------------------------------------------------- confirmations
def confirm(row, delivery=None):
    """Plain confirmation for a queue decision: what happened / what's waiting / what's next (+ undo when there is one)."""
    st = row.get("status"); kind = row.get("kind") or ""; m = _meta(row); subj = (row.get("subject") or kind or "this item")[:90]
    d = delivery if isinstance(delivery, dict) else ({"ok": not str(delivery or "").startswith("NOT"), "text": str(delivery or "")} if delivery else None)
    if row.get("already_decided"):
        return {"state": "already", "what_happened": f"Nothing new: '{subj}' was already {st}. I didn't run it again.",
                "waiting_for": None, "next": "Nothing else to do here."}
    if st == "blocked_guardrail":
        flags = [f.get("rule") for f in (m.get("guardrail") or {}).get("flags", [])][:3]
        return {"state": "held", "what_happened": f"Held, not approved: the safety check flagged '{subj}'" + (f" ({', '.join(flags)})" if flags else "") + ".",
                "waiting_for": "you to edit the draft", "next": "Edit it so the flagged part is gone, then approve again."}
    if st == "rejected":
        return {"state": "rejected", "what_happened": f"Rejected '{subj}'. Nothing was sent or changed.", "waiting_for": None,
                "next": "It stays in your queue history; ask me for a new draft any time."}
    if st == "approved":
        if d and not d.get("ok"):
            return {"state": "failed", "what_happened": f"Approved '{subj}', but {d.get('text', 'it did not go through')}",
                    "waiting_for": "you to tap Retry" if d.get("retry", True) else "you to fix what it names",
                    "next": "Nothing was sent. The approved draft is saved on the card.",
                    **({"retry": f"/api/queue/{row['id']}/retry-delivery"} if d.get("retry", True) else {})}   # S13: no Retry button when a retry cannot work
        txt = (d or {}).get("text") or ""
        if "MOCK" in txt.upper() or "mock" in txt or "practice" in txt.lower() or not txt:
            happened = f"Approved '{subj}'. " + ("It ran in practice mode only (mock): nobody outside this app received anything." if txt else "It's marked ready; nothing was sent by the app.")
        elif "LIVE" in txt:
            happened = f"Approved and sent '{subj}': {txt}"
        else: happened = f"Approved '{subj}'. {txt}"
        nxt = {"calendar-invite": "The call is on the calendar once the calendar connection is live; until then it's a practice booking.",
               "funnel-publish": "Your funnel is on its hosted link now. You can unpublish it from the funnel card."}.get(kind,
               "Reverts are in Actions." if kind.endswith("-change") else "You'll see any reply in your inbox.")
        return {"state": "approved", "what_happened": happened, "waiting_for": None, "next": nxt}
    return {"state": st or "pending", "what_happened": f"'{subj}' is waiting for your approval. Nothing has been sent.",
            "waiting_for": "your approval tap", "next": "Approve, edit or reject it in your queue."}

# ---------------------------------------------------------------- Idempotency-Key store (used by app._idem_mw)
IDEM = "CREATE TABLE IF NOT EXISTS idem_keys(k TEXT PRIMARY KEY, fp TEXT, status TEXT, code INTEGER, body TEXT, ctype TEXT, created REAL)"
KEY_RX = re.compile(r"^[A-Za-z0-9_.:-]{8,128}$")
TTL = 24 * 3600
def idem_scope(key, who, method, path): return hashlib.sha256(f"{who}|{method}|{path}|{key}".encode()).hexdigest()
STALE_AFTER = 120
def idem_begin(k, fp):
    """-> ('new', None) | ('replay', row) | ('busy', None) | ('stale', row) | ('mismatch', None) | ('unknown', row)
    Package 41: an in-flight key older than STALE_AFTER is NOT turned back into 'new' (the first try may have reached the provider
    and be about to finish, or have crashed after the send). The caller holds it and tells the person; nothing runs again blind.
    'unknown': the first try ended in a 5xx, so whether the side effect happened is unknown: held the same way."""
    db.x(IDEM)
    now = time.time()
    if db.xn("DELETE FROM idem_keys WHERE k=? AND created<?", (k, now - TTL)): pass
    if db.xn("INSERT OR IGNORE INTO idem_keys(k, fp, status, created) VALUES(?,?,?,?)", (k, fp, "inflight", now)) == 1: return "new", None
    r = db.q("SELECT * FROM idem_keys WHERE k=?", (k,), one=True) or {}
    if r.get("fp") != fp: return "mismatch", None
    if r.get("status") == "done": return "replay", r
    if r.get("status") == "unknown": return "unknown", r
    if r.get("status") == "inflight" and now - (r.get("created") or 0) > STALE_AFTER: return "stale", r
    return "busy", None
def idem_finish(k, code, body, ctype):
    if code >= 500:   # the request may have had its effect before the crash: keep the key as 'unknown' so a repeat is held, not replayed blind
        db.x("UPDATE idem_keys SET status='unknown', code=? WHERE k=?", (code, k)); return
    if body is None or len(body) > 262144: db.x("DELETE FROM idem_keys WHERE k=?", (k,)); return   # nothing storable to replay
    db.x("UPDATE idem_keys SET status='done', code=?, body=?, ctype=? WHERE k=?", (code, body.decode("utf-8", "replace"), ctype, k))
def idem_abort(k): db.x("DELETE FROM idem_keys WHERE k=?", (k,))
