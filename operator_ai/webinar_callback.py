"""Double opt-in, live-room-only AI callbacks through the workspace voice bridge."""

import hashlib
import time

from . import (
    action_safety,
    auto_dial as dial,
    autonomy,
    call_bridge,
    db,
    exec_hub,
    settings,
)

STATEMENT = "If I disconnect while this webinar is live, I want one AI call at my registered number to help me rejoin. I can turn this off here."


def binding():
    workflow = settings.get(call_bridge.WORKFLOW_KEY)
    agent = settings.get(call_bridge.AGENT_KEY)
    if not workflow or not agent:
        return ""
    return hashlib.sha256(
        str((workflow, agent, exec_hub.conn_stamp("ghl"))).encode()
    ).hexdigest()


def _eligible(ev, r, now):
    if (
        not ev.get("auto_rejoin")
        or not ev.get("callback_binding")
        or ev.get("demo")
        or ev.get("status") in ("finished", "cancelled", "superseded")
        or not r
        or r.get("opted_out")
        or r.get("demo")
        or r.get("bought")
        or not r.get("phone")
        or db.is_demo_db()
    ):
        return False
    start = float(ev["when"].get("starts") or 0)
    end = start + int(ev["plan"].get("total_min") or 0) * 60
    if not start or not start <= now < end - 60:
        return False
    phone = dial._uk_local(dial.norm_phone(r["phone"]))
    lead = dial.lead(phone)
    return bool(
        dial.capture_on()
        and dial.written_consent(lead)
        and lead["consent_detail"].endswith(f"(webinar:{ev['id']})")
        and not dial.on_dnc(phone)
        and ev["callback_binding"] == binding()
        and not autonomy.paused()
    )


def request(ev, token, enabled, now=None):
    from . import webinar_system as W

    now = now or time.time()
    if not token or not isinstance(enabled, bool):
        return False
    with W._LOCK:
        people = W.people(ev["id"])
        r = next((p for p in people.values() if p["token"] == token), None)
        if not r or (enabled and not _eligible(ev, r, now)):
            return False
        r["callback_request"] = (
            {"at": now, "statement": STATEMENT, "binding": ev.get("callback_binding")}
            if enabled
            else None
        )
        W._save_people(ev["id"], people)
    return True


def field(ev, token, now):
    from . import webinar_system as W

    if not ev.get("callback_binding") or not token:
        return ""
    r = W.by_token(ev["id"], token)
    if not _eligible(ev, r, now):
        return ""
    checked = " checked" if r.get("callback_request") else ""
    return f'<label style="display:flex;gap:10px;margin:12px 0"><input style="width:auto" type="checkbox" id="rejoinCall"{checked}>{STATEMENT}</label><span role="status" id="rejoinStatus"></span>'


def attempt(event, person, now):
    from . import webinar_system as W, webinar_ops

    if not event.get("event", {}).get("callback_binding") or not person.get("token"):
        return False
    eid, token = event["id"], person["token"]
    phone = dial._uk_local(dial.norm_phone(person.get("phone")))

    def check(at):
        ev = W.load(eid)
        r = W.by_token(eid, token)
        if not _eligible(ev, r, at):
            return False
        opt = r.get("callback_request") or {}
        last = float(r.get("last_seen") or 0)
        return (
            opt.get("statement") == STATEMENT
            and opt.get("binding") == ev["callback_binding"]
            and r.get("attended")
            and float(ev["when"]["starts"]) <= float(opt.get("at") or 0) <= last
            and webinar_ops.LEFT_AFTER_S < at - last < 600
            and dial._uk_local(dial.norm_phone(r["phone"])) == phone
            and dial.plan_call(phone, at, "webinar_rejoin")["allowed"]
        )

    if not check(now):
        return False
    key = "rejoin-call:" + eid + ":" + hashlib.sha256(phone.encode()).hexdigest()
    if not action_safety.once(key, "webinar_ops"):
        return False
    outcome = dial.attempt(
        phone, now, "webinar_rejoin", before_call=lambda: check(time.time())
    )
    return bool(outcome.get("dialled") or outcome.get("queue_id"))


def still_away(lead, now):
    """Re-resolve a single attendee from consent. Never put a private room token in the queue."""
    from . import webinar_system as W, webinar_ops

    detail = lead.get("consent_detail") or ""
    if "(webinar:" not in detail or not detail.endswith(")"):
        return False
    eid = detail.rsplit("(webinar:", 1)[1][:-1]
    ev = W.load(eid)
    people = [
        r
        for r in W.people(eid).values()
        if dial._uk_local(dial.norm_phone(r.get("phone"))) == lead["phone"]
    ]
    if len(people) != 1 or not _eligible(ev, people[0], now):
        return False
    person = people[0]
    opt = person.get("callback_request") or {}
    last = float(person.get("last_seen") or 0)
    return bool(
        opt.get("statement") == STATEMENT
        and opt.get("binding") == ev["callback_binding"]
        and person.get("attended")
        and float(ev["when"]["starts"]) <= float(opt.get("at") or 0) <= last
        and webinar_ops.LEFT_AFTER_S < now - last < 600
    )
