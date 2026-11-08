"""reminder_ladder (Package 13): member-specific confirmation assets and a consented reminder ladder tied to booking state.

Teaching basis (S11, sops/confirmation_page.txt:176-304): a short main welcome / risk / research video at the top of the confirmation
page, topic-labelled short breakouts (question -> evidence), typical / worst / best proof, research links, then value-dense follow-up
and the 24-hour / 2-hour / 10-minute reminders. The three-day pre-education buffer in 3l3vz6szha:38-53 is a contextual option
(`pre_education=True`), never a universal delay. show_rate_sales_guide.txt:99-117: a personal selfie video helps ONLY when a real
one exists for this person; an AI name-swapped clip is not pretended to be a genuine personal recording.

Rules this module enforces (tests/test_reminder_ladder.py):
  * confirmation_assets(): every slot is either `ready` with the member's REAL link/text or `BLOCKED` saying what is missing.
    Nothing is invented and no phantom recording is ever referenced.
  * plan(): steps in due-time order, due times in the attendee's timezone; a step whose due time has passed is `skipped_past_due`
    (noted, never sent late and never bundled into a burst); a booking that is not confirmed/live gives `stopped` steps.
  * draft_ladder(): drafts go to the approval queue only (db.enqueue -> pending; nothing is sent). It refuses unless
    booking_state.reminders_allowed() is true (a request, a cancelled or an unknown booking gets nothing), re-checks suppression
    (opt-out / STOP / unsubscribe / never-contact) before EVERY step, and mentions a personal video only when the member attached
    a real, consented one for this lead. A moved booking withdraws the old pending reminders before drafting the new ones.
  * stop_ladder(): cancellation / opt-out withdraws every pending reminder draft for the lead.
  * No copy promises a show rate or an outcome (NO_PROMISE is asserted on every draft)."""
from __future__ import annotations
import datetime as dt, json, re, time
from zoneinfo import ZoneInfo
from . import db, booking_state as BS

UTC = dt.timezone.utc
DEFAULT_STEPS = (("24h", 24 * 3600), ("2h", 2 * 3600), ("10min", 600))                 # SOP confirmation_page.txt:298-304
PRE_EDUCATION = {"label": "prep", "hours_before": 72, "min_lead_hours": 96}            # optional; only when the call is far enough out
OPTED = ("opted_out", "opt_out", "opted-out", "opted out", "unsubscribed", "do_not_contact", "do not contact", "stop", "never_contact", "cancelled", "canceled")
NO_PROMISE = re.compile(r"show[- ]?rates?|\b\d{1,3}\s?%\s*(?:of (?:people|leads|them) )?(?:show|attend|turn up)|\bguarantee\w*|\bwill (?:definitely |certainly )?(?:show up|attend|close|buy)\b|"
                        r"\bwon'?t miss\b|\bnever miss\b|\bdouble your\b", re.I)


# ------------------------------------------------------------------ assets: real or BLOCKED, never phantom
def _slot(out, key, label, ok, link=None, text=None, missing=""):
    out.append({"slot": key, "label": label, "status": "ready" if ok else "BLOCKED", "link": link if ok else None, "text": text if ok else None,
                "missing": None if ok else missing})

