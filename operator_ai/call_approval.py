"""One owner decision per CRM call. No bearer credentials or room tokens on the card."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import time
from zoneinfo import ZoneInfo

from . import (
    action_safety,
    auto_dial as dial,
    call_bridge,
    db,
    exec_hub,
    settings,
    spend_guard,
)

KIND = "ex-setter-call"


def _digest(values):
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


def _binding(lead, purpose):
    return _digest(
        [
            purpose,
            lead["id"],
            lead["phone"],
            lead["name"],
            lead["tz"],
            lead["consent_at"],
            lead["consent_source"],
            lead["consent_detail"],
            dial.standing()["at"],
            settings.get(call_bridge.WORKFLOW_KEY),
            settings.get(call_bridge.AGENT_KEY),
            settings.get(call_bridge.SMS_KEY),
            exec_hub.conn_stamp("ghl"),
            exec_hub.generation("ghl"),
        ]
    )


def _card(lead, purpose, expires):
    title = "Webinar rejoin" if purpose == "webinar_rejoin" else "Appointment enquiry"
    name = " ".join((lead["name"] or "").split())[:60] or "Opted-in lead"
    until = dt.datetime.fromtimestamp(expires, ZoneInfo("Europe/London")).strftime(
        "%d %b %H:%M %Z"
    )
    body = (
        f"Approve one AI call to {name} at {lead['phone']}.\n"
        f"Consent via {lead['consent_source'].replace('_', ' ')} · {lead['tz']}\n"
        f"Your CRM workflow will place the call. Carrier charges may apply. "
        f"Approval expires {until}. "
        + (
            "The attendee must still be away from the live room."
            if purpose == "webinar_rejoin"
            else "We check consent and calling hours again before calling."
        )
    )
    return title + " · AI call", body


def propose(lead, purpose, now):
    from . import office

    if office.rule("ghl_full") == "block" or db.is_demo_db():
        return None
    stamp = _binding(lead, purpose)
    expires = now + (300 if purpose == "webinar_rejoin" else 3600)
    subject, body = _card(lead, purpose, expires)
    # The same job can be scanned by two workers. Never re-prompt after a dismissal
    # on the same day, or after a previous rejoin request.
    key = f"setter-request:{stamp}:{dial._day_start(now)}"
    if not action_safety.once(key, "auto_dial"):
        return None
    qid = db.enqueue(
        None,
        "sales",
        KIND,
        "phone",
        lead["phone"],
        subject,
        body,
        {
            "verbatim": True,
            "prospect_facing": False,
            "opener": False,
            "purpose": purpose,
            "expires": expires,
            "call_binding": stamp,
        },
    )
    if qid:
        db.audit("auto_dial", "call_awaiting_approval", f"queue:{qid}", purpose)
    return qid


def _valid(item, meta, now):
    from . import office, webinar_callback

    lead = dial.lead(item["recipient"])
    purpose = meta["purpose"]
    if (
        not lead
        or db.is_demo_db()
        or office.rule("ghl_full") == "block"
        or purpose not in ("call", "webinar_rejoin")
        or not item["created"] <= now < meta["expires"]
        or meta["call_binding"] != _binding(lead, purpose)
        or (item["subject"], item["body"]) != _card(lead, purpose, meta["expires"])
    ):
        return False
    if purpose == "webinar_rejoin" and not webinar_callback.still_away(lead, now):
        return False
    return dial.plan_call(lead["phone"], now, purpose)["allowed"]


def on_approval(qid):
    """Called only by the winning queue tap, never by a job or a delivery retry."""
    spend_guard.check_queue_tap(qid)
    item = db.q(
        "SELECT * FROM queue WHERE id=? AND kind=? AND status='approved'",
        (qid, KIND),
        one=True,
    )
    if not item:
        return
    meta = json.loads(item["meta"])
    if not action_safety.once(f"setter-tap:{qid}:{meta['call_binding']}", "auto_dial"):
        return
    ok = False
    detail = "No call placed. The request expired, the setup changed or the lead is no longer eligible."
    try:
        now = time.time()
        if _valid(item, meta, now):

            def recheck():
                return (
                    _valid(item, meta, time.time()) and call_bridge.readiness()["ready"]
                )

            result = dial.attempt(
                item["recipient"],
                now,
                meta["purpose"],
                before_call=recheck,
                approval=qid,
            )
            ok = result["dialled"]
            if ok:
                detail = "The CRM accepted this call request. Check the call log for the outcome."
            elif result["outcome"] == "failed":
                detail = "The CRM did not confirm the call. Check its call log before doing anything else."
            elif result["reasons"]:
                detail = "No call placed. " + result["reasons"][0]
    except Exception as exc:
        db.audit("auto_dial", "call_held", f"queue:{qid}", type(exc).__name__)
        detail = "Call unconfirmed. Check your CRM call log before taking any further action."
    meta["call_result"] = {"ok": ok, "detail": detail}
    db.x("UPDATE queue SET meta=? WHERE id=?", (json.dumps(meta), qid))
