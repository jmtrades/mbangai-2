"""Fix prompt 13 Nov (P0): the member product areas a paying workspace owner is shown, made real or honestly labelled.

- POST /api/leads creates a lead in THIS workspace (nothing is sent; do_not_contact is stored as the lead's status, which every send
  path already refuses: lead_followups.suppressed). It never starts client research.
- POST /api/inbox/draft creates a follow-up DRAFT in the approval queue (subject, body, recipient). It stays a draft until the member
  approves it in the queue; this endpoint never calls a mail or SMS provider. GET /api/inbox/drafts lists them.
- AREA_ALIASES: paths a member (or a tester) reasonably tries for an advertised area. Each answers with the real member endpoint's data
  or one honest "where this lives / not ready yet" body instead of a raw 403 "Not available in your workspace"."""
from .profile_fields import clip_words
import json, re, time

from fastapi import APIRouter, Body, Depends, HTTPException

from . import db
from .auth import require as R

router = APIRouter()

def _lead_user(lid: int, u=Depends(R("leads"))):
    """perf1216 s6: a lead reached by its number follows the same setter / closer routing as the list (app.lead_lane_ok)."""
    from .app import lead_user
    return lead_user(lid, u)
_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[A-Za-z]{2,24}$")


def _s(p, k, n):
    v = p.get(k)
    return re.sub(r"\s+", " ", str(v)).strip()[:n] if isinstance(v, (str, int, float)) and str(v).strip() else ""


def _cols():
    try: return {r["name"] for r in db.q("PRAGMA table_info(leads)")}
    except Exception: return set()


@router.post("/api/leads/search")
def lead_search_run(p: dict = Body(...), u=Depends(R("leads"))):
    """addendum c87a9f85 E-13: the Leads page's "Find leads": the same lead_search.find path the chat uses (one lead search, P0-5).
    No AI and no credits; rows are saved to Leads and openers wait in the approval queue. Not connected -> an honest note, no DEMO rows."""
    q = _s(p, "query", 300).strip()
    if len(q) < 3: raise HTTPException(400, "Say who you're looking for, e.g. \"fitness coaches in Manchester on Instagram\".")
    from . import lead_search
    res = lead_search.find(q, user=u)
    keep = ("name", "handle", "platform", "niche", "offer", "url", "followers", "fit")
    return {"query": q, "connected": bool(res.get("connected")), "message": res.get("message") or "", "credits": 0,
            "rows": [{k: r.get(k) for k in keep if r.get(k) is not None} for r in res.get("rows") or []],
            "saved": len(res.get("saved") or []), "openers": len(res.get("openers") or [])}


@router.get("/api/leads/suggested")
def leads_suggested(u=Depends(R("leads"))):
    """JI-04: leads lead search found, waiting for a member to approve each one (not in the CRM, not worked by outreach)."""
    from . import lead_search
    return {"rows": lead_search.suggested_rows(), "days": lead_search.suggested_days(), "auto_add": lead_search.auto_add()}


@router.post("/api/leads/{lid}/approve")
def leads_approve(lid: int, u=Depends(_lead_user)):
    from . import lead_search
    return lead_search.approve(lid, u["username"])


@router.post("/api/leads/{lid}/dismiss")
def leads_dismiss(lid: int, u=Depends(_lead_user)):
    from . import lead_search
    return lead_search.dismiss(lid, u["username"])


AUTO_NOTE = ("Off: found leads wait in Suggested leads until someone approves each one. Leave this off until the lead-search assessment is "
             "signed off.")


@router.get("/api/leads/auto-add")
def leads_auto_add(u=Depends(R("settings"))):
    from . import lead_search
    return {"on": lead_search.auto_add(), "note": AUTO_NOTE if not lead_search.auto_add() else "On: found leads go straight into Leads."}


@router.post("/api/leads/auto-add")
def leads_auto_add_set(p: dict = Body(...), u=Depends(R("settings"))):
    from . import lead_search
    lead_search.set_auto_add(bool((p or {}).get("on")), u["username"])
    return leads_auto_add(u)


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


