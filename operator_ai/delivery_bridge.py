"""Phase 1: the approved-draft delivery bridge (email).

Before this, an approved email draft from the member-facing agents (webinar and VSL funnel reminders, sales and lead follow-ups,
onboarding welcomes, accountability nudges, follow-up sequences, fulfilment client reports, flow email steps, lead-magnet follow-ups)
was only marked "ready for manual sending". Now app._run_delivery hands it here after the person's own tap on the queue card, and it
goes out through the one gated executor, exec_hub's email_send area, which adds the AI disclosure, the sender's address and the
unsubscribe line, skips anyone on the suppression list and checks the connection binding, then reads the provider's answer back.

Modes (exec_hub.mode('email_send')):
  live      -> the member's own connected provider sends it; the receipt is the provider's answer (accepted, not proof of inbox).
  practice  -> the simulator records it, labelled PRACTICE; nothing leaves the server.
  setup     -> email isn't connected: nothing is sent and no simulator runs; the card says "Connect email to send for real".
Demo items and example/test addresses (example.com, .test, .invalid, localhost) are never emailed in any mode.
Safety (Junior, 15 Nov): only an OWNER's approval sends; a coach/setter/closer approval becomes an awaiting item in the owner's Actions
(exec_hub), never a send under the owner's identity. A draft with a future meta.send_at (24 h / 1 h reminders) is held in
scheduled_sends and sent by the ops worker when due, cancellable until then (cancel_scheduled, or the queue item leaving 'approved').
The only recipient is the queue row's own recipient, exactly as shown on the approval card.
Exactly once: app._run_delivery runs each attempt through action_safety.once, and exec_hub.propose returns the same action for the
same payload within its idempotency window, so a double tap or a retry after success never sends twice.
"""
import json, time, re

from . import db

from .action_safety import ActionError

AGENTS = {"webinar_run", "vsl_funnel", "sales", "lead_reply", "onboarding", "accountability", "followup_system", "followup",
          "fulfilment", "flows", "minis", "webinar_system", "lifecycle", "retention", "referrals", "lead_magnet"}
EMAIL = re.compile(r"^[^@\s<>]+@[^@\s<>]+\.[a-z]{2,}$", re.I)
EXAMPLE = re.compile(r"@(?:[\w-]+\.)*(?:example\.(?:com|org|net)|test|invalid|localhost|example)$", re.I)
CONNECT = "Connect email (Connections > Email) to send approved drafts for real."


def _meta(r):
    m = r.get("meta") or {}
    if isinstance(m, str):
        try: m = json.loads(m or "{}")
        except Exception: m = {}
    return m


def address(r):
    """The address on the approval card (the queue row's recipient), only. Never a different meta field."""
    v = str(r.get("recipient") or "").strip()
    return v.lower() if EMAIL.match(v) else None


def applies(r):
    """An approved email draft from one of the bridged agents."""
    return r.get("agent") in AGENTS and str(r.get("channel") or "").strip().lower() == "email"


def _role(username):
    try:
        u = db.q("SELECT role FROM users WHERE username=?", (str(username or ""),), one=True)
        return (u or {}).get("role") or ""
    except Exception:
        return ""


def _send_at(m):
    v = m.get("send_at")
    if v in (None, ""): return None
    try: return float(v)
    except (TypeError, ValueError): pass
    try:
        import datetime as dt
        d = dt.datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        if d.tzinfo is None: d = d.replace(tzinfo=dt.timezone.utc)
        return d.timestamp()
    except Exception:
        return None


def _init():
    db.x("CREATE TABLE IF NOT EXISTS scheduled_sends(qid INTEGER PRIMARY KEY, send_at REAL, status TEXT, by TEXT, created REAL, done REAL, result TEXT)")


def _when(ts):
    import datetime as dt
    return dt.datetime.fromtimestamp(ts, dt.timezone.utc).strftime("%H:%M UTC on %d %b")


