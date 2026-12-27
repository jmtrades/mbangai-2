"""Phase 1: the approved-draft delivery bridge (email, texts, calendar bookings, CRM notes).

Channels (KINDS): email -> exec_hub email_send; sms -> sms_send (consent required, STOP line, live only with the workspace's
live_sms_enabled switch); calendar -> booking.book (only drafts carrying meta.booking.start; chain calendar-invites keep their own
path); crm -> ghl_full.note (only drafts carrying meta.contact_id; a saved note is not contact with the lead). Every rule below
(owner-only approval, held send times, overdue, unknown, practice labels, exact recipient) applies to all four.

Before this, an approved email draft from the member-facing agents (webinar and VSL funnel reminders, sales and lead follow-ups,
onboarding welcomes, accountability nudges, follow-up sequences, fulfilment client reports, flow email steps, lead-magnet follow-ups)
was only marked "ready for manual sending". Now app._run_delivery hands it here after the person's own tap on the queue card, and it
goes out through the one gated executor, exec_hub's email_send area, which adds the AI disclosure, the sender's address and the
unsubscribe line, skips anyone on the suppression list and checks the connection binding, then reads the provider's answer back.

Modes (exec_hub.mode('email_send')):
  live      -> the member's own connected provider sends it; the receipt is the provider's answer (accepted, not proof of inbox).
  practice  -> the simulator records it, labelled PRACTICE; nothing leaves the server.
  setup     -> email isn't connected: nothing is sent and no simulator runs; the card says "Connect email to send for real".
               d1 (GA-01): unless platform sending is on (member_sender.py): then an EMAIL goes through the gated exec_hub area
               platform_send (the member's verified domain, else "<Member> via MBang AI" with their verified Reply-To), after the
               suppression, marketing-consent and cap checks. Switch OFF -> "Sending isn't switched on yet", nothing sent.
Demo items and example/test addresses (example.com, .test, .invalid, localhost) are never emailed in any mode.
Safety (Junior, 15 Nov): only an OWNER's approval sends; a coach/setter/closer approval becomes an awaiting item in the owner's Actions
(exec_hub), never a send under the owner's identity. A draft with a future meta.send_at (24 h / 1 h reminders) is held in
scheduled_sends and sent by the ops worker when due, cancellable until then (cancel_scheduled, or the queue item leaving 'approved').
The only recipient is the queue row's own recipient, exactly as shown on the approval card.
Honest outcomes (Junior, 16 Nov): every outcome carries sent=True only when the connected provider accepted a live send; only that
is written to meta.delivery (what lead_followups.delivered counts as contact). Held / waiting / scheduled / practice / expired /
unknown / cancelled go to meta.delivery_held and show on the card. A send time more than OVERDUE in the past is never sent late;
a held send a worker claimed but never finished turns 'unknown' (never resent) and the owner is notified.
Exactly once: app._run_delivery runs each attempt through action_safety.once, and exec_hub.propose returns the same action for the
same payload within its idempotency window, so a double tap or a retry after success never sends twice.
"""
from . import swallowed as _sw   # audit 596beae5 item 31: swallowed exceptions on outbound paths are logged
import json, time, re

from . import db

from .action_safety import ActionError

AGENTS = {"webinar_run", "vsl_funnel", "sales", "lead_reply", "onboarding", "accountability", "followup_system", "followup",
          "fulfilment", "flows", "minis", "webinar_system", "lifecycle", "retention", "referrals", "lead_magnet", "weekly_report"}
EMAIL = re.compile(r"^[^@\s<>]+@[^@\s<>]+\.[a-z]{2,}$", re.I)
EXAMPLE = re.compile(r"@(?:[\w-]+\.)*(?:example\.(?:com|org|net)|test|invalid|localhost|example)$", re.I)
CONNECT = "Connect email (Connections > Email) to send approved drafts for real."


