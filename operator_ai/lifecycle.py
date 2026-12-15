"""Package 15 (S13, sops/email_matrix.txt:103-172, 196-211, 268-278): segmented email / SMS / WhatsApp lifecycle.

What this module is: the planner + scheduler that turns CRM signals about ONE recipient into a member-specific sequence of
approved steps, and then releases each step as a DRAFT in the approval queue when it is due. Nothing here sends anything:
every released step is a queue row (db.enqueue) or, for the email executor, a scheduled ex_email_seq step that the owner
already approved. Provider delivery stays in areas/email_send.py and channels_ext.deliver.

Segmentation (the 15 slices in the SOP) is bound to signals the CRM actually holds for the person: lead source and
sales-funnel origin, pipeline stage, behaviour events (opened / clicked / replied / booked / purchased / cart abandoned /
attended), demographics the member collected on a form, cadence and topic preferences, membership level, device. A
dimension with no signal is reported as unknown, never guessed. Two members with different offers / assets, or two contacts
in different segments, get different content AND cadence; a generic "quick note / following up / last note" sequence does not
pass member_specific().

Consent and suppression: opt-out, bounce, complaint, revoked consent, never-contact (action_safety) and the email executor's
suppression list block every channel, including transactional. Marketing steps also respect the recipient's frequency cap,
channel and topic preferences and their afternoon send window in THEIR timezone (SOP: 3 pm in the person's timezone; worst is
9 pm - 11 am). Transactional steps (receipts, booking confirmations) bypass caps and the marketing window, never suppression.

The "keep it simple and remind them" origin email is planned only for members whose sales team speaks to the lead; ecommerce
and lead-magnet-only members get the credibility-assets opener instead (SOP: not needed where no verbal sales happen).

Durability: each (sequence, recipient, step) is one lc_steps row claimed atomically (queued -> releasing, one worker wins) before
anything is created, so two overlapping ticks or a crash never produce two drafts. State is re-checked at claim time: cancelled /
revoked sequence, purchased (for pre-purchase sequences), opted out, bounced, complained, suppressed.

SMS / WhatsApp: a step on a channel whose transport is stored-only (no provider wired, owner switch off) is held as
'unavailable' with the reasons, and A2P registration + jurisdiction clearance are requirements fields the owner must record; a
consent checkbox on a form is consent, not legal clearance.

Rights / fees / qualifier sentences survive the spam-word style filter: flagged words are softened in place, sentences are never
dropped, and meaning_guard.preserve restores anything an outer filter removed.
"""
from . import plurals as _pl
import json, os, re, threading, time
from datetime import datetime, timedelta
from . import db, settings

try: from zoneinfo import ZoneInfo
except Exception: ZoneInfo = None   # pragma: no cover

CHANNELS = ("email", "sms", "whatsapp")
DIMENSIONS = ("demographic", "geographic", "behaviour", "engagement", "purchases", "funnel_stage", "loyalty", "abandoned_cart",
              "cadence", "lead_magnet", "survey", "membership", "seasonal", "events", "device")
TRANSACTIONAL = ("receipt", "booking_confirmation", "order_update", "password_reset", "appointment_reminder")
# SOP: afternoon (noon - 6 pm, peak 3 pm) in the recipient's timezone; after 9 pm until 11 am is the worst window.
WINDOW = (12, 18); QUIET = (21, 11)
FREQ_DAYS = {"daily": 1, "every_few_days": 3, "weekly": 7, "fortnightly": 14, "monthly": 30, "minimal": 30}
STOP_EVENTS = {"nurture": ("purchased", "cancelled", "refunded"), "pre_call": ("cancelled", "no_show_closed", "purchased"),
               "post_purchase": ("refunded", "cancelled"), "abandoned_cart": ("purchased", "cancelled"), "reactivation": ("purchased", "replied", "cancelled")}
STUCK_AFTER = 15 * 60
GENERIC = re.compile(r"\b(?:quick note|just following up|following up|last note|checking in|touching base|circling back|just wanted to)\b", re.I)
# the executor's spam-word rule, softened in place here (never a dropped sentence)
SOFTEN = [(re.compile(r"\bguaranteed\b", re.I), "assured"), (re.compile(r"\bguarantees?\b", re.I), "promises"),
          (re.compile(r"\brisk[- ]free\b", re.I), "low-commitment"), (re.compile(r"\bact now\b", re.I), "when you are ready"),
          (re.compile(r"\bget rich\b", re.I), "build income"), (re.compile(r"\b100% free\b", re.I), "free"),
          (re.compile(r"\bonly (\d+) (spots|places) left\b", re.I), r"\1 \2 available")]
_PHONE_CC = {"44": "GB", "1": "US", "353": "IE", "61": "AU", "49": "DE", "33": "FR", "34": "ES", "31": "NL"}

