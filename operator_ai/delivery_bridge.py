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
Exactly once: app._run_delivery runs each attempt through action_safety.once, and exec_hub.propose returns the same action for the
same payload within its idempotency window, so a double tap or a retry after success never sends twice.
"""
import re

from .action_safety import ActionError

AGENTS = {"webinar_run", "vsl_funnel", "sales", "lead_reply", "onboarding", "accountability", "followup_system", "followup",
          "fulfilment", "flows", "minis", "webinar_system", "lifecycle", "retention", "referrals", "lead_magnet"}
EMAIL = re.compile(r"^[^@\s<>]+@[^@\s<>]+\.[a-z]{2,}$", re.I)
EXAMPLE = re.compile(r"@(?:[\w-]+\.)*(?:example\.(?:com|org|net)|test|invalid|localhost|example)$", re.I)
CONNECT = "Connect email (Connections > Email) to send approved drafts for real."


def _meta(r):
    m = r.get("meta") or {}
    if isinstance(m, str):
        import json
        try: m = json.loads(m or "{}")
        except Exception: m = {}
    return m


def address(r):
    """The one email address this draft is for: the queue row's recipient, else meta.email / meta.to. None if it isn't an address."""
    m = _meta(r)
    for v in (r.get("recipient"), m.get("email"), m.get("to")):
        v = str(v or "").strip()
        if EMAIL.match(v): return v.lower()
    return None


def applies(r):
    """An approved email draft from one of the bridged agents."""
    return r.get("agent") in AGENTS and str(r.get("channel") or "").strip().lower() == "email"


def _who(r):
    return {"role": "owner", "username": r.get("decided_by") or "owner"}


def deliver_email(r):
    """Send one approved email draft through exec_hub email_send. Returns the delivery text; raises ActionError when it can't."""
    to = address(r)
    if not to:
        raise ActionError("no_address", "this draft has no email address to send to", 409, retry=False)
    m = _meta(r)
    if r.get("demo") or m.get("example") or EXAMPLE.search(to):
        return "PRACTICE: example recipient, so nothing was sent (demo and example addresses are never emailed)."
    from . import exec_hub as hub
    hub.load_areas()
    mode = hub.mode("email_send")
    if mode == "setup":
        return f"PRACTICE: nothing was sent. {CONNECT}"
    payload = {"to": [to], "subject": str(r.get("subject") or "")[:200], "body": str(r.get("body") or "")}
    user = _who(r)
    try:
        act = hub.propose("email_send", "send", payload, user)
        if act.get("status") == "awaiting": act = hub.decide(act["id"], "approved", user, wait=True)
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