@router.post("/api/leads/import")
def lead_import(p: dict = Body(...), u=Depends(R("leads"))):
    """A19: CSV import with a preview. Header row optional (name,email,phone,source,notes). Rows whose email is already a lead, or
    repeated in the file, are skipped (dedupe). dry_run=true only previews. Nothing is ever sent."""
    import csv, io
    raw = str(p.get("csv") or "")
    if len(raw) > CSV_MAX_CHARS:   # B13: said, never silently cut mid-row
        raise HTTPException(413, f"That file is too big to import in one go (up to {CSV_MAX_ROWS} rows / 200 KB). Split it and import each part.")
    try: rows = [r for r in csv.reader(io.StringIO(raw)) if any(c.strip() for c in r)]
    except csv.Error: raise HTTPException(400, "That doesn't read as a CSV. Use one lead per line: name, email, phone, source, notes.")
    if not rows: raise HTTPException(400, "Paste at least one row: name, email, phone, source, notes.")
    cols = ["name", "email", "phone", "source", "notes"]
    if any(c.strip().lower() in ("name", "email") for c in rows[0]):
        cols = [c.strip().lower() for c in rows[0]]; rows = rows[1:]
    have = {str(r["email"] or "").lower() for r in db.q("SELECT email FROM leads WHERE email IS NOT NULL AND email<>''")}
    have_names = {str(r["name"] or "").strip().lower() for r in db.q("SELECT name FROM leads WHERE email IS NULL OR email=''")}
    over = max(0, len(rows) - CSV_MAX_ROWS)
    seen, out = set(), []
    for r in rows[:CSV_MAX_ROWS]:
        d = {cols[i]: c.strip() for i, c in enumerate(r) if i < len(cols)}
        name, email = d.get("name", "")[:120], d.get("email", "")[:200].lower()
        why = None
        if not name and not email: why = "no name or email"
        elif email and not _EMAIL.match(email): why = "email doesn't look right"
        elif email and email in have: why = "already a lead"
        elif email and email in seen: why = "repeated in this file"
        elif not email and name.lower() in have_names: why = "already a lead"
        elif not email and ("n:" + name.lower()) in seen: why = "repeated in this file"
        seen.add(email or "n:" + name.lower())
        out.append({"name": name, "email": email, "phone": d.get("phone", "")[:40], "source": d.get("source", "")[:80] or "CSV import",
                    "notes": d.get("notes", "")[:300], "skip": why})
    add = [x for x in out if not x["skip"]]
    if p.get("dry_run", True):
        return {"ok": True, "preview": out, "will_add": len(add), "will_skip": len(out) - len(add), "over_limit": over, "sent": 0,
                **({"note": f"Only the first {CSV_MAX_ROWS} rows are read; {over} more were left out. Import them separately."} if over else {})}
    for x in add:
        extra = {k: x[k] for k in ("phone", "notes") if x[k]}
        db.x("INSERT INTO leads(name,email,source,message,answers,score,tier,status,created,demo) VALUES(?,?,?,?,?,?,?,?,?,0)",
             (x["name"] or x["email"], x["email"], x["source"], "", json.dumps(extra), None, None, "new", time.time()))
    db.audit(u["username"], "leads_imported", "leads", f"{len(add)} added, {len(out) - len(add)} skipped; nothing sent")
    return {"ok": True, "added": len(add), "skipped": len(out) - len(add), "over_limit": over, "sent": 0,
            "message": f"Added {len(add)} lead{'s' if len(add) != 1 else ''}; skipped {len(out) - len(add)}." +
                       (f" {over} rows past the {CSV_MAX_ROWS}-row limit were left out." if over else "") + " Nothing was sent."}


CSV_MAX_ROWS, CSV_MAX_CHARS = 500, 200_000


@router.patch("/api/leads/{lid}")
def lead_update(lid: int, p: dict = Body(...), u=Depends(_lead_user)):
    row = db.q("SELECT * FROM leads WHERE id=?", (lid,), one=True)
    if not row: raise HTTPException(404, "not found")
    if "do_not_contact" in p:
        st = "do_not_contact" if p.get("do_not_contact") else ("new" if row["status"] == "do_not_contact" else row["status"])
        db.x("UPDATE leads SET status=? WHERE id=?", (st, lid)); db.audit(u["username"], "lead_dnc", f"lead:{lid}", st)
    return {"ok": True, "lead": db.q("SELECT * FROM leads WHERE id=?", (lid,), one=True)}


QUAL_STATUS = {"hot": "qualified", "warm": "qualified"}


def next_step(status, tier=None, unknown=None):
    """P1-5: the one plain next step the Leads panel shows after qualifying."""
    if status == "do_not_contact": return "Nothing: they're marked do not contact."
    if status == "qualified":
        return "Propose a time for a call." if tier == "hot" else "Send a short reply and offer a call."
    if status == "not_yet":
        return "Ask them: " + ", ".join(str(u).replace("_", " ") for u in (unknown or [])[:3]) + "." if unknown else "Ask the remaining questions."
    return "Keep them on your nurture list for now."


@router.get("/api/leads/qualify/questions")
def qualify_questions(u=Depends(R("leads"))):
    from .agents import sales
    return {"questions": sales.QUESTIONS, "note": "Ask these on a call or by message, then record the answers. Nothing is sent from here."}


@router.post("/api/leads/{lid}/qualify")
def lead_qualify(lid: int, p: dict = Body(...), u=Depends(_lead_user)):
    """A19: record the lead's answers to the qualifying questions and score them with the same transparent scorer every inbound path
    uses (agents.sales.score_lead). Status: qualified (hot/warm) / not_yet (unanswered core questions) / not_a_fit. Nothing is sent."""
    from .agents import sales
    row = db.q("SELECT * FROM leads WHERE id=?", (lid,), one=True)
    if not row: raise HTTPException(404, "That lead isn't in your workspace.")
    keys = [q["key"] for q in sales.QUESTIONS]
    ans = {k: _s(p.get("answers") if isinstance(p.get("answers"), dict) else p, k, 500) for k in keys}
    if not any(ans.values()): raise HTTPException(400, "Record at least one answer to the qualifying questions.")
    sc = sales.score_lead(ans, asked=[k for k in keys if ans[k]])
    status = QUAL_STATUS.get(sc["tier"]) or ("not_yet" if sc["unknown"] else "not_a_fit")
    if (row.get("status") or "") == "do_not_contact": status = "do_not_contact"
    try: prev = json.loads(row.get("answers") or "{}")
    except Exception: prev = {}
    prev = prev if isinstance(prev, dict) else {}
    prev["qualification"] = {"answers": ans, "score": sc["score"], "tier": sc["tier"], "breakdown": sc["breakdown"], "unknown": sc["unknown"], "at": time.time(),
                             "status": status, "next_step": next_step(status, sc["tier"], sc["unknown"])}   # P1-5: what the Leads panel shows
    db.x("UPDATE leads SET answers=?, score=?, tier=?, status=? WHERE id=?", (json.dumps(prev), sc["score"], sc["tier"], status, lid))
    db.audit(u["username"], "lead_qualified", f"lead:{lid}", f"{status} ({sc['tier']}, {sc['score']}); nothing sent")
    label = {"qualified": "Qualified", "not_yet": "Not yet: some answers are missing", "not_a_fit": "Not a fit right now", "do_not_contact": "Do not contact"}[status]
    return {"ok": True, "status": status, "label": label, "score": sc["score"], "tier": sc["tier"], "breakdown": sc["breakdown"],
            "ask_next": sc["unknown"], "next_step": prev["qualification"]["next_step"], "lead": db.q("SELECT * FROM leads WHERE id=?", (lid,), one=True), "sent": 0}