def _meta(r):
    m = r.get("meta") or {}
    if isinstance(m, str):
        try: m = json.loads(m or "{}")
        except Exception: m = {}
    return m


E164 = re.compile(r"^\+[1-9]\d{7,14}$")
# Phase 1 rest: one bridge, four channels. area/op in exec_hub, the noun the card uses, what to connect.
KINDS = {
    "email": {"area": "email_send", "op": "send", "noun": "email", "connect": CONNECT},
    "sms": {"area": "sms_send", "op": "send", "noun": "text", "connect": "Connect SMS (Connections > SMS and phone) and switch texts on to send approved texts for real."},
    "calendar": {"area": "booking", "op": "book", "noun": "booking", "connect": "Connect your calendar (Connections > Calendar booking) to book approved times for real."},
    "crm": {"area": "ghl_full", "op": "note", "noun": "CRM note", "connect": "Connect your CRM (Connections > CRM) to save approved notes for real."},
}


def kind(r):
    ch = str(r.get("channel") or "").strip().lower()
    return {"text": "sms", "booking": "calendar", "crm note": "crm", "crm_note": "crm"}.get(ch, ch)


def address(r):
    """The address on the approval card (the queue row's recipient), only. Never a different meta field.
    email / calendar: an email address; sms: an international mobile number; crm: the contact id the card was drafted for."""
    v = str(r.get("recipient") or "").strip(); k = kind(r)
    if k == "sms": return v if E164.match(re.sub(r"[\s()-]", "", v)) and v else None
    if k == "crm": return str(_meta(r).get("contact_id") or "").strip() or None
    return v.lower() if EMAIL.match(v) else None


def applies(r):
    """An approved email / text / booking / CRM-note draft from one of the bridged agents."""
    k = kind(r)
    if r.get("agent") not in AGENTS or k not in KINDS: return False
    if k == "calendar":   # only drafts that carry the time to book; chain calendar-invites keep their own booking path
        return r.get("kind") != "calendar-invite" and bool((_meta(r).get("booking") or {}).get("start") or _meta(r).get("start"))
    if k == "crm": return bool(_meta(r).get("contact_id"))
    return True


def _role(username):
    try:
        u = db.q("SELECT role FROM users WHERE username=?", (str(username or ""),), one=True)
        return (u or {}).get("role") or ""
    except Exception:
        _sw.note("delivery_bridge._role")
        return ""


def _send_at(m):
    v = m.get("send_at")
    if v in (None, ""): return None
    try: return float(v)
    except (TypeError, ValueError): _sw.note("delivery_bridge._send_at")
    try:
        import datetime as dt
        d = dt.datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        if d.tzinfo is None: d = d.replace(tzinfo=dt.timezone.utc)
        return d.timestamp()
    except Exception:
        _sw.note("delivery_bridge._send_at")
        return None


OVERDUE = 15 * 60          # a send time more than this far in the past is never sent late (a "starts in 1 hour" note after the event)
STUCK = 10 * 60            # a held send claimed by a worker that never finished: shown as unknown, never resent


def _init():
    db.x("CREATE TABLE IF NOT EXISTS scheduled_sends(qid INTEGER PRIMARY KEY, send_at REAL, status TEXT, by TEXT, created REAL, done REAL, result TEXT)")
    from .exec_hub import add_columns
    add_columns("scheduled_sends", ("claimed REAL",))


def _when(ts):
    import datetime as dt
    return dt.datetime.fromtimestamp(ts, dt.timezone.utc).strftime("%H:%M UTC on %d %b")


def _out(text, state, sent=False, **kw):
    """Every outcome says plainly whether the provider accepted a live send. Only sent=True counts as contact (meta.delivery);
    held / waiting / practice / skipped / expired / unknown go in meta.delivery_held (see record)."""
    return {"text": text, "state": state, "sent": bool(sent), **kw}


