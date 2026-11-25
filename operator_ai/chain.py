"""The connected lead chain, per tenant:

  Meta lead-ads webhook ─▶ verify signature ─▶ durable inbox (idempotent on leadgen_id)
     ─▶ fetch lead from Meta (live gates) ─▶ qualify (rule scorer + cited passages from the tenant's own KB scope)
     ─▶ follow-up drafts via the outreach loop (approval queue)          ─▶ reply recorded
     ─▶ booking DM with REAL free slots from the tenant's calendar (approval queue)
     ─▶ calendar invite proposal (approval queue, owner-only tap) ─▶ on approval: event + invite on the tenant's calendar
     ─▶ show-up ladder drafts (approval queue) ─▶ every step in chain_events + audit ─▶ report()

Everything here runs inside one bound tenant (tenancy.use): tables live in that tenant's database, secrets in its vault,
the KB is its scope, the calendar is its calendar. Nothing reaches a person without a queue approval: the webhook and the
processor only read from Meta and write drafts; the only external write (a calendar invite) happens in execute_booking,
which is reached solely from an approved 'calendar-invite' queue item."""
from __future__ import annotations
import datetime as dt, json, random, re, sqlite3, time
from pathlib import Path
from . import db, tenancy, settings
from .live import meta, gcal, net

MAX_BODY = 256 * 1024
MAX_ATTEMPTS = 8
SCHEMA = """
CREATE TABLE IF NOT EXISTS chain_inbox(id INTEGER PRIMARY KEY, source TEXT, dedupe_key TEXT UNIQUE, payload TEXT, status TEXT,
  attempts INTEGER DEFAULT 0, next_at REAL, last_error TEXT, created REAL, updated REAL);
CREATE TABLE IF NOT EXISTS chain_leads(id INTEGER PRIMARY KEY, leadgen_id TEXT UNIQUE, source TEXT, page_id TEXT, form_id TEXT, ad_id TEXT,
  adset_id TEXT, campaign_id TEXT, name TEXT, email TEXT, phone TEXT, business TEXT, answers TEXT, score INTEGER, tier TEXT,
  qualification TEXT, loop_id INTEGER, stage TEXT, created REAL, updated REAL);
CREATE TABLE IF NOT EXISTS chain_events(id INTEGER PRIMARY KEY, lead_id INTEGER, step TEXT, status TEXT, detail TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS chain_bookings(id INTEGER PRIMARY KEY, lead_id INTEGER, queue_id INTEGER, event_id TEXT UNIQUE, start TEXT, end TEXT,
  tz TEXT, attendee TEXT, mode TEXT, status TEXT, html_link TEXT, error TEXT, created REAL, updated REAL);
"""
STAGES = ("received", "qualified", "followup_queued", "replied", "booking_offered", "invite_proposed", "recorded_local", "booked", "ladder_queued", "showed", "no_show", "closed", "lost")
# recorded_local: the approved invite was written ONLY to the in-app local calendar (no calendar provider connected). Nobody was invited and no
# provider confirmed it, so it is NOT booked: no booked stage, no show-up ladder ("you're booked"), no outcome marking, no Schedule pixel.

class SignatureError(Exception): pass

def init():
    c = db.conn(); c.executescript(SCHEMA); c.commit(); c.close()
    from . import exec_hub as _hub
    _hub.add_columns("chain_bookings", ("conn_gen INTEGER", "conn_account TEXT"))   # Package 41x46: the calendar grant the invite was proposed on

def _cal_stamp():
    from . import exec_hub as _hub
    return _hub.conn_stamp("google_calendar")

def _ev(lead_id, step, status, detail=""):
    db.x("INSERT INTO chain_events(lead_id,step,status,detail,ts) VALUES(?,?,?,?,?)",
         (lead_id, step, status, detail if isinstance(detail, str) else json.dumps(detail)[:2000], time.time()))
def _stage(lead_id, stage):
    db.x("UPDATE chain_leads SET stage=?, updated=? WHERE id=?", (stage, time.time(), lead_id))
def _tid(): return tenancy.require()["id"]