def _slot(v):
    import datetime as dt
    s = str(v or "").strip()
    try: d = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError: return None
    return d if d.tzinfo else None


@router.post("/api/leads/{lid}/propose-time")
def lead_propose_time(lid: int, p: dict = Body(...), u=Depends(_lead_user)):
    """A19: "Propose a time". The member gives 1-3 slots (ISO time with an offset) from their own availability; one booking DRAFT goes to
    the approval queue carrying meta.booking (start, minutes, tz) so approving it books through the connected calendar (delivery_bridge,
    which says PRACTICE when none is connected). Addendum c87a9f85 E-05: the G22 follow-ups (day 3/7/14, the shared cadence) are drafted
    with it, held, unless they already exist; calendar reminders still wait for a confirmed booking. Nothing is sent or booked here."""
    import datetime as dt
    row = db.q("SELECT * FROM leads WHERE id=?", (lid,), one=True)
    if not row: raise HTTPException(404, "That lead isn't in your workspace.")
    to = (row.get("email") or "").strip()
    if not to: raise HTTPException(400, "Add an email address to this lead first: the invite goes to their email.")
    why = _blocked(row, to)
    if why: raise HTTPException(409, f"Not drafted: this person is marked {why}, so nothing may go to them.")
    raw = p.get("slots") if isinstance(p.get("slots"), list) else [p.get("start")]
    slots = [d for d in (_slot(x) for x in raw[:3]) if d]
    if not slots: raise HTTPException(400, "Give at least one time with its time zone, e.g. 2026-12-01T15:00:00+00:00.")
    now = dt.datetime.now(dt.timezone.utc)
    if any(d <= now for d in slots): raise HTTPException(400, "That time has already passed. Pick a time in the future.")
    try: minutes = max(10, min(120, int(p.get("minutes") or 30)))
    except (TypeError, ValueError): minutes = 30
    from . import booking_notify as _bn
    tz = _s(p, "tz", 60) or _bn.tz_name()
    from .member_lead import first_name as _first
    first = _first(row.get("name"))   # P1-5: never "Hi Lead," / "Hi Test,"
    def fmt(d):   # round on 53d72055, D-4: the time as the workspace (and the person invited) reads it, so a June slot is BST, not "UTC"
        try:
            from zoneinfo import ZoneInfo
            l = d.astimezone(ZoneInfo(tz))
        except Exception:
            return d.strftime("%a %d %b %Y %H:%M") + (" UTC" if d.utcoffset() == dt.timedelta(0) else d.strftime(" (UTC%z)"))
        return l.strftime("%a %d %b %Y %H:%M") + (" UK time" if tz == "Europe/London" else f" {l.tzname()} ({tz})")
    times = "\n".join(f"- {fmt(d)}" for d in slots)
    body = (f"Hi {first},\n\nThanks for the chat. Would one of these times work for a {minutes}-minute call?\n{times}\n\n"
            "Reply with the one that suits you and I'll send the invite.")
    qid = db.enqueue(None, "sales", "booking", "calendar", to, "A time for our call", body,
                     meta={"prospect_facing": True, "transactional": True, "lead_id": lid, "draft_only": True, "source": "propose_time",
                           "booking": {"start": slots[0].isoformat(), "minutes": minutes, "tz": tz, "title": "Call", "options": [d.isoformat() for d in slots]}})
    if not qid: return {"ok": False, "sent": False, "booked": False, "followups": [], "message": db.NOT_QUEUED}   # c87 E-15
    item = db.q("SELECT id, status, kind, channel, recipient, subject, body, created FROM queue WHERE id=?", (qid,), one=True)
    fus = _propose_followups(lid, row, to, first, slots[0], fmt)
    db.audit(u["username"], "booking_proposed", f"queue:{qid}", f"lead:{lid}; draft only, waiting for approval; {len(fus)} follow-up drafts")
    return {"ok": True, "draft": item, "sent": False, "booked": False, "followups": fus,
            "message": "Booking draft saved in your approval queue" + (f", with {len(fus)} follow-ups (day {', '.join(str(f['day']) for f in fus)})" if fus else "") +
                       ". Nothing is sent or booked until you approve it there."}