# ---------------------------------------------------------------- storage
def _init():
    db.x("""CREATE TABLE IF NOT EXISTS lc_sequences(id INTEGER PRIMARY KEY AUTOINCREMENT, member TEXT, recipient TEXT, kind TEXT, segment TEXT,
            stop_on TEXT, status TEXT, created REAL, approved_by TEXT, cancelled_at REAL, cancel_why TEXT)""")
    db.x("""CREATE TABLE IF NOT EXISTS lc_steps(id INTEGER PRIMARY KEY AUTOINCREMENT, seq_id INTEGER, member TEXT, recipient TEXT, channel TEXT, step INTEGER,
            due REAL, due_note TEXT, kind TEXT, topic TEXT, subject TEXT, body TEXT, status TEXT, claimed_by TEXT, claimed_at REAL, released_at REAL,
            queue_id INTEGER, error TEXT, created REAL)""")
    db.x("CREATE TABLE IF NOT EXISTS lc_events(id INTEGER PRIMARY KEY AUTOINCREMENT, recipient TEXT, channel TEXT, type TEXT, detail TEXT, ts REAL)")
    db.x("CREATE TABLE IF NOT EXISTS lc_prefs(recipient TEXT PRIMARY KEY, frequency TEXT, channels TEXT, topics TEXT, timezone TEXT, updated REAL, source TEXT)")

def _rl(x): return str(x or "").strip().lower()
def _now(now=None): return float(now) if now is not None else time.time()

# ---------------------------------------------------------------- consent, suppression, events
SUPPRESSING = ("opted_out", "bounced", "complained", "revoked", "never_contact")

def record_event(recipient, type_, channel="email", detail="", ts=None):
    """CRM-shaped lifecycle event for one recipient: opted_out / bounced / complained / revoked / purchased / cancelled / refunded /
    booked / replied / opened / clicked / cart_abandoned / attended. Suppressing events also go onto the email executor's list so
    one-off sends skip the person too."""
    _init(); recipient = _rl(recipient); type_ = _rl(type_)
    db.x("INSERT INTO lc_events(recipient, channel, type, detail, ts) VALUES(?,?,?,?,?)", (recipient, channel, type_, str(detail or "")[:400], _now(ts)))
    if type_ in SUPPRESSING and "@" in recipient:
        try:
            from .areas import email_send as EM
            cur = EM.suppressed() | {recipient}; settings.put("ex_email_suppress", sorted(cur), "lifecycle")
        except Exception: pass
    db.audit("lifecycle", f"lc_{type_}", recipient, str(detail or "")[:200])

def events(recipient, since=None):
    _init(); r = _rl(recipient)
    return db.q("SELECT type, channel, detail, ts FROM lc_events WHERE recipient=? AND ts>=? ORDER BY ts", (r, float(since or 0)))

def consent(recipient, channel="email"):
    """-> {"ok": bool, "reasons": [...]}: why nothing (marketing OR transactional) may go to this person on this channel.
    Sources: lc_events (opt-out / bounce / complaint / revoked), the email executor's suppression list, action_safety.never_contact."""
    _init(); r = _rl(recipient); reasons = []
    for e in db.q("SELECT type, channel FROM lc_events WHERE recipient=? AND type IN (?,?,?,?,?)", (r, *SUPPRESSING)):
        if e["channel"] in (channel, "all", None, ""): reasons.append(e["type"])
    if "@" in r:
        try:
            from .areas import email_send as EM
            if r in EM.suppressed() and "opted_out" not in reasons: reasons.append("suppressed")
        except Exception: pass
    if not reasons:   # g21: erased contacts (email or phone) are suppressed on every channel by their salted hash
        try:
            from .erasure import is_erased
            if is_erased(r): reasons.append("erased")
        except Exception: pass
    if not reasons:   # the box-wide never-contact list (owner's own addresses, never-invite); the suppression list is already covered above
        try:
            from . import action_safety as _AS
            if _AS.never_contact(r): reasons.append("never_contact")
        except Exception: pass
    return {"ok": not reasons, "reasons": list(dict.fromkeys(reasons))}   # most specific first: the recorded event, then 'suppressed'


# ---------------------------------------------------------------- preferences
def update_preferences(recipient, frequency=None, channels=None, topics=None, timezone=None, source="recipient"):
    """The recipient's own preference update (preference centre, reply, form): frequency (daily / weekly / monthly / minimal),
    channels they accept, topics they want, their timezone. Only what they said changes; the rest is kept."""
    _init(); r = _rl(recipient); cur = preferences(r)
    if frequency is not None:
        if _rl(frequency) not in FREQ_DAYS: raise ValueError(f"frequency must be one of {sorted(FREQ_DAYS)}")
        cur["frequency"] = _rl(frequency)
    if channels is not None: cur["channels"] = sorted({_rl(c) for c in channels if _rl(c) in CHANNELS})
    if topics is not None: cur["topics"] = sorted({_rl(t) for t in topics if _rl(t)})
    if timezone is not None:
        if ZoneInfo:
            try: ZoneInfo(str(timezone))
            except Exception: raise ValueError(f"unknown timezone {timezone!r}")
        cur["timezone"] = str(timezone)
    db.x("INSERT OR REPLACE INTO lc_prefs(recipient, frequency, channels, topics, timezone, updated, source) VALUES(?,?,?,?,?,?,?)",
         (r, cur.get("frequency"), json.dumps(cur.get("channels")), json.dumps(cur.get("topics")), cur.get("timezone"), time.time(), source))
    db.audit("lifecycle", "lc_preferences", r, json.dumps({k: cur.get(k) for k in ("frequency", "channels", "topics", "timezone")}))
    return cur

