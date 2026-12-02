"""S5 (sandbox wiring run, 1 Dec 2026): follow-up candidates come from the connected CRM.

With GoHighLevel live and 8 contacts in it, the follow-up goal ended "incomplete" and chat said "no open leads on record ...
connect your CRM": lead_followups only ever read the in-app leads table. When a CRM is connected (crm.provider()) the sweep reads
it instead (paged, through the guarded chokepoint):

  candidates   open opportunities that are not in a booked / won / lost stage, plus contacts with no appointment;
  never        a contact GoHighLevel marks do-not-disturb (dnd / dndSettings), one on our own do-not-contact or unsubscribe lists,
               GoHighLevel's own "(Example)" seed contacts (unless the owner opts in: setting followups_include_examples),
               a contact who is already booked, or one with no email;
  recency      measured from the last message WE sent (the conversation's last outbound), never from the day the contact was added.

Drafts only: each one is a pending approval card addressed to the real contact (name <email>), never a placeholder. Nothing is sent."""
import json, time

from . import db

INCLUDE_EXAMPLES = "followups_include_examples"
# P-1 (round on 0811935b): a contact the owner tagged for a follow-up in the CRM is drafted whatever its recency (do-not-disturb,
# suppression, booked, closed and an already-waiting draft still hold it). Still a draft for approval; nothing is sent.
FOLLOWUP_TAGS = {"needs-follow-up", "needs follow-up", "needs followup", "follow-up", "follow up", "followup", "no reply", "no-reply"}
LOOK_BACK_DAYS, LOOK_AHEAD_DAYS = 30, 90
REASONS = {"do_not_disturb": "do not disturb", "example_contact": "GoHighLevel example contact", "booked": "booked", "no_contact_detail": "no email on file",
           "recent_contact": "contacted recently", "never_contacted": "added recently, no first message yet", "followup_waiting": "a follow-up is already waiting",
           "never_contact": "on your do-not-contact list", "unsubscribed": "unsubscribed", "not_queued_empty": "nothing left to say after the fact check"}


def _suppressed(email):
    e = (email or "").strip().lower()
    if not e: return None
    try:
        from .action_safety import never_contact as _nc
        if _nc(e): return "never_contact"
    except Exception: pass
    try:
        from .areas.email_send import suppressed as _sup
        if e in {str(x).strip().lower() for x in _sup()}: return "unsubscribed"
    except Exception: pass
    return None


def candidates(p):
    """Every contact the sweep looks at, each with the facts the decision needs: {contact, stage, booked, open_opp}. Read-only."""
    import datetime as dt
    now = dt.datetime.now(dt.timezone.utc)
    names = p.stage_names()
    opps = p.opportunities(status="open")
    events = p.appointments(now - dt.timedelta(days=LOOK_BACK_DAYS), now + dt.timedelta(days=LOOK_AHEAD_DAYS))
    by_contact = {}
    for o in opps:
        if o.get("contactId"): by_contact.setdefault(o["contactId"], []).append(names.get(o.get("pipelineStageId"), ""))
    out = []
    for c in p.contacts(limit=1000):
        stages = by_contact.get(c["id"], [])
        booked = p.has_appointment(c["id"], events) or any(p.stage_is(s, ("book", "appointment", "scheduled", "showed")) for s in stages)
        closed = bool(stages) and all(p.stage_is(s, ("won", "lost", "closed", "abandon")) for s in stages)
        out.append({"contact": c, "stages": stages, "booked": booked, "closed": closed})
    return out


def _waiting(contact_id):
    rows = db.q("SELECT meta FROM queue WHERE status IN ('pending','blocked_guardrail') AND meta LIKE ?", (f'%"crm_contact_id": "{contact_id}"%',))
    return bool(rows)


def _body(first):
    return (f"Hi {first},\n\nYou got in touch a little while ago and I wanted to check you have what you need.\n\n"
            "If a quick call would help, reply to this email and I'll send over a couple of times.\n\nNo pressure either way.")


def sweep(p, n_days=None, now=None, owner=None):
    """Same shape as lead_followups.sweep, plus 'source' (the CRM's label) and 'skipped_list' ([{name, reason}] in plain words)."""
    from . import settings
    if n_days is None:
        from . import followup_cadence as _fc; n_days = _fc.days()[0]
    now = now or time.time(); cut = now - n_days * 86400
    include_examples = settings.get(INCLUDE_EXAMPLES, False) is True
    out, skipped, listed = [], {}, []
    cands = candidates(p)
    def skip(c, why):
        skipped[why] = skipped.get(why, 0) + 1; listed.append({"name": p.display(c), "reason": REASONS.get(why, why.replace("_", " ")), "code": why})
    for row in cands:
        c = row["contact"]; email = (c.get("email") or "").strip()
        if p.is_example(c) and not include_examples: skip(c, "example_contact"); continue
        if p.dnd(c): skip(c, "do_not_disturb"); continue
        sup = _suppressed(email)
        if sup: skip(c, sup); continue
        if row["booked"]: skip(c, "booked"); continue
        if row["closed"]: skip(c, "closed"); continue
        if not email: skip(c, "no_contact_detail"); continue
        if _waiting(c["id"]): skip(c, "followup_waiting"); continue
        try: last = p.last_outbound(c["id"]) or 0
        except Exception: last = 0
        asked = bool({str(t).strip().lower() for t in (c.get("tags") or [])} & FOLLOWUP_TAGS)   # P-1: the owner tagged it for a follow-up
        if last and last > cut and not asked: skip(c, "recent_contact"); continue
        from .adapters.ghl import _ts
        added = _ts(c["dateAdded"]) if c.get("dateAdded") else 0
        if not last and added > cut and not asked: skip(c, "never_contacted"); continue
        name = p.display(c)
        first = (c.get("firstName") or name).replace("MBANG-TEST", "").strip().split(" ")[0] or "there"
        meta = {"crm": p.name, "crm_source": p.label, "crm_contact_id": c["id"], "no_reply_days": n_days, "scheduled": True, "owner": owner,
                "prior_contact": f"{p.kind} contact (enquiry on file)", "prospect_facing": True}
        qid = db.enqueue(None, "sales", f"follow-up (no reply {n_days}d)", "email", f"{name} <{email}>", "Following up", _body(first), meta, False)
        if not qid: skip(c, "not_queued_empty"); continue
        out.append(qid)
    db.audit("lead_followups", "sweep_crm", f"days:{n_days}", f"source={p.name} checked={len(cands)} drafted={len(out)} skipped={json.dumps(skipped)}")
    return {"checked": len(cands), "drafted": len(out), "queue_ids": out, "skipped": skipped, "held": [], "source": p.label, "skipped_list": listed}