def _journey(lead_id, to, evidence=None, by="chain"):
    """Mirror the lead's real position into the shared journey state machine (journey.py). Never breaks the chain on a refusal."""
    try:
        from . import journey
        return journey.try_transition(f"chain:{lead_id}", to, evidence or {}, actor=by)
    except Exception as e:
        return {"ok": False, "why": f"{type(e).__name__}"}

# ------------------------------------------------------------------ 1. webhook
def webhook_secrets():
    """(app_secret, verify_token). The real app secret once Meta is connected; until then a per-tenant random practice
    secret, so signature checking is never switched off."""
    from . import connections
    m = connections.get("meta_ads")
    return (m.get("app_secret") or m.get("practice_app_secret"), m.get("verify_token") or m.get("practice_verify_token"))   # v4 N-9

def verify_subscription(mode, token, challenge):
    return meta.verify_subscription(mode, token, challenge, webhook_secrets()[1])

def ingest_webhook(raw: bytes, signature: str):
    """Verify, then store each leadgen change once. Returns counts. Raises SignatureError (answer 403) on a bad signature.
    Fast by design (Meta wants a 200 quickly): fetching and qualifying happen in process_pending."""
    init()
    if len(raw) > MAX_BODY: raise SignatureError("payload too large")
    secret, _ = webhook_secrets()
    if not meta.verify_signature(raw, signature or "", secret or ""):
        db.audit("meta-webhook", "webhook_signature_rejected", f"tenant:{_tid()}", f"{len(raw)} bytes")
        raise SignatureError("bad signature")
    try: payload = json.loads(raw)
    except ValueError: raise SignatureError("signed but not JSON")
    acc = dup = 0
    for ch in meta.parse_leadgen(payload):
        try:
            db.x("INSERT INTO chain_inbox(source,dedupe_key,payload,status,attempts,next_at,created,updated) VALUES(?,?,?,?,0,?,?,?)",
                 ("meta_leadgen", f"meta:leadgen:{ch['leadgen_id']}", json.dumps(ch), "pending", time.time(), time.time(), time.time()))
            acc += 1
        except sqlite3.IntegrityError:
            dup += 1
    db.audit("meta-webhook", "webhook_received", f"tenant:{_tid()}", f"accepted={acc} duplicates={dup}")
    return {"accepted": acc, "duplicates": dup}

# ------------------------------------------------------------------ 2. durable processing with retries
def _claim(iid):
    with db._lock, db.conn() as c:
        return c.execute("UPDATE chain_inbox SET status='processing', updated=? WHERE id=? AND status IN ('pending','retry','held')",
                         (time.time(), iid)).rowcount == 1

def backoff(attempts):
    return min(3600.0, 30.0 * (2 ** max(0, attempts - 1))) * (0.8 + 0.4 * random.random())

def process_pending(limit=20, now=None):
    """Process due inbox rows. Retryable failures (network, 429/5xx, Meta throttling) back off exponentially up to
    MAX_ATTEMPTS, then the row goes 'dead' (visible in the report, audited). Closed Meta gates park the row as 'held':
    it is retried when the owner switches Meta on, never dropped."""
    init(); now = now or time.time(); done = []
    rows = db.q("SELECT * FROM chain_inbox WHERE status IN ('pending','retry','held') AND COALESCE(next_at,0)<=? ORDER BY id LIMIT ?", (now, limit))
    for r in rows:
        if not _claim(r["id"]): continue
        try:
            lead_id = _process(json.loads(r["payload"]))
            db.x("UPDATE chain_inbox SET status='done', last_error=NULL, updated=? WHERE id=?", (time.time(), r["id"])); done.append(lead_id)
        except meta.MetaDisabled as e:
            db.x("UPDATE chain_inbox SET status='held', next_at=?, last_error=?, updated=? WHERE id=?", (now + 900, str(e)[:300], time.time(), r["id"]))
        except net.LiveError as e:
            a = r["attempts"] + 1
            if e.retryable and a < MAX_ATTEMPTS:
                db.x("UPDATE chain_inbox SET status='retry', attempts=?, next_at=?, last_error=?, updated=? WHERE id=?",
                     (a, now + backoff(a), str(e)[:300], time.time(), r["id"]))
            else:
                db.x("UPDATE chain_inbox SET status='dead', attempts=?, last_error=?, updated=? WHERE id=?", (a, str(e)[:300], time.time(), r["id"]))
                db.audit("chain", "lead_ingest_dead", f"inbox:{r['id']}", str(e)[:300])
        except Exception as e:                                             # bug or bad data: park it, keep the worker alive
            db.x("UPDATE chain_inbox SET status='dead', attempts=attempts+1, last_error=?, updated=? WHERE id=?", (f"{type(e).__name__}: {e}"[:300], time.time(), r["id"]))
            db.audit("chain", "lead_ingest_dead", f"inbox:{r['id']}", f"{type(e).__name__}")
    return done

