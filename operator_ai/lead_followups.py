"""'Follow up with my leads who haven't replied in N days' as a real scheduled job (agentic-v1, 1 Nov; Package 14, 7 Nov).
A daily schedule (kind 'lead_followups', stored with the member's other schedules) runs sweep(): every open lead in this workspace whose
last contact is N+ days old and that has no follow-up already waiting gets the next follow-up DRAFTED into the approval queue.
Nothing is sent: queue items are 'pending' until the owner approves them (db.enqueue runs the guardrail too).

Package 14 (S12, course/transcripts/1ipku3qx11.txt): a follow-up is value-led or it is not drafted. Every draft adds ONE real asset
the member actually has (a deliverable the system built for them, a named asset or link from their profile); when there is none left
to offer the draft is HELD with a reason instead of an empty "just checking this landed" chaser. A pending follow-up of ANY age blocks
a new one. The lifecycle (open | replied | booked | opted_out | cleaner) lives in lead_followup_state in the workspace DB, so it
survives scheduler restarts, and opted-out / cancelled / never-contact leads are suppressed in every path (sweep, reactivation,
cleaner). A queue row left 'approved' with no delivery record is an unknown prior send: nothing is replayed, it is held and reported."""
import json, re, time
from . import db

LEADFU = re.compile(r"\bfollow[- ]?ups?\s+(?:up\s+)?(?:with\s+|on\s+)?(?:my\s+|the\s+|all\s+|any\s+)?(?:\w+\s+)?leads?\b[^.?!\n]{0,40}?\b(?:who|that|which)?\s*(?:haven'?t|have not|hasn'?t|didn'?t|did not|don'?t|aren'?t)\s+(?:replied|responded|answered|got back|come back)"
                    r"(?:[^.?!\n]{0,20}?\b(?:in|for|after|within)\s+(?P<n>\d{1,2}|one|two|three|four|five|seven|a)\s+(?P<u>days?|weeks?))?", re.I)
WORDS = {"one": 1, "a": 1, "two": 2, "three": 3, "four": 4, "five": 5, "seven": 7}
CLOSED = ("replied", "booked", "time arranged", "won", "lost", "closed", "unsubscribed", "do_not_contact", "member", "suggested")   # JI-04: suggested = not approved
# lead.status values that mean "never contact again" in every path (sweep, reactivation, cleaner)
OPTED = ("unsubscribed", "do_not_contact", "opted_out", "opt_out", "opted-out", "cancelled", "canceled", "stop", "never_contact")
STATUSES = ("open", "replied", "booked", "opted_out", "cleaner")
STATE = """CREATE TABLE IF NOT EXISTS lead_followup_state(lead_id INTEGER PRIMARY KEY, status TEXT NOT NULL, owner TEXT, since REAL,
           last_sent_key TEXT, updated REAL, note TEXT)"""
TRANSFERS = """CREATE TABLE IF NOT EXISTS lead_owner_transfers(id INTEGER PRIMARY KEY, lead_id INTEGER, from_owner TEXT, to_cleaner TEXT,
               transferred_at REAL, reason TEXT, commission TEXT, by TEXT)"""
# deliverables that are the member's own operating material, never something to offer a lead
INTERNAL_SKILLS = {"report", "kpis", "client_plan", "hiring", "optimise", "fulfilment", "retention", "sales_call", "media_buying", "onboarding", "outreach"}

def days(text):
    m = LEADFU.search(text or "")
    if not m: return None
    if not m.group("n"):
        from . import followup_cadence as _fc; return _fc.days()[0]   # G22: the first step of the shared cadence (default 3)
    n = int(m.group("n")) if m.group("n").isdigit() else WORDS[m.group("n").lower()]
    return max(1, min(60, n * (7 if m.group("u").lower().startswith("week") else 1)))

def parsed(text, base=None):
    n = days(text)
    if n is None: return None
    p = {"freq": "daily", "dow": 0, "dom": 1, "hour": 9, "minute": 0, **({k: base[k] for k in ("hour", "minute") if base and k in base} if base and base.get("freq") == "daily" else {}),
         "kind": "lead_followups", "days": n, "title": f"Lead follow-ups: no reply in {n} day{'s' if n != 1 else ''}",
         "prompt": f"Draft follow-ups for leads who haven't replied in {n} days (into the approval queue; nothing is sent)", "outside_asked": False}
    return p

