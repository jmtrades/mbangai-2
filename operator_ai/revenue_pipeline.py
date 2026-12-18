"""An opt-in daily recovery job. No sends or CRM writes occur in this loop."""

from __future__ import annotations

from collections import Counter
from contextlib import closing
import datetime as dt
import json
import time

from . import (
    action_safety,
    autonomy,
    crm,
    crm_followups,
    db,
    lead_followups as leads,
    member_context,
)

DAY = 86400
LIMIT = 10
QUIET = 3


def _location(provider):
    return getattr(getattr(provider, "a", None), "loc", None)


def start(user, source, now=None):
    from . import operator_brain as brain
    from fastapi import HTTPException

    if user.get("role") != "owner":
        raise HTTPException(
            403, "Only a workspace owner can start daily lead recovery."
        )
    if source not in ("leads", "crm"):
        raise HTTPException(400, "Choose Leads or the connected CRM.")
    if autonomy.paused():
        raise HTTPException(409, "Resume automation before starting lead recovery.")
    loc = _location(crm.provider()) if source == "crm" else None
    if source == "crm" and not loc:
        raise HTTPException(409, "Connect a live CRM location first.")
    now = now or time.time()
    brain.init()
    with closing(db.conn()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        for row in conn.execute(
            "SELECT * FROM brain_jobs WHERE domain='pipeline' AND status!='stopped'"
        ):
            bound = json.loads(row["source"])
            if bound["kind"] != source:
                continue
            if row["member"] == user["username"] and bound.get("location") == loc:
                conn.commit()
                return brain._view(brain.job(row["id"]))
            raise HTTPException(
                409, "Stop the existing recovery job for this source first."
            )
        name = "Daily recovery · " + ("Connected CRM" if loc else "Workspace leads")
        jid = conn.execute(
            """INSERT INTO brain_jobs(member, domain, name, goal, caps, source, status, blocked, next_check, started, created, updated)
                      VALUES(?,'pipeline',?,'{}','{}',?,'running','{}',?,?,?,?)""",
            (
                user["username"],
                name,
                json.dumps({"kind": source, "location": loc}),
                now,
                now,
                now,
                now,
            ),
        ).lastrowid
    db.audit(user["username"], "brain_job_start", f"brain:{jid}", name)
    if not loc:
        brain.check(jid, now)
    return brain._view(brain.job(jid))


def _active(jid):
    return not autonomy.paused() and db.q(
        "SELECT id FROM brain_jobs WHERE id=? AND status='running'", (jid,), one=True
    )


def _pending(email):
    return db.q(
        """SELECT 1 FROM queue WHERE (lower(recipient)=? OR lower(recipient) LIKE ?)
                 AND channel='email' AND status IN ('pending','blocked_guardrail','approved')
                 AND (status!='approved' OR NOT json_valid(meta) OR json_extract(meta,'$.delivery') IS NULL) LIMIT 1""",
        (email, "%<" + email + ">"),
        one=True,
    )


def _local(only=None):
    if only is not None:
        return db.q("SELECT * FROM leads WHERE id=? AND demo=0", (only,))
    return db.q("""SELECT * FROM leads WHERE demo=0 AND email!='' AND lower(status) IN ('new','open','qualified','warm','hot','routed:closer-pool','routed:setter-pool')
                 ORDER BY score DESC, created DESC LIMIT 500""")


def _crm_rows(p, only=None):
    names = p.stage_names()
    today = dt.datetime.now(dt.timezone.utc)
    events = p.appointments(
        today - dt.timedelta(days=30), today + dt.timedelta(days=90)
    )
    opportunities = sorted(
        p.opportunities(status="open"),
        key=lambda o: o.get("monetaryValue") or 0,
        reverse=True,
    )
    visited = set()
    for o in opportunities:
        cid = o.get("contactId")
        if not cid or (only and cid != only) or cid in visited:
            continue
        visited.add(cid)
        if not only and len(visited) > 30:
            break
        stage = names.get(o.get("pipelineStageId"))
        if (
            not stage
            or p.stage_is(
                stage,
                (
                    "book",
                    "appointment",
                    "scheduled",
                    "showed",
                    "won",
                    "lost",
                    "closed",
                    "abandon",
                    "replied",
                ),
            )
            or p.has_appointment(cid, events)
        ):
            continue
        c = p.get(cid)
        if not c or c.get("id") != cid or p.dnd(c) or p.is_example(c):
            continue
        last = p.a.latest_activity(cid)
        if not last or last[0] != "outbound":
            continue
        yield {
            "id": cid,
            "email": c.get("email"),
            "name": p.display(c),
            "message": stage,
            "contact_at": last[1],
        }


def _eligible(row, remote, cutoff, current_job=None):
    from .delivery_bridge import EMAIL

    email = (row.get("email") or "").strip().lower()
    if not EMAIL.fullmatch(email) or crm_followups._suppressed(email):
        return False
    from .areas.email_send import suppressed

    if email in {str(x).strip().lower() for x in suppressed()}:
        return False
    if remote:
        return 0 < row["contact_at"] <= cutoff
    if (row.get("status") or "").lower() not in (
        "new",
        "open",
        "qualified",
        "warm",
        "hot",
        "routed:closer-pool",
        "routed:setter-pool",
    ):
        return False
    if leads.suppressed(row) or leads.lifecycle(row) != "open":
        return False
    rows = [
        r
        for r in leads._rows_for(row["id"])
        if current_job is None
        or leads._meta(r["meta"]).get("pipeline_job") != current_job
        or leads.delivered(r)
    ]
    last = leads.last_contact(row, rows)
    if any(
        leads._is_fu(r) and r["status"] == "approved" and not leads.delivered(r)
        for r in rows
    ):
        return False
    return 0 < (last or row.get("created") or 0) <= cutoff


def delivery_allowed(meta, to):
    """An owner tap cannot revive a stopped job or a changed opportunity."""
    from . import operator_brain as brain

    j = brain.job(meta["pipeline_job"])
    if not j or j["domain"] != "pipeline" or not _active(j["id"]):
        return False
    remote = j["source"]["kind"] == "crm"
    if remote:
        p = crm.provider()
        if not p or _location(p) != j["source"]["location"]:
            return False
        rows = _crm_rows(p, meta["crm_contact_id"])
    else:
        rows = _local(meta["lead_id"])
    return any(
        (r.get("email") or "").strip().lower() == to.lower()
        and _eligible(r, remote, time.time() - QUIET * DAY, j["id"])
        for r in rows
    )


def _recover(j, now):
    remote = j["source"]["kind"] == "crm"
    if remote:
        p = crm.provider()
        if not p or _location(p) != j["source"]["location"]:
            raise LookupError("location")
        rows = _crm_rows(p)
    else:
        rows = _local()
    counts = Counter()
    ids = []
    with member_context.for_saved_client(j["member"], None):
        # Only resources that the workspace owner has put on their profile.
        resources = [
            a
            for a in leads.assets(j["member"])
            if a["kind"] in ("profile_asset", "link")
        ]
    for row in rows:
        if len(ids) >= LIMIT or not _active(j["id"]):
            break
        counts["checked"] += 1
        email = (row.get("email") or "").strip().lower()
        if not _eligible(row, remote, now - QUIET * DAY) or _pending(email):
            continue
        if remote and crm_followups._waiting(row["id"]):
            continue
        history = db.q(
            """SELECT meta,created,status FROM queue WHERE lower(recipient)=? AND channel='email'
                        AND agent='sales' ORDER BY id DESC LIMIT 50""",
            (email,),
        )
        if history and (
            history[0]["created"] > now - QUIET * DAY
            or history[0]["status"] == "rejected"
        ):
            continue
        used = {leads._meta(r["meta"]).get("asset_key") for r in history}
        asset = leads.pick(resources, used, row)
        if not asset:
            counts["missing_resource"] += 1
            continue
        body = leads.body_for(row, asset)
        key = brain_key(email, now)
        if not _active(j["id"]) or not action_safety.once(key, "pipeline"):
            continue
        meta = {
            "pipeline_job": j["id"],
            "scheduled": True,
            "prospect_facing": True,
            "owner": j["member"],
            "prior_contact": "Open CRM opportunity" if remote else "Workspace lead",
            "asset_key": asset["key"],
            "no_reply_days": QUIET,
            ("crm_contact_id" if remote else "lead_id"): row["id"],
        }
        qid = db.enqueue(
            None,
            "sales",
            "follow-up (daily recovery)",
            "email",
            email,
            "A resource for your next step",
            body,
            meta,
            False,
        )
        if qid:
            ids.append(qid)
    return counts, ids


def brain_key(email, now):
    import hashlib

    return (
        "recovery:"
        + str(int(now // DAY))
        + ":"
        + hashlib.sha256(email.encode()).hexdigest()
    )


def check(j, now):
    from . import operator_brain as brain

    jid = j["id"]
    if autonomy.paused():
        return []
    if not db.q(
        "SELECT 1 FROM users WHERE username=? AND role='owner'",
        (j["member"],),
        one=True,
    ):
        brain.pause(jid, "system")
        return []
    if not db.xn(
        """UPDATE brain_jobs SET next_check=? WHERE id=? AND next_check<=? AND status='running'""",
        (now + DAY, jid, now),
    ):
        return []
    day = brain._day(j, now)
    try:
        counts, ids = _recover(j, now)
    except Exception as exc:
        db.audit("system", "recovery_held", f"brain:{jid}", type(exc).__name__)
        return [
            brain._decide(
                j,
                day,
                now,
                stage="recovery",
                variant="",
                rule=None,
                action="ask",
                params={},
                shown={},
                entry="I couldn't finish checking eligibility. Review the source and any drafts in Approvals. I'll retry tomorrow.",
                status="waiting",
            )
        ]
    text = f"Reviewed {counts['checked']} records. Prepared {len(ids)} follow-up drafts for approval. Nothing was sent."
    if counts["missing_resource"]:
        text += f" {counts['missing_resource']} eligible leads need a new resource. Add a guide, checklist or training link to your profile."
    out = []
    for qid in ids:
        out.append(
            brain._decide(
                j,
                day,
                now,
                stage="recovery",
                variant="",
                rule=None,
                action="follow_up",
                params={},
                shown={},
                entry=f"Follow-up #{qid} is ready for review.",
                status="queued",
                queue_id=qid,
                approval="queued",
            )
        )
    out.append(
        brain._decide(
            j,
            day,
            now,
            stage="recovery",
            variant="",
            rule=None,
            action="review_pipeline",
            params={},
            shown={**counts, "drafted": len(ids)},
            entry=text,
            status="applied",
        )
    )
    return out
