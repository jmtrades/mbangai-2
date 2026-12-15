"""Package 52: lead magnets, audience-triggered value and verified fulfilment.

Teaching basis (paraphrased, internal provenance only): course/transcripts/1il5gan3u8.txt:85-118 (a call to action about twice a
week on content - "DM / comment the word" - with value, value, value in between; not a CTA every day; give people something in
exchange for their attention, ideally a SMALLER free training that leads to the LONGER webinar); 1il5gan3u8.txt:831-848 (B-roll
lead magnets 3-5 times a week; 5-7 value emails a week with ONE call to action to book a call; the emails carry consumable
resources); 1il5gan3u8.txt:990-998 (the booking CTA goes in once a week, not in every email).

What this module does:
* ladder(member): the member's own value ladder, smaller resource -> free training -> longer webinar, built only from assets
  the member really has; a missing rung is shown as a gap to create, never invented.
* register_asset / check_asset: availability tracking. A magnet whose file or link has not been confirmed to exist is BLOCKED:
  there is no dead download. This module does no network I/O; a URL is confirmed only by a caller-supplied check (readback).
* capture(...): lawful opt-in and comment-keyword capture. Opt-in needs an affirmative, not pre-ticked, consent record. A
  keyword comment binds EXACTLY to the commenter (not to anyone they mention) and only requests that one resource. Platform
  event ids dedupe repeats; withdrawn consent / suppression stops capture and cancels pending fulfilment.
* delivery_path / approve_path / fulfil: fulfilment binds to a CONNECTED (live transport) AND owner-APPROVED path. Without an
  email integration the honest state is "Not delivered automatically; saved to leads." - never a phantom email-tool connection.
  Practice/simulated transport never counts as delivery. fulfil() only creates an approval-queue DRAFT; nothing is sent here.
* record_delivery(...): delivery and readback are recorded separately from capture; "delivered" needs a provider reference
  AND a readback, otherwise it stays "unconfirmed".
* cadence_check(plan) / weekly_plan(member): weekly CTA guidance and 5-7 VALUE emails are never turned into 5-7 daily SALES CTAs.
  The cadence is a planning ceiling, not recipient consent and not a budget activation.
"""
from . import plurals as _pl
import hashlib, json, os, re, time
from urllib.parse import urlparse
from . import db

try:
    from . import lifecycle as _LC
except Exception:   # pragma: no cover
    _LC = None
try:
    from . import action_safety as _AS
except Exception:   # pragma: no cover
    _AS = None
try:
    from . import meaning_guard as _MG
except Exception:   # pragma: no cover
    _MG = None

NOT_DELIVERED = "Not delivered automatically; saved to leads."


def _rl(x): return str(x or "").strip().lower()
def _now(now=None): return float(now) if now is not None else time.time()


def _init():
    db.x("""CREATE TABLE IF NOT EXISTS lm_assets(id INTEGER PRIMARY KEY AUTOINCREMENT, member TEXT, magnet TEXT, title TEXT, kind TEXT, tier TEXT,
            location TEXT, keyword TEXT, status TEXT, checked_at REAL, detail TEXT, UNIQUE(member, magnet))""")
    db.x("""CREATE TABLE IF NOT EXISTS lm_captures(id INTEGER PRIMARY KEY AUTOINCREMENT, member TEXT, magnet TEXT, recipient TEXT, channel TEXT, source TEXT,
            event_id TEXT, keyword TEXT, consent TEXT, status TEXT, dedupe TEXT UNIQUE, created REAL, withdrawn_at REAL)""")
    db.x("""CREATE TABLE IF NOT EXISTS lm_paths(member TEXT, magnet TEXT, channel TEXT, approved_by TEXT, approved_at REAL, PRIMARY KEY(member, magnet, channel))""")
    db.x("""CREATE TABLE IF NOT EXISTS lm_fulfilment(id INTEGER PRIMARY KEY AUTOINCREMENT, capture_id INTEGER UNIQUE, member TEXT, magnet TEXT, recipient TEXT,
            channel TEXT, status TEXT, detail TEXT, queue_id INTEGER, created REAL)""")
    db.x("""CREATE TABLE IF NOT EXISTS lm_delivery(id INTEGER PRIMARY KEY AUTOINCREMENT, fulfilment_id INTEGER, recipient TEXT, status TEXT, provider_ref TEXT,
            readback TEXT, ts REAL)""")