def record(m, out, now=None):
    """Write one outcome into a queue row's meta (in place). meta.delivery = a real accepted send only; everything else is delivery_held."""
    now = now or time.time()
    if out.get("sent"):
        m["delivery"] = {"ok": True, "at": now, "text": str(out["text"])[:300], "sent": True}; m.pop("delivery_held", None)
    else:
        m["delivery_held"] = {"state": out.get("state") or "held", "at": now, "text": str(out["text"])[:300],
                              **{k: out[k] for k in ("send_at", "action") if out.get(k) is not None}}
        d = m.get("delivery")
        if isinstance(d, dict) and not d.get("sent"): m.pop("delivery", None)   # an older 'ok' record for an unsent item is not contact
    return m


def _overdue(at, now):
    return f"Not sent: its send time ({_when(at)}) has passed, so it wasn't sent late. Draft a new one if it's still useful."


def deliver_email(r, now=None):
    """Deliver one approved email draft, or hold it until its send time. Returns an outcome dict (text, state, sent); raises ActionError
    when it can't. sent is True only when the connected provider accepted a live send."""
    k = KINDS[kind(r)]; to = address(r)
    if not to:
        what = {"sms": "mobile number", "crm": "CRM contact"}.get(kind(r), "email address")
        raise ActionError("no_address", f"this draft has no {what} to send to", 409, retry=False)
    if kind(r) == "sms": to = re.sub(r"[\s()-]", "", to)
    m = _meta(r)
    if r.get("demo") or m.get("example") or (kind(r) in ("email", "calendar") and EXAMPLE.search(to)) or (kind(r) == "sms" and to.startswith("+1555")):
        return _out("PRACTICE: example recipient, so nothing was sent (demo and example addresses are never contacted).", "practice")
    from . import exec_hub as hub
    hub.load_areas()
    if _platform(r, hub):   # d1: no connected mailbox -> the platform path (member's verified domain, else MBang AI on their behalf)
        held = _platform_hold(r)
        if held is not None: return held
    elif hub.mode(k["area"]) == "setup":
        return _out(f"PRACTICE: nothing was sent. {k['connect']}", "practice")
    at = _send_at(m); now = now or time.time()
    if at and at < now - OVERDUE:
        db.audit(str(r.get("decided_by") or "system"), "email_overdue_not_sent", f"queue:{r['id']}", _when(at))
        return _out(_overdue(at, now), "expired", send_at=at)
    if at and at > now + 60:
        _init()
        db.x("INSERT OR REPLACE INTO scheduled_sends(qid,send_at,status,by,created) VALUES(?,?,?,?,?)",
             (int(r["id"]), at, "scheduled", str(r.get("decided_by") or ""), now))
        db.audit(str(r.get("decided_by") or "system"), "email_scheduled", f"queue:{r['id']}", _when(at))
        return _out(f"Scheduled: this {k['noun']} to {to} goes out at {_when(at)}. You can cancel it until then.", "scheduled", send_at=at)
    return _send_now(r, to)


def _settled(act, to, mode, kn="email"):
    """Turn a finished exec_hub action into an outcome. Raises for failed / unknown."""
    st, xid = act.get("status"), act.get("id"); k = KINDS.get(kn) or KINDS["email"]
    res = act.get("result") if isinstance(act.get("result"), dict) else {}
    if st == "done":
        if mode == "practice" or act.get("mode") == "practice":
            return _out(f"PRACTICE (simulated, nothing sent): the {k['noun']} to {to} was recorded, action {xid}. {k['connect']}", "practice", action=xid)
        if (res.get("skipped_unsubscribed") or res.get("skipped_opt_out")) and not res.get("sent"):
            return _out(f"NOT SENT: {to} has opted out, so it was skipped (action {xid}).", "skipped", action=xid)
        if kn == "calendar":
            return _out(f"Booked with {to}: the calendar confirmed the event and sent the invite, action {xid}.", "sent", sent=True, action=xid)
        if kn == "crm":
            return _out(f"Saved as a note on the CRM contact (the CRM returned note {res.get('note_id')}), action {xid}. Nobody was messaged.", "saved", action=xid)
        how = {"email": "by email", "sms": "by text"}.get(kn, "")
        return _out(f"Sent {how} to {to}: the provider accepted it (that isn't proof it arrived), action {xid}.", "sent",
                    sent=bool(res.get("sent", 1)), action=xid)
    if st == "unknown":
        raise ActionError("outcome_unknown", "the email provider didn't answer, so it is held and not repeated", 409, retry=False)
    err = act.get("error") or {}
    why = err.get("message") if isinstance(err, dict) else str(err or st)
    raise ActionError("email_failed", f"the email wasn't sent: {str(why)[:160]}", 409, retry=True)


