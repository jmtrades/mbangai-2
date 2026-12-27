"""t215u: 'do it, don't describe it'. Real working systems for the general growth asks that used to end as a document only:
- a lead follow-up system (trigger, timed steps, messages) with a CRM connection config (GoHighLevel practice/live, generic webhook,
  CSV export). New leads from any form are enrolled automatically; every message is a DRAFT in the approval queue (approval never
  delivers by itself), webhook deliveries to the member's own CRM wait for a tap too. Missing credentials are asked for in chat
  while everything else is finished.
- 'what's the link for my webinar/funnel': the real /s/<slug> URLs, absolute when the app has a public base.
- referral programme, client onboarding portal, sales objection tracker, content calendar (posts queued for approval), feedback survey:
  each builds the hosted page/tracker it needs (tools_builder) and captures entries into the workspace.
No testimonials, no income claims, no scarcity, nothing sent."""
from __future__ import annotations
import csv, datetime as dt, io, ipaddress, json, re, secrets, time
from contextlib import closing
from urllib.parse import urlparse
from zoneinfo import ZoneInfo
from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi.responses import Response
from . import auth, db

Z = ZoneInfo("Europe/London")
router = APIRouter(); R = auth.require

# ------------------------------------------------------------------ storage
def _init():
    db.x("""CREATE TABLE IF NOT EXISTS followup_systems(id TEXT PRIMARY KEY, owner TEXT, name TEXT, trigger TEXT, steps TEXT, crm TEXT,
            status TEXT DEFAULT 'active', deliverable_id INTEGER, thread_id TEXT, created REAL, updated REAL)""")
    db.x("""CREATE TABLE IF NOT EXISTS followup_enrollments(id INTEGER PRIMARY KEY AUTOINCREMENT, system_id TEXT, lead_id INTEGER, name TEXT, email TEXT,
            phone TEXT, source TEXT, step INTEGER DEFAULT 0, next_at REAL, status TEXT DEFAULT 'active', created REAL, demo INTEGER DEFAULT 0)""")

def _prof(user):
    try:
        from . import member_context as _mc
        return _mc.profile(user)   # P9 #13
    except Exception: return {}

def _s(v, n=120): return re.sub(r"\s+", " ", str(v or "")).strip()[:n]

def _book_url(user):
    try:
        from . import sites
        for s in sites.mine(user):
            for p in s.get("pages") or []:
                if re.search(r"book|apply", p["key"]): return _abs(p["url"])
    except Exception: pass
    return ""

def _base():
    try:
        from . import oauth_connect
        b = oauth_connect.public_base(None)
        return b if b.startswith("https://") else ""
    except Exception: return ""

def _abs(u):
    b = _base(); return (b + u) if (b and u.startswith("/")) else u

# ------------------------------------------------------------------ the follow-up system
STOP_ON = ["they reply", "they book a call", "they buy", "they unsubscribe or say stop"]

def steps_for(prof, user):
    biz = _s(prof.get("business_name"), 60) or "my business"; offer = _s(prof.get("offer"), 90) or "your offer"
    who = _s(prof.get("avatar"), 80) or "your ideal clients"; res = _s(prof.get("result"), 90) or "the result you came for"
    pain = _s(prof.get("pain"), 90) or "the thing that's been holding you back"
    me = _s((user.get("name") or "").split(" ")[0], 30) or "me"
    book = "{book_url}"
    return [
        {"n": 1, "delay_h": 0, "when": "Instantly", "ch": "email", "subject": "Got it {first_name}: here's what happens next",
         "body": f"Hi {{first_name}},\n\nThanks for reaching out to {biz}. I read every one of these.\n\nHere's the next step: book a short call and we'll look at where you are with {pain} and what it takes to get {res}.\n\n{book}\n\nIf now's not the time, reply and tell me what you're stuck on. I'll point you the right way.\n\n{me}"},
        {"n": 2, "delay_h": 0.1, "when": "+5 minutes", "ch": "sms",
         "body": f"Hi {{first_name}}, it's {me} from {biz}. Got your details. Quick one: what's the main thing you want sorted first?"},
        {"n": 3, "delay_h": 24, "when": "Day 1", "ch": "email", "subject": f"The one thing most {who} get wrong",
         "body": f"Hi {{first_name}},\n\nMost {who} try to fix {pain} by doing more of what isn't working. More effort, same result.\n\nThe fix is a clear plan, done in the right order. That's exactly what {offer} is built around.\n\nWant me to map it for you? Pick a time here: {book}\n\n{me}"},
        {"n": 4, "delay_h": 72, "when": "Day 3", "ch": "email", "subject": f"How {offer} works",
         "body": f"Hi {{first_name}},\n\nStraight answer on how it works: {offer}. The goal is {res}.\n\nNo pressure and no hard sell on the call. We look at your situation and decide together if it's a fit.\n\n{book}\n\n{me}"},
        {"n": 5, "delay_h": 120, "when": "Day 5", "ch": "sms",
         "body": f"Hi {{first_name}}, {me} here. Still want help with {pain}? Reply YES and I'll send you a time."},
        {"n": 6, "delay_h": 168, "when": "Day 7", "ch": "email", "subject": "Should I close your file?",
         "body": f"Hi {{first_name}},\n\nI haven't heard back, so I'll assume the timing isn't right and stop emailing after this one.\n\nIf you still want to sort {pain}, just reply 'still in' and I'll pick it up from here.\n\n{me}"},
    ]

def _fill(t, lead, prof, user):
    first = (_s(lead.get("name"), 40).split(" ") or [""])[0] or "there"
    v = {"first_name": first, "book_url": _book_url(user) or "[your booking link]", "who_short": (_s(prof.get("avatar"), 40) or "people").split(" ")[0].lower() + ("" if (_s(prof.get("avatar"), 40) or "people").split(" ")[0].endswith("s") else "s"),
         "offer_short": _s(prof.get("offer"), 40) or "it"}
    return re.sub(r"\{(\w+)\}", lambda m: v.get(m.group(1), m.group(0)), t)

def crm_from(text):
    t = (text or "").lower()
    if re.search(r"\b(?:ghl|go ?high ?level|highlevel|lead ?connector)\b", t): return "ghl"
    if re.search(r"\b(?:hubspot|pipedrive|salesforce|zoho|keap|activecampaign|close\.com|monday|airtable|notion)\b", t): return "webhook"
    if "webhook" in t or "zapier" in t or "make.com" in t: return "webhook"
    if re.search(r"\bcsv|spreadsheet|google sheets?|excel\b", t): return "csv"
    return "ghl" if re.search(r"\bcrm\b", t) else "csv"

def _ghl_state():
    try:
        from . import exec_hub as hub
        hub.load_areas(); st = hub.area_status("ghl_full"); return st
    except Exception: return {"mode": "setup", "connected": False, "label": "CRM"}

def connection_config(sid, crm, prev=None):
    prev = prev or {}; g = _ghl_state()
    wh = dict(prev.get("webhook") or {})
    cfg = {"primary": crm,
           "ghl": {"mode": g.get("mode"), "connected": bool(g.get("connected")),
                   "needs": [] if g.get("connected") else ["Private Integration token (Sub-account Settings > Private Integrations)", "Location ID (Settings > Business Profile)"],
                   "pipeline": ["New lead", "Contacted", "Call booked", "Won", "Lost"], "tags": ["new-lead", f"followup-{sid}"],
                   "field_map": {"name": "firstName + lastName", "email": "email", "phone": "phone", "source": "source"},
                   "workflow": "Enrol new contacts in 'New lead follow-up' (mirrors the steps here)",
                   "note": "Until it's connected, contacts and enrolments run on the labelled CRM PRACTICE simulator: nothing reaches a real account."},
           "webhook": {"url": wh.get("url") or None, "method": "POST", "content_type": "application/json", "events": ["lead.created", "followup.step_due"],
                       "status": "ready (each delivery waits for your approval)" if wh.get("url") else "needs your webhook URL",
                       "payload_example": {"event": "lead.created", "lead": {"name": "DEMO Sam Example", "email": "sam@example.com", "phone": "", "source": "funnel:<page>"},
                                           "followup_system": sid, "step": 1, "at": "2026-11-02T09:00:00Z"}},
           "csv": {"url": f"/api/growth/followup/{sid}/export.csv", "columns": ["name", "email", "phone", "source", "step", "next_message_at", "status"]}}
    return cfg