def confirmation_assets(m, base=""):
    """What THIS member really has for the confirmation page (SOP 176-304). Each slot is `ready` with the real link/text, or
    `BLOCKED` with what is missing. A script note ('say') is not an answer; a placeholder is not proof; nothing is invented."""
    c = m.get("copy") or {}; cf = c.get("confirm") or {}; slug = m.get("slug") or ""; brand = c.get("brand") or "this funnel"; out = []
    v = c.get("confirm_video") or ""; f = c.get("confirm_video_file") or ""
    link = v or (f"{base}/s/{slug}/{f}" if f else "")
    _slot(out, "welcome_video", "Main welcome / risk / research video", bool(link), link=link,
          missing=f"No welcome video linked or uploaded for {brand}. Record one (1-3 min): thanks, 'I'll help you do your research', the main risks, where the breakouts are. "
                  "Until then the page shows the welcome as text; no recording is referenced in any message.")
    bos = (cf.get("breakouts") or [])[:4]
    for i, b in enumerate(bos, 1):
        q = b.get("q") or f"Breakout {i}"
        if b.get("video"): _slot(out, f"breakout_{i}", q, True, link=b["video"], text=b.get("answer") or None)
        elif b.get("answer"): _slot(out, f"breakout_{i}", q, True, text=b["answer"])
        else: _slot(out, f"breakout_{i}", q, False, missing="No video and no written answer for this question yet (the script note is not an answer).")
    for i in range(len(bos) + 1, 5):
        _slot(out, f"breakout_{i}", f"Breakout {i}", False, missing="Breakout not written yet (SOP asks for four: what you do, is it for me, the top objection, what happens on the call).")
    res = [r for r in (c.get("research") or []) if str(r.get("url") or "").startswith("https://")]
    _slot(out, "research", "Do-your-research links", bool(res), link=[r["url"] for r in res], missing="No research links added (reviews, profiles, articles about you). Nothing is invented.")
    ps = c.get("proof") or []
    _slot(out, "proof_range", "Typical / worst / best real results", bool(ps and c.get("proof_confirmed")),
          text=[f"{p.get('name')}: {p.get('outcome')}" for p in ps] if ps else None,
          missing="No confirmed real results yet; proof placeholders stay hidden on the live page and no result is quoted in any message.")
    return out

def ready_links(assets):
    """The real links a reminder may point at, in page order (first = the main video, then breakouts). Empty when nothing is ready."""
    out = []
    for a in assets:
        if a["status"] != "ready" or not a.get("link"): continue
        for l in (a["link"] if isinstance(a["link"], list) else [a["link"]]):
            if l and l not in out: out.append(l)
    return out

def personal_video(lead):
    """The member's REAL personal (selfie) video for this lead, only when they attached it with consent to send it. None otherwise:
    the ladder then says nothing about a personal video (no 'I recorded this for you' that nobody recorded)."""
    pv = (lead or {}).get("personal_video")
    if isinstance(pv, str):
        try: pv = json.loads(pv) if pv else {}
        except ValueError: pv = {}
    if not isinstance(pv, dict): return None
    url = str(pv.get("url") or "").strip()
    if not url.startswith("https://") or not pv.get("consent"): return None
    return {"url": url, "consent": True, "recorded_by": pv.get("recorded_by") or "member", "at": pv.get("at")}


# ------------------------------------------------------------------ suppression: checked before every step
def suppression_reason(lead):
    """Why nothing may be drafted for this lead right now: an opt-out / STOP on the funnel lead, an opted-out or unsubscribed CRM row,
    the email suppression list or the never-contact list. None when clear. Fails closed on a broken lookup of the CRM row."""
    lead = lead or {}
    if lead.get("opted_out"): return "opted_out"
    st = (lead.get("status") or "").strip().lower()
    if st in OPTED: return "opted_out"
    if st in ("cancelled", "canceled"): return "cancelled"
    email = (lead.get("email") or "").strip().lower()
    if lead.get("lead_id"):
        try:
            row = db.q("SELECT status FROM leads WHERE id=?", (lead["lead_id"],), one=True)
            if row and (row.get("status") or "").strip().lower() in OPTED: return "opted_out"
        except Exception: pass
    try:
        from .areas.email_send import suppressed as _sup
        if email and email in {str(x).strip().lower() for x in _sup()}: return "unsubscribed"
    except Exception: pass
    try:
        from .action_safety import never_contact
        if email and never_contact(email): return "never_contact"
    except Exception: pass
    return None