def _payload(r, to, kn):
    m = _meta(r); body = str(r.get("body") or "")
    if kn == "sms": return {"to": to, "body": body, "consent": bool(m.get("sms_consent") or m.get("consent"))}
    if kn == "crm": return {"contact_id": to, "body": body}
    if kn == "calendar":
        b = m.get("booking") or {}
        return {"email": to, "start": b.get("start") or m.get("start"), "minutes": int(b.get("minutes") or 30), "tz": b.get("tz") or "Europe/London",
                "title": str(b.get("title") or r.get("subject") or "Call")[:120], "notes": body[:2000]}
    return {"to": [to], "subject": str(r.get("subject") or "")[:200], "body": body}


def _platform(r, hub):
    """d1: an email whose member has no connected mailbox (email_send is 'setup') goes by the platform path. Practice and live inboxes
    keep their own path (order of choice: connected inbox -> verified member domain -> platform on the member's behalf)."""
    return kind(r) == "email" and hub.mode("email_send") == "setup"


def _platform_hold(r):
    """None when the platform path can take this email now; else the honest outcome (or a plain ActionError the member can fix)."""
    from . import member_sender as MS
    c = MS.choose()
    if c["route"] in ("domain", "platform"): return None
    if c["code"] in ("off", "not_set_up"):
        if not MS.started(): return _out(f"PRACTICE: nothing was sent. {CONNECT}", "practice")
        return _out(f"{c['message']} Your approved draft is saved: it can go once sending is switched on, or connect your own email "
                    "(Connections > Email).", "not_switched_on")
    raise ActionError(f"sender_{c['code']}", c["message"], 409, retry=True)


def _send_platform(r, to, hub):
    """d1: guards first (suppression, marketing consent, caps), then the gated platform_send action (the owner's tap, read back)."""
    from . import member_sender as MS
    held = _platform_hold(r)
    if held is not None: return held
    stop = MS.precheck(r, to)
    if stop:
        state, text, retry = stop
        if state == "skipped": return _out(text, "skipped")
        raise ActionError("platform_cap", text, 429, retry=retry)
    p = {"to": [to], "subject": str(r.get("subject") or "")[:200], "body": str(r.get("body") or ""), "marketing": MS.is_marketing(r)}
    return _propose(r, to, "email", "platform_send", "send", p, hub, "platform")


def _send_now(r, to):
    from . import exec_hub as hub
    hub.load_areas()
    kn = kind(r); k = KINDS[kn]
    if kn == "sms": to = re.sub(r"[\s()-]", "", to or "")
    meta = _meta(r)
    if r.get("agent") == "weekly_report":
        from . import member_face
        r = {**r, "body": member_face.presentation(r.get("body") or "")}
    if r.get("agent") == "followup_system" and meta.get("enrollment"):
        from . import growth_systems
        if not growth_systems.delivery_allowed(meta, kn, to):
            return _out("This lead or sequence is no longer eligible. Nothing was sent.", "skipped")
    if meta.get("pipeline_job"):
        from . import revenue_pipeline
        if not revenue_pipeline.delivery_allowed(meta, to):
            return _out("The opportunity has changed or the job is paused. Nothing was sent.", "skipped")
    if _platform(r, hub): return _send_platform(r, to, hub)
    mode = hub.mode(k["area"])
    if mode == "setup":
        return _out(f"PRACTICE: nothing was sent. {k['connect']}", "practice")
    return _propose(r, to, kn, k["area"], k["op"], _payload(r, to, kn), hub, mode)