def build_followup(user, text, thread_id=None):
    _init(); prof = _prof(user); crm = crm_from(text)
    sid = "fu_" + secrets.token_hex(4); steps = steps_for(prof, user)
    cfg = connection_config(sid, crm)
    m = re.search(r"https://[^\s\"'<>]+", text or "")
    if m and _url_ok(m.group(0)): cfg["webhook"].update(url=m.group(0), status="ready (each delivery waits for your approval)")
    trig = "A new lead comes in: any form on your pages (opt-in, application, registration), a lead you add in Leads, or a lead your CRM sends in"
    md = _md(sid, prof, steps, cfg, trig)
    did = None
    try:
        from . import mbang
        did = mbang.save(user["username"], "outreach", "Lead follow-up system", text or "", md, [], {"followup_system": sid, "mode": "system"}, None, bool(db.is_demo_db()))
    except Exception: pass
    now = time.time()
    db.x("INSERT INTO followup_systems(id,owner,name,trigger,steps,crm,status,deliverable_id,thread_id,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
         (sid, user["username"], "Lead follow-up system", trig, json.dumps(steps), json.dumps(cfg), "active", did, thread_id, now, now))
    db.audit(user["username"], "followup_system_built", sid, crm)
    return get(sid)

def _md(sid, prof, steps, cfg, trig):
    lines = [f"# Lead follow-up system", "", f"**Trigger:** {trig}.", f"**Stops when:** " + ", ".join(STOP_ON) + ".", "",
             "| Step | When | Channel | Message |", "|---|---|---|---|"]
    for s in steps: lines.append(f"| {s['n']} | {s['when']} | {s['ch'].upper()} | {(s.get('subject') + ': ') if s.get('subject') else ''}{s['body'][:140].replace(chr(10), ' ')}… |")
    lines += ["", "## Messages in full", ""]
    for s in steps: lines += [f"### {s['n']}. {s['when']} · {s['ch'].upper()}", *( [f"**Subject:** {s['subject']}"] if s.get("subject") else []), "", s["body"], ""]
    lines += ["## CRM connection", "", f"- **Primary:** {cfg['primary']}",
              f"- **CRM:** {cfg['ghl']['note']}",
              f"- **Webhook:** POST JSON to {cfg['webhook']['url'] or '(your URL)'} on {', '.join(cfg['webhook']['events'])}",
              f"[Download CSV]({cfg['csv']['url']})", "", "Every message and every CRM delivery waits in your approval queue. Nothing goes out on its own."]
    return "\n".join(lines)

def get(sid):
    _init(); r = db.q("SELECT * FROM followup_systems WHERE id=?", (sid,), one=True)
    if not r: return None
    en = db.q("SELECT * FROM followup_enrollments WHERE system_id=? ORDER BY id DESC LIMIT 200", (sid,))
    return {"id": r["id"], "name": r["name"], "trigger": r["trigger"], "steps": json.loads(r["steps"]), "crm": json.loads(r["crm"]), "status": r["status"],
            "deliverable_id": r["deliverable_id"], "created": r["created"], "enrolled": len(en), "enrollments": en,
            "csv_url": f"/api/growth/followup/{r['id']}/export.csv"}

def latest():
    _init(); r = db.q("SELECT id FROM followup_systems WHERE status='active' ORDER BY created DESC LIMIT 1", one=True)
    return get(r["id"]) if r else None

def _url_ok(u):
    """A member's webhook must be public https: no localhost / private ranges (it's their CRM, not our network)."""
    try:
        p = urlparse(u)
        if p.scheme != "https" or not p.hostname: return False
        h = p.hostname
        if h in ("localhost",) or h.endswith(".local") or h.endswith(".internal") or h.endswith(".ts.net"): return False
        try: ip = ipaddress.ip_address(h)
        except ValueError: return True
        return not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved)
    except Exception: return False

def set_webhook(sid, url, by="owner"):
    if not _url_ok(url): raise ValueError("That webhook needs to be a public https:// URL from your CRM, Zapier or Make.")
    s = get(sid); cfg = s["crm"]; cfg["webhook"].update(url=url, status="ready (each delivery waits for your approval)")
    if cfg["primary"] == "csv": cfg["primary"] = "webhook"
    db.x("UPDATE followup_systems SET crm=?, updated=? WHERE id=?", (json.dumps(cfg), time.time(), sid)); db.audit(by, "followup_webhook_set", sid, urlparse(url).hostname)
    return get(sid)

def add_channel(sid, crm):
    s = get(sid); cfg = s["crm"]
    if crm == "webhook" and cfg["primary"] == "csv": cfg["primary"] = "webhook"
    cfg.setdefault("also", []); 
    if crm not in cfg["also"] and crm != cfg["primary"]: cfg["also"].append(crm)
    db.x("UPDATE followup_systems SET crm=?, updated=? WHERE id=?", (json.dumps(cfg), time.time(), sid)); return get(sid)

def export_csv(sid):
    s = get(sid)
    if not s: return ""
    out = io.StringIO(); w = csv.writer(out); w.writerow(s["crm"]["csv"]["columns"])
    for e in s["enrollments"]:
        w.writerow([e["name"] or "", e["email"] or "", e["phone"] or "", e["source"] or "", e["step"], dt.datetime.fromtimestamp(e["next_at"], Z).strftime("%Y-%m-%d %H:%M") if e["next_at"] else "", e["status"]])
    return out.getvalue()

def _queue_step(s, e, step, user):
    prof = _prof(user); lead = {"name": e["name"]}
    to = e["email"] if step["ch"] == "email" else e.get("phone")
    if not to or _stop_reason(e):   # Package 14: an opted-out / never-contact person gets nothing from this path either
        return None
    meta = {"prospect_facing": True, "opener": False, "prior_contact": f"opted in via {e.get('source') or 'a form'}", "followup_system": s["id"], "step": step["n"],
            "enrollment": e["id"], "lead_id": e.get("lead_id"), "send_at": e.get("next_at")}
    return db.enqueue(None, "followup_system", f"follow-up {step['ch']}", step["ch"], to, _fill(step.get("subject") or f"Step {step['n']}", lead, prof, user),
                      _fill(step["body"], lead, prof, user), meta, demo=bool(e.get("demo")))

def _webhook_item(s, e, event="lead.created"):
    url = ((s["crm"].get("webhook") or {}).get("url"))
    if not url: return None
    body = json.dumps({"event": event, "lead": {"name": e["name"], "email": e["email"], "phone": e.get("phone") or "", "source": e.get("source") or ""},
                       "followup_system": s["id"], "step": e.get("step"), "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")})
    return db.enqueue(None, "followup_system", "crm webhook", "webhook", urlparse(url).hostname, f"CRM webhook: {event}", body,
                      {"prospect_facing": False, "webhook_url_host": urlparse(url).hostname, "followup_system": s["id"]}, demo=bool(e.get("demo")))