_ANS = [("revenue", r"revenue|turnover|per month|monthly"), ("capital", r"capital|invest|budget"), ("timeline", r"timeline|when|start"),
        ("decision", r"decision|decide|partner"), ("bottleneck", r"bottleneck|challenge|problem|struggl|biggest"),
        ("business", r"business|company|brand|programme|program")]
def map_answers(fields):
    """Meta form fields -> the scorer's answer keys. Custom question names vary per form, so match on wording.
    Values are kept AS TYPED: the shared normaliser (agents.sales.normalise_answers) parses money ('1.5k' = 1500, '£2k-5k' keeps both
    ends), reads negation ('not ready' is not 'ready') and treats a blank or non-answer as unknown. `asked` records which core
    questions the form actually asked, so 'asked but left blank' is reported as that and never scored as an answer."""
    a = {"name": fields.get("full_name") or " ".join(x for x in (fields.get("first_name"), fields.get("last_name")) if x) or "",
         "email": fields.get("email") or "", "phone": fields.get("phone_number") or ""}
    for k, v in fields.items():
        if k in ("full_name", "first_name", "last_name", "email", "phone_number"): continue
        for key, rx in _ANS:
            if key not in a and re.search(rx, k.replace("_", " "), re.I): a[key] = "" if v is None else str(v); break
    a["asked"] = [k for k in ("revenue", "capital", "timeline", "decision") if k in a]
    return a

def _process(ch):
    """One lead: fetch (Meta, gated) -> store -> qualify -> follow-up drafts. Idempotent on leadgen_id."""
    ex = db.q("SELECT id FROM chain_leads WHERE leadgen_id=?", (ch["leadgen_id"],), one=True)
    if ex: return ex["id"]
    client = meta.client_for_tenant()                                       # raises MetaDisabled while the switch is off
    lead = client.lead(ch["leadgen_id"])
    f = meta.lead_fields(lead.get("field_data")); a = map_answers(f)
    lid = db.x("INSERT OR IGNORE INTO chain_leads(leadgen_id,source,page_id,form_id,ad_id,adset_id,campaign_id,name,email,phone,business,answers,stage,created,updated) "
               "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
               (ch["leadgen_id"], "meta_lead_ads", ch.get("page_id"), lead.get("form_id") or ch.get("form_id"), lead.get("ad_id") or ch.get("ad_id"),
                lead.get("adset_id"), lead.get("campaign_id"), a.get("name"), a.get("email"), a.get("phone"), a.get("business") or "",
                json.dumps({k: v for k, v in a.items() if k not in ("email", "phone")}), "received", time.time(), time.time()))
    lid = lid or db.q("SELECT id FROM chain_leads WHERE leadgen_id=?", (ch["leadgen_id"],), one=True)["id"]
    _ev(lid, "lead_received", "ok", {"leadgen_id": ch["leadgen_id"], "form_id": lead.get("form_id"), "ad_id": lead.get("ad_id")})
    _journey(lid, "application_received", {"leadgen_id": ch["leadgen_id"]})
    q = qualify(lid)
    if q["route"]["route"] in ("closer", "setter"): start_followup(lid)
    else: _ev(lid, "followup", "skipped", "nurture: no outreach drafted (" + "; ".join(q["route"]["reasons"]) + ")")
    return lid