def _propose_followups(lid, row, to, first, slot, fmt):
    """E-05: day 3/7/14 follow-up drafts after a proposed time (the G22 cadence), held in the queue with meta.lead_id. Deduplicated: none
    are added while this lead already has follow-up drafts waiting."""
    import time as _t
    from . import followup_cadence as _fc, settings
    waiting = db.q("SELECT meta FROM queue WHERE status IN ('pending','blocked_guardrail') AND kind LIKE 'follow-up%'") or []
    for w in waiting:
        try:
            if str(json.loads(w["meta"] or "{}").get("lead_id")) == str(lid): return []
        except Exception: pass
    from . import member_facts as _mf   # audit 596beae5 item 11: the sign-off is the workspace's own business name (profile, then Get started)
    brand = _mf.business_name() or ((settings.get("business", {}) or {}).get("name") or "the team")
    ask = f"{fmt(slot)} is still free for a short call if you'd like it."
    cad = list(_fc.days()); out = []
    for i, day in enumerate(cad):
        if i == 0: body = f"Hi {first},\n\nJust making sure my note about a call reached you. {ask}\n\nSpeak soon,\n{brand}"
        elif i == len(cad) - 1: body = (f"Hi {first},\n\nLast note from me on this. If now isn't the right time, no problem at all. Whenever you're ready, "
                                       f"reply here and I'll pick it up.\n\nSpeak soon,\n{brand}")
        else: body = f"Hi {first},\n\nA quick nudge in case the times got buried. Reply with a time that suits you and I'll send the invite.\n\nSpeak soon,\n{brand}"
        q = db.enqueue(None, "sales", f"follow-up {i + 1}", "email", to, "A time for our call", body,   # audit 596beae5 item 13: no "Re:", there is no thread to reply to yet
                       meta={"prospect_facing": True, "lead_id": lid, "draft_only": True, "source": "propose_time", "day": day, "followup": True,
                             "opener": False, "prior_contact": "a time for a call was proposed to this enquiry",
                             "send_at": _t.time() + day * 86400})
        if q: out.append({"queue_id": q, "day": day})
    return out


@router.post("/api/leads/{lid}/outreach")
def lead_outreach(lid: int, p: dict = Body(default={}), u=Depends(_lead_user)):
    """B13: a first message (and value-only follow-ups) for THIS lead, written with AI from the member's profile and only what is stored on
    the lead (outreach_loop.lead_drafts: the member-AI gate, one charge, the claim checker, the P9 #8 house rules). AI paused -> the
    built-in version, labelled as a template, 0 credits. Every draft waits in the approval queue; nothing is sent. A do-not-contact /
    STOP / unsubscribed person gets no draft at all (Q4)."""
    from . import outreach_loop as OL
    row = db.q("SELECT * FROM leads WHERE id=?", (lid,), one=True)
    if not row: raise HTTPException(404, "That lead isn't in your workspace.")
    to = (row.get("email") or "").strip()
    why = _blocked(row, to)
    if why: raise HTTPException(409, f"No draft: this person is marked {why}, so nothing may go to them.")
    obs = _s(p, "observation", 300)
    if obs:   # what the member saw becomes a fact stored on the lead, so the draft only ever uses stored facts
        try: a = json.loads(row.get("answers") or "{}")
        except Exception: a = {}
        a = a if isinstance(a, dict) else {}
        a["observation"] = obs
        db.x("UPDATE leads SET answers=? WHERE id=?", (json.dumps(a), lid)); row["answers"] = json.dumps(a)
    prof = OL.member_profile(u["username"])
    if prof is None:
        try:
            from . import member_context as _mc; prof = _mc.profile(u["username"]) or {}
        except Exception: prof = {}
    from . import followup_cadence as _FC
    days = _FC.days() if p.get("followups", True) else ()   # G22: the shared cadence (default day 3/7/14)
    name = (row.get("name") or to or "this lead").strip()
    d = OL.lead_drafts(row, prof, days=days, label=f"Outreach draft: {name}")
    if d.get("missing"):
        raise HTTPException(400, "Add what you sell and who it's for in your Business profile first, then draft again. Nothing was charged.")
    channel = "email (approval needed)" if to else "dm (approval needed)"
    recipient = to or name
    base = {"prospect_facing": True, "lead_id": lid, "draft_only": True, "transport": "none until approved", "outreach": True,
            "ai": bool(d["ai"]), "template": bool(d["template"]), "label": d["label"], "lead": {"name": name, "email": to}}
    ids = [db.enqueue(None, "outreach", "opener", channel, recipient, clip_words(f"First message to {name}", 160), d["opener"], meta={**base, "opener": True})]
    if not ids[0]: return {"ok": False, "sent": False, "queue_ids": [], "message": db.NOT_QUEUED}   # c87 E-15
    for day, body in zip(d["days"], d["followups"]):
        ids.append(db.enqueue(None, "outreach", f"follow-up day {day}", channel, recipient, clip_words(f"Follow-up (day {day}) to {name}", 160), body,
                              meta={**base, "opener": False, "day": day, "prior_contact": f"opener queue {ids[0]}"}))
    ids = [i for i in ids if i]
    rows = [db.q("SELECT id, status, kind, channel, recipient, subject, body FROM queue WHERE id=?", (i,), one=True) for i in ids]
    db.audit(u["username"], "outreach_drafted", f"lead:{lid}", f"{len(ids)} drafts ({'AI' if d['ai'] else 'built-in template'}); nothing sent")
    held = sum(1 for r in rows if r and r["status"] == "blocked_guardrail")
    what = f"a first message and {len(ids) - 1} follow-up{'s' if len(ids) != 2 else ''}" if len(ids) > 1 else "a first message"
    msg = (f"Drafted {what} with AI from your profile and this lead's details ({d['cost_credits']} credits)." if d["ai"]
           else f"{TEMPLATE_NOTE}: {d['reason']}. Drafted {what} from your profile.")
    msg += " They're in your approval queue; nothing is sent until you approve them." + (f" {held} held by a safety check until you edit it." if held else "")
    if p.get("member_view") and not d["ai"]:
        msg = f"Standard draft (no credits used). Drafted {what} from your profile. Check your approval queue before sending."
        d = {**d, "label":"Standard draft", "reason":"AI writing unavailable"}
    return {"ok": True, "ai": d["ai"], "template": d["template"], "label": d["label"], "reason": d["reason"], "cost_credits": d["cost_credits"],
            "facts_used": d["facts"], "drafts": rows, "sent": 0, "message": msg,
            "member_message": msg.replace(TEMPLATE_NOTE, "Standard draft (no credits used)")}