# ---------------------------------------------------------------- value ladder
TIERS = ("quick_resource", "free_training", "webinar")
TIER_NOTE = {"quick_resource": "smaller resource (checklist, guide, template, short video) - minutes to consume",
             "free_training": "short free training that solves one step and points to the longer session",
             "webinar": "the longer webinar / workshop where the full method and the offer are presented"}


def ladder(member):
    """Smaller resource -> free training -> longer webinar, from the member's REAL registered assets. Unavailable assets stay on
    the ladder marked BLOCKED; a tier with no asset is a gap to create (not a fabricated resource)."""
    m = member or {}; mid = _rl(m.get("id")); _init()
    rows = {r["tier"]: r for r in db.q("SELECT * FROM lm_assets WHERE member=? ORDER BY id", (mid,))}
    topic = ((m.get("audience") or {}).get("problems") or [m.get("offer") or "the main problem you solve"])[0]
    steps = []
    for i, t in enumerate(TIERS):
        r = rows.get(t)
        nxt = TIERS[i + 1] if i + 1 < len(TIERS) else None
        if r: steps.append({"tier": t, "magnet": r["magnet"], "title": r["title"], "status": "available" if r["status"] == "available" else "BLOCKED",
                            "keyword": r["keyword"], "leads_to": nxt, "note": TIER_NOTE[t]})
        else: steps.append({"tier": t, "magnet": None, "title": None, "status": "gap", "leads_to": nxt,
                            "note": f"create a {TIER_NOTE[t].removeprefix('the ')} about {topic}", "keyword": None})
    return {"member": mid, "topic": topic, "offer": m.get("offer"), "steps": steps,
            "guidance": "give value in exchange for attention; start the sales process only after someone asks for more"}


# ---------------------------------------------------------------- assets: availability tracking (no dead downloads)
def register_asset(member_id, magnet, title, tier, location, keyword=None, kind="file"):
    _init()
    if tier not in TIERS: raise ValueError(f"tier must be one of {TIERS}")
    kw = _rl(keyword) or None
    if kw and not re.fullmatch(r"[a-z0-9][a-z0-9_-]{1,30}", kw): raise ValueError("keyword must be one word (letters, digits, - or _)")
    db.x("INSERT OR REPLACE INTO lm_assets(member, magnet, title, kind, tier, location, keyword, status, checked_at, detail) VALUES(?,?,?,?,?,?,?,?,?,?)",
         (_rl(member_id), _rl(magnet), str(title or "")[:200], kind, tier, str(location or ""), kw, "unverified", None, "not checked yet"))
    db.audit(_rl(member_id), "lm_asset_registered", f"lm:{_rl(magnet)}", f"{tier}: {location}")
    return asset(member_id, magnet)


def asset(member_id, magnet):
    _init(); return db.q("SELECT * FROM lm_assets WHERE member=? AND magnet=?", (_rl(member_id), _rl(magnet)), one=True)


def check_asset(member_id, magnet, url_check=None, now=None):
    """Confirm the asset exists. Local file: must exist and be non-empty. URL: only a caller-supplied url_check(url) -> True/False
    (a readback from the hosting service) can confirm it; without one it stays 'unverified' (and fulfilment stays BLOCKED)."""
    a = asset(member_id, magnet)
    if not a: return {"status": "missing", "detail": "no such magnet registered"}
    loc = a["location"]; u = urlparse(loc)
    if u.scheme in ("http", "https") and u.netloc:
        if url_check is None: status, detail = "unverified", "link not checked: no readback from the hosting service"
        else:
            try: ok = url_check(loc)
            except Exception as e: ok, detail = None, f"check failed ({type(e).__name__})"
            status = "available" if ok is True else "missing" if ok is False else "unverified"
            detail = {"available": "link confirmed by readback", "missing": "link does not resolve"}.get(status, "check inconclusive")
    elif loc and os.path.isfile(loc) and os.path.getsize(loc) > 0: status, detail = "available", "file present"
    else: status, detail = "missing", "file not found or empty"
    db.x("UPDATE lm_assets SET status=?, checked_at=?, detail=? WHERE member=? AND magnet=?", (status, _now(now), detail, _rl(member_id), _rl(magnet)))
    return {"status": status, "detail": detail}