def preferences(recipient):
    _init(); row = db.q("SELECT * FROM lc_prefs WHERE recipient=?", (_rl(recipient),), one=True)
    if not row: return {"frequency": None, "channels": None, "topics": None, "timezone": None}
    return {"frequency": row["frequency"], "channels": json.loads(row["channels"]) if row["channels"] else None,
            "topics": json.loads(row["topics"]) if row["topics"] else None, "timezone": row["timezone"]}

# ---------------------------------------------------------------- recipient-zone scheduling
def recipient_tz(recipient, contact=None):
    """The recipient's timezone from their preference row, then a collected field; None when unknown (never guessed)."""
    tz = preferences(recipient).get("timezone") or ((contact or {}).get("fields") or {}).get("timezone") or (contact or {}).get("timezone")
    if not tz or not ZoneInfo: return None
    try: ZoneInfo(str(tz)); return str(tz)
    except Exception: return None

def in_window(due, tz, window=WINDOW, quiet=QUIET, transactional=False):
    """Shift `due` (epoch) into the recipient's afternoon window in THEIR timezone. Marketing: anything outside noon-6 pm moves to
    the next window start (SOP: afternoon wins, 9 pm - 11 am loses). Transactional: only the night (quiet) is avoided, and it moves
    to 8 am local (SOP: order / support notifications do best in the morning). Unknown tz -> unchanged, flagged in the note."""
    if not tz or not ZoneInfo: return due, "timezone unknown: due time left as planned"
    z = ZoneInfo(tz); d = datetime.fromtimestamp(due, z)
    if transactional:
        if d.hour >= 22 or d.hour < 8:
            t = (d + timedelta(days=1)).replace(hour=8, minute=0, second=0, microsecond=0) if d.hour >= 22 else d.replace(hour=8, minute=0, second=0, microsecond=0)
            return t.timestamp(), f"moved out of night hours to 08:00 {tz}"
        return due, f"within hours in {tz}"
    if window[0] <= d.hour < window[1]: return due, f"within the afternoon window in {tz}"
    t = d.replace(hour=window[0], minute=0, second=0, microsecond=0)
    if d.hour >= window[1]: t = t + timedelta(days=1)
    return t.timestamp(), f"moved to {t.strftime('%H:%M')} {tz} (afternoon window)"

# ---------------------------------------------------------------- segmentation (15 SOP slices, bound to CRM signals)
def _ev_types(contact):
    out = {}
    for e in (contact.get("events") or []):
        t = _rl(e.get("type") if isinstance(e, dict) else e)
        if t: out[t] = out.get(t, 0) + 1
    return out

def segment(contact):
    """CRM signals -> {"tags": [...], "dims": {dimension: value}, "evidence": {dimension: signal used}, "unknown": [dimensions]}.
    Every value traces to a field or event the CRM holds for this person. contact keys read (all optional): source, origin
    (ad / form / page), stage, tags, events[{type, ts, ...}], fields{age, job, income, city, country, timezone, device},
    purchases[{sku, ts}], lead_magnet, membership, survey{...}, cadence, phone, email."""
    c = contact or {}; f = c.get("fields") or {}; ev = _ev_types(c); dims, why, tags = {}, {}, []
    def put(dim, val, src):
        dims[dim] = val; why[dim] = src; tags.append(f"{dim}:{val}")
    demo = {k: f[k] for k in ("age", "job", "income", "life_stage") if f.get(k)}
    if demo: put("demographic", "|".join(f"{k}={v}" for k, v in demo.items()), f"form fields {sorted(demo)}")
    geo = f.get("city") or f.get("country") or f.get("region")
    if geo: put("geographic", str(geo), "collected location field")
    beh = [t for t in ("clicked", "opened", "replied", "visited") if ev.get(t)]
    if beh: put("behaviour", "+".join(beh), f"events {beh}")
    if ev:
        opens = ev.get("opened", 0) + ev.get("clicked", 0) + ev.get("replied", 0)
        put("engagement", "avid" if opens >= 3 else ("warm" if opens else "skimmer"), f"{opens} open/click/reply events")
    pur = c.get("purchases") or ([] if not ev.get("purchased") else [{"sku": "unknown"}])
    if pur: put("purchases", ",".join(str(p.get("sku") or "item") for p in pur[:3]), f"{_pl.n(len(pur), 'purchase record')}")
    stage = _rl(c.get("stage"))
    if stage: put("funnel_stage", stage, "pipeline stage")
    elif ev.get("purchased"): put("funnel_stage", "customer", "purchased event")
    elif ev.get("booked"): put("funnel_stage", "booked", "booked event")
    elif c.get("source"): put("funnel_stage", "new_lead", "lead source present, no stage")
    if len(pur) >= 3 or "vip" in {_rl(t) for t in (c.get("tags") or [])}: put("loyalty", "vip", "3+ purchases or VIP tag")
    elif pur: put("loyalty", "repeat" if len(pur) > 1 else "first_buyer", f"{_pl.n(len(pur), 'purchase')}")
    if ev.get("cart_abandoned") and not ev.get("purchased"): put("abandoned_cart", "yes", "cart_abandoned event without purchase")
    cad = _rl(c.get("cadence") or preferences(c.get("email") or c.get("phone") or "").get("frequency"))
    if cad: put("cadence", cad, "stated cadence preference")
    if c.get("lead_magnet"): put("lead_magnet", str(c["lead_magnet"]), "lead magnet downloaded")
    if c.get("survey"): put("survey", ",".join(f"{k}={v}" for k, v in list(dict(c["survey"]).items())[:3]), "survey answers")
    if c.get("membership"): put("membership", str(c["membership"]), "membership / subscription level")
    season = f.get("season") or c.get("season")
    if season: put("seasonal", str(season), "seasonal purchase pattern field")
    if ev.get("attended") or ev.get("registered_event"): put("events", "attendee", "event attendance")
    if f.get("device") or c.get("device"): put("device", _rl(f.get("device") or c.get("device")), "device from opens")
    src = _rl(c.get("source"))
    if src: tags.append(f"source:{src}")
    unknown = [d for d in DIMENSIONS if d not in dims]
    return {"tags": tags, "dims": dims, "evidence": why, "unknown": unknown, "known": len(dims)}