# ------------------------------------------------------------------ 3. qualification with citations from the tenant's KB scope
_OWN_IDX: dict = {}
def _own_index(tid):
    from . import index
    idx = index._tenant_index(tid)
    return idx if idx.N else None

def kb_search(query, k=3):
    """Search ONLY the bound tenant's KB scope. course -> the course-derived index (owner tenant only, re-checked here);
    own -> the tenant's kb/ folder; empty -> nothing."""
    t = tenancy.require()
    if t["kb_scope"] == "course":
        if t["kind"] != "owner": raise tenancy.LicenceError("course KB is owner-only")
        from . import index
        idx = index.get_index()
    elif t["kb_scope"] == "own": idx = _own_index(t["id"])
    else: idx = None
    if not idx or not idx.N: return []
    return [{"doc_id": r["chunk"].doc_id, "title": r["chunk"].title, "lines": f"L{r['chunk'].line_start}-L{r['chunk'].line_end}",
             "method": getattr(r["chunk"], "method_label", ""), "snippet": r["chunk"].text[:240], "score": r["score"]}
            for r in idx.search(query, k=k)]

def qualify(lead_id):
    from .agents import sales
    L = db.q("SELECT * FROM chain_leads WHERE id=?", (lead_id,), one=True); a = json.loads(L["answers"] or "{}")
    s = sales.score_lead(a, asked=a.get("asked"))
    query = " ".join(x for x in (a.get("bottleneck"), "qualify lead sales call", s["fields"]["timeline"]["value"] if s["fields"]["timeline"]["status"] == "answered" else "", "objection") if x)
    cites = kb_search(query, k=3)
    qual = {"score": s["score"], "tier": s["tier"], "breakdown": s["breakdown"], "citations": cites,
            "unknown": s["unknown"], "contradictions": s["contradictions"], "fields": s["fields"], "route": s["route"], "booked": False,
            "kb_scope": tenancy.require()["kb_scope"], "method": "rule scorer + cited KB passages (no LLM call; tenant AI budget not spent)",
            "note": None if cites else "no KB passages for this tenant's scope (client tenants start empty until they add their own material)"}
    db.x("UPDATE chain_leads SET score=?, tier=?, qualification=?, stage='qualified', updated=? WHERE id=?",
         (s["score"], s["tier"], json.dumps(qual), time.time(), lead_id))
    _ev(lead_id, "qualified", s["tier"], {"score": s["score"], "citations": [c["doc_id"] + " " + c["lines"] for c in cites]})
    _journey(lead_id, "application_received", {"source": "qualify"})   # no-op when already received / further along
    _journey(lead_id, "qualified" if s["route"]["route"] in ("closer", "setter") else "not_qualified", {"score": s["score"], "tier": s["tier"]})
    return qual

# ------------------------------------------------------------------ 4. follow-up (outreach loop, approval-gated)
def start_followup(lead_id, by="chain"):
    from . import outreach_loop
    L = db.q("SELECT * FROM chain_leads WHERE id=?", (lead_id,), one=True)
    if L["loop_id"]: return outreach_loop.get(L["loop_id"])
    a = json.loads(L["answers"] or "{}")
    loop = outreach_loop.start({"prospect_id": f"lead-{lead_id}", "brand": (L["business"] or L["name"] or "your programme")[:80],
                                "observation": a.get("bottleneck") or "", "channel": "ads"}, by=by, queue_followups=True)
    db.x("UPDATE chain_leads SET loop_id=?, stage='followup_queued', updated=? WHERE id=?", (loop["id"], time.time(), lead_id))
    _ev(lead_id, "followup", "queued", {"loop_id": loop["id"], "queue_ids": [s["queue_id"] for s in loop["steps"]]})
    return loop