def enroll(lead, user=None, s=None):
    """Enroll once in the selected active system, or the most recently built one."""
    _init(); s = s or latest()
    if not s or s["status"] != "active": return None
    email = _s(lead.get("email"), 200).lower()
    phone = re.sub(r"[() .-]", "", _s(lead.get("phone"), 30))
    if not (email or phone): return None
    now = time.time()
    # A form retry and a simultaneous webinar capture share this write lock.
    with closing(db.conn()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("""SELECT 1 FROM followup_enrollments WHERE system_id=? AND
                         ((?!='' AND lower(trim(email))=?) OR (?!='' AND phone=?) OR lead_id=?) LIMIT 1""",
                        (s["id"],email,email,phone,phone,lead.get("id"))).fetchone():
            return None
        eid = conn.execute("""INSERT INTO followup_enrollments(system_id,lead_id,name,email,phone,source,step,next_at,status,created,demo)
                         VALUES(?,?,?,?,?,?,0,?,'active',?,?)""",
                         (s["id"],lead.get("id"),_s(lead.get("name")),email,phone,_s(lead.get("source")),now,now,int(bool(lead.get("demo"))))).lastrowid
    if not user:   # users live in the auth store; the system row knows whose it is
        o = db.q("SELECT owner FROM followup_systems WHERE id=?", (s["id"],), one=True)
        user = {"username": (o or {}).get("owner") or "owner"}
    e = db.q("SELECT * FROM followup_enrollments WHERE id=?", (eid,), one=True)
    q = _advance(s, e, user)
    from . import autonomy
    wq = None if autonomy.paused() or _stop_reason(e) else _webhook_item(s, e)
    return {"enrollment": eid, "queued": q, "webhook_queued": wq}

def _advance(s, e, user, now=None):
    """Claim this due step once. After downtime draft only the most recent
    reachable step. A future check can retry an interrupted claim."""
    from . import autonomy
    if autonomy.paused() or s.get("status") != "active": return []
    steps = s["steps"]; step = e["step"]; now = now or time.time()
    if e.get("next_at") is None or e["next_at"] > now + 60: return []
    claim = now + 600
    if not db.xn("""UPDATE followup_enrollments SET next_at=? WHERE id=? AND status='active'
                    AND step=? AND next_at=?""", (claim, e["id"], step, e["next_at"])):
        return []
    if _stop_reason(e):
        db.x("UPDATE followup_enrollments SET status='stopped', next_at=NULL WHERE id=?", (e["id"],))
        return []
    due = None
    while step < len(steps) and e["created"] + steps[step]["delay_h"] * 3600 <= now + 60:
        current = steps[step]
        if e.get("email" if current["ch"]=="email" else "phone"): due = current
        step += 1
    queued = []
    if due:
        existing = db.q("""SELECT id FROM queue WHERE agent='followup_system' AND json_valid(meta)
                         AND json_extract(meta,'$.enrollment')=? AND json_extract(meta,'$.step')=? LIMIT 1""",
                        (e["id"],due["n"]),one=True)
        if not existing:
            at = e["created"] + due["delay_h"] * 3600
            qid = _queue_step(s, dict(e, next_at=at), due, user)
            if qid: queued.append(qid)
    nxt = (e["created"] + steps[step]["delay_h"] * 3600) if step < len(steps) else None
    db.x("UPDATE followup_enrollments SET step=?, next_at=?, status=? WHERE id=? AND next_at=? AND status='active'",
         (step,nxt,"active" if nxt else "complete",e["id"],claim))
    return queued

def _stop_reason(e):
    """Why an enrolment must stop (Package 14: the same suppression in every path). The lead's own status (booked/won/lost/closed),
    its persisted lifecycle (replied/booked/opted_out), an opt-out status, the never-contact list or the email suppression list."""
    from . import lead_followups as LF
    if e.get("lead_id"):
        lead = db.q("SELECT * FROM leads WHERE id=?", (e["lead_id"],), one=True)
        if not lead: return "lead unavailable"
        if (lead.get("status") or "").lower() in (*LF.CLOSED, *LF.OPTED, "client"): return "lead closed"
        if LF.suppressed(lead) or LF.lifecycle(lead) != "open": return "lead no longer open"
        if e.get("email") and (lead.get("email") or "").strip().lower() != e["email"].lower(): return "address changed"
    if e.get("email"):
        from .areas.email_send import suppressed
        if e["email"].lower() in {str(x).strip().lower() for x in suppressed()}: return "unsubscribed"
        if LF.suppressed({"id": e.get("lead_id") or 0, "email":e["email"],"status":""}): return "email suppressed"
    return None

def delivery_allowed(meta, channel, recipient):
    from . import autonomy
    e = db.q("""SELECT e.* FROM followup_enrollments e JOIN followup_systems s ON s.id=e.system_id
               WHERE e.id=? AND e.system_id=? AND s.status='active' AND e.status IN ('active','complete')""",
             (meta["enrollment"],meta["followup_system"]), one=True)
    if not e or autonomy.paused() or _stop_reason(e): return False
    address = e.get("email" if channel=="email" else "phone") or ""
    return bool(address and address.lower() == recipient.lower())

def tick(now=None):
    from . import autonomy
    if autonomy.paused(): return 0
    _init(); n = 0; now = now or time.time()
    for e in db.q("SELECT * FROM followup_enrollments WHERE status='active' AND next_at IS NOT NULL AND next_at<=? ORDER BY next_at LIMIT 200", (now + 60,)):
        try:
            if _stop_reason(e):
                db.x("UPDATE followup_enrollments SET status='stopped' WHERE id=?", (e["id"],)); continue
            s = get(e["system_id"])
            if not s or s["status"] != "active": continue
            u = {"username": (db.q("SELECT owner FROM followup_systems WHERE id=?", (s["id"],), one=True) or {}).get("owner") or "owner"}
            n += len(_advance(s, e, u, now))
        except Exception as exc:
            db.audit("system","followup_check_held",f"enrollment:{e['id']}",type(exc).__name__)
    return n

def on_new_lead(lead_id, name, email, phone="", source="", demo=False):
    """Called by every lead capture (funnel forms, webinar registration). Never raises."""
    try:
        _init()
        if not db.q("SELECT 1 AS x FROM followup_systems WHERE status='active' LIMIT 1", one=True): return None
        return enroll({"id": lead_id, "name": name, "email": email, "phone": phone, "source": source, "demo": demo})
    except Exception: return None

# ------------------------------------------------------------------ cleaner role and reactivation (Package 14; course/transcripts/1ipku3qx11.txt)
# The lesson: setters/closers can keep up with this week's and last week's leads; by week three the leads of week one stop being
# followed up with, and it compounds. The cleaner's SOLE job is those neglected leads, and the cleaner OWNS them: ownership and the
# commission move from the original closer to the cleaner, explicitly, and the cleaner is measured on getting old leads to re-engage
# and book. Fresh leads never go to the cleaner. A date filter alone is not ownership: every transfer is a recorded row.
CLEANER_AFTER_DAYS = 21   # "three to four weeks max": past that a closer's daily volume has buried the lead

def _lead_rows(lead_id):
    from . import lead_followups as LF
    return LF._rows_for(lead_id)

def _last_owner_activity(lead, rows):
    """When someone last did anything about this lead: its creation, or any follow-up drafted / decided / delivered for it."""
    from . import lead_followups as LF
    ts = [lead.get("created") or 0]
    for r in rows:
        ts += [r.get("created") or 0, r.get("decided") or 0, ((LF._meta(r.get("meta")).get("delivery") or {}).get("at") or 0)]
    st = LF.state(lead["id"])
    if st and st.get("updated"): ts.append(st["updated"])
    return max(ts)

def neglected_leads(older_than_days=CLEANER_AFTER_DAYS, now=None):
    """Open leads nobody has touched for N+ days. Excluded: anything fresh (created or worked inside the window), anything suppressed
    (opted-out / never-contact / unsubscribed), replied or booked leads, and leads a cleaner already owns."""
    from . import lead_followups as LF
    now = now or time.time(); cut = now - older_than_days * 86400; out, skipped = [], {}
    if not db.q("SELECT name FROM sqlite_master WHERE name='leads'"): return out, skipped
    for l in db.q("SELECT * FROM leads WHERE COALESCE(status,'') NOT IN (%s)" % ",".join("?" * len(LF.CLOSED)), LF.CLOSED):
        why = LF.suppressed(l)
        if why: skipped[why] = skipped.get(why, 0) + 1; continue
        lc = LF.lifecycle(l)
        if lc != "open": skipped[lc] = skipped.get(lc, 0) + 1; continue
        if (l.get("created") or 0) > cut: skipped["fresh"] = skipped.get("fresh", 0) + 1; continue
        rows = _lead_rows(l["id"])
        if _last_owner_activity(l, rows) > cut: skipped["owner_active"] = skipped.get("owner_active", 0) + 1; continue
        out.append(l)
    return out, skipped

def assign_cleaner(cleaner, older_than_days=CLEANER_AFTER_DAYS, now=None, by="owner", reason=None):
    """Move every neglected lead to `cleaner`: lifecycle 'cleaner' with the cleaner as owner, plus one lead_owner_transfers row per lead
    (from_owner, to_cleaner, transferred_at, reason, commission). Returns {'assigned', 'transfers', 'skipped'}. Drafts nothing."""
    from . import lead_followups as LF
    cleaner = _s(cleaner, 60)
    if not cleaner: raise ValueError("The cleaner needs a name (who owns these leads now).")
    now = now or time.time(); LF._init()
    leads, skipped = neglected_leads(older_than_days, now)
    default_owner = LF._owner() or "setter/closer"
    reason = reason or f"no owner activity for {older_than_days}+ days (cleaner role)"
    transfers = []
    for l in leads:
        st = LF.state(l["id"]) or {}
        frm = st.get("owner") or default_owner
        tid = db.x("INSERT INTO lead_owner_transfers(lead_id,from_owner,to_cleaner,transferred_at,reason,commission,by) VALUES(?,?,?,?,?,?,?)",
                   (l["id"], frm, cleaner, now, reason, f"commission on this lead moves from {frm} to {cleaner}", by))
        LF.set_state(l["id"], "cleaner", owner=cleaner, note=f"transfer #{tid}: {reason}", now=now, by=by)
        transfers.append({"id": tid, "lead_id": l["id"], "from_owner": frm, "to_cleaner": cleaner, "transferred_at": now, "reason": reason})
    db.audit(by, "cleaner_assigned", cleaner, json.dumps({"assigned": len(transfers), "older_than_days": older_than_days, "skipped": skipped}))
    return {"assigned": [t["lead_id"] for t in transfers], "transfers": transfers, "skipped": skipped}

def transfers(cleaner=None, lead_id=None):
    from . import lead_followups as LF
    LF._init(); sql, a = "SELECT * FROM lead_owner_transfers WHERE 1=1", []
    if cleaner: sql += " AND to_cleaner=?"; a.append(cleaner)
    if lead_id: sql += " AND lead_id=?"; a.append(int(lead_id))
    return db.q(sql + " ORDER BY id", a)

def cleaner_leads(cleaner):
    from . import lead_followups as LF
    LF._init()
    ids = [r["lead_id"] for r in db.q("SELECT lead_id FROM lead_followup_state WHERE owner=? AND status IN ('cleaner','replied','booked','opted_out')", (cleaner,))]
    return [l for l in (db.q("SELECT * FROM leads WHERE id=?", (i,), one=True) for i in ids) if l]

def reactivation_sweep(cleaner, now=None, n_days=CLEANER_AFTER_DAYS):
    """Value-led reactivation drafts (approval queue only) for the leads this cleaner owns: the same real-asset grounding, suppression,
    no-multiplication and unknown-send rules as the daily sweep. Returns {'checked', 'drafted', 'queue_ids', 'held'}."""
    from . import lead_followups as LF
    now = now or time.time(); out, held = [], []
    for l in cleaner_leads(cleaner):
        if (LF.state(l["id"]) or {}).get("status") != "cleaner": continue
        r = LF.draft(l, n_days, now, owner=cleaner, kind="reactivation", by=cleaner, extra_meta={"cleaner": cleaner}, asset_owner=LF._owner() or "")   # the member's assets, worked by the cleaner
        if "queue_id" in r: out.append(r["queue_id"])
        else: held.append({"lead_id": l["id"], "reason": r["held"], **({"queue_ids": r["queue_ids"]} if r.get("queue_ids") else {})})
    db.audit(cleaner, "reactivation_sweep", cleaner, f"drafted={len(out)} held={len(held)}")
    return {"checked": len(out) + len(held), "drafted": len(out), "queue_ids": out, "held": held}

def record_lead_outcome(lead_id, outcome, by="owner"):
    """What happened after the cleaner's work: 'replied' | 'booked' | 'opted_out'. Writes the lead's status and the persisted lifecycle
    (the owner stays with the cleaner, so progression is measured against the transfer)."""
    from . import lead_followups as LF
    m = {"replied": "replied", "booked": "booked", "opted_out": "do_not_contact"}
    if outcome not in m: raise ValueError("outcome must be replied, booked or opted_out")
    db.x("UPDATE leads SET status=? WHERE id=?", (m[outcome], int(lead_id)))
    return LF.set_state(lead_id, outcome, note=f"{outcome} recorded by {by}", by=by)

def cleaner_progress(cleaner):
    """Measured progression for a cleaner: leads assigned, reactivation drafts made, re-engaged (replied after the transfer) and booked."""
    from . import lead_followups as LF
    LF._init(); tr = transfers(cleaner)
    first = {t["lead_id"]: t["transferred_at"] for t in reversed(tr)}
    st = {r["lead_id"]: r for r in db.q("SELECT * FROM lead_followup_state WHERE owner=?", (cleaner,))}
    def after(lid, statuses): r = st.get(lid); return bool(r and r["status"] in statuses and (r["since"] or 0) >= (first.get(lid) or 0))
    booked = [lid for lid in first if after(lid, ("booked",))]
    re_engaged = [lid for lid in first if after(lid, ("replied", "booked"))]
    drafted = db.q("SELECT COUNT(*) n FROM queue WHERE kind LIKE 'reactivation%' AND meta LIKE ?", (f'%"cleaner": "{cleaner}"%',), one=True)["n"]
    return {"cleaner": cleaner, "assigned": len(first), "drafted": drafted, "re_engaged": len(re_engaged), "booked": len(booked),
            "open": sum(1 for lid in first if (st.get(lid) or {}).get("status") == "cleaner"), "transfers": tr}

def _register_tick():
    try:
        from . import exec_hub as hub
        if tick not in hub.TICKS: hub.TICKS.append(tick)
        from . import webinar_system as _W
        if _W.noshow_tick not in hub.TICKS: hub.TICKS.append(_W.noshow_tick)
    except Exception: pass
_register_tick()

# ------------------------------------------------------------------ hosted pages for the off-script systems
def _tool(user, tid, kind, text, spec=None, title=None):
    from . import tools_builder as tb
    return tb.build(user, text, tid, kind, spec=spec, title=title)

OBJ_SPEC = {"title": "Sales call objection tracker", "sub": "One row per call: what they said, what you said, what happened next.",
            "columns": [{"id": "date", "label": "Call date", "type": "date"}, {"id": "prospect", "label": "Prospect", "type": "text"},
                        {"id": "objection", "label": "Objection", "type": "select", "options": ["Price", "Timing", "Need to ask partner", "Not sure it works for me", "Need to think", "Other"]},
                        {"id": "exact_words", "label": "Their exact words", "type": "longtext"}, {"id": "my_answer", "label": "What I said", "type": "longtext"},
                        {"id": "outcome", "label": "Outcome", "type": "select", "options": ["Closed", "Follow-up booked", "Lost", "Thinking"]},
                        {"id": "follow_up", "label": "Follow-up date", "type": "date"}],
            "due": "follow_up", "done": "outcome", "done_values": ["Closed", "Lost"]}
REF_SPEC = {"title": "Referral tracker", "sub": "Who referred who, where it's at, and the thank-you owed.",
            "columns": [{"id": "referrer", "label": "Referred by (client)", "type": "text"}, {"id": "friend", "label": "Referred person", "type": "text"},
                        {"id": "contact", "label": "Their email or phone", "type": "text"}, {"id": "date", "label": "Date introduced", "type": "date"},
                        {"id": "status", "label": "Status", "type": "select", "options": ["Introduced", "Call booked", "Joined", "Not a fit"]},
                        {"id": "thanks", "label": "Thank-you sent", "type": "check"}, {"id": "next", "label": "Next follow-up", "type": "date"}],
            "due": "next", "done": "status", "done_values": ["Joined", "Not a fit"]}
REF_FORM = {"title": "Referred by a client? Start here", "sub": "Leave your details and we'll be in touch to see if it's a fit. No obligation.",
            "fields": [{"id": "name", "label": "Your name", "type": "text"}, {"id": "email", "label": "Email", "type": "email"},
                       {"id": "referred_by", "label": "Who referred you?", "type": "text"}, {"id": "goal", "label": "What do you want help with?", "type": "textarea"}], "cta": "Send my details", "leads": True}
ONB_FORM = {"title": "Welcome aboard: let's get you set up", "sub": "Two minutes. This is how we make your first week count.",
            "fields": [{"id": "name", "label": "Your name", "type": "text"}, {"id": "email", "label": "Email", "type": "email"}, {"id": "phone", "label": "Best phone number", "type": "text"},
                       {"id": "goal", "label": "The one result you want most from this", "type": "textarea"}, {"id": "where_now", "label": "Where you are with it right now", "type": "textarea"},
                       {"id": "availability", "label": "Best days and times for sessions", "type": "text"},
                       {"id": "anything", "label": "Anything we should know before we start?", "type": "textarea"}], "cta": "Finish my onboarding"}
SURVEY_FORM = {"title": "Quick feedback: how did it go?", "sub": "Five questions, two minutes. Honest answers help us get better.",
               "fields": [{"id": "respondent", "label": "Your name (optional)", "type": "text"}, {"id": "reply_email", "label": "Email (optional)", "type": "email"},
                          {"id": "rating", "label": "Overall, how was it?", "type": ["5 - Excellent", "4 - Good", "3 - OK", "2 - Poor", "1 - Bad"]},
                          {"id": "result", "label": "What changed for you?", "type": "textarea"}, {"id": "improve", "label": "What one thing should we improve?", "type": "textarea"},
                          {"id": "recommend", "label": "Would you recommend us to a friend?", "type": ["Yes", "Maybe", "No"]},
                          {"id": "quote_ok", "label": "Can we quote your answer (first name only)?", "type": ["No", "Yes"]}], "cta": "Send feedback"}

def _onb_checklist(prof):
    offer = _s(prof.get("offer"), 80) or "your offer"
    return ["Fill in the welcome form (link sent with this checklist)", "Book your kick-off call", f"Read the {offer} start-here guide",
            "Join the client group / channel", "Set your goal for week 1", "Put your sessions in your calendar", "Send any questions before the kick-off call"]

# ------------------------------------------------------------------ chat
FU_ASK = re.compile(r"\b(?:follow[\s-]?up|nurture|drip|lead\s+follow)\w*\b[^.?!\n]{0,60}\b(?:system|sequence|automation|flow|cadence|process|machine|workflow)\b|"
                    r"\b(?:system|sequence|automation|workflow)\b[^.?!\n]{0,30}\bfollow[\s-]?up\b|"
                    r"\b(?:set up|setup|build|create|automate|make)\b[^.?!\n]{0,40}\b(?:automated|automatic)\b[^.?!\n]{0,20}\bfollow[\s-]?ups?\b|\bautomate\b[^.?!\n]{0,20}\bfollow[\s-]?ups?\b", re.I)
# a question ABOUT a thing ("what is a content calendar?", "should I use a CRM?") is coaching, not a build order
ASKQ = re.compile(r"^\s*(?:what(?:'s| is| are)|how (?:do|does|should|can|would)|why|should|is it|is there|do i need|does|explain|tell me about|which)\b", re.I)
DOVERB = re.compile(r"\b(?:build|make|create|set up|setup|give me|write|draft|connect|send|schedule|automate|track)\b", re.I)
CRM_ASK = re.compile(r"\b(?:send|push|sync|pass|feed)\b[^.?!\n]{0,40}\bleads?\b[^.?!\n]{0,50}\b(?:crm|webhook|zapier|make\.com|hubspot|pipedrive)\b|"
                     r"\b(?:webhook|csv export)\b[^.?!\n]{0,60}\b(?:leads?|follow[\s-]?ups?|crm|contacts?)\b|\b(?:leads?|follow[\s-]?ups?)\b[^.?!\n]{0,60}\b(?:webhook|csv)\b", re.I)
HOOK_URL = re.compile(r"\b(?:webhook|zapier|make\.com|crm)\b[^\n]{0,80}(https://[^\s\"'<>]+)|(https://hooks\.[^\s\"'<>]+)", re.I)
LINK_ASK = re.compile(r"\b(?:link|url|address)\b(?!\s*(?:clicks?|ctr|click[\s-]?through|clickthrough|you|them|him|her|up|with|in\s+bio)\b)[^?!\n]{0,60}\b(?:register|registration|sign ?up|share|opt[\s-]?in|webinar|funnel|page)\b|"
                      r"\b(?:where|what)(?:'s| is)\b[^?!\n]{0,30}\b(?:my|the)\b[^?!\n]{0,20}\b(?:webinar|registration|funnel|landing)\b[^?!\n]{0,20}\b(?:link|page|url)\b", re.I)
REFERRAL = re.compile(r"\b(?:build|make|create|set up|setup|design|start|give me|run|do|map)\b[^.?!\n]{0,40}\b(?:referral\s+(?:program(?:me)?|system|scheme|plan|engine)|cuban[\s-]?link|warm[\s-]?intro(?:duction)?s?(?:\s+(?:chain|system|plan))?|(?:first[\s-]degree|warm)\s+network)\b|"
                      r"\bcuban[\s-]?link\b", re.I)   # Package 09: a Cuban Link ask is a relationship-map + intro-draft workflow, never an ad manifest
PORTAL = re.compile(r"\b(?:build|make|create|set up|setup|give me)\b[^.?!\n]{0,40}\b(?:client\s+)?onboarding\s+(?:portal|hub|system|area|page|flow|process)\b|\bclient\s+portal\b", re.I)
OBJ = re.compile(r"\bobjection\s+(?:tracker|log|sheet|tracking)\b", re.I)
CAL = re.compile(r"\bcontent\s+calendar\b|\b(?:posting|social|content)\s+(?:schedule|plan)\b[^.?!\n]{0,40}\bschedul", re.I)
SURVEY = re.compile(r"\b(?:build|make|create|set up|give me|write)\b[^.?!\n]{0,40}\b(?:feedback\s+)?(?:survey|feedback form|questionnaire|nps)\b", re.I)

# 15 Dec next round: "analyse mes publicités" + a pasted ad that says "one follow up sequence" built a follow-up system and switched it on, and
# "what should my follow up cadence be - no wait don't do that. Actually yes do it. No don't." did the same. Only the member's own ask
# decides (a short first line above a pasted block is the ask; the block is material), and an ask whose last word is "don't" builds nothing.
_CALLED_OFF = re.compile(r"\b(?:no,?\s+(?:wait,?\s+)?(?:don'?t|do\s+not)|(?:don'?t|do\s+not)\s+(?:do\s+)?(?:that|it|this|bother)|never\s?mind|forget\s+(?:it|that)|cancel\s+that|scrap\s+that|ignore\s+that)\b", re.I)
_GO_ON = re.compile(r"\b(?:actually,?\s+(?:yes|do)|yes,?\s+do\s+it|go\s+ahead|do\s+it\s+anyway|on\s+second\s+thoughts?,?\s+(?:yes|do))\b", re.I)

def _ask_part(t):
    head, sep, rest = (t or "").partition("\n\n")
    return head if sep and head.strip() and len(head) <= 200 and len(rest.strip()) >= 80 else (t or "")

def called_off(t):
    off = [m.start() for m in _CALLED_OFF.finditer(t or "")]
    return bool(off) and off[-1] > max([m.start() for m in _GO_ON.finditer(t or "")] or [-1])

def wants(text):
    t = text or ""
    if len(t) > 800: return None
    t = _ask_part(t)
    if called_off(t): return None
    from . import job_noun   # audit 596 item 9: "write a 3-email nurture sequence" is writing, "add Jane Smith to my CRM workflow" is one CRM card: neither builds a system
    if job_noun.claims(t): return None
    for k, rx in (("followup", FU_ASK), ("crm", CRM_ASK), ("hook_url", HOOK_URL), ("referral", REFERRAL), ("portal", PORTAL), ("objection", OBJ), ("calendar", CAL), ("survey", SURVEY), ("link", LINK_ASK)):
        if rx.search(t):
            if k == "link" and re.search(r"\b(?:build|make|create|write)\b", t, re.I): continue
            if k == "hook_url" and not latest(): continue
            if k not in ("link", "hook_url") and ASKQ.search(t) and not re.search(r"\b(?:can|could|will|would) you\b", t, re.I) and not DOVERB.search(t.split("?")[0][12:]): return None
            return k
    return None

def _site_card(turn, s, label):
    turn.emit({"t": "card", "kind": "site", "site": s, "label": label})

def _dl_emit(turn, did, user):
    try:
        from . import agent
        x = agent._dl(did, agent._ownf(user)); turn.deliverables.append(x); turn.emit({"t": "deliverable", **x})
    except Exception: pass

def chat_turn(turn, text, user, tid):
    k = wants(text)
    if not k: return None
    try: return HANDLERS[k](turn, text, user, tid)
    except Exception:
        import traceback; traceback.print_exc(); return None

NOSHOW = re.compile(r"no[- ]?shows?|didn'?t (?:show|turn up|attend)|did not (?:show|attend)|missed (?:the|my) (?:webinar|training|workshop|live)|(?:don'?t|didn'?t|never) (?:show up|attend)", re.I)
WEBINAR_WORDS = re.compile(r"\b(?:webinars?|trainings?|workshops?|masterclass(?:es)?|challenges?|live (?:session|event|call|stream)|replays?|registrants?|attend(?:ees?)?)\b", re.I)
NOSHOW_CALLS = "Build me a no-show recovery sequence for my booked calls: tag no-shows in the CRM and send missed-you messages that rebook them."
def _offer(turn, text, options):
    """F-143: ask with tappable options; a plain say() for callers whose turn has no question card."""
    q = getattr(turn, "question", None)
    if callable(q): q(text, options)
    else: turn.say(text)

def h_noshow(turn, text, user, tid):
    """fix6 run_f: a no-show follow-up hangs off the member's webinar, not every new lead."""
    from . import sites, webinar_system as W
    xs = sorted(_sites_of(user, "webinar"), key=lambda x: x.get("created") or 0, reverse=True)
    eid = None
    for x in xs:
        try: eid = (sites._meta(x["slug"]) or {}).get("webinar")
        except Exception: eid = None
        if eid: break
    if not eid and not WEBINAR_WORDS.search(text or ""):   # capmap: no webinar and the ask isn't about one: these are booked-call no-shows
        return NOSHOW_CALLS
    if not eid:   # F-143: never build something the member didn't ask for; offer the prerequisite instead
        _offer(turn, "You don't have a webinar yet, so there are no no-shows to follow up. Want me to build a webinar funnel first? "
                      "The no-show follow-up comes built in, and nothing goes live or gets sent until you approve it.", ["Build me a webinar funnel", "Not now"])
        return True
    turn.step("ns", label="Switching on your webinar no-show follow-up", status="running", tool="followup_system")
    ev = W.load(eid); ev["auto_noshow"] = True; W.save(ev)
    seq = ev["plan"]["sequence"]["followup"]["no_show"]
    turn.step("ns", label=f"On: {len(seq)} no-show messages after {ev['plan']['title'][:60]}", status="done")
    turn.emit({"t": "card", "kind": "ex_table", "area": "followup", "title": "No-show follow-up", "cols": [["when", "When"], ["channel", "Channel"], ["message", "Message"]],
               "rows": [dict(when=f"{st['when'].lstrip('+')} after the start", channel=st["ch"].upper(), message=(st.get("subject") or st["body"])[:90]) for st in seq],
               "note": "Only registrants who didn't attend. Every message waits for your approval.", "mode": "approval"})
    n = len([r for r in W.segments(eid)["no_show"] if not r.get("demo")])
    turn.say(f"Done. Your no-show follow-up is switched on for **{ev['plan']['title']}** ({ev['when'].get('label') or 'your scheduled date'}).\n\n"
             f"**Trigger:** someone registered but didn't attend the live session.\n"
             + "\n".join(f"- **{st['when'].lstrip('+')} after the start, {st['ch'].upper()}:** {_s(re.sub(r'\{first_name\},?\s*', '', st.get('subject') or st['body']).replace('{replay_url}', '(replay link)').replace(' Reply STOP to opt out.', ''), 120)}" for st in seq) + "\n\n"
             "When the session ends I check who registered and didn't show, and their messages drop into your approval queue as drafts with the replay link. Nothing goes out on its own. "
             + (f"Right now {n} real registrant{'s' if n != 1 else ''} would get it." if n else "No real registrants yet, so nobody is queued until people sign up."))
    return True

def h_followup(turn, text, user, tid):
    if NOSHOW.search(text or ""): return h_noshow(turn, text, user, tid)
    turn.step("fu", label="Building your follow-up system", status="running", tool="followup_system")
    s = build_followup(user, text, tid); cfg = s["crm"]
    turn.step("fu", label=f"Built: trigger + {len(s['steps'])} timed steps + CRM connection", status="done", detail=s["trigger"][:160])
    rows = [dict(when=st["when"], channel=st["ch"].upper(), message=(st.get("subject") or st["body"])[:90]) for st in s["steps"]]
    turn.emit({"t": "card", "kind": "ex_table", "area": "followup", "title": "Follow-up sequence", "cols": [["when", "When"], ["channel", "Channel"], ["message", "Message"]], "rows": rows,
               "note": "Stops when " + ", ".join(STOP_ON) + ". Every message waits for your approval.", "mode": "approval"})
    if s.get("deliverable_id"): _dl_emit(turn, s["deliverable_id"], user)
    # backfill: the leads already in the workspace join the sequence now (their step 1 drafts go to the approval queue)
    leads = db.q("SELECT * FROM leads WHERE (email IS NOT NULL AND email<>'') AND (status IS NULL OR status IN ('new','contacted','open','')) ORDER BY created DESC LIMIT 25")
    queued = 0
    for l in leads:
        r = enroll({"id": l["id"], "name": l["name"], "email": l["email"], "source": l["source"], "demo": l.get("demo")}, user, s)
        if r: queued += len(r["queued"])
    ghl_line = ""
    if cfg["primary"] == "ghl" or re.search(r"\bcrm\b", text, re.I):
        g = _ghl_state(); from . import exec_hub as hub
        if g.get("mode") == "setup" and hub.can_approve(user):
            try: hub.set_practice("ghl_full", True, user); g = _ghl_state()
            except Exception: pass
        n_ct = 0; pend = None
        if g.get("mode") in ("practice", "live"):
            ids = []
            for l in leads[:10]:
                try:
                    a = hub.propose("ghl_full", "upsert_contact", {"email": l["email"], "firstName": (l["name"] or "").split(" ")[0], "tags": cfg["ghl"]["tags"], "source": "follow-up system"}, user, tid)
                    if a.get("status") == "done": n_ct += 1; ids.append((a.get("result") or {}).get("contact_id"))
                except Exception: pass
            if ids:
                try: pend = hub.propose("ghl_full", "enroll", {"contact_ids": [i for i in ids if i], "workflow_name": "New lead follow-up"}, user, tid)
                except Exception: pend = None
        live = g.get("mode") == "live"
        ghl_line = (f"**CRM:** {'Connected' if live else 'Practice mode. No changes to live accounts'}."
                    + (f" {n_ct} of your leads were added as contacts" + (", and enrolling them in the workflow is waiting for your approval." if pend and pend.get("status") == "awaiting" else ".") if n_ct else ""))
        if pend: 
            try:
                from . import agent_exec as X; X.action_card(turn, pend, user)
            except Exception: pass
    wh = cfg["webhook"]
    intro = "Your follow-up sequence is drafted."
    if not _ghl_state().get("connected") and not wh.get("url"):
        intro += " It’s in practice mode. Connect your CRM or add a webhook URL to take it live."
    turn.say(intro + "\n\n"
             f"**Trigger:** {s['trigger']}.\n**Sequence:** {len(s['steps'])} steps over 7 days (instant email, 5-minute text, day 1, day 3, day 5, day 7). It stops the moment they reply, book or buy.\n"
             f"**Approval:** every message lands in your approval queue as a draft. Nothing goes out on its own.\n\n"
             + (ghl_line + "\n" if ghl_line else "")
             + f"**Webhook (any other CRM, Zapier or Make):** {('connected to ' + urlparse(wh['url']).hostname + '. Each delivery waits for your approval.') if wh.get('url') else 'set up and waiting for your URL.'}\n"
             f"[Download CSV]({s['csv_url']})\n\n"
             + (f"{queued} message drafts for the leads you already have are in your approval queue now.\n\n" if queued else "No leads in your workspace yet, so nothing is queued. The second someone fills in one of your forms, their first message drops into your approval queue.\n\n"))
    need = []
    if not _ghl_state().get("connected") and cfg["primary"] == "ghl": need.append("your CRM **Private Integration token** and **Location ID** (use the secure Connect box, not the chat)")
    if not wh.get("url"): need.append("your **webhook URL** if you want leads pushed to another CRM (paste it here)")
    if need:
        try:
            from . import agent_exec as X; X.connect_card(turn, "ghl_full", user, "Paste your Private Integration token and Location ID here. They're stored encrypted, never shown in chat.")
        except Exception: pass
        turn.question("To take it live I need " + " and ".join(need) + ". The draft is ready for review.", [])
    return True

def h_crm(turn, text, user, tid):
    s = latest()
    if not s: return h_followup(turn, text, user, tid)
    turn.step("crm", label="Connecting your follow-up system", status="running", tool="followup_system")
    m = re.search(r"https://[^\s\"'<>]+", text or ""); out = []
    if m:
        try: s = set_webhook(s["id"], m.group(0), user["username"]); out.append(f"Webhook connected to {urlparse(m.group(0)).hostname}. Every delivery waits for your approval.")
        except ValueError as e: out.append(str(e))
    elif re.search(r"webhook|zapier|make\.com|hubspot|pipedrive|other crm", text, re.I):
        s = add_channel(s["id"], "webhook")
        out.append("Webhook delivery is set up: on every new lead (and every step that falls due) I prepare a JSON POST to your CRM and put it in your approval queue.")
    if re.search(r"\bcsv|spreadsheet|export\b", text, re.I) or True:
        out.append(f"CSV export of everyone in the sequence (name, email, phone, source, step, next message, status): {_abs(s['csv_url'])}")
    ex = json.dumps(s["crm"]["webhook"]["payload_example"], indent=2)
    turn.step("crm", label="Connection ready", status="done")
    turn.emit({"t": "card", "kind": "note", "text": "Webhook payload (POST, JSON):\n" + ex})
    turn.say("Done.\n\n" + "\n".join(f"- {x}" for x in out) + "\n\nThe payload format is in the card above, so your CRM, Zapier or Make can map the fields.")
    if not s["crm"]["webhook"].get("url"):
        turn.question("Paste your CRM's webhook URL (it starts with https://) and I'll connect it. Everything else is done.", [])
    return True

def h_hook_url(turn, text, user, tid): return h_crm(turn, text, user, tid)

def _sites_of(user, kind=None):
    from . import sites
    try: xs = sites.mine(user)
    except Exception: xs = []
    return [x for x in xs if not kind or x.get("kind") == kind]

def h_link(turn, text, user, tid):
    want_web = bool(re.search(r"webinar|regist", text, re.I))
    xs = _sites_of(user, "webinar") if want_web else []
    if want_web and not xs:   # F-143: no dead end, but no unasked build either: offer it
        _offer(turn, "You don't have a webinar funnel yet, so there's no link to share. Want me to build one? You get registration, thank-you "
                      "and replay pages as a private draft, and it only goes live when you say 'publish it'.", ["Build me a webinar funnel", "Not now"])
        return True
    xs = xs or _sites_of(user)
    if not xs: return None
    s = sorted(xs, key=lambda x: x.get("created") or 0, reverse=True)[0]
    base = _base()
    def u(p): return (base + p) if base else p
    first = u(s["url"])
    _site_card(turn, s, "Your live pages. Entries land in your workspace.")
    pages = "\n".join(f"- {p['label']}: {u(p['url'])}" for p in s["pages"])
    turn.say(f"Here's the link to share for **{s['title']}**:\n\n{first}\n\nAll the pages:\n{pages}\n\n"
             + ("Everyone who registers lands on your registrant list and in Leads, and their reminders queue for your approval. " if s.get("kind") == "webinar"
                else "Every entry is saved in your workspace. " if s.get("kind") == "tool" else "Every form entry lands in Leads. ")
             + ("" if base else "This is the in-app link; it works for anyone who can reach this app. ") + "Copy it into your bio, posts and DMs.")
    return True

def h_referral(turn, text, user, tid):
    """Package 09: referral programme / Cuban Link. Builds the hosted tracker + referral page as before, AND maps the member's own
    first-degree names from the message (member-entered; nothing is scraped), queues intro drafts for approval, and writes the disclosed
    terms. Never touches ad areas: a Cuban Link ask produces no ad manifest."""
    from . import referrals as RF
    prof = _prof(user); offer = _s(prof.get("offer"), 80) or "your offer"
    turn.step("ref", label="Building your referral programme: tracker + referral page", status="running", tool="build")
    t = _tool(user, tid, "custom", text, spec=REF_SPEC); f = _tool(user, tid, "form", text, spec=REF_FORM)
    turn.step("ref", label="Built: referral tracker + referral landing page", status="done")
    _site_card(turn, f, "Referral page: share this link with clients. Every entry lands in your workspace and Leads.")
    _site_card(turn, t, "Referral tracker: one row per introduction.")
    pm = re.search(r"\b(\d{1,2}(?:\.\d)?)\s*%", text)
    if pm and not RF.terms(user):
        try: RF.set_terms(user, float(pm.group(1)))
        except RF.ReferralError: pass
    mapped = RF.map_from_text(user, text); drafts = []
    for c in mapped["added"][:10]:
        try: drafts.append(RF.draft_intro(user, c["id"], prof))
        except Exception: pass
    s = RF.summary(user); terms = RF.terms(user)
    if drafts: turn.emit({"t": "card", "kind": "queue", "count": len(drafts), "text": f"{len(drafts)} warm-intro drafts are waiting for your approval. Nothing has been sent."})
    turn.say("Done. Your referral programme is built and live.\n\n"
             f"**1. Referral page:** {_abs(f['url'])}\nClients share this. Their friend leaves their details, it lands in Leads, and your follow-up system picks them up.\n\n"
             f"**2. Referral tracker:** {_abs(t['url'])}\nWho referred who, status, and the thank-you you owe.\n\n"
             "**3. Your relationship map (the warm-intro chain):** " + (f"{len(mapped['added'])} name{'s' if len(mapped['added']) != 1 else ''} mapped from your message"
                                                                       f"{', ' + str(len(drafts)) + ' intro drafts queued for your approval' if drafts else ''}. " if mapped["added"]
                                                                       else "list the people who already know you, one per line as `Name (how you know them)`, and I'll map them and draft each ask. ")
             + s["note"] + " Second-degree people only come in through a named first-degree contact of yours; I don't read anyone's followers.\n\n"
             "**4. Stages I track:** " + " -> ".join(RF.STAGES) + ". Each moves only when you tell me what happened; a draft is never counted as sent, and a booking is never counted as a deal.\n\n"
             f"**5. Referral terms (written and disclosed before any ask):** {RF.terms_text(terms)} "
             + ("" if terms else "Say 'referral fee 5%' to set them. ") + "A fee is owed only once that person has agreed in writing AND the funds have cleared.\n\n"
             "**6. When to ask:** right after a client hits a win, not before. The ask is simple:\n"
             f"> \"Glad that's working. Who else do you know who's dealing with the same thing? Send them this link and I'll look after them: {_abs(f['url'])}\"\n\n"
             f"**7. The thank-you:** a personal thank-you plus something useful from {offer} (an extra session or a resource). Keep any reward simple and tell the friend about it upfront.\n\n"
             "Nothing goes to anyone until you approve it, and this is relationship work, not retargeting: no ads are set up from here.")
    return True

def h_portal(turn, text, user, tid):
    prof = _prof(user)
    turn.step("onb", label="Building the onboarding portal: welcome form + checklist", status="running", tool="build")
    f = _tool(user, tid, "form", text, spec=ONB_FORM)
    items = _onb_checklist(prof)
    c = _tool(user, tid, "checklist", "Build me a checklist: " + ", ".join(items), title="New client start-here checklist")
    turn.step("onb", label="Built: welcome form + start-here checklist", status="done")
    _site_card(turn, f, "Welcome form: answers land in your workspace (Sites > Entries).")
    _site_card(turn, c, "Start-here checklist for new clients.")
    turn.say("Done. Your client onboarding portal is live.\n\n"
             f"**1. Welcome form:** {_abs(f['url'])}\nNew clients fill this in first: goal, where they are now, availability. Every answer is saved in your workspace.\n\n"
             f"**2. Start-here checklist:** {_abs(c['url'])}\n" + "\n".join(f"- {x}" for x in items) + "\n\n"
             "**How to use it:** the moment someone pays, send them both links in your welcome message. Then check their answers before the kick-off call. "
             "Say 'add a question about …' or 'add a step for …' and I'll update it on the same link.")
    return True

def h_objection(turn, text, user, tid):
    turn.step("obj", label="Building your objection tracker", status="running", tool="build")
    t = _tool(user, tid, "custom", text, spec=OBJ_SPEC)
    turn.step("obj", label="Built: objection tracker", status="done")
    _site_card(turn, t, "Fill one row in after every call. Rows past their follow-up date turn red.")
    turn.say(f"Objection tracker built and live: {_abs(t['url'])}\nColumns: " + ", ".join(c["label"] for c in OBJ_SPEC["columns"]) + ". Fill one row in after every call. After 10 calls you'll see which objection keeps coming up, and that's where we sharpen the script.\n")
    rest = re.sub(r"\b(?:and\s+)?(?:an?\s+)?objection\s+(?:tracker|log|sheet|tracking)\b[^.?!\n]*", "", text, flags=re.I).strip(" ,.")
    if re.search(r"\b(?:script|call|pitch)\b", rest, re.I): return rest   # the sales script itself is written by the normal build
    return True

def h_calendar(turn, text, user, tid):
    """Package 36: pillars from the member's recorded objections, owned assets and tone; concrete scripts; cadence from their resources;
    repurposed items resolve to real owned media or are BLOCKED; every row is a draft, and approving a draft does not publish it."""
    from . import content_engine as CE
    prof = _prof(user); tl = text.lower()
    days = 14 if re.search(r"\b(?:2|two)[\s-]weeks?\b|fortnight", tl) else 7 if re.search(r"\b(?:1|one|a)[\s-]week\b", tl) else 30 if re.search(r"\bmonth\b", tl) else 14
    days = int(re.search(r"\b(\d{1,2})[\s-]days?\b", tl).group(1)) if re.search(r"\b(\d{1,2})[\s-]days?\b", tl) else days
    n = max(3, min(days, 30))
    nets = [x for x in ("instagram", "facebook", "linkedin", "tiktok") if x in tl or (x == "instagram" and re.search(r"\b(?:ig|insta)\b", tl))] or ["instagram"]
    turn.step("cal", label=f"Planning {n} days of content for {', '.join(x.title() for x in nets)}", status="running", tool="content")
    cal = CE.build_calendar(user, prof, days=n, networks=nets, resources=CE.resources_from_text(text, prof))
    rows, qn, cid = cal["rows"], cal["queued"], cal["calendar"]
    try:
        from . import mbang
        did = mbang.save(user["username"], "content", f"{n}-day content calendar", text, CE.calendar_markdown(cal), [],
                         {"calendar": cid, "queued": qn, "blocked": len(cal["blocked"]), "cadence": cal["cadence"]["per_week"], "pillars": [p["label"] for p in cal["pillars"]]}, None, bool(db.is_demo_db()))
        _dl_emit(turn, did, user)
    except Exception: pass
    turn.step("cal", label=f"Calendar built: {len(cal['items'])} drafts, {qn} queued for approval" + (f", {len(cal['blocked'])} blocked" if cal["blocked"] else ""), status="done")
    turn.emit({"t": "card", "kind": "ex_table", "area": "content", "title": "Content calendar", "cols": ["When", "Network", "Pillar / format", "Hook"], "rows": rows,
               "note": "Drafts in your approval queue. Approving a draft marks it ready; publishing is a separate Instagram + Facebook action with its own tap.", "mode": "approval"})
    turn.emit({"t": "card", "kind": "queue", "count": qn, "text": f"{qn} scheduled drafts are waiting for your approval. Nothing has been posted."})
    why = "; ".join(f"{p['label']} ({p['why']})" for p in cal["pillars"][:4])
    turn.say(f"Done. {n} days of content for {', '.join(x.title() for x in nets)}: {cal['cadence']['per_week']} posts a week ({cal['cadence']['note']}).\n\n"
             f"**Pillars and why:** {why}.\n\n"
             + (f"**Blocked ({len(cal['blocked'])}):** " + "; ".join(b["reason"] for b in cal["blocked"][:2]) + ". I don't make clips from media I can't see.\n\n" if cal["blocked"] else "")
             + f"All {qn} drafts are in your approval queue with a date, a script (hook, body, CTA) and the reason the post exists. Approving a draft doesn't publish it: "
             "posting goes through your Instagram + Facebook connection and waits for its own tap"
             + (", and Instagram posts need a photo or video you own added first" if "instagram" in nets or "tiktok" in nets else "") + ".\n\n"
             "Tell me your real objections ('they keep saying it's too expensive'), your hours a week and whether you have an editor, and I'll re-plan around them. "
             "Want any day changed? Say 'swap day 3 for a client question' and I'll update it.")
    return True

def h_survey(turn, text, user, tid):
    turn.step("sv", label="Building your feedback survey", status="running", tool="build")
    f = _tool(user, tid, "form", text, spec=SURVEY_FORM)
    turn.step("sv", label="Built: feedback survey (answers saved to your workspace)", status="done")
    _site_card(turn, f, "Feedback survey. Every answer is saved in your workspace (Sites > Entries) and exports as CSV.")
    turn.say(f"Done. Your feedback survey is live: {_abs(f['url'])}\n\nFive questions: overall rating, what changed, the one thing to improve, would they recommend you, and permission to quote them. "
             f"Every answer is saved in your workspace, and you can see them all and download a CSV at {_abs('/api/assistant/sites/' + f['slug'] + '/submissions')} or in Sites > Entries.\n\n"
             "Send the link to each client on their last day. Only quote people who ticked yes, and only their real words.")
    return True

HANDLERS = {"followup": h_followup, "crm": h_crm, "hook_url": h_hook_url, "link": h_link, "referral": h_referral, "portal": h_portal,
            "objection": h_objection, "calendar": h_calendar, "survey": h_survey}

# ------------------------------------------------------------------ API
def _staff(u):
    """sweep t981u: a follow-up system holds leads' names, emails and phone numbers and can deliver them to an outside address. In a member
    workspace the member is the owner; in a team workspace students never reach it and only the owner sets where leads are sent."""
    if u.get("role") == "student": raise HTTPException(403, "Follow-up systems are for the workspace owner and their team.")
    return u
def _owner_only(u):
    if u.get("role") != "owner": raise HTTPException(403, "Only the workspace owner can change where leads are sent.")
    return u

@router.get("/api/growth/followup")
def api_list(u=Depends(R("mbang"))):
    _staff(u)
    _init(); return {"systems": [get(r["id"]) for r in db.q("SELECT id FROM followup_systems ORDER BY created DESC LIMIT 20")]}

@router.get("/api/growth/followup/{sid}")
def api_get(sid: str, u=Depends(R("mbang"))):
    _staff(u)
    s = get(sid)
    if not s: raise HTTPException(404, "No such follow-up system")
    return s

@router.get("/api/growth/followup/{sid}/export.csv")
def api_csv(sid: str, u=Depends(R("mbang"))):
    _staff(u)
    if not get(sid): raise HTTPException(404, "No such follow-up system")
    return Response(export_csv(sid), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="followup-{sid}.csv"'})

@router.post("/api/growth/followup/{sid}/webhook")
def api_webhook(sid: str, p: dict = Body(...), u=Depends(R("mbang"))):
    _owner_only(u)
    if not get(sid): raise HTTPException(404, "No such follow-up system")
    try: return set_webhook(sid, str(p.get("url") or "")[:500], u.get("username") or "owner")
    except ValueError as e: raise HTTPException(400, str(e))

@router.post("/api/growth/followup/{sid}/enroll")
def api_enroll(sid: str, p: dict = Body(...), u=Depends(R("mbang"))):
    _staff(u)
    s = get(sid)
    if not s: raise HTTPException(404, "No such follow-up system")
    r = enroll({"name": p.get("name"), "email": p.get("email"), "phone": p.get("phone"), "source": "manual", "demo": bool(p.get("demo"))}, u, s)
    if not r: raise HTTPException(400, "Needs an email or phone, and they mustn't already be in this sequence")
    return {**r, "note": "Queued for your approval. Nothing was sent."}