def magnet_state(member_id, magnet):
    a = asset(member_id, magnet)
    if not a or a["status"] != "available":
        return {"state": "BLOCKED", "why": (a or {}).get("detail") or "no such magnet registered",
                "member_message": "This resource is not available yet, so nothing will be offered for download."}
    return {"state": "available", "why": a["detail"]}


# ---------------------------------------------------------------- consent / suppression
def _suppressed(recipient, channel):
    reasons = []
    if _LC is not None:
        try:
            c = _LC.consent(recipient, channel=channel)
            if not c["ok"]: reasons += c["reasons"]
        except Exception: reasons.append("consent state unreadable (fails closed)")
    elif _AS is not None and _AS.never_contact(recipient): reasons.append("never_contact")
    return reasons


# ---------------------------------------------------------------- capture
SOURCES = ("opt_in_form", "comment_keyword")
_NEG = re.compile(r"\b(?:no|not|don'?t|do\s+not|never|stop|unsubscribe|without)\b[^.!?\n]{0,25}$", re.I)


def keyword_requested(comment, keyword):
    """True when the comment asks for the resource with that exact keyword (word boundary, case-insensitive, not negated)."""
    kw = _rl(keyword); txt = str(comment or "")
    if not kw: return False
    for m in re.finditer(rf"(?<![\w-]){re.escape(kw)}(?![\w-])", txt, re.I):
        if not _NEG.search(txt[max(0, m.start() - 30):m.start()]): return True
    return False


def _dedupe(member, magnet, source, event_id, recipient):
    base = f"{member}|{magnet}|{source}|" + (f"evt:{event_id}" if event_id else f"rcpt:{recipient}")
    return hashlib.sha256(base.encode()).hexdigest()


def capture(member_id, magnet, recipient, source, channel="email", consent=None, event_id=None, comment=None, commenter=None, now=None):
    """Record ONE lawful request for a magnet. -> {"ok", "capture_id", "status", "duplicate", "reasons"}.
    opt_in_form: consent={"given": True, "text": "...", "pre_ticked": False}; recipient is the address typed by the person.
    comment_keyword: comment text + commenter (the platform handle that wrote it); the recipient MUST equal the commenter;
    the request covers this resource only on the platform's message channel, not email marketing."""
    _init(); mid, mg = _rl(member_id), _rl(magnet); now = _now(now); reasons = []
    a = asset(mid, mg)
    if not a: return {"ok": False, "capture_id": None, "status": "rejected", "duplicate": False, "reasons": ["no such magnet for this member"]}
    if source not in SOURCES: raise ValueError(f"source must be one of {SOURCES}")
    rcpt = _rl(recipient)
    if source == "opt_in_form":
        c = consent or {}
        if c.get("given") is not True: reasons.append("no affirmative opt-in")
        if c.get("pre_ticked"): reasons.append("pre-ticked boxes are not consent")
        if not str(c.get("text") or "").strip(): reasons.append("the consent wording shown to the person was not recorded")
        if channel == "email" and "@" not in rcpt: reasons.append("not an email address")
        kw = None
    else:
        kw = a["keyword"]
        if not kw: reasons.append("this magnet has no comment keyword")
        elif not keyword_requested(comment, kw): reasons.append(f"the comment does not ask for '{kw}'")
        if not _rl(commenter) or rcpt != _rl(commenter): reasons.append("recipient must be exactly the person who commented (not someone they mention)")
        if not event_id: reasons.append("platform comment id missing (needed to dedupe and to prove the request)")
        channel = "dm"
        c = {"given": True, "text": f"commented '{kw}' to request this resource", "scope": "this resource only, reply on the platform"}
    if reasons: return {"ok": False, "capture_id": None, "status": "rejected", "duplicate": False, "reasons": reasons}
    dk = _dedupe(mid, mg, source, event_id, rcpt)
    prev = db.q("SELECT * FROM lm_captures WHERE dedupe=?", (dk,), one=True)
    if prev: return {"ok": True, "capture_id": prev["id"], "status": prev["status"], "duplicate": True, "reasons": ["duplicate event: already recorded"]}
    sup = _suppressed(rcpt, channel)
    status = "suppressed" if sup else "captured"
    cid = db.x("INSERT INTO lm_captures(member, magnet, recipient, channel, source, event_id, keyword, consent, status, dedupe, created) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
               (mid, mg, rcpt, channel, source, str(event_id or "") or None, kw, json.dumps({**c, "at": now}), status, dk, now))
    db.audit(mid, f"lm_{status}", f"lm_capture:{cid}", f"{mg} <- {rcpt} via {source}" + (f" ({', '.join(sup)})" if sup else ""))
    return {"ok": not sup, "capture_id": cid, "status": status, "duplicate": False, "reasons": sup}


