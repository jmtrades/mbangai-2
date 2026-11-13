"""Fix prompt 13 Nov (P0): the member product areas a paying workspace owner is shown, made real or honestly labelled.

- POST /api/leads creates a lead in THIS workspace (nothing is sent; do_not_contact is stored as the lead's status, which every send
  path already refuses: lead_followups.suppressed). It never starts client research.
- POST /api/inbox/draft creates a follow-up DRAFT in the approval queue (subject, body, recipient). It stays a draft until the member
  approves it in the queue; this endpoint never calls a mail or SMS provider. GET /api/inbox/drafts lists them.
- AREA_ALIASES: paths a member (or a tester) reasonably tries for an advertised area. Each answers with the real member endpoint's data
  or one honest "where this lives / not ready yet" body instead of a raw 403 "Not available in your workspace"."""
import json, re, time

from fastapi import APIRouter, Body, Depends, HTTPException

from . import db
from .auth import require as R

router = APIRouter()
_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[A-Za-z]{2,24}$")


def _s(p, k, n):
    v = p.get(k)
    return re.sub(r"\s+", " ", str(v)).strip()[:n] if isinstance(v, (str, int, float)) and str(v).strip() else ""


def _cols():
    try: return {r["name"] for r in db.q("PRAGMA table_info(leads)")}
    except Exception: return set()


@router.post("/api/leads")
def lead_create(p: dict = Body(...), u=Depends(R("leads"))):
    name, email = _s(p, "name", 120), _s(p, "email", 200).lower()
    if not name and not email: raise HTTPException(400, "Give the lead a name or an email.")
    if email and not _EMAIL.match(email): raise HTTPException(400, "That email doesn't look right.")
    dnc = bool(p.get("do_not_contact"))
    extra = {k: _s(p, k, 300) for k in ("phone", "notes", "company") if _s(p, k, 300)}
    lid = db.x("INSERT INTO leads(name,email,source,message,answers,score,tier,status,created,demo) VALUES(?,?,?,?,?,?,?,?,?,0)",
               (name or email, email, _s(p, "source", 80) or "added by hand", _s(p, "message", 2000), json.dumps(extra), None, None,
                "do_not_contact" if dnc else "new", time.time()))
    db.audit(u["username"], "lead_created", f"lead:{lid}", ("do not contact; " if dnc else "") + "added by hand, nothing sent")
    row = db.q("SELECT * FROM leads WHERE id=?", (lid,), one=True)
    return {"ok": True, "lead": row, "do_not_contact": dnc, "sent": 0,
            "message": "Saved to your leads. Nothing was sent." + (" Marked do not contact: no follow-up or message will ever go to them." if dnc else "")}


@router.patch("/api/leads/{lid}")
def lead_update(lid: int, p: dict = Body(...), u=Depends(R("leads"))):
    row = db.q("SELECT * FROM leads WHERE id=?", (lid,), one=True)
    if not row: raise HTTPException(404, "not found")
    if "do_not_contact" in p:
        st = "do_not_contact" if p.get("do_not_contact") else ("new" if row["status"] == "do_not_contact" else row["status"])
        db.x("UPDATE leads SET status=? WHERE id=?", (st, lid)); db.audit(u["username"], "lead_dnc", f"lead:{lid}", st)
    return {"ok": True, "lead": db.q("SELECT * FROM leads WHERE id=?", (lid,), one=True)}


def _blocked(lead, to):
    """Why nothing may go to this person (plain words), or None. A lead uses every send path's own check; a bare address the
    never-contact list and the email suppression list."""
    if lead:
        if (lead.get("status") or "").lower() == "do_not_contact": return "do not contact"
        from . import lead_followups
        why = lead_followups.suppressed(lead)
        return why.replace("_", " ") if why else None
    from .action_safety import never_contact
    if never_contact(to): return "never contact"
    try:
        from .areas.email_send import suppressed as _sup
        if to.lower() in {str(x).strip().lower() for x in _sup()}: return "unsubscribed"
    except Exception: pass
    return None