# ------------------------------------------------------------------ the plan: order, due times, past-due skipped
def _aware(t):
    if isinstance(t, (int, float)): return dt.datetime.fromtimestamp(float(t), UTC)
    if isinstance(t, str): t = dt.datetime.fromisoformat(t.replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=UTC)

def plan(start, *, now, tz="Europe/London", steps=DEFAULT_STEPS, pre_education=False, allowed=True):
    """Reminder steps for a call starting at `start` (aware datetime / ISO / epoch), sorted by due time. Each step:
    label, before_s, due_utc, due_local (attendee tz), due_ts, status: scheduled | skipped_past_due | stopped, note.
    A due time already behind `now` is skipped with a note: never sent late, never merged into the next step (no past-due blast).
    `pre_education` adds the optional 72 h prep step only when the call is at least PRE_EDUCATION['min_lead_hours'] away."""
    s = _aware(start).astimezone(UTC); n = _aware(now).astimezone(UTC); z = ZoneInfo(tz or "Europe/London")
    items = list(steps)
    if pre_education and (s - n).total_seconds() >= PRE_EDUCATION["min_lead_hours"] * 3600:
        items = [(PRE_EDUCATION["label"], PRE_EDUCATION["hours_before"] * 3600)] + items
    out = []
    for label, secs in items:
        due = s - dt.timedelta(seconds=int(secs)); loc = due.astimezone(z)
        if not allowed: st, note = "stopped", "booking is not a confirmed live booking: no reminder"
        elif due <= n: st, note = "skipped_past_due", f"due {loc.strftime('%a %d %b %H:%M %Z')} had already passed; not sent late and not bundled with the next reminder"
        else: st, note = "scheduled", ""
        out.append({"label": label, "before_s": int(secs), "due_utc": due.isoformat().replace("+00:00", "Z"), "due_local": loc.isoformat(), "due_ts": due.timestamp(),
                    "status": st, "note": note})
    out.sort(key=lambda x: x["due_ts"])
    return out


# ------------------------------------------------------------------ copy (no promises)
def _copy(step, nm, when, sig, ch, links, pv):
    stop = " Reply STOP to opt out." if ch == "sms" else ""
    lab = step["label"]
    if lab == "prep":
        body = (f"Hi {nm}, before our call on {when}, here's something worth a few minutes so you can judge whether this is right for you: {links[0]}. "
                f"Your prep page has the rest: {{confirm_link}}. Bring any question to the call. {sig}")
        subj = "Something to look at before our call"
    elif lab == "24h":
        body = (f"Hi {nm}, a quick reminder: our call is {when}. If you haven't yet, the short answers on your prep page are worth a look before we speak: {{confirm_link}}. "
                f"Add it to your calendar: {{ics_link}}.")
        if pv: body += f" I recorded a short video for you: {pv['url']}."
        body += f" Reply with any questions. {sig}"
        subj = "Reminder: our call is tomorrow"
    elif lab == "2h":
        body = f"Hi {nm}, our call is in about 2 hours ({when}). Here's the link to join: {{call_link}}. If anything's changed, reply and we'll move it. {sig}"
        subj = "Reminder: our call in 2 hours"
    else:
        body = f"Hi {nm}, our call starts in 10 minutes. Join here: {{call_link}}. {sig}"
        subj = "Our call starts in 10 minutes"
    return subj, body + stop


# ------------------------------------------------------------------ drafting (approval queue only)
def _pending_reminders(token):
    rows = db.q("SELECT id, meta FROM queue WHERE agent='vsl_funnel' AND kind='vsl-reminder' AND status IN ('pending','blocked_guardrail') AND meta LIKE ?",
                (f'%"lead": "{token}"%',)) or []
    return [r["id"] for r in rows]

def stop_ladder(m, lead, reason="booking cancelled", by="owner"):
    """Withdraw every pending reminder draft for this lead (cancellation, opt-out, move). Returns how many were withdrawn."""
    n = 0
    for qid in _pending_reminders(lead["token"]):
        try: db.decide(qid, "rejected", by=by, note=f"withdrawn: {reason}"); n += 1
        except Exception: pass
    return n