def deliver_email(r, now=None):
    """Deliver one approved email draft (or hold it until its send time). Returns the delivery text; raises ActionError when it can't."""
    to = address(r)
    if not to:
        raise ActionError("no_address", "this draft has no email address to send to", 409, retry=False)
    m = _meta(r)
    if r.get("demo") or m.get("example") or EXAMPLE.search(to):
        return "PRACTICE: example recipient, so nothing was sent (demo and example addresses are never emailed)."
    from . import exec_hub as hub
    hub.load_areas()
    if hub.mode("email_send") == "setup":
        return f"PRACTICE: nothing was sent. {CONNECT}"
    at = _send_at(m); now = now or time.time()
    if at and at > now + 60:
        _init()
        db.x("INSERT OR REPLACE INTO scheduled_sends(qid,send_at,status,by,created) VALUES(?,?,?,?,?)",
             (int(r["id"]), at, "scheduled", str(r.get("decided_by") or ""), now))
        db.audit(str(r.get("decided_by") or "system"), "email_scheduled", f"queue:{r['id']}", _when(at))
        return f"Scheduled: this email to {to} goes out at {_when(at)}. You can cancel it until then."
    return _send_now(r, to)


def _send_now(r, to):
    from . import exec_hub as hub
    hub.load_areas()
    mode = hub.mode("email_send")
    if mode == "setup":
        return f"PRACTICE: nothing was sent. {CONNECT}"
    by = str(r.get("decided_by") or "")
    owner = _role(by) == "owner"
    payload = {"to": [to], "subject": str(r.get("subject") or "")[:200], "body": str(r.get("body") or "")}
    user = {"role": "owner" if owner else (_role(by) or "member"), "username": by or "member"}
    try:
        act = hub.propose("email_send", "send", payload, user)
        if act.get("status") == "awaiting":
            if not owner:   # never under the owner's identity: the owner approves it in Actions
                return (f"Waiting for the workspace owner: this email to {to} is in their Actions to approve. Nothing was sent yet "
                        f"(action {act.get('id')}).")
            act = hub.decide(act["id"], "approved", user, wait=True)
    except hub.ExError as e:
        raise ActionError("email_refused", str(e), getattr(e, "code", None) or 409, retry=bool(getattr(e, "retry", False))) from None
    st, xid = act.get("status"), act.get("id")
    res = act.get("result") if isinstance(act.get("result"), dict) else {}
    if st == "done":
        if mode == "practice":
            return f"PRACTICE (simulated, nothing sent): the email to {to} was recorded, action {xid}. {CONNECT}"
        if res.get("skipped_unsubscribed") and not res.get("sent"):
            return f"NOT SENT: {to} has unsubscribed, so it was skipped (action {xid})."
        return f"Sent by email to {to}: the provider accepted it (that isn't proof it reached the inbox), action {xid}."
    if st == "unknown":
        raise ActionError("outcome_unknown", "the email provider didn't answer, so it is held and not repeated", 409, retry=False)
    err = act.get("error") or {}
    why = err.get("message") if isinstance(err, dict) else str(err or st)
    raise ActionError("email_failed", f"the email wasn't sent: {str(why)[:160]}", 409, retry=True)


def cancel_scheduled(qid, by):
    """Cancel a held send. Returns True when one was waiting."""
    _init()
    n = db.xn("UPDATE scheduled_sends SET status='cancelled', done=? WHERE qid=? AND status='scheduled'", (time.time(), int(qid)))
    if n: db.audit(by, "email_schedule_cancelled", f"queue:{qid}", "")
    return bool(n)


def send_due(now=None):
    """Ops worker: send each held email whose time has come, once (claimed first). Skips any whose queue item is no longer approved."""
    _init(); now = now or time.time(); sent = 0
    for s in db.q("SELECT * FROM scheduled_sends WHERE status='scheduled' AND send_at<=?", (now,)) or []:
        if not db.xn("UPDATE scheduled_sends SET status='sending' WHERE qid=? AND status='scheduled'", (s["qid"],)): continue
        r = db.q("SELECT * FROM queue WHERE id=?", (s["qid"],), one=True)
        if not r or r["status"] != "approved":
            db.x("UPDATE scheduled_sends SET status='cancelled', done=?, result=? WHERE qid=?", (now, "queue item no longer approved", s["qid"])); continue
        try:
            out, st = _send_now(r, address(r)), "done"; sent += 1
        except Exception as e:
            out, st = str(e)[:300], "failed"
        db.x("UPDATE scheduled_sends SET status=?, done=?, result=? WHERE qid=?", (st, time.time(), out[:300], s["qid"]))
        try:
            m = _meta(r); m["delivery"] = {"ok": st == "done", "at": time.time(), "text": out[:300]}
            db.x("UPDATE queue SET meta=? WHERE id=?", (json.dumps(m), s["qid"]))
        except Exception: pass
        db.audit("system", "email_scheduled_" + st, f"queue:{s['qid']}", out[:160])
    return sent