@router.post("/api/inbox/draft")
def followup_draft(p: dict = Body(...), u=Depends(R("inbox"))):
    to, subject, body = _s(p, "to", 200) or _s(p, "recipient", 200), _s(p, "subject", 160), str(p.get("body") or "").strip()[:5000]
    lead = None
    if p.get("lead_id"):
        try: lead = db.q("SELECT * FROM leads WHERE id=?", (int(p["lead_id"]),), one=True)
        except (TypeError, ValueError): lead = None
        if not lead: raise HTTPException(404, "That lead isn't in your workspace.")
        to = to or (lead.get("email") or "")
    if not to: raise HTTPException(400, "Who is it to? Give an email address (or a lead).")
    if not body: raise HTTPException(400, "Write the message body.")
    why = _blocked(lead, to)
    if why: raise HTTPException(409, f"Not drafted: this person is marked {why}, so nothing may go to them.")
    channel = "sms" if re.fullmatch(r"\+?[\d\s()-]{7,20}", to) else "email"
    qid = db.enqueue(None, "followup", "follow-up", channel, to, subject or "Following up", body,
                     meta={"prospect_facing": True, "prior_contact": "member's own lead" if lead else "member's own contact", "lead_id": (lead or {}).get("id"),
                           "draft_only": True, "source": "inbox_draft"})
    item = db.q("SELECT id, status, kind, channel, recipient, subject, body, created FROM queue WHERE id=?", (qid,), one=True)
    db.audit(u["username"], "followup_drafted", f"queue:{qid}", "draft only, waiting for approval")
    return {"ok": True, "draft": item, "sent": False, "send": False,
            "message": "Draft saved in your approval queue. Nothing is sent until you approve it there." if item["status"] != "blocked_guardrail"
                       else "Draft saved, but the safety check is holding it: edit it in your approval queue before it can be approved."}


@router.get("/api/inbox/drafts")
def followup_drafts(u=Depends(R("inbox"))):
    rows = db.q("SELECT id, status, kind, channel, recipient, subject, body, created FROM queue WHERE kind='follow-up' ORDER BY id DESC LIMIT 100")
    return {"drafts": rows, "note": "Drafts wait in your approval queue. Nothing here has been sent."}


# Paths a member reasonably tries for an advertised area -> (real member path to serve, or None) and an honest note.
AREA_ALIASES = {
    "/api/billing": ("/api/credits/billing", None),
    "/api/channels": ("/api/channels/status", None),
    "/api/growth/followup": ("/api/inbox/drafts", "Follow-ups are drafts in your approval queue: POST /api/inbox/draft makes one; nothing sends until you approve it."),
    "/api/growth/followups": ("/api/inbox/drafts", None),
    "/api/followups": ("/api/inbox/drafts", None),
    "/api/connectors": ("/api/oauth/inventory", "Connect real accounts in Settings > Connections. The Channels page is a practice simulator."),
    "/api/reporting": (None, "Reports aren't a separate screen yet. Your Home and the weekly check-in show your numbers; ask the chat for a weekly report."),
    "/api/reports": (None, "Reports aren't a separate screen yet. Your Home and the weekly check-in show your numbers; ask the chat for a weekly report."),
    "/api/command": (None, "The command centre is the platform owner's screen. Your Home is your workspace at a glance."),
    "/api/command-centre": (None, "The command centre is the platform owner's screen. Your Home is your workspace at a glance."),
    "/api/booking": (None, "Booking: connect your calendar in Settings > Connections. Booked calls then show in Call review. Nothing books itself."),
    "/api/bookings": (None, "Booking: connect your calendar in Settings > Connections. Booked calls then show in Call review. Nothing books itself."),
}


def alias_for(path, method):
    """(new_path, note) for a member-area alias, or None. A POST to the follow-up alias goes to the draft maker."""
    a = AREA_ALIASES.get(path.rstrip("/"))
    if not a: return None
    if path.rstrip("/").startswith(("/api/growth/followup", "/api/followups")) and method == "POST": return ("/api/inbox/draft", a[1])
    if method not in ("GET", "HEAD") and a[0] in ("/api/credits/billing", "/api/channels/status", "/api/oauth/inventory", "/api/inbox/drafts"): return (None, a[1] or "Read-only here.")
    return a


def honest_body(path, note):
    return {"available": False, "area": path.rstrip("/").rsplit("/", 1)[-1], "message": note,
            "note": "This isn't an error: it tells you where this lives in your workspace."}