def _meta(m):
    try: d = json.loads(m or "{}") if isinstance(m, str) else m
    except Exception: return {}
    return dict(d) if isinstance(d, dict) else {}   # c87 AJ-7: hosted-form leads store answers as a list; never let one lead abort the sweep

def _meta_lead(m):
    try: return int(_meta(m).get("lead_id") or 0)
    except Exception: return 0

# ------------------------------------------------------------------ lifecycle (persisted in the workspace DB)
def _init():
    db.x(STATE); db.x(TRANSFERS)

def state(lead_id):
    _init(); return db.q("SELECT * FROM lead_followup_state WHERE lead_id=?", (int(lead_id),), one=True)

def set_state(lead_id, status, owner=None, last_sent_key=None, note=None, now=None, by="lead_followups"):
    """Persist one lead's lifecycle status (and owner / last asset offered). `since` moves only when the status changes."""
    if status not in STATUSES: raise ValueError(f"unknown lifecycle status {status!r}")
    _init(); now = now or time.time(); cur = state(lead_id)
    if cur:
        since = cur["since"] if cur["status"] == status else now
        db.x("UPDATE lead_followup_state SET status=?, owner=?, since=?, last_sent_key=?, updated=?, note=? WHERE lead_id=?",
             (status, owner if owner is not None else cur["owner"], since, last_sent_key if last_sent_key is not None else cur["last_sent_key"], now,
              note if note is not None else cur["note"], int(lead_id)))
    else:
        db.x("INSERT INTO lead_followup_state(lead_id,status,owner,since,last_sent_key,updated,note) VALUES(?,?,?,?,?,?,?)",
             (int(lead_id), status, owner, now, last_sent_key, now, note))
    if not cur or cur["status"] != status: db.audit(by, "lead_lifecycle", f"lead:{lead_id}", status)
    return state(lead_id)

def lifecycle(lead):
    """Effective lifecycle for a lead row. A terminal change written on the lead itself (an inbound reply, a booking, an opt-out) wins
    and is persisted; otherwise the persisted state; otherwise 'open'."""
    s = (lead.get("status") or "").lower(); row = state(lead["id"])
    cur = row["status"] if row else None
    if s in OPTED:
        if cur != "opted_out": set_state(lead["id"], "opted_out", note=f"lead status {s}")
        return "opted_out"
    if cur == "opted_out": return "opted_out"
    if s in ("booked", "time arranged", "won", "member", "client"):
        if cur != "booked": set_state(lead["id"], "booked", note=f"lead status {s}")
        return "booked"
    if s == "replied" and cur not in ("booked",):
        if cur != "replied": set_state(lead["id"], "replied", note="lead status replied")
        return "replied"
    return cur or "open"

def suppressed(lead):
    """Reason this lead must not receive anything from ANY path (sweep, reactivation, cleaner), or None."""
    s = (lead.get("status") or "").lower()
    if s in OPTED: return "opted_out"
    from .action_safety import never_contact as _nc
    if _nc(lead.get("email")): return "never_contact"   # agentichard H7
    try:
        from .areas.email_send import suppressed as _sup
        if (lead.get("email") or "").strip().lower() in {str(x).strip().lower() for x in _sup()}: return "unsubscribed"
    except Exception: pass
    if lifecycle(lead) == "opted_out": return "opted_out"
    from . import optout as _oo
    if _oo.lead_opted_out(lead): return "opted_out"   # P6 item 2: their own message said STOP / unsubscribe / don't contact
    return None

# ------------------------------------------------------------------ the member's real assets
_URL = re.compile(r"https?://[^\s<>\"']+")

def _summary(md):
    for line in (md or "").splitlines():
        t = re.sub(r"[#*_`>|]+", " ", line).strip(); t = re.sub(r"\s+", " ", t)
        if len(t) < 25 or "$" in t or "%" in t or t.lower().startswith(("trigger", "stops when", "step ")): continue
        return t[:140].rstrip(" ,;:") + ("" if t[:140].endswith((".", "!", "?")) else ".")
    return ""