def member_specific(steps, member):
    """A sequence is the member's own when its copy names the member's business or offer in every step AND is not the generic
    'quick note / following up / last note' shape. Returns (ok, reasons)."""
    m = member or {}; names = [x for x in (m.get("business"), m.get("offer"), *(m.get("assets") or [])) if x]
    if not names: return False, ["member has no business / offer / assets on record"]
    reasons = []
    for i, s in enumerate(steps or []):
        txt = f"{s.get('subject', '')} {s.get('body', '')}"
        if not any(str(n).lower() in txt.lower() for n in names): reasons.append(f"step {i + 1} names none of the member's business/offer/assets")
        if GENERIC.search(txt) and len(txt) < 400: reasons.append(f"step {i + 1} is generic filler")
    return not reasons, reasons

# ---------------------------------------------------------------- planning
def _motion(member):
    return _rl((member or {}).get("sales_motion") or "sales_team")

def origin_reminder(member, contact):
    """SOP 'keep it simple and remind them': the ad / page / form they came through + their own answers, sent as soon as the lead
    arrives. ONLY for members whose sales team then speaks to the lead; ecommerce and lead-magnet-only members get None + why."""
    mo = _motion(member); c = contact or {}; o = c.get("origin") or {}
    if mo in ("ecommerce", "no_verbal_sales", "lead_magnet", "self_serve"): return None, f"sales motion '{mo}': no verbal sales conversation, origin reminder not needed"
    if not (o.get("ad") or o.get("page") or o.get("form") or c.get("answers")): return None, "no origin data on record (ad / page / form / answers)"
    biz = member.get("business") or "our team"
    lines = [f"Hi {c.get('name') or 'there'},", "", f"You just asked {biz} about {member.get('offer') or 'working together'}. Here's where you came from so it's fresh:"]
    if o.get("ad"): lines.append(f"- the ad you responded to: {o['ad']}")
    if o.get("page"): lines.append(f"- the page you were on: {o['page']}")
    if o.get("form"): lines.append(f"- the form you filled in: {o['form']}")
    if c.get("answers"): lines.append("- your answers: " + "; ".join(f"{k}: {v}" for k, v in dict(c["answers"]).items()))
    for a in (member.get("credibility") or [])[:4]: lines.append(f"- about us: {a}")
    lines += ["", f"{biz}"]
    return {"channel": "email", "day": 0, "kind": "origin_reminder", "topic": "booking", "subject": f"your {biz} request and what happens next", "body": "\n".join(lines)}, "sales team speaks to this lead"