# ------------------------------------------------------------------ 5. reply -> booking DM with real free slots
def record_reply(lead_id, text, by="setter"):
    """Inbound reply. Recorded by a person (or a future inbound channel). Offers real free slots from the tenant calendar."""
    from . import outreach_loop, channels
    L = db.q("SELECT * FROM chain_leads WHERE id=?", (lead_id,), one=True)
    if not L or not L["loop_id"]: raise ValueError("lead has no outreach loop")
    channels.init()
    db.x("INSERT INTO channel_messages(channel,direction,chat_id,chat_type,external_user,username,text,status,run_id,queue_id,thread_id,created) "
         "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", (outreach_loop.CHANNEL, "in", f"lead-{lead_id}", "private", f"lead-{lead_id}", None,
                                             str(text)[:2000], "received", None, None, L["loop_id"], time.time()))
    from . import lead_search   # NEW-07: "stop" / "not interested" is an opt-out: suppressed, no booking offer
    if lead_search.is_opt_out(text):
        for who in (L["email"], L["phone"]):
            if who: lead_search.on_reply(who, text, by=f"chain reply ({by})")
        _stage(lead_id, "opted_out"); _ev(lead_id, "reply", "opt_out", {"by": by})
        return {"opted_out": True, "loop": None, "slots": [], "calendar": None}
    _stage(lead_id, "replied"); _ev(lead_id, "reply", "recorded", {"by": by})
    cal = gcal.for_tenant(); slots = gcal.offer_slots(cal, n=2)
    loop = outreach_loop.queue_booking(L["loop_id"], by=by, slots=[s["label"] for s in slots])
    _stage(lead_id, "booking_offered"); _ev(lead_id, "booking_offer", "queued", {"slots": slots, "calendar": cal.mode})
    _journey(lead_id, "availability_offered", {"slots": [s["start"] for s in slots], "calendar": cal.mode}, by=by)
    return {"loop": loop, "slots": slots, "calendar": cal.mode}

# ------------------------------------------------------------------ 6. calendar invite: propose (queue) -> approve -> execute
def propose_booking(lead_id, start_iso, attendee, minutes=None, by="setter"):
    L = db.q("SELECT * FROM chain_leads WHERE id=?", (lead_id,), one=True)
    if not L: raise KeyError("lead not found")
    email = gcal.check_attendee(attendee)
    start = gcal._parse(start_iso)
    if start.tzinfo is None: start = start.replace(tzinfo=gcal.ZoneInfo(settings.get("calendar_timezone", "Europe/London")))
    end = start + dt.timedelta(minutes=int(minutes or settings.get("calendar_slot_minutes", 30) or 30))
    cal = gcal.for_tenant()
    if not gcal.is_free(cal, start, end): raise gcal.SlotTaken("that slot is no longer free")
    tz = settings.get("calendar_timezone", "Europe/London")
    init(); st = _cal_stamp() if cal.mode == "google" else {}
    bid = db.x("INSERT INTO chain_bookings(lead_id,start,end,tz,attendee,mode,status,created,updated,conn_gen,conn_account) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
               (lead_id, gcal._iso(start), gcal._iso(end), tz, email, cal.mode, "proposed", time.time(), time.time(), st.get("gen"), st.get("account")))
    eid = gcal.event_id(_tid(), f"booking-{bid}")
    db.x("UPDATE chain_bookings SET event_id=? WHERE id=?", (eid, bid))
    brand = settings.get("brand") or "our team"
    label = start.astimezone(gcal.ZoneInfo(tz)).strftime("%a %d %b %H:%M")
    body = (f"15-minute call with {brand} on {label} ({tz}). We'll look at where your funnel leaks and the one fix that matters most. "
            f"Reply if the time no longer works and we'll move it.")
    qid = db.enqueue(None, "booking", "calendar-invite", f"calendar ({cal.mode})", email, f"Call with {brand}", body,
                     meta={"chain_lead": lead_id, "booking_id": bid, "event_id": eid, "start": gcal._iso(start), "end": gcal._iso(end),
                           "calendar": cal.mode, "prospect_facing": True, "opener": False, "prior_contact": "replied to follow-up",
                           "approval": "owner tap required: approving sends a real calendar invite when the calendar is live"},
                     demo=False)
    db.x("UPDATE chain_bookings SET queue_id=? WHERE id=?", (qid, bid))
    _stage(lead_id, "invite_proposed"); _ev(lead_id, "invite", "proposed", {"queue_id": qid, "booking_id": bid, "calendar": cal.mode})
    _journey(lead_id, "appointment_requested", {"booking_id": bid, "calendar": cal.mode}, by=by)
    return {"booking_id": bid, "queue_id": qid, "event_id": eid, "calendar": cal.mode}