def assets(owner=None, lead=None):
    """What the member REALLY has to offer a lead, in a stable order: deliverables the system built for them (shareable skills only,
    with real content), then named assets and links from their profile. Nothing here is invented; an empty list means hold."""
    out = []
    if db.q("SELECT name FROM sqlite_master WHERE name='deliverables'"):
        rows = db.q("SELECT id,owner,skill,title,markdown FROM deliverables WHERE " + ("owner=? " if owner else "1=1 ") + "ORDER BY id DESC LIMIT 40", (owner,) if owner else ())
        for r in rows:
            title = re.sub(r"\s+", " ", r["title"] or "").strip()
            if not title or (r["skill"] or "") in INTERNAL_SKILLS or len((r["markdown"] or "").strip()) < 80: continue
            out.append({"key": f"deliverable:{r['id']}", "kind": "deliverable", "id": r["id"], "skill": r["skill"], "title": title[:90], "summary": _summary(r["markdown"])})
    if owner:
        try:
            from . import member_context as _mc
            prof = _mc.profile(owner)   # P9 #13
        except Exception: prof = {}
        for item in re.split(r"(?:,(?!\d{3}(?!\d))|[;\n])+", str(prof.get("assets") or "")):
            item = re.sub(r"\s+", " ", item).strip(" .")
            if len(item) >= 4 and not _URL.search(item): out.append({"key": "profile_asset:" + re.sub(r"\W+", "_", item.lower())[:60], "kind": "profile_asset", "title": item[:90], "summary": ""})
        for u in _URL.findall(str(prof.get("links") or "")):
            if not re.search(r"(?:lead.?magnet|guide|checklist|training|webinar|video|watch|free|download|resource|blog|case)", u, re.I): continue   # only resources, not socials/booking
            out.append({"key": f"link:{u}", "kind": "link", "title": u, "summary": ""})
    return out

def _words(*xs):
    return {w for x in xs for w in re.findall(r"[a-z][a-z0-9]{3,}", str(x or "").lower())} - {"with", "that", "this", "from", "your", "have", "what", "about", "demo"}

def pick(cands, used, lead=None):
    """The next asset for this lead: not one already offered to them, most relevant to what they told us first, newest first after that."""
    used = {u for u in (used or set()) if u}
    a = _meta(lead.get("answers")) if lead else {}
    want = _words(a.get("bottleneck"), a.get("niche"), a.get("offer"), (lead or {}).get("message"))
    best = None
    for i, c in enumerate(cands):
        if c["key"] in used: continue
        score = (len(want & _words(c["title"], c.get("summary"), c.get("skill"))), -i)
        if best is None or score > best[0]: best = (score, c)
    return best[1] if best else None

# ------------------------------------------------------------------ one grounded draft
def _is_fu(r):
    k = (r.get("kind") or "").lower()
    return ("follow" in k or "reactivation" in k) and (r.get("agent") in (None, "sales", "cleaner") or "lead_id" in (r.get("meta") or ""))

def delivered(r):
    """The lead was really contacted: meta.delivery records a send the provider accepted (sent=True), or an older path marked the row
    sent/done. Held, waiting, scheduled, practice, expired or unknown outcomes (meta.delivery_held, or an older 'ok' record whose text
    says so) are not contact."""
    m = _meta(r.get("meta")); d = m.get("delivery") or {}
    if r.get("status") in ("sent", "done"): return True
    if "sent" in d: return bool(d.get("sent"))
    txt = str(d.get("text") or "").lstrip().lower()
    if txt.startswith(("practice", "waiting", "scheduled", "not sent", "cancelled", "unknown", "executed on the mock", "mock")): return False
    return bool(d.get("ok"))

def _rows_for(lead_id):
    return [r for r in db.q("SELECT id, agent, kind, status, created, decided, meta FROM queue WHERE meta LIKE ?", (f'%"lead_id": {int(lead_id)}%',)) if _meta_lead(r["meta"]) == int(lead_id)]

def last_contact(lead, rows):
    """When something last really went OUT to this lead; 0 = never contacted. Audit 596beae5 item 5: the day the lead was added is not
    contact (a lead added minutes ago was reported as 'recent contact' and never followed up)."""
    ts = [0]
    for r in rows:
        if r["status"] in ("sent", "done") or (r["status"] == "approved" and delivered(r)):
            ts.append((_meta(r["meta"]).get("delivery") or {}).get("at") or r.get("decided") or r.get("created") or 0)
    return max(ts)