def _propose(r, to, kn, area, op, payload, hub, mode):
    k = KINDS[kn]
    by = str(r.get("decided_by") or "")
    owner = _role(by) == "owner"
    user = {"role": "owner" if owner else (_role(by) or "member"), "username": by or "member"}
    try:
        act = hub.propose(area, op, payload, user)
        if act.get("status") == "awaiting":
            if not owner:   # never under the owner's identity: the owner approves it in Actions
                return _out(f"Waiting for the workspace owner: this {k['noun']} to {to} is in their Actions to approve. Nothing was sent yet "
                            f"(action {act.get('id')}).", "waiting", action=act.get("id"))
            act = hub.decide(act["id"], "approved", user, wait=True)
    except hub.ExError as e:
        raise ActionError("email_refused", str(e), getattr(e, "code", None) or 409, retry=bool(getattr(e, "retry", False))) from None
    out = _settled(act, to, mode, kn)
    if kn == "calendar" and out.get("sent"):   # G21: the calendar confirmed the event (live readback): the lead it was for is now booked
        try:
            from . import member_booking; member_booking.mark_booked(_meta(r))
        except Exception as e: _report("delivery.mark_booked", e)   # P2-14: the event is booked; the lead flag failing is alerted, not fatal
    return out


def cancel_scheduled(qid, by):
    """Cancel a held send. Returns True when one was waiting."""
    _init()
    n = db.xn("UPDATE scheduled_sends SET status='cancelled', done=? WHERE qid=? AND status='scheduled'", (time.time(), int(qid)))
    if n:
        db.audit(by, "email_schedule_cancelled", f"queue:{qid}", "")
        _mark(qid, _out("Cancelled: this email won't be sent.", "cancelled"))
    return bool(n)


def scheduled(qid):
    """The held-send row for a queue item (or None): status, send_at."""
    try:
        _init(); return db.q("SELECT qid, send_at, status, done, result FROM scheduled_sends WHERE qid=?", (int(qid),), one=True)
    except Exception:
        _sw.note("delivery_bridge.scheduled")
        return None


def _mark(qid, out):
    """Copy a send outcome onto the queue card. P2-9: a failed write is retried once, then logged and alerted (never swallowed), so
    a real send can't silently show as "not sent"; it still never breaks the send itself."""
    last = None
    for attempt in (1, 2):
        try:
            row = db.q("SELECT meta FROM queue WHERE id=?", (qid,), one=True)
            if not row: return False
            m = _meta(row); record(m, out)
            db.x("UPDATE queue SET meta=? WHERE id=?", (json.dumps(m), qid))
            return True
        except Exception as e:
            last = e
            if attempt == 1: time.sleep(0.05)
    _report("delivery.mark_outcome", last, f"queue {qid} state {str((out or {}).get('state') or '')[:20]}")
    return False


def _report(where, exc, note=""):
    try:
        from . import ops_alerts; ops_alerts.report(where, exc, note)
    except Exception: print("ops report:", where, type(exc).__name__)


def _owners():
    try: return [u["username"] for u in db.q("SELECT username FROM users WHERE role='owner'") or []] or ["owner"]
    except Exception: return ["owner"]