def on_queue_decision(item, decision, by="owner"):
    """db.decide hook for kind 'calendar-invite'. Approval is the only path to execute_booking."""
    m = json.loads(item.get("meta") or "{}") if isinstance(item.get("meta"), str) else (item.get("meta") or {})
    bid = m.get("booking_id")
    if not bid: return None
    if decision == "approved": return execute_booking(bid, by=by, queue_id=item["id"])
    db.x("UPDATE chain_bookings SET status='rejected', updated=? WHERE id=?", (time.time(), bid))
    b = db.q("SELECT lead_id FROM chain_bookings WHERE id=?", (bid,), one=True)
    _ev(b["lead_id"], "invite", "rejected", {"booking_id": bid, "by": by}); return None

def execute_booking(booking_id, by="owner", queue_id=None):
    from . import outreach_loop
    b = db.q("SELECT * FROM chain_bookings WHERE id=?", (booking_id,), one=True)
    if not b: raise KeyError("booking not found")
    item = db.q("SELECT * FROM queue WHERE id=?", (b["queue_id"],), one=True)
    if not item or item["status"] != "approved" or (queue_id and queue_id != b["queue_id"]):
        raise PermissionError("a calendar invite runs only from its own approved queue item")
    if b["status"] in ("created", "recorded_local"): return dict(b)            # idempotent: approval retried / double tap
    try: email = gcal.check_attendee(b["attendee"])                            # re-check at send time (blocklist may have changed)
    except gcal.BlockedAttendee as e:
        db.x("UPDATE chain_bookings SET status='failed', error=?, updated=? WHERE id=?", (str(e)[:300], time.time(), booking_id))
        _ev(b["lead_id"], "invite", "blocked", str(e)[:300]); db.audit(by, "calendar_invite_blocked", f"booking:{booking_id}", "attendee blocked at send time")
        return db.q("SELECT * FROM chain_bookings WHERE id=?", (booking_id,), one=True)
    cal = gcal.for_tenant()
    if cal.mode != b["mode"]:
        db.x("UPDATE chain_bookings SET status='failed', error=?, updated=? WHERE id=?", (f"calendar changed from {b['mode']} to {cal.mode} since proposal: re-propose", time.time(), booking_id))
        _ev(b["lead_id"], "invite", "failed", "calendar mode changed; re-propose"); return db.q("SELECT * FROM chain_bookings WHERE id=?", (booking_id,), one=True)
    if cal.mode == "google":   # re-check the calendar grant the owner approved: revoked / expired / reconnected / another account -> held, never sent
        from . import exec_hub as _hub
        stamp = {"gen": b.get("conn_gen"), "account": b.get("conn_account")} if (b.get("conn_gen") is not None or b.get("conn_account")) else None
        why = _hub.conn_block("google_calendar", stamp, "live")
        if why:
            db.x("UPDATE chain_bookings SET status='failed', error=?, updated=? WHERE id=?", (f"Not sent: {why}; re-propose on the current calendar"[:300], time.time(), booking_id))
            _ev(b["lead_id"], "invite", "blocked", why); db.audit(by, "calendar_invite_blocked", f"booking:{booking_id}", why[:200])
            return db.q("SELECT * FROM chain_bookings WHERE id=?", (booking_id,), one=True)
    brand = settings.get("brand") or "our team"
    try:
        res = cal.create_event(b["event_id"], f"Call with {brand}", item["body"], gcal._parse(b["start"]), gcal._parse(b["end"]), b["tz"], email,
                               send_updates="all" if cal.mode == "google" else "none")
    except net.LiveError as e:
        db.x("UPDATE chain_bookings SET status='failed', error=?, updated=? WHERE id=?", (str(e)[:300], time.time(), booking_id))
        _ev(b["lead_id"], "invite", "failed", str(e)[:300]); db.audit(by, "calendar_invite_failed", f"booking:{booking_id}", str(e)[:300])
        return db.q("SELECT * FROM chain_bookings WHERE id=?", (booking_id,), one=True)
    if not res.get("id") or str(res.get("id")) != str(b["event_id"]) or res.get("status") == "cancelled":
        # Packages 12/13: 'booked' needs the calendar's own authenticated answer naming THIS event. No id / a different id / a cancelled
        # event is held as unknown (still a request): no booked stage, no show-up ladder, no outcome marking.
        db.x("UPDATE chain_bookings SET status='unknown', error=?, updated=? WHERE id=?", ("the calendar did not confirm this event; check it before anything else", time.time(), booking_id))
        _ev(b["lead_id"], "invite", "unknown", {"mode": cal.mode}); db.audit(by, "calendar_invite_unconfirmed", f"booking:{booking_id}", f"{cal.mode} calendar returned no matching event")
        return db.q("SELECT * FROM chain_bookings WHERE id=?", (booking_id,), one=True)
    if cal.mode != "google":
        # Package 12: the in-app local calendar is not a calendar provider. The time is held there (so nothing double-books it), but nobody was
        # invited and no provider confirmed anything: the row is 'recorded_local', the lead is NOT booked, no show-up ladder ("you're booked"),
        # no CRM booked stage, no outcome marking. Connecting a calendar and re-proposing (or an authenticated provider signal) confirms it.
        hold = None
        try:
            from . import booking_state as BS
            hold = BS.record_local(email, b["start"], int((gcal._parse(b["end"]) - gcal._parse(b["start"])).total_seconds() // 60) or 30, b["tz"] or "Europe/London",
                                   f"Call with {brand}", local_event_id=res.get("id"), action_id=f"chain_booking:{booking_id}", by=by)["id"]
        except Exception as e:                                                  # an overlapping hold already exists: the chain row still says the truth
            hold = f"not held: {type(e).__name__}"
        db.x("UPDATE chain_bookings SET status='recorded_local', html_link=NULL, error=?, updated=? WHERE id=?",
             ("recorded on the in-app calendar only: no calendar provider connected, nobody invited, not confirmed", time.time(), booking_id))
        db.audit(by, "calendar_event_recorded_local", f"booking:{booking_id}", f"local calendar only; event {res['id']}; not a confirmed booking")
        _stage(b["lead_id"], "recorded_local"); _ev(b["lead_id"], "invite", "recorded_local", {"mode": cal.mode, "invite_sent": False, "hold": hold})
        _journey(b["lead_id"], "recorded_local", {"local_record": str(res["id"]), "hold": hold}, by=by)
        return db.q("SELECT * FROM chain_bookings WHERE id=?", (booking_id,), one=True)
    db.x("UPDATE chain_bookings SET status='created', html_link=?, error=NULL, updated=? WHERE id=?", (res.get("html_link"), time.time(), booking_id))
    db.audit(by, "calendar_invite_sent" if res.get("invite_sent") else "calendar_event_created", f"booking:{booking_id}",
             f"{cal.mode} calendar; event {res['id']}; duplicate={res['duplicate']}")
    _stage(b["lead_id"], "booked"); _ev(b["lead_id"], "invite", "created", {"mode": cal.mode, "invite_sent": res.get("invite_sent"), "duplicate": res["duplicate"]})
    _journey(b["lead_id"], "booking_confirmed", {"signal": "api_readback", "verified": True, "event_id": str(res["id"]), "provider": "google_calendar"}, by=by)
    L = db.q("SELECT loop_id FROM chain_leads WHERE id=?", (b["lead_id"],), one=True)
    if L and L["loop_id"]:
        outreach_loop.queue_ladder(L["loop_id"], by=by)
        _stage(b["lead_id"], "ladder_queued"); _ev(b["lead_id"], "show_up_ladder", "queued", {"loop_id": L["loop_id"]})
    return db.q("SELECT * FROM chain_bookings WHERE id=?", (booking_id,), one=True)

def is_booked(lead_id):
    """A lead counts as booked ONLY when a confirmed booking record exists (chain_bookings.status='created': the event was written to
    the tenant's calendar from an approved queue item). A proposed invite, a pending or approved queue item, a draft 'booking' in the
    approval queue or a stage label on its own is a request, not a booking."""
    return bool(db.q("SELECT 1 FROM chain_bookings WHERE lead_id=? AND status='created' LIMIT 1", (lead_id,), one=True))

def booking_state(lead_id):
    rows = db.q("SELECT status, COUNT(*) n FROM chain_bookings WHERE lead_id=? GROUP BY status", (lead_id,))
    by = {r["status"]: r["n"] for r in rows}
    out = {"booked": by.get("created", 0) > 0, "bookings": by, "pending_requests": by.get("proposed", 0)}
    if by.get("recorded_local"): out["recorded_local"] = by["recorded_local"]   # held on the in-app calendar only: never booked
    return out

def mark_outcome(lead_id, outcome, by="closer"):
    if outcome not in ("showed", "no_show", "closed", "lost"): raise ValueError("outcome: showed | no_show | closed | lost")
    if outcome in ("showed", "no_show") and not is_booked(lead_id):
        raise ValueError(f"{outcome} needs a confirmed booking: this lead has only a request or draft, nothing on the calendar")
    _stage(lead_id, outcome); _ev(lead_id, "outcome", outcome, {"by": by}); db.audit(by, "chain_outcome", f"lead:{lead_id}", outcome)
    if outcome in ("showed", "no_show"): _journey(lead_id, "attended" if outcome == "showed" else "no_show", {"source": "host_marked_after_call", "by": by}, by=by)

# ------------------------------------------------------------------ 7. reporting
def report():
    init()
    def counts(sql, args=()): return {r["k"]: r["n"] for r in db.q(sql, args)}
    leads = db.q("SELECT id,leadgen_id,name,tier,score,stage,loop_id,created FROM chain_leads ORDER BY id DESC LIMIT 100")
    qrows = db.q("SELECT q.kind k, q.status s, COUNT(*) n FROM queue q GROUP BY q.kind, q.status")
    queue = {}
    for r in qrows: queue.setdefault(r["k"], {})[r["s"]] = r["n"]
    funnel_steps = ("lead_received", "qualified", "followup", "reply", "booking_offer", "invite", "show_up_ladder", "outcome")
    t = tenancy.current() or {}
    return {"tenant": t.get("id"), "kb_scope": t.get("kb_scope"),
            "inbox": counts("SELECT status k, COUNT(*) n FROM chain_inbox GROUP BY status"),
            "leads_by_stage": counts("SELECT stage k, COUNT(*) n FROM chain_leads GROUP BY stage"),
            "leads_by_tier": counts("SELECT COALESCE(tier,'unscored') k, COUNT(*) n FROM chain_leads GROUP BY tier"),
            "steps": {s: counts("SELECT status k, COUNT(*) n FROM chain_events WHERE step=? GROUP BY status", (s,)) for s in funnel_steps},
            "bookings": counts("SELECT status k, COUNT(*) n FROM chain_bookings GROUP BY status"),
            "booked_leads": db.q("SELECT COUNT(DISTINCT lead_id) n FROM chain_bookings WHERE status='created'", one=True)["n"],   # confirmed only; drafts/requests never count
            "recorded_local_leads": db.q("SELECT COUNT(DISTINCT lead_id) n FROM chain_bookings WHERE status='recorded_local'", one=True)["n"],   # local calendar only: not booked
            "queue": queue,
            "external_sends": db.q("SELECT COUNT(*) n FROM audit WHERE action='calendar_invite_sent'", one=True)["n"],
            "leads": [{**{k: v for k, v in l.items() if k not in ("name",)}, "name": (l["name"] or "")[:1] + "…" if l["name"] else ""} for l in leads],
            "live": {"meta": meta.gates(), "calendar": gcal.gates()}}