def withdraw(member_id, recipient, channel="all", by="recipient"):
    """The person withdrew consent: record it (lifecycle suppression), mark their captures withdrawn and cancel unsent fulfilment."""
    _init(); r, mid = _rl(recipient), _rl(member_id); now = time.time()
    if _LC is not None: _LC.record_event(r, "revoked", channel=channel, detail=f"lead magnet consent withdrawn ({by})")
    n = db.xn("UPDATE lm_captures SET status='withdrawn', withdrawn_at=? WHERE member=? AND recipient=? AND status!='withdrawn'", (now, mid, r))
    f = db.q("SELECT id, queue_id FROM lm_fulfilment WHERE member=? AND recipient=? AND status IN ('draft_pending_approval','saved_to_leads')", (mid, r))
    for row in f:
        db.x("UPDATE lm_fulfilment SET status='cancelled', detail=? WHERE id=?", ("consent withdrawn", row["id"]))
        if row["queue_id"]: db.xn("UPDATE queue SET status='rejected' WHERE id=? AND status IN ('pending','blocked_guardrail')", (row["queue_id"],))
    db.audit(by, "lm_withdrawn", r, f"{_pl.n(n, 'capture')}, {_pl.n(len(f), 'fulfilment')} cancelled")
    return {"captures_withdrawn": n, "fulfilments_cancelled": len(f)}


# ---------------------------------------------------------------- delivery path (connected AND approved)
def delivery_path(member_id, magnet, channel="email", integration=None):
    """Honest delivery state. `integration` = the actual capability readback {"available", "transport"}; by default it is read from
    lifecycle.capability(channel). Only transport 'live' + an owner approval for this magnet/channel is 'connected_approved'."""
    _init()
    cap = integration
    if cap is None:
        try: cap = _LC.capability(channel) if _LC is not None else {"available": False, "transport": "unavailable"}
        except Exception: cap = {"available": False, "transport": "unavailable"}
    transport = _rl(cap.get("transport")) or "unavailable"
    appr = db.q("SELECT * FROM lm_paths WHERE member=? AND magnet=? AND channel=?", (_rl(member_id), _rl(magnet), _rl(channel)), one=True)
    if transport != "live" or not cap.get("available"):
        state = "practice_only" if transport == "practice" else "not_connected"
        return {"state": state, "transport": transport, "approved": bool(appr), "message": NOT_DELIVERED,
                "why": "simulated transport never delivers" if state == "practice_only" else f"no connected {channel} integration"}
    if not appr: return {"state": "connected_unapproved", "transport": transport, "approved": False, "message": NOT_DELIVERED,
                         "why": "integration is connected but the owner has not approved this magnet's delivery path"}
    return {"state": "connected_approved", "transport": transport, "approved": True, "approved_by": appr["approved_by"], "message": "Delivery draft goes to the approval queue."}


def approve_path(member_id, magnet, channel, approved_by):
    if not str(approved_by or "").strip(): raise ValueError("approved_by is required")
    _init(); db.x("INSERT OR REPLACE INTO lm_paths(member, magnet, channel, approved_by, approved_at) VALUES(?,?,?,?,?)",
                  (_rl(member_id), _rl(magnet), _rl(channel), str(approved_by), time.time()))
    db.audit(str(approved_by), "lm_path_approved", f"lm:{_rl(magnet)}", channel)