def plan(member, contact, kind=None, channel="email"):
    """Member + one contact's CRM signals -> {"kind", "segment", "steps": [{channel, day, kind, topic, subject, body}], "stop_on", "notes"}.
    Content and cadence follow the segment; every step names the member's own business / offer / assets; qualifier sentences the
    member recorded (rights, fees, conditions) are appended verbatim and protected."""
    m = member or {}; c = contact or {}; seg = segment(c); d = seg["dims"]; notes = []
    biz = m.get("business") or "our team"; offer = m.get("offer") or "what we do"; name = c.get("name") or "there"
    assets = list(m.get("assets") or []); cred = list(m.get("credibility") or []); quals = [q for q in (m.get("qualifiers") or []) if str(q).strip()]
    stage = d.get("funnel_stage", "new_lead")
    kind = kind or ("post_purchase" if stage == "customer" else "abandoned_cart" if d.get("abandoned_cart") else "pre_call" if stage == "booked" else
                    "reactivation" if d.get("engagement") == "skimmer" and stage not in ("new_lead",) else "nurture")
    eng = d.get("engagement"); cad = d.get("cadence")
    gap = {"avid": 2, "warm": 3, "skimmer": 5}.get(eng, 3)
    if cad in FREQ_DAYS: gap = max(gap, FREQ_DAYS[cad]); notes.append(f"cadence stretched to the recipient's '{cad}' preference")
    def step(day, topic, subject, body, k="marketing"):
        tail = ("\n\n" + "\n".join(quals)) if quals and k != "transactional" else ""
        return {"channel": channel, "day": float(day), "kind": k, "topic": topic, "subject": subject[:80], "body": body + tail}
    steps = []
    if kind == "post_purchase":
        bought = d.get("purchases", "your order")
        steps.append(step(0, "orders", f"your {biz} receipt for {bought}", f"Hi {name},\n\nThanks for buying {bought} from {biz}. This is your receipt and what happens next.\n\n{biz}", "transactional"))
        how = next((a for a in assets if re.search(r"how|setup|set up|instruction|start", str(a), re.I)), None)
        steps.append(step(gap, "getting_started", f"getting the most from {bought}", f"Hi {name},\n\n" + (f"Here's the {how} for {bought}: start there." if how else f"Here's how {biz} customers get the most from {bought}.") + f"\n\n{biz}"))
        rev = next((a for a in assets if re.search(r"review|testimonial|unboxing", str(a), re.I)), None)
        if rev: steps.append(step(gap * 2, "social_proof", f"what other {biz} customers said about {bought}", f"Hi {name},\n\nAn independent look at {bought}: {rev}.\n\n{biz}"))
        nxt = next((a for a in assets if a not in (how, rev)), None)
        if nxt: steps.append(step(gap * 4, "cross_sell", f"pairs with your {bought}", f"Hi {name},\n\nCustomers who bought {bought} from {biz} often add {nxt}. Only if it's useful.\n\n{biz}"))
    elif kind == "abandoned_cart":
        steps.append(step(0, "cart", f"you left something at {biz}", f"Hi {name},\n\nYour {biz} cart is saved. If a question stopped you, reply and we'll answer it.\n\n{biz}"))
        if cred: steps.append(step(gap, "credibility", f"before you decide on {offer}", f"Hi {name},\n\nSo you can check us properly: {cred[0]}.\n\n{biz}"))
    elif kind == "pre_call":
        o, why = origin_reminder(m, c)
        if o: steps.append({**o, "channel": channel, "day": 0.0, "body": o["body"] + (("\n\n" + "\n".join(quals)) if quals else "")}); notes.append(why)
        else: notes.append(why)
        steps.append(step(0.02, "booking", f"your {biz} call is booked", f"Hi {name},\n\nYour call with {biz} about {offer} is confirmed. Details are in the calendar invite.\n\n{biz}", "transactional"))
        if cred: steps.append(step(1, "credibility", f"who you're speaking to at {biz}", f"Hi {name},\n\nBefore the call: {'; '.join(cred[:3])}.\n\n{biz}"))
    elif kind == "reactivation":
        steps.append(step(0, "value", f"one useful thing from {biz}", f"Hi {name},\n\nYou haven't opened much from us lately, so just one thing: {assets[0] if assets else offer}. If you'd rather hear from us less, reply 'less' and we'll stretch it out.\n\n{biz}"))
    else:   # nurture: newbies get the 101, origin reminder when a sales team will call
        o, why = origin_reminder(m, c)
        if o: steps.append({**o, "channel": channel, "day": 0.0, "body": o["body"] + (("\n\n" + "\n".join(quals)) if quals else "")}); notes.append(why)
        else:
            notes.append(why)
            steps.append(step(0, "credibility", f"what {biz} actually does", f"Hi {name},\n\nYou asked about {offer}. So you can check us out properly: {'; '.join(cred[:3]) if cred else biz}.\n\n{biz}"))
        lm = d.get("lead_magnet")
        topic1 = f"the {lm} you downloaded" if lm else offer
        steps.append(step(gap, "education", f"the 101 on {offer}", f"Hi {name},\n\nSince you picked up {topic1}, here's the one thing most people miss about {offer}" + (f": {assets[0]}" if assets else "") + f".\n\n{biz}"))
        if d.get("geographic"): steps.append(step(gap * 2, "local", f"{offer} near {d['geographic']}", f"Hi {name},\n\nYou're in {d['geographic']}: here's what {biz} is doing locally with {offer}.\n\n{biz}"))
        if d.get("demographic"): steps.append(step(gap * 3, "fit", f"is {offer} right for you", f"Hi {name},\n\nYou told us {d['demographic'].replace('|', ', ')}. Here is how {offer} fits that, honestly, including when it doesn't.\n\n{biz}"))
    ok, reasons = member_specific(steps, m)
    if not ok: raise ValueError("sequence is not member-specific: " + "; ".join(reasons))
    return {"kind": kind, "segment": seg, "steps": steps, "stop_on": list(STOP_EVENTS.get(kind, ("purchased", "cancelled"))), "notes": notes, "gap_days": gap}