TEMPLATE_NOTE = "This is the built-in template, not an AI draft"


@router.post("/api/leads/{lid}/follow-up")
def lead_follow_up(lid: int, p: dict = Body(default={}), u=Depends(_lead_user)):
    """P1-8 (fix-all 81b79317, R16): the Leads "Draft follow-up" button for a lead the member has already contacted. ONE follow-up draft
    on the G19 / II-4 follow-up path (the follow-up agent, else a plain next step), in the approval queue with meta.lead_id. Nothing is
    sent. A do-not-contact / STOP / unsubscribed person gets no draft."""
    row = db.q("SELECT * FROM leads WHERE id=?", (lid,), one=True)
    if not row: raise HTTPException(404, "That lead isn't in your workspace.")
    to = (row.get("email") or "").strip()
    why = _blocked(row, to)
    if why: raise HTTPException(409, f"Not drafted: this person is marked {why}, so nothing may go to them.")
    if not to: raise HTTPException(400, "Add an email address to this lead first: the follow-up goes to their email.")
    from . import lead_followups as _lf   # L-02: a follow-up follows something; a never-contacted lead gets the first message first
    talked = str(row.get("status") or "").lower() in ("contacted", "replied", "engaged", "booked", "called", "messaged", "won", "client")   # a conversation already happened
    if not talked and not any(r["status"] in ("sent", "done") or (r["status"] == "approved" and _lf.delivered(r)) for r in _lf._rows_for(lid)):
        raise HTTPException(409, "Send the first message before a follow-up. Use Draft outreach for this lead first.")
    out = _agent_draft(row, u)
    held = str(out.get("held") or "")
    if not out.get("ok") and (held in ("recent_contact", "cadence_done") or held.startswith("lifecycle:")):   # the member asked for it: a plain next step, as a draft
        out = _next_step_draft(row, u)
    return out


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
    if p.get("deal_id") not in (None, "") and not p.get("lead_id"):   # G19: the Pipeline card's "Draft follow-up"
        return deal_draft(str(p["deal_id"])[:64], u)
    to, subject, body = _s(p, "to", 200) or _s(p, "recipient", 200) or _s(p, "email", 200), _s(p, "subject", 160), str(p.get("body") or "").strip()[:5000]
    lead = None
    if p.get("lead_id"):
        try: lead = db.q("SELECT * FROM leads WHERE id=?", (int(p["lead_id"]),), one=True)
        except (TypeError, ValueError): lead = None
        if not lead: raise HTTPException(404, "That lead isn't in your workspace.")
        to = to or (lead.get("email") or "")
    if not to: raise HTTPException(400, "Who is it to? Give an email address (or a lead).")
    if not body:   # master II-4: a lead id or an email alone asks the follow-up agent to write it (a draft; nothing is sent)
        if not lead and _EMAIL.match(to or ""):
            lead = db.q("SELECT * FROM leads WHERE lower(email)=? ORDER BY id DESC LIMIT 1", (to.lower(),), one=True)
        if not lead: raise HTTPException(404, "That address isn't one of your leads. Add them under Leads first, or write the message yourself.")
        why = _blocked(lead, to)   # P6 item 2: an opted-out lead gets no AI-written follow-up either
        if why: raise HTTPException(409, f"Not drafted: this person is marked {why}, so nothing may go to them.")
        return _agent_draft(lead, u)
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


HELD = {"followup_waiting": "a follow-up for them is already waiting in your approval queue", "no_asset": "there's nothing new and real to offer them yet (build a page or add a resource first)",
        "no_contact_detail": "they have no email address", "unknown_prior_send": "an earlier follow-up was approved but we can't tell whether it went, so I won't repeat it",
        "recent_contact": "you were in touch recently", "never_contacted": "nothing has been sent to them yet, so there is nothing to follow up (draft a first message instead)"}

def _agent_draft(lead, u):
    from . import lead_followups
    r = lead_followups.draft(lead, owner=u["username"], by=u["username"])
    if r.get("queue_id"):
        item = db.q("SELECT id, status, kind, channel, recipient, subject, body, created FROM queue WHERE id=?", (r["queue_id"],), one=True)
        db.audit(u["username"], "followup_drafted", f"queue:{r['queue_id']}", "agent draft, waiting for approval")
        return {"ok": True, "draft": item, "sent": False, "send": False, "lead_id": lead["id"], "written_by": "follow-up agent",
                "message": "The follow-up agent wrote a draft for this lead. It's in your approval queue; nothing is sent until you approve it."}
    if r.get("held") == "no_asset" and (lead.get("email") or "").strip():
        return _next_step_draft(lead, u)   # master v2 II-4: nothing new to offer is still a genuine next step, as a draft
    why = str(r.get("held") or "")
    why = HELD.get(why) or ("they're marked " + why.replace("_", " ").replace("lifecycle:", ""))
    return {"ok": False, "draft": None, "sent": False, "send": False, "lead_id": lead["id"], "held": r.get("held"),
            "message": f"No draft this time: {why}. Nothing was sent."}