# ---------------------------------------------------------------- fulfilment (draft only) + delivery readback
def fulfil(capture_id, member=None, recipient=None, integration=None):
    """Bind one capture to its fulfilment. Never sends. -> {"status", "message", "queue_id", ...}.
    BLOCKED when the asset is not available; 'saved_to_leads' when no connected+approved path; otherwise one approval-queue draft
    addressed to exactly the captured recipient (a different `recipient` argument is refused)."""
    _init(); cap = db.q("SELECT * FROM lm_captures WHERE id=?", (capture_id,), one=True)
    if not cap: return {"status": "rejected", "message": "no such capture"}
    if recipient is not None and _rl(recipient) != cap["recipient"]:
        return {"status": "rejected", "message": "recipient does not match the person who asked for this resource"}
    prev = db.q("SELECT * FROM lm_fulfilment WHERE capture_id=?", (capture_id,), one=True)
    if prev and prev["status"] not in ("saved_to_leads", "blocked"):
        return {"status": prev["status"], "message": "already bound", "queue_id": prev["queue_id"], "fulfilment_id": prev["id"], "duplicate": True}
    if cap["status"] != "captured":
        return {"status": "suppressed", "message": f"capture is {cap['status']}; nothing will be prepared"}
    sup = _suppressed(cap["recipient"], cap["channel"])
    if sup: return {"status": "suppressed", "message": "consent withdrawn or suppressed: " + ", ".join(sup)}
    ms = magnet_state(cap["member"], cap["magnet"])
    def _store(status, detail, qid=None):
        if prev: db.x("UPDATE lm_fulfilment SET status=?, detail=?, queue_id=? WHERE id=?", (status, detail, qid, prev["id"])); return prev["id"]
        return db.x("INSERT INTO lm_fulfilment(capture_id, member, magnet, recipient, channel, status, detail, queue_id, created) VALUES(?,?,?,?,?,?,?,?,?)",
                    (capture_id, cap["member"], cap["magnet"], cap["recipient"], cap["channel"], status, detail, qid, time.time()))
    if ms["state"] != "available":
        fid = _store("blocked", ms["why"]); return {"status": "BLOCKED", "message": ms["member_message"], "fulfilment_id": fid}
    path = delivery_path(cap["member"], cap["magnet"], cap["channel"], integration)
    if path["state"] != "connected_approved":
        fid = _store("saved_to_leads", path["why"])
        return {"status": "saved_to_leads", "message": NOT_DELIVERED, "why": path["why"], "fulfilment_id": fid, "delivered": False}
    a = asset(cap["member"], cap["magnet"]); m = member or {}
    qual = " ".join(m.get("qualifiers") or [])
    body = f"Here is {a['title']} you asked for: {a['location']}\n" + (f"\n{qual}\n" if qual else "") + "\nReply STOP and we will not send anything else."
    if _MG is not None and qual: body = _MG.preserve(qual, body)[0]
    qid = db.enqueue(None, "lead_magnet", "lead magnet delivery", cap["channel"], cap["recipient"], f"{a['title']}", body,
                     meta={"prior_contact": f"{cap['source']} request {cap['event_id'] or cap['id']}", "lm_capture": cap["id"], "opener": False})
    fid = _store("draft_pending_approval", "awaiting owner approval in the queue", qid)
    return {"status": "draft_pending_approval", "message": "Delivery draft is waiting for approval; nothing has been sent.", "queue_id": qid,
            "fulfilment_id": fid, "delivered": False}


def record_delivery(fulfilment_id, status, provider_ref=None, readback=None, now=None):
    """Delivery is recorded separately from capture. 'delivered' requires a provider reference AND a readback, else 'unconfirmed'."""
    _init(); f = db.q("SELECT * FROM lm_fulfilment WHERE id=?", (fulfilment_id,), one=True)
    if not f: raise ValueError("no such fulfilment")
    if f["status"] not in ("draft_pending_approval", "delivered", "unconfirmed", "failed"):
        raise ValueError(f"fulfilment is {f['status']}: there is no approved delivery to record")
    st = _rl(status)
    if st == "delivered" and not (str(provider_ref or "").strip() and readback): st = "unconfirmed"
    if st not in ("delivered", "unconfirmed", "failed", "bounced"): raise ValueError("status must be delivered / unconfirmed / failed / bounced")
    did = db.x("INSERT INTO lm_delivery(fulfilment_id, recipient, status, provider_ref, readback, ts) VALUES(?,?,?,?,?,?)",
               (fulfilment_id, f["recipient"], st, str(provider_ref or "") or None, json.dumps(readback) if readback else None, _now(now)))
    db.x("UPDATE lm_fulfilment SET status=? WHERE id=?", ({"bounced": "failed"}.get(st, st), fulfilment_id))
    if st == "bounced" and _LC is not None: _LC.record_event(f["recipient"], "bounced", channel=f["channel"], detail="lead magnet delivery bounced")
    return {"delivery_id": did, "status": st}