# ---------------------------------------------------------------- style filter that keeps meaning
def safe_filter(text, outer=None):
    """Spam-word / style clean-up that never deletes a sentence: flagged words are softened in place; `outer` (any other filter)
    runs after, and meaning_guard.preserve puts back every protected clause (rights, fees, conditions, negations, numbers) it
    dropped. Returns (text, report)."""
    orig = text or ""; out = orig
    for rx, rep in SOFTEN: out = rx.sub(rep, out)
    report = {"softened": out != orig, "restored": []}
    if outer:
        try: out2 = outer(out)
        except Exception: out2 = out
        try:
            from . import meaning_guard as MG
            out2, rep = MG.preserve(out, out2, hold=False)
            report["restored"] = rep.get("restored", [])
        except Exception:
            out2 = out if len(out2 or "") < len(out) else out2   # module missing: keep the softened text rather than a cut one
        out = out2
    return out, report

# ---------------------------------------------------------------- SMS / WhatsApp requirements and capability
def _country(contact):
    c = contact or {}; f = c.get("fields") or {}
    if f.get("country"): return str(f["country"]).upper()[:2]
    digits = re.sub(r"\D", "", str(c.get("phone") or ""))
    for n in (3, 2, 1):
        if digits[:n] in _PHONE_CC: return _PHONE_CC[digits[:n]]
    return None

def requirements(channel, contact=None):
    """What must be true before a marketing SMS / WhatsApp step may even be drafted for this person. These are owner-recorded
    fields in settings, not inferences: sms_a2p_registration = {"status": "approved", ...}; messaging_jurisdictions_cleared =
    ["GB", ...]; whatsapp_templates_approved = true. A consent checkbox on the form is consent (needed too) but is NOT legal clearance."""
    ch = _rl(channel)
    if ch == "email": return {"channel": ch, "blocked": False, "unmet": [], "fields": []}
    fields = []
    if ch == "sms":
        a2p = settings.get("sms_a2p_registration") or {}
        fields.append({"id": "a2p_registration", "met": isinstance(a2p, dict) and _rl(a2p.get("status")) == "approved",
                       "note": "10DLC / A2P brand + campaign registration approved by the carrier registry (owner records it on the SMS card)"})
    if ch == "whatsapp":
        fields.append({"id": "whatsapp_template_approval", "met": settings.get("whatsapp_templates_approved", False) is True,
                       "note": "Meta-approved message templates for business-initiated messages"})
    cc = _country(contact); cleared = [str(x).upper() for x in (settings.get("messaging_jurisdictions_cleared") or [])]
    fields.append({"id": "jurisdiction", "met": bool(cc) and cc in cleared,
                   "note": (f"recipient country {cc} must be on the cleared list (owner confirms the local rules: TCPA, PECR, DNC registries)" if cc
                            else "recipient country unknown: record it on the contact before messaging")})
    cd = (contact or {}).get("consent"); addr = _rl((contact or {}).get("phone") or (contact or {}).get("email"))
    recorded = bool(cd.get(ch)) if isinstance(cd, dict) else False
    if not recorded and addr: recorded = any(e["type"] == "consented" and e["channel"] == ch for e in events(addr))
    fields.append({"id": "consent_record", "met": recorded,
                   "note": "a recorded opt-in for this channel (checkbox, keyword or signed form); consent alone does not clear the fields above"})
    unmet = [f["id"] for f in fields if not f["met"]]
    return {"channel": ch, "blocked": bool(unmet), "unmet": unmet, "fields": fields}

def capability(channel):
    """Honest transport state for a channel: email asks the executor; sms / whatsapp ask channels_ext (stored-only until a provider is wired)."""
    ch = _rl(channel)
    if ch == "email":
        try:
            from . import exec_hub as hub
            m = hub.mode("email_send"); return {"channel": ch, "available": m in ("live", "practice"), "transport": m, "reasons": [] if m in ("live", "practice") else ["email provider not set up"]}
        except Exception as e: return {"channel": ch, "available": False, "transport": "unavailable", "reasons": [f"email executor unavailable ({type(e).__name__})"]}
    try:
        from . import channels_ext as CX
        return CX.capability(ch)
    except Exception as e: return {"channel": ch, "available": False, "transport": "unavailable", "reasons": [f"channels unavailable ({type(e).__name__})"]}