def _biz_name(settings):
    """The member's own business name for a sign-off, or "". Never the platform's brand (the copy guardrail holds prospect mail that
    names the course provider, so a draft signed with it could never be approved)."""
    biz = str((settings.get("business") or {}).get("name") or settings.get("brand") or "").strip()[:80]
    return "" if re.search(r"\bm\s*-?\s*bang\b", biz, re.I) else biz


def _next_step_draft(lead, u):
    """A plain, true next-step follow-up (no invented offer, figure or testimonial), in the approval queue. Nothing is sent."""
    try:
        from . import settings
        biz = _biz_name(settings)
    except Exception: biz = ""
    from .member_lead import first_name as _first
    first = _first(lead.get("name"))   # P1-5
    NL = chr(10)
    body = (f"Hi {first}," + NL + NL + "Thanks for getting in touch" + (f" with {biz}" if biz else "") + ". I wanted to follow up personally: would a short call "
            "this week help? Reply with a day and time that suits you and I'll confirm it." + NL + NL
            + "If now isn't the right time, just say so and I won't chase you." + NL + NL + (biz or ""))
    qid = db.enqueue(None, "followup", "follow-up", "email", lead["email"], "Following up", body.strip(),
                     meta={"prospect_facing": True, "prior_contact": "member's own lead", "lead_id": lead["id"], "draft_only": True, "source": "followup_agent_next_step"})
    item = db.q("SELECT id, status, kind, channel, recipient, subject, body, created FROM queue WHERE id=?", (qid,), one=True)
    db.audit(u["username"], "followup_drafted", f"queue:{qid}", "agent next-step draft, waiting for approval")
    return {"ok": True, "draft": item, "sent": False, "send": False, "lead_id": lead["id"], "written_by": "follow-up agent",
            "message": "There's no new page or resource to offer them yet, so the follow-up agent drafted a simple next step (a short call). "
                       "It's in your approval queue; nothing is sent until you approve it."}


_DEAL_LINE = {
    "lead": "Thanks for getting in touch. Would a short call this week help? Reply with a day and time that suits you and I'll confirm it.",
    "contacted": "I wanted to follow up on my last message. Would a short call this week help? Reply with a day and time that suits you and I'll confirm it.",
    "call_booked": "Just checking our call still works for you. If anything has come up, reply and we'll find another time.",
    "proposal": "I wanted to check you received the proposal and see if you have any questions. Happy to talk it through on a quick call if that helps.",
}
QUEUE_WHERE = "your Approval queue"


def deal_draft(deal_id, u):
    """G19 / retest 29b01706 #7: the Pipeline "Draft follow-up" button. ONE plain follow-up draft for that deal goes to the approval
    queue (kind follow-up, draft only). It uses only what the member saved on the deal (the name, the stage) or on the matching lead
    (the email): no invented offer, result or detail. Nothing is sent; a second click returns the draft already waiting."""
    from . import office
    office._deals_init()
    deal = db.q("SELECT * FROM office_deals WHERE id=?", (deal_id,), one=True)
    if not deal: raise HTTPException(404, "That deal isn't in your pipeline.")
    stage = deal.get("stage") or "lead"
    if stage in ("won", "lost"): raise HTTPException(400, "That deal is closed, so there's nothing to follow up.")
    name = str(deal.get("name") or "").strip()
    email = str(deal.get("email") or "").strip().lower()
    lead = None
    try:
        if email: lead = db.q("SELECT * FROM leads WHERE lower(email)=? ORDER BY id DESC LIMIT 1", (email,), one=True)
        elif name: lead = db.q("SELECT * FROM leads WHERE lower(name)=? AND COALESCE(email,'')<>'' ORDER BY id DESC LIMIT 1", (name.lower(),), one=True)
    except Exception: lead = None
    email = email or str((lead or {}).get("email") or "").strip().lower()
    if email and not _EMAIL.match(email): email = ""
    why = _blocked(lead, email) if (lead or email) else None
    if why: raise HTTPException(409, f"Not drafted: this person is marked {why}, so nothing may go to them.")
    waiting = db.q("SELECT id, status, kind, channel, recipient, subject, body, created FROM queue WHERE kind='follow-up' AND status IN ('pending','blocked_guardrail') "
                   "AND meta LIKE ? ORDER BY id DESC LIMIT 1", (f'%"deal_id": {json.dumps(str(deal["id"]))}%',), one=True)
    if waiting:
        return {"ok": True, "draft": waiting, "sent": False, "send": False, "deal_id": deal["id"], "existing": True, "where": "#/queue",
                "message": f"A follow-up draft for {name or 'this deal'} is already waiting in {QUEUE_WHERE}. Nothing has been sent."}
    from .member_lead import first_name as _first
    first = _first(name)   # P1-5
    try:
        from . import settings
        biz = _biz_name(settings)
    except Exception: biz = ""
    NL = chr(10)
    body = (f"Hi {first}," + NL + NL + _DEAL_LINE.get(stage, _DEAL_LINE["lead"]) + NL + NL
            + "If now isn't the right time, just say so and I won't chase you." + (NL + NL + biz if biz else ""))
    to = email or name or "No email yet"
    qid = db.enqueue(None, "followup", "follow-up", "email", to, "Following up", body.strip(),
                     meta={"prospect_facing": True, "prior_contact": "member's own pipeline deal", "deal_id": str(deal["id"]), "lead_id": (lead or {}).get("id"),
                           "recipient_name": name, "draft_only": True, "source": "pipeline_draft_followup", **({} if email else {"needs_address": True})})
    item = db.q("SELECT id, status, kind, channel, recipient, subject, body, created FROM queue WHERE id=?", (qid,), one=True)
    db.audit(u["username"], "followup_drafted", f"queue:{qid}", f"deal:{deal['id']}; draft only, waiting for approval")
    if item["status"] == "blocked_guardrail":
        msg = f"Follow-up draft for {name or 'this deal'} saved in {QUEUE_WHERE}, but the safety check is holding it: edit it there before it can be approved. Nothing has been sent."
    elif not email:
        msg = (f"Follow-up draft for {name or 'this deal'} saved in {QUEUE_WHERE}. There's no email address for them yet, so add one (or copy the text) "
               "before you approve it. Nothing has been sent.")
    else:
        msg = f"Follow-up draft for {name or 'this deal'} ({email}) saved in {QUEUE_WHERE}. Nothing is sent until you approve it there."
    return {"ok": True, "draft": item, "sent": False, "send": False, "deal_id": deal["id"], "where": "#/queue", "message": msg}