def status(capture_id):
    """Capture, fulfilment and delivery states side by side (never merged into one 'sent' flag)."""
    _init(); c = db.q("SELECT * FROM lm_captures WHERE id=?", (capture_id,), one=True)
    f = db.q("SELECT * FROM lm_fulfilment WHERE capture_id=?", (capture_id,), one=True)
    d = db.q("SELECT * FROM lm_delivery WHERE fulfilment_id=? ORDER BY id", (f["id"],)) if f else []
    return {"capture": c and c["status"], "fulfilment": f and f["status"], "deliveries": [r["status"] for r in d],
            "delivered": any(r["status"] == "delivered" for r in d)}


# ---------------------------------------------------------------- cadence: weekly CTA, value emails, no daily sales CTAs
SALES_CTA = ("book_call", "buy", "apply", "sales")
LIMITS = {"value_emails_min": 5, "value_emails_max": 7, "email_sales_cta_per_week": 1, "content_keyword_cta_per_week": 2, "sales_cta_days_per_week": 2}


def cadence_check(plan):
    """plan: [{"day": 0-6, "channel": "email"|"content", "kind": "value"|"sales", "cta": None|"book_call"|"dm_keyword"|..., "resource": ...}]
    for ONE week. Violations: more than 7 emails; more than one booking/sales CTA across the week's emails; sales CTAs on more than
    two days; keyword CTAs on content more than ~twice a week; an email with no value/resource. -> {"ok", "violations", "counts"}."""
    v = []; emails = [p for p in plan or [] if _rl(p.get("channel")) == "email"]; content = [p for p in plan or [] if _rl(p.get("channel")) == "content"]
    sales = [p for p in plan or [] if _rl(p.get("cta")) in SALES_CTA or _rl(p.get("kind")) == "sales"]
    e_sales = [p for p in emails if p in sales]
    kw = [p for p in content if _rl(p.get("cta")) == "dm_keyword"]
    days = {p.get("day") for p in sales}
    if len(emails) > LIMITS["value_emails_max"]: v.append(f"{len(emails)} emails in a week; the guidance is 5-7")
    if len(e_sales) > LIMITS["email_sales_cta_per_week"]:
        v.append(f"{len(e_sales)} emails carry a booking/sales CTA; 5-7 value emails a week carry ONE booking CTA per week, not one per email")
    if len(days) > LIMITS["sales_cta_days_per_week"]: v.append(f"sales CTAs on {len(days)} days: this is a daily sales cadence, not the weekly CTA guidance")
    if len(kw) > LIMITS["content_keyword_cta_per_week"] + 1:
        v.append(f"{len(kw)} keyword CTAs on content; the guidance is about twice a week with value in between")
    no_value = [p for p in emails if _rl(p.get("kind")) == "sales" and not p.get("resource")]
    if no_value: v.append(f"{_pl.n(len(no_value), 'email')} {_pl.verb(len(no_value), 'is', 'are')} pure pitches with no value or resource")
    return {"ok": not v, "violations": v, "counts": {"emails": len(emails), "email_sales_ctas": len(e_sales), "sales_cta_days": len(days), "keyword_ctas": len(kw)}}


def weekly_plan(member, emails_per_week=5):
    """A compliant week for THIS member: 5-7 value emails, each carrying a real available resource where one exists, ONE booking
    CTA in the week, keyword CTAs twice on content. Planning only; recipients' own frequency preferences and consent still apply."""
    n = max(LIMITS["value_emails_min"], min(LIMITS["value_emails_max"], int(emails_per_week)))
    lad = ladder(member); avail = [s for s in lad["steps"] if s["status"] == "available"]
    plan = []
    for d in range(n):
        res = avail[d % len(avail)]["title"] if avail else None
        plan.append({"day": d, "channel": "email", "kind": "value", "cta": "book_call" if d == n - 1 else None, "resource": res,
                     "note": "value email" + (f" pointing to {res}" if res else " (no resource available yet: teach directly)")})
    kwm = next((s for s in avail if s.get("keyword")), None)
    for d in (1, 4):
        plan.append({"day": d, "channel": "content", "kind": "value", "cta": "dm_keyword" if kwm else None, "keyword": kwm and kwm["keyword"],
                     "note": f"comment '{kwm['keyword']}' for {kwm['title']}" if kwm else "no available keyword magnet: value post without CTA"})
    chk = cadence_check(plan)
    return {"member": lad["member"], "plan": plan, "check": chk,
            "note": "cadence is a ceiling for planning, not consent to message anyone or permission to spend"}