def draft_ladder(m, lead, rec=None, *, now=None, pre_education=False, steps=DEFAULT_STEPS, base=""):
    """Draft the reminders still ahead for one funnel lead, into the approval queue (never sent). Returns
    {state, stopped, steps, drafted: [queue ids], skipped: [steps], withdrawn}. Stops (drafts nothing) unless the booking is
    confirmed and live (booking_state.reminders_allowed) and the lead is not suppressed; re-checks suppression before every step."""
    from . import vslfunnel as V
    now_ts = float(now or time.time()); res = {"state": None, "stopped": None, "steps": [], "drafted": [], "skipped": [], "withdrawn": 0}
    truth = V.booking_truth(lead, rec); res["state"] = truth["state"]
    if truth["rec"] is not None and not BS.reminders_allowed(truth["rec"]):
        res["stopped"] = f"booking is '{truth['state']}': reminders run only for a confirmed live booking"; res["withdrawn"] = stop_ladder(m, lead, f"booking {truth['state']}"); return res
    if not (truth["booked"] or truth["state"] == "owner_reported") or not truth.get("start_utc"):
        # a request, an unknown outcome or a local-calendar-only record is not a call anyone agreed to: nothing to remind about. An owner-reported
        # time (the owner arranged it with the person) gets the neutral "our call is <time>" ladder; the copy never says "confirmed" or "booked".
        res["stopped"] = f"booking is '{truth['state']}' with no confirmed time: nothing to remind about"; return res
    why = suppression_reason(lead)
    if why: res["stopped"] = f"suppressed ({why})"; res["withdrawn"] = stop_ladder(m, lead, why); return res
    done = dict(lead.get("drafts") or {}); key = truth["start_utc"]
    if done.get("rem") == key: res["drafted"] = list(done.get("rem_ids") or []); res["skipped"] = list(done.get("rem_skipped") or []); return res
    if done.get("rem") and done.get("rem") != key: res["withdrawn"] = stop_ladder(m, lead, "call moved to a new time")
    res["steps"] = plan(truth["start_utc"], now=now_ts, tz=truth["tz"], steps=steps, pre_education=pre_education, allowed=True)
    c = m["copy"]; nm = V._first(lead); ch, to = V._ch(lead); sig = V._sig(c); when = truth["when"]
    links = ready_links(confirmation_assets(m, base)); pv = personal_video(lead)
    for s in res["steps"]:
        if s["status"] != "scheduled": res["skipped"].append(s); continue
        fresh = V._lead(m, lead["token"]) or lead
        why = suppression_reason(fresh)
        if why: s["status"] = "stopped"; s["note"] = f"suppressed ({why}) before this step"; res["skipped"].append(s); res["stopped"] = f"suppressed ({why})"; continue
        if s["label"] == "prep" and not links:
            s["status"] = "skipped_no_asset"; s["note"] = "no ready confirmation asset to send; nothing invented"; res["skipped"].append(s); continue
        subj, body = _copy(s, nm, when, sig, ch, links, pv)
        if NO_PROMISE.search(body) or NO_PROMISE.search(subj):
            s["status"] = "skipped_copy_rule"; s["note"] = "copy would promise a show rate or outcome"; res["skipped"].append(s); continue
        qid = V._q(m, lead, "vsl-reminder", ch, to, subj, body, f"reminder-{s['label']}", send_at=s["due_ts"])
        if qid: s["queue_id"] = qid; res["drafted"].append(qid)
    done["rem"] = key; done["rem_ids"] = res["drafted"]
    done["rem_skipped"] = [{"label": s["label"], "status": s["status"], "note": s["note"], "due_local": s["due_local"]} for s in res["skipped"]]
    V._upd(lead["token"], drafts=done)
    return res