def chat_followup_draft(turn, text, user):
    """G19 in chat: "Draft a (short) follow-up (message) for <name>( at <company>)" -> the same queued draft as the button, for a deal
    or lead with that exact name. True when answered here; False (unknown name) lets the normal path write it. Nothing is sent."""
    from .agent import DRAFT_FOLLOWUP
    m = DRAFT_FOLLOWUP.search(text or "")
    who = re.sub(r"\s+", " ", (m.group("who") if m else "") or "").strip(" '\"").lower()
    if not who: return False
    try:
        from . import office
        office._deals_init()
        deal = db.q("SELECT id FROM office_deals WHERE lower(trim(name))=? AND stage NOT IN ('won','lost') ORDER BY updated DESC LIMIT 1", (who,), one=True)
        lead = None if deal else db.q("SELECT * FROM leads WHERE lower(trim(name))=? OR lower(email)=? ORDER BY id DESC LIMIT 1", (who, who), one=True)
    except Exception:
        return False
    if not deal and not lead: return False
    turn.step("s1", label="Drafting the follow-up into your approval queue", tool="draft_followup", status="running")
    try:
        r = deal_draft(str(deal["id"]), user) if deal else _agent_draft(lead, user)
    except HTTPException as e:
        turn.step("s1", label="Not drafted", status="blocked", detail=str(e.detail)[:160]); turn.say(str(e.detail)); return True
    turn.step("s1", label=("Draft saved in your approval queue" if r.get("draft") else "Not drafted"), status="done" if r.get("draft") else "blocked")
    turn.say(r.get("message") or "Nothing was sent.")
    if r.get("draft"): turn.emit({"t": "suggest", "items": ["Open my approval queue"]})
    return True


@router.get("/api/inbox/drafts")
def followup_drafts(u=Depends(R("inbox"))):
    rows = db.q("SELECT id, status, kind, channel, recipient, subject, body, created FROM queue WHERE kind='follow-up' OR (agent='webinar_system' "
                "AND status IN ('pending','blocked_guardrail')) ORDER BY id DESC LIMIT 100") or []
    try:   # master v2 I-3: a scheduled webinar's reminder / follow-up emails, as drafts (personalised per registrant on sign-up)
        from . import webinar_system as _W
        tpl = _W.workspace_drafts()
    except Exception: tpl = []
    return {"drafts": list(rows) + tpl, "sent": 0, "note": "Drafts wait in your approval queue. Nothing here has been sent." +
            (" " + _W.DRAFTS_NOTE if tpl else "")}