def body_for(lead, asset, owner_first=""):
    """Line 1 (house target line, fixed range only for qualified leads), ONE real asset offered as a statement, one small ask. Nothing
    claimed as attached; the member sends the asset after approval."""
    from .agents import sales
    from .member_lead import first_name as _first
    first = _first(lead.get("name"))   # P1-5: never "Hi Lead," / "Hi Test,"
    a = _meta(lead.get("answers"))
    try: l1 = sales.target_line(sales.target(a, lead.get("tier") or "warm"))
    except Exception: l1 = f"Hi {first}, picking this back up."
    topic = re.sub(r"\s+", " ", str(a.get("bottleneck") or "")).strip(" .").lower()
    since = f"Since you mentioned {topic}, " if topic and len(topic) < 60 else ""
    if asset["kind"] == "deliverable":
        mid = f"{since}I put together {asset['title']}." + (f" {asset['summary']}" if asset.get("summary") else "")
        ask = "Reply 'send it' and it's yours."
    elif asset["kind"] == "link":
        mid = f"{since}this covers the first step: {asset['title']}"; ask = "Reply if you want me to walk you through it."
    else:
        mid = f"{since}I have {asset['title']} that covers exactly this."; ask = "Reply 'yes' and I'll send it over."
    mid = mid[0].upper() + mid[1:]
    return sales.polish("\n".join([l1, mid, ask]))

def draft(lead, n_days=3, now=None, owner=None, kind="follow-up", by="lead_followups", recent_cut=None, extra_meta=None, asset_owner=None):
    """One value-led follow-up draft for one lead, or a hold. Order of checks: suppression (opted-out / never-contact / unsubscribed),
    lifecycle (only open or cleaner-owned leads), a waiting follow-up of ANY age, an unknown prior send (approved, no delivery record),
    contact detail, recency, a real asset not yet offered. `owner` is who works the lead (the cleaner for reactivation); the assets
    offered are always the member's own (`asset_owner`, default `owner`). Returns {'queue_id', 'asset'} or {'held': reason, ...}. Nothing is sent."""
    now = now or time.time(); lid = lead["id"]
    why = suppressed(lead)
    if why: return {"held": why, "suppressed": True}
    lc = lifecycle(lead)
    if lc not in ("open", "cleaner"): return {"held": f"lifecycle:{lc}"}
    rows = _rows_for(lid)
    if any(r["status"] in db.OPEN and _is_fu(r) for r in rows): return {"held": "followup_waiting"}
    unknown = [r["id"] for r in rows if r["status"] == "approved" and _is_fu(r) and not delivered(r)]
    if unknown:   # approved but no delivery record: nobody knows whether it went. Never replay; hold and tell the owner.
        set_state(lid, lc, note=f"unknown prior send: queue {unknown}", by=by)
        db.audit(by, "followup_held_unknown_send", f"lead:{lid}", json.dumps({"queue_ids": unknown}))
        return {"held": "unknown_prior_send", "queue_ids": unknown}
    if not (lead.get("email") or lead.get("name")): return {"held": "no_contact_detail"}
    if recent_cut is not None:
        _last = last_contact(lead, rows)
        if _last > recent_cut: return {"held": "recent_contact"}
        # audit 596beae5 item 5: a lead added inside the window with nothing sent yet has not been contacted at all. It is not "recent
        # contact"; it needs a first message, not a chaser (older never-contacted leads are still followed up, as before)
        if not _last and (lead.get("created") or 0) > recent_cut: return {"held": "never_contacted"}
    from . import followup_cadence as _fc   # G22: the shared cadence; the sweep stops after its last step (no endless chasers)
    cad = _fc.days(); step = sum(1 for r in rows if _is_fu(r) and r["status"] not in ("rejected", "blocked_guardrail"))
    if kind == "follow-up" and step >= len(cad): return {"held": "cadence_done"}
    st = state(lid) or {}
    used = {_meta(r["meta"]).get("asset_key") for r in rows if _is_fu(r)} | {st.get("last_sent_key")}
    asset = pick(assets(owner if asset_owner is None else (asset_owner or None), lead), used, lead)   # '' = every asset in this workspace
    if not asset:
        set_state(lid, lc, note="held: no real asset left to add (build or add one to your profile)", by=by)
        return {"held": "no_asset"}
    from .action_safety import once as _once   # agentichard: two overlapping sweeps (restart, 2 workers) draft one follow-up, not two
    if not _once(f"followup:{lid}:{n_days}:{int(now // 86400)}:{kind}", "lead_followups"): return {"held": "followup_waiting"}
    body = body_for(lead, asset)
    meta = {"lead_id": lid, "day": cad[min(step, len(cad) - 1)], "cadence_step": step + 1, "no_reply_days": n_days, "scheduled": True, "prior_contact": "lead application", "asset_key": asset["key"], "asset_title": asset["title"],
            "asset_kind": asset["kind"], "owner": owner, "lifecycle": lc, **(extra_meta or {})}
    qid = db.enqueue(None, "sales", f"{kind} (no reply {n_days}d)", "email", lead.get("email") or lead.get("name"), "Following up", body, meta, bool(lead.get("demo")))
    if not qid: return {"held": "not_queued_empty", "note": db.NOT_QUEUED}   # c87 E-15: nothing marked as sent
    set_state(lid, lc, owner=owner if lc == "cleaner" else None, last_sent_key=asset["key"], note="", by=by)
    return {"queue_id": qid, "asset": asset}