# ---------------------------------------------------------------- enrol + durable per-step claims
def enroll(member, contact, planned, approved_by, now=None, member_id=None):
    """Store an approved plan as one lc_sequences row + one lc_steps row per step, each due time moved into the recipient's window.
    Nothing is created in the approval queue until tick() releases a due step."""
    _init(); now = _now(now); c = contact or {}
    recipient = _rl(c.get("email") if planned["steps"] and planned["steps"][0]["channel"] == "email" else (c.get("phone") or c.get("email")))
    if not recipient: raise ValueError("contact has no address for this channel")
    tz = recipient_tz(recipient, c)
    sid = db.x("INSERT INTO lc_sequences(member, recipient, kind, segment, stop_on, status, created, approved_by) VALUES(?,?,?,?,?,?,?,?)",
               (member_id or (member or {}).get("id") or (member or {}).get("business") or "member", recipient, planned["kind"], json.dumps(planned["segment"]["tags"]),
                json.dumps(planned.get("stop_on") or []), "active", now, str(approved_by)))
    out = []; cd = c.get("consent") if isinstance(c.get("consent"), dict) else {}
    for ch in {s["channel"] for s in planned["steps"]} & {"sms", "whatsapp"}:   # the opt-in the CRM holds for this channel, kept as an event so tick() can see it
        if cd.get(ch) and _rl(c.get("phone") or c.get("email")): record_event(_rl(c.get("phone") or c.get("email")), "consented", channel=ch, detail=f"opt-in recorded on the contact: {cd.get(ch)}", ts=now)
    for i, s in enumerate(planned["steps"]):
        rec = _rl(c.get("phone") or c.get("email")) if s["channel"] in ("sms", "whatsapp") else recipient
        due, note = in_window(now + float(s.get("day", 0)) * 86400, tz, transactional=s.get("kind") == "transactional")
        rid = db.x("INSERT INTO lc_steps(seq_id, member, recipient, channel, step, due, due_note, kind, topic, subject, body, status, created) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (sid, member_id or (member or {}).get("id") or (member or {}).get("business") or "member", rec, s["channel"], i, due, note, s.get("kind", "marketing"),
                    s.get("topic"), s.get("subject"), s.get("body"), "queued", now))
        out.append({"id": rid, "step": i, "due": due, "due_note": note, "channel": s["channel"], "kind": s.get("kind", "marketing")})
    db.audit(str(approved_by), "lc_enrolled", f"lc_seq:{sid}", f"{_pl.n(len(out), 'step')} for {recipient} ({planned['kind']})")
    return {"seq_id": sid, "recipient": recipient, "timezone": tz, "steps": out}

def cancel(seq_id, why="cancelled", by="owner"):
    """Owner cancelled / approval revoked: every unreleased step stops. Returns how many."""
    _init(); now = time.time()
    db.x("UPDATE lc_sequences SET status='cancelled', cancelled_at=?, cancel_why=? WHERE id=?", (now, why, seq_id))
    n = db.xn("UPDATE lc_steps SET status='cancelled', error=? WHERE seq_id=? AND status='queued'", (why, seq_id))
    db.audit(by, "lc_cancelled", f"lc_seq:{seq_id}", f"{_pl.n(n, 'step')}: {why}"); return n

def _frequency_block(row, now):
    """Marketing cap from the recipient's stated frequency: one marketing step per FREQ_DAYS window counting released steps."""
    p = preferences(row["recipient"]); f = p.get("frequency")
    if not f or f not in FREQ_DAYS: return None
    since = now - FREQ_DAYS[f] * 86400
    n = db.q("SELECT COUNT(*) n FROM lc_steps WHERE recipient=? AND kind!='transactional' AND status IN ('drafted','sent') AND released_at>=?", (row["recipient"], since), one=True)["n"]
    return f"frequency cap: '{f}' preference, {_pl.n(n, 'marketing message')} already in the last {_pl.n(FREQ_DAYS[f], 'day')}" if n >= 1 else None

def step_block(row, now=None):
    """Why a claimed step must NOT be released right now, re-checked at claim time (never trusted from enrol time):
    cancelled / revoked sequence, a stop event (purchased for pre-purchase kinds), consent / suppression (also for transactional),
    then for marketing only: channel preference, topic preference, frequency cap. Then channel availability and SMS / WhatsApp requirements."""
    now = _now(now); seq = db.q("SELECT * FROM lc_sequences WHERE id=?", (row["seq_id"],), one=True) or {}
    if seq.get("status") != "active": return "cancelled" if seq.get("status") == "cancelled" else f"sequence {seq.get('status') or 'missing'}"
    stop = set(json.loads(seq.get("stop_on") or "[]"))
    hit = [e["type"] for e in events(row["recipient"], seq.get("created")) if e["type"] in stop]
    if hit: return hit[0]
    cs = consent(row["recipient"], row["channel"])
    if not cs["ok"]: return cs["reasons"][0]
    trans = row.get("kind") == "transactional"
    if not trans:
        p = preferences(row["recipient"])
        if p.get("channels") is not None and row["channel"] not in p["channels"]: return f"recipient accepts {', '.join(p['channels']) or 'no channel'} only"
        if p.get("topics") is not None and row.get("topic") and row["topic"] not in p["topics"]: return f"topic '{row['topic']}' not in the recipient's chosen topics"
        fb = _frequency_block(row, now)
        if fb: return fb
    return None