# Paths a member reasonably tries for an advertised area -> (real member path to serve, or None) and an honest note.
AREA_ALIASES = {
    "/api/billing": ("/api/credits/billing", None),
    "/api/channels": ("/api/channels/status", None),
    "/api/growth/followup": ("/api/inbox/drafts", "Follow-ups are drafts in your approval queue: POST /api/inbox/draft makes one; nothing sends until you approve it."),
    "/api/growth/followups": ("/api/inbox/drafts", None),
    "/api/followups": ("/api/inbox/drafts", None),
    "/api/connectors": ("/api/oauth/inventory", "Connect real accounts in Connections. The Channels page is a practice simulator."),
    "/api/reporting": (None, "Reports aren't a separate screen yet. Your Home and the weekly check-in show your numbers; ask the chat for a weekly report."),
    "/api/reports": (None, "Reports aren't a separate screen yet. Your Home and the weekly check-in show your numbers; ask the chat for a weekly report."),
    # fix prompt v2: #/command renders this workspace's overview from /api/dashboard, so the API serves the same data (no contradiction)
    "/api/command": ("/api/dashboard", None),
    "/api/command-centre": ("/api/dashboard", None),
    "/api/integrations": ("/api/oauth/inventory", "Your connections: connect or disconnect real accounts in Connections."),
    "/api/plan": ("/api/credits/billing", None),
    "/api/fulfillment": (None, "Client fulfilment isn't a separate screen in your workspace. Your clients' check-ins are under Accountability; ask the chat for a fulfilment plan."),
    "/api/fulfilment": (None, "Client fulfilment isn't a separate screen in your workspace. Your clients' check-ins are under Accountability; ask the chat for a fulfilment plan."),
    "/api/booking": (None, "Booking: connect your calendar in Connections. Booked calls then show in Call review. Nothing books itself."),
    "/api/bookings": (None, "Booking: connect your calendar in Connections. Booked calls then show in Call review. Nothing books itself."),
    # master prompt I-10: the last raw 403s for a workspace owner
    "/api/notifications": ("/api/mbang/agent/notifications", None),
    "/api/domains": ("/api/mbang/custom-domains", None),
    "/api/waitlist": (None, "The waitlist is the platform's own sign-up list, not part of your workspace. People who ask about your offer land in Leads."),
    # P8 #5: the webinar chain runs on the owner's own offer (live_ops.chain_student), so members get this note, not a 403
    "/api/chain/webinar": (None, "The webinar chain is a platform-owner tool: it runs on the owner's own offer, so it isn't part of your workspace. For your webinar, open Webinars or ask the chat 'Plan my webinar': it builds the outline, slide script, pitch and show-up plan from your own offer, as drafts. Nothing is sent or published without your approval."),
    "/api/chain": (None, "The webinar chain is a platform-owner tool: it runs on the owner's own offer, so it isn't part of your workspace. For your webinar, open Webinars or ask the chat 'Plan my webinar': it builds the outline, slide script, pitch and show-up plan from your own offer, as drafts. Nothing is sent or published without your approval."),
    "/api/deck/to-webinar-chain": (None, "The webinar chain is a platform-owner tool: it runs on the owner's own offer, so it isn't part of your workspace. For your webinar, open Webinars or ask the chat 'Plan my webinar': it builds the outline, slide script, pitch and show-up plan from your own offer, as drafts. Nothing is sent or published without your approval."),
    # L-09: the member's Autopilot rules live on /api/autopilot/rules. Platform-owner console routes (/api/owner/*, /api/live/*,
    # /api/evals, /api/beyond/links) stay a server-side 403 for member workspaces; the web never asks for them there (runtime guards).
    "/api/owner/judgement": ("/api/autopilot/rules", None),
    "/api/profile/from-sources": (None, "Building a profile from built-in sources is a platform-owner tool. Fill in your profile under Settings."),
    "/api/widget/setup": (None, "The website chat widget isn't part of member workspaces yet."),
    "/api/request": (None, "Access requests go to the platform team, not your workspace. People who contact you land in Leads; questions for us go to Help."),
}


# Paths a member workspace may reach but whose own route is platform-only (TENANT_HIDE): always answered via the alias above.
CLIENT_ALWAYS = {"/api/integrations", "/api/deck/to-webinar-chain"}


def alias_for(path, method):
    """(new_path, note) for a member-area alias, or None. A POST to the follow-up alias goes to the draft maker."""
    a = AREA_ALIASES.get(path.rstrip("/"))
    if not a: return None
    if path.rstrip("/").startswith(("/api/growth/followup", "/api/followups")) and method == "POST": return ("/api/inbox/draft", a[1])
    if method not in ("GET", "HEAD") and a[0] in ("/api/credits/billing", "/api/channels/status", "/api/oauth/inventory", "/api/inbox/drafts", "/api/dashboard"): return (None, a[1] or "Read-only here.")
    if method not in ("GET", "HEAD") and a[0] == "/api/mbang/agent/notifications": return ("/api/mbang/agent/notifications/read", None)
    if method not in ("GET", "HEAD") and a[0] == "/api/mbang/custom-domains": return ("/api/mbang/custom-domains", None)
    if path.rstrip("/") == "/api/fulfilment" and method != "GET": return None   # POST /api/fulfilment is the real agent run
    return a


def honest_body(path, note):
    return {"available": False, "area": path.rstrip("/").rsplit("/", 1)[-1], "message": note,
            "note": "This isn't an error: it tells you where this lives in your workspace."}


# Launch I-12 / AD-12-16 (fix prompt v2): uploading your own footage to cut into ads isn't built yet. Say so plainly (200, nothing
# stored, nothing charged) instead of a 405, and point at what works today. Request bodies are not read.
FOOTAGE_NOT_YET = ("Uploading your own footage to cut into ads isn't available yet. Nothing was uploaded or charged. Today you can make "
                   "image, video and carousel ads from your copy on the Ads page (Your ads), or ask the chat for an ad.")


@router.post("/api/mbang/creatives/upload")
@router.post("/api/mbang/footage")
@router.post("/api/mbang/footage/upload")
@router.post("/api/mbang/ads/upload")
def footage_upload(u=Depends(R("mbang"))):
    return {"available": False, "area": "footage_upload", "uploaded": False, "charged": 0, "message": FOOTAGE_NOT_YET}


@router.post("/api/mbang/agent/voice")
def voice_post(u=Depends(R("mbang"))):
    """GET /api/mbang/agent/voice is the status; talking happens through the chat box's mic (speech to text) and the speaker
    button (read aloud, the stock "eve" voice). A POST here used to 405."""
    return {"available": True, "how": "Tap the mic in the chat box to talk, and the speaker button on a reply to hear it read aloud.",
            "message": "Voice works in the chat: the mic turns what you say into text, and the speaker reads replies aloud in a stock voice. "
                       "Live phone-style calls with the coach aren't available yet.", "stt": "/api/mbang/agent/stt"}