def _owner():
    try:
        r = db.q("SELECT username FROM users WHERE role='owner' ORDER BY id LIMIT 1", one=True)
        return r["username"] if r else None
    except Exception: return None

def sweep(n_days=None, now=None, owner=None):
    """Draft one value-led follow-up per stale open lead. Returns {'checked', 'drafted', 'queue_ids', 'skipped', 'held'}; 'held' lists
    every lead not drafted with its reason (so the owner sees what was held and why). Cleaner-owned leads belong to the cleaner's
    reactivation path, not the daily sweep."""
    if n_days is None:
        from . import followup_cadence as _fc; n_days = _fc.days()[0]   # G22
    try:   # S5: with a CRM connected the candidates are ITS contacts and open opportunities, not the in-app leads table
        from . import crm, crm_followups
        _p = crm.provider()
    except Exception: _p = None
    if _p is not None: return crm_followups.sweep(_p, n_days=n_days, now=now, owner=owner or _owner())
    now = now or time.time(); cut = now - n_days * 86400
    if not db.q("SELECT name FROM sqlite_master WHERE name='leads'"): return {"checked": 0, "drafted": 0, "queue_ids": [], "skipped": {}, "held": []}
    _init(); owner = owner or _owner()
    leads = db.q("SELECT * FROM leads WHERE COALESCE(status,'') NOT IN (%s)" % ",".join("?" * len(CLOSED)), CLOSED)
    out, held, skipped = [], [], {"recent_contact": 0, "followup_waiting": 0, "no_contact_detail": 0}
    for l in leads:
        if (state(l["id"]) or {}).get("status") == "cleaner":
            skipped["cleaner_owned"] = skipped.get("cleaner_owned", 0) + 1; continue
        r = draft(l, n_days, now, owner, recent_cut=cut)
        if "queue_id" in r: out.append(r["queue_id"]); continue
        skipped[r["held"]] = skipped.get(r["held"], 0) + 1
        if r["held"] not in ("recent_contact", "never_contacted"): held.append({"lead_id": l["id"], "reason": r["held"], **({"queue_ids": r["queue_ids"]} if r.get("queue_ids") else {})})
    db.audit("lead_followups", "sweep", f"days:{n_days}", f"checked={len(leads)} drafted={len(out)} held={json.dumps(skipped)}")
    return {"checked": len(leads), "drafted": len(out), "queue_ids": out, "skipped": skipped, "held": held}


def open_leads():
    """JI-04: the leads the follow-up sweep may work (never a closed or suggested one). S5: the connected CRM's contacts when there is one."""
    try:
        from . import crm, crm_followups
        _p = crm.provider()
        if _p is not None: return [{"id": r["contact"]["id"], "name": _p.display(r["contact"]), "email": r["contact"].get("email"), "source": _p.label}
                                   for r in crm_followups.candidates(_p) if not r["closed"]]
    except Exception: pass
    if not db.q("SELECT name FROM sqlite_master WHERE name='leads'"): return []
    return db.q("SELECT * FROM leads WHERE COALESCE(status,'') NOT IN (%s)" % ",".join("?" * len(CLOSED)), CLOSED)