def tick(now=None, limit=200):
    """Release due steps as DRAFTS. Each row is CLAIMED atomically (queued -> releasing, one worker wins) before any check or
    insert, so two overlapping ticks / workers never draft the same step twice. Statuses: drafted (queue row created), skipped
    (state says no), unavailable (channel transport stored-only), blocked (A2P / jurisdiction unmet), cancelled."""
    _init(); now = _now(now); me = f"{os.getpid()}:{threading.get_ident()}"; out = {"drafted": 0, "skipped": 0, "unavailable": 0, "blocked": 0}
    for r in db.q("SELECT * FROM lc_steps WHERE status='queued' AND due<=? ORDER BY due, id LIMIT ?", (now, limit)):
        if db.xn("UPDATE lc_steps SET status='releasing', claimed_by=?, claimed_at=? WHERE id=? AND status='queued'", (me, now, r["id"])) != 1: continue
        why = step_block(r, now)
        if why:
            st = "cancelled" if why == "cancelled" else "skipped"
            db.x("UPDATE lc_steps SET status=?, error=? WHERE id=? AND status='releasing'", (st, why, r["id"])); out["skipped"] += 1; continue
        if r["channel"] != "email":
            req = requirements(r["channel"], {"phone": r["recipient"]} if "@" not in r["recipient"] else {"email": r["recipient"]})
            unmet = [u for u in req["unmet"] if not (r.get("kind") == "transactional" and u == "consent_record")]   # a receipt needs no marketing opt-in; A2P + jurisdiction still apply
            if unmet:
                db.x("UPDATE lc_steps SET status='blocked', error=? WHERE id=? AND status='releasing'", ("requirements unmet: " + ", ".join(unmet), r["id"])); out["blocked"] += 1; continue
        cap = capability(r["channel"])
        if not cap["available"]:
            db.x("UPDATE lc_steps SET status='unavailable', error=? WHERE id=? AND status='releasing'", ("; ".join(cap["reasons"])[:300], r["id"])); out["unavailable"] += 1; continue
        body, rep = safe_filter(r["body"])
        kind = f"lifecycle {r['kind']} step {r['step'] + 1}"
        qid = db.enqueue(f"lc-{r['seq_id']}", "lifecycle", kind, r["channel"], r["recipient"], r.get("subject") or "", body,
                         meta={"lc_seq": r["seq_id"], "lc_step": r["id"], "topic": r.get("topic"), "transactional": r.get("kind") == "transactional", "softened": rep["softened"]})
        db.x("UPDATE lc_steps SET status='drafted', queue_id=?, released_at=? WHERE id=? AND status='releasing'", (qid, now, r["id"])); out["drafted"] += 1
    st = stuck(now)
    if st: db.audit("lifecycle", "lc_stuck", "lifecycle", f"{_pl.n(len(st), 'step')} claimed but never finished; not re-released: ids {[s['id'] for s in st][:20]}")
    if out["drafted"]: db.audit("lifecycle", "lc_drafted", "lifecycle", f"{_pl.n(out['drafted'], 'step draft')} in the approval queue")
    return out

def stuck(now=None):
    """Steps claimed as 'releasing' whose worker never finished (crash mid-release). Reported, never re-released on a timer."""
    _init(); now = _now(now)
    return db.q("SELECT id, seq_id, recipient, step, claimed_by, claimed_at FROM lc_steps WHERE status='releasing' AND claimed_at<? ORDER BY claimed_at", (now - STUCK_AFTER,))

def steps(seq_id):
    _init(); return db.q("SELECT id, step, channel, recipient, due, due_note, kind, topic, subject, status, queue_id, error FROM lc_steps WHERE seq_id=? ORDER BY step", (seq_id,))

# ---------------------------------------------------------------- hooks into the email executor (additive)
def email_step_check(row):
    """areas/email_send.STEP_CHECKS hook: an approved ex_email_seq step is re-checked for lifecycle state (purchased / cancelled /
    revoked / bounced / complained) and the recipient's channel preference before it goes out."""
    r = _rl(row.get("recipient")); cs = consent(r, "email")
    if not cs["ok"]: return cs["reasons"][0]
    recent = {e["type"] for e in events(r, float(row.get("due") or 0) - 90 * 86400)}
    for t in ("purchased", "cancelled", "refunded"):
        if t in recent: return t
    p = preferences(r)
    if p.get("channels") is not None and "email" not in p["channels"]: return "recipient prefers " + (", ".join(p["channels"]) or "no channel")
    return None

def email_due(recipient, due, step=None):
    """areas/email_send.DUE_HOOKS hook: a queued sequence step's due time moves into the recipient's afternoon window when their
    timezone is known; otherwise unchanged."""
    tz = recipient_tz(recipient)
    return in_window(float(due), tz)[0] if tz else float(due)

def install():
    try:
        from .areas import email_send as EM
        if email_step_check not in EM.STEP_CHECKS: EM.STEP_CHECKS.append(email_step_check)
        if email_due not in EM.DUE_HOOKS: EM.DUE_HOOKS.append(email_due)
        return True
    except Exception: return False