def _stuck(now):
    """A worker that died after claiming a held send: the provider may or may not have it. Never resend; say 'unknown' and tell the owner."""
    n = 0
    for s in db.q("SELECT * FROM scheduled_sends WHERE status='sending' AND COALESCE(claimed, send_at, 0) < ?", (now - STUCK,)) or []:
        if not db.xn("UPDATE scheduled_sends SET status='unknown', done=?, result=? WHERE qid=? AND status='sending'",
                     (now, "worker stopped mid-send; not resent", s["qid"])): continue
        n += 1
        out = _out(f"Unknown: the send due at {_when(s['send_at'])} was interrupted, so we can't tell if it went out. It won't be resent; "
                   "check your mailbox's Sent folder, and send it by hand if it isn't there.", "unknown", send_at=s["send_at"])
        _mark(s["qid"], out)
        db.audit("system", "email_scheduled_unknown", f"queue:{s['qid']}", "claimed, never finished")
        try:
            from . import notifications
            for o in _owners():
                notifications.add(o, "An email may not have been sent", href="/queue", kind="alert",
                                  body=f"A scheduled email (due {_when(s['send_at'])}) was interrupted mid-send. It won't be resent: check your Sent folder.")
        except Exception as e: _report("delivery.stuck_notice", e)
    return n


def _sync_waiting():
    """A non-owner's email the owner later approved in Actions: copy the action's real outcome back onto the queue card, once."""
    from . import exec_hub as hub
    for r in db.q("SELECT id, recipient, channel, meta FROM queue WHERE status='approved' AND meta LIKE '%\"waiting\"%'") or []:
        m = _meta(r); h = m.get("delivery_held") or {}
        if h.get("state") != "waiting" or not h.get("action"): continue
        try: act = hub.public(h["action"])
        except Exception: _sw.note("delivery_bridge._sync_waiting"); continue
        if act.get("status") in ("awaiting", "running"): continue
        try: out = _settled(act, address(r) or r.get("recipient"), act.get("mode"), kind(r))
        except ActionError as e:
            out = _out(f"Not sent: {e}" if act.get("status") != "unknown" else "Unknown: the email provider didn't answer; it won't be resent.",
                       "unknown" if act.get("status") == "unknown" else "not_sent", action=h["action"])
        if act.get("status") == "rejected": out = _out("Not sent: the workspace owner declined it.", "not_sent", action=h["action"])
        record(m, out); db.x("UPDATE queue SET meta=? WHERE id=?", (json.dumps(m), r["id"]))


def send_due(now=None):
    """Ops worker: send each held email whose time has come, once (claimed first). Skips any whose queue item is no longer approved,
    never sends one more than OVERDUE late, turns a claimed-but-unfinished send into 'unknown' (never resent) and copies an owner's
    later decision on a waiting email back to its card."""
    _init(); now = now or time.time(); sent = 0
    _stuck(now)
    for s in db.q("SELECT * FROM scheduled_sends WHERE status='scheduled' AND send_at<=?", (now,)) or []:
        if not db.xn("UPDATE scheduled_sends SET status='sending', claimed=? WHERE qid=? AND status='scheduled'", (now, s["qid"])): continue
        r = db.q("SELECT * FROM queue WHERE id=?", (s["qid"],), one=True)
        if not r or r["status"] != "approved":
            db.x("UPDATE scheduled_sends SET status='cancelled', done=?, result=? WHERE qid=?", (now, "queue item no longer approved", s["qid"]))
            if r: _mark(s["qid"], _out("Cancelled: the item was no longer approved at its send time, so nothing was sent.", "cancelled"))
            continue
        if s["send_at"] < now - OVERDUE:
            out = _out(_overdue(s["send_at"], now), "expired", send_at=s["send_at"]); st = "expired"
        else:
            try:
                out = _send_now(r, address(r)); st = "done"; sent += 1
            except Exception as e:
                out, st = _out(f"Not sent: {str(e)[:250]}", "not_sent"), "failed"
        db.x("UPDATE scheduled_sends SET status=?, done=?, result=? WHERE qid=?", (st, time.time(), out["text"][:300], s["qid"]))
        _mark(s["qid"], out)
        db.audit("system", "email_scheduled_" + (out.get("state") if st == "done" else st), f"queue:{s['qid']}", out["text"][:160])
    try: _sync_waiting()
    except Exception as e: _report("delivery.sync_waiting", e)
    return sent
