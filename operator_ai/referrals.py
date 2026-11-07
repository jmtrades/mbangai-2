"""Package 09: warm-introduction / Cuban Link / referral workflow (teaching basis S08, sops/cuban_link.txt 10-52, 120-160).

What this is: a relationship map the MEMBER types in (first-degree names, company, how they know them), second-degree
candidates that are only ever reached through a NAMED first-degree contact, introduction drafts that wait in the approval
queue in the member's own voice (never written as if the mutual sent them), referral-stage tracking
(mapped -> asked -> introduced -> booked -> closed -> cleared_funds), and referral-fee eligibility that needs BOTH agreed
written terms AND cleared funds (SOP 8: "simple, disclosed, and written ... when it's earned (on paid invoices)").

What this is NOT: no graph scraping (there is no function that takes a profile URL and reads followers), no impersonation,
no ad retargeting (a "Cuban Link" ask never produces an ad manifest), no invented sent/deal counts (SOP Phase 0: even five
names is a valid start). Nothing here sends anything: drafts go to the queue and stay drafts until a person decides.
"""
from __future__ import annotations
import json, re, time
from . import db

TEACHING_BASIS = "S08"
STAGES = ("mapped", "asked", "introduced", "booked", "closed", "cleared_funds")
TERMINAL = ("lost",)
DEFAULT_PCT = 5.0          # SOP 2: "Referral terms drafted (e.g., 5% on first deal; paid on cleared funds)"
EARNED_ON = "cleared funds from the referred client's first paid invoice"
PAY_TIMING = "within 14 days of the funds clearing"

CUBAN = re.compile(r"\bcuban[\s-]?link\b|\bwarm[\s-]?intro(?:duction)?s?\b|\b(?:map|list)\b[^.?!\n]{0,30}\b(?:my\s+)?(?:network|contacts|first[\s-]degree)\b|"
                   r"\breferral\s+(?:program(?:me)?|system|scheme|plan|engine|tracker|workflow)\b|\bask\b[^.?!\n]{0,30}\bfor\s+(?:an?\s+)?(?:intro|introduction|referral)s?\b", re.I)

class ReferralError(ValueError): pass

# ------------------------------------------------------------------ storage
def _init():
    db.x("""CREATE TABLE IF NOT EXISTS ref_contacts(id INTEGER PRIMARY KEY AUTOINCREMENT, owner TEXT, name TEXT, company TEXT, how_known TEXT, channel TEXT,
            degree INTEGER DEFAULT 1, via_id INTEGER, link_evidence TEXT, stage TEXT DEFAULT 'mapped', stage_log TEXT DEFAULT '[]', intro_qid INTEGER,
            cleared_amount REAL, cleared_evidence TEXT, terms_agreed TEXT, created REAL, updated REAL)""")
    db.x("""CREATE TABLE IF NOT EXISTS ref_terms(owner TEXT PRIMARY KEY, pct REAL, earned_on TEXT, pay_timing TEXT, created REAL, updated REAL)""")

def _s(v, n=160): return re.sub(r"\s+", " ", str(v or "")).strip()[:n]
def _owner(user): return user["username"] if isinstance(user, dict) else str(user or "owner")

def _row(r):
    if not r: return None
    d = dict(r); d["stage_log"] = json.loads(d.get("stage_log") or "[]"); d["terms_agreed"] = json.loads(d["terms_agreed"]) if d.get("terms_agreed") else None
    return d

def get(cid):
    _init(); return _row(db.q("SELECT * FROM ref_contacts WHERE id=?", (int(cid),), one=True))

def contacts(user, degree=None):
    _init(); o = _owner(user)
    rows = db.q("SELECT * FROM ref_contacts WHERE owner=? ORDER BY id", (o,))
    return [_row(r) for r in rows if degree is None or r["degree"] == degree]

# ------------------------------------------------------------------ relationship mapping (member-entered; no scraping)
def add_contact(user, name, how_known, company="", channel=""):
    """A first-degree contact the member actually knows. `how_known` is the relationship evidence and is required: a name on its own
    is not a relationship (SOP 8: "Never exaggerate results or relationships")."""
    _init(); name, how = _s(name, 80), _s(how_known, 160)
    if not name: raise ReferralError("A contact needs a name.")
    if not how or len(how) < 3: raise ReferralError(f"How do you know {name}? Say it in a few words (e.g. 'my accountant since 2021', 'former colleague at Acme'). I only map people you actually know.")
    if re.search(r"https?://|instagram\.com|linkedin\.com|@\w+", how) and len(re.sub(r"https?://\S+|@\w+", "", how).strip()) < 3:
        raise ReferralError("A profile link isn't a relationship. Say how you know them in your own words.")
    now = time.time()
    rid = db.x("INSERT INTO ref_contacts(owner,name,company,how_known,channel,degree,stage,stage_log,created,updated) VALUES(?,?,?,?,?,1,'mapped',?,?,?)",
               (_owner(user), name, _s(company, 80), how, _s(channel, 40), json.dumps([{"stage": "mapped", "at": now, "evidence": how}]), now, now))
    db.audit(_owner(user), "referral_contact_mapped", f"ref:{rid}", f"degree 1: {name}")
    return get(rid)

def add_second_degree(user, name, via_id, link_evidence, company=""):
    """A second-degree candidate: only reachable THROUGH a named first-degree contact, with the member saying how they're linked
    ("Dana's accountant", "runs the gym Dana trains at"). No follower lists are read; the link is the member's own knowledge."""
    _init(); via = get(via_id)
    if not via or via["owner"] != _owner(user) or via["degree"] != 1:
        raise ReferralError("A second-degree candidate needs a named first-degree contact of yours as the bridge. Map that person first.")
    name, link = _s(name, 80), _s(link_evidence, 160)
    if not name: raise ReferralError("The candidate needs a name.")
    if not link or len(link) < 3: raise ReferralError(f"How is {name} connected to {via['name']}? One line, in your words.")
    now = time.time()
    rid = db.x("INSERT INTO ref_contacts(owner,name,company,how_known,degree,via_id,link_evidence,stage,stage_log,created,updated) VALUES(?,?,?,?,2,?,?,'mapped',?,?,?)",
               (_owner(user), name, _s(company, 80), f"via {via['name']}: {link}", via["id"], link, json.dumps([{"stage": "mapped", "at": now, "evidence": link}]), now, now))
    db.audit(_owner(user), "referral_contact_mapped", f"ref:{rid}", f"degree 2 via ref:{via['id']}")
    return get(rid)

LINE = re.compile(r"^\s*(?:[-*•]\s*|\d+[.)]\s*)?(?P<name>[A-Z][\w'’.-]+(?:\s+[A-Z][\w'’.-]+){0,3})\s*(?:\((?P<how1>[^)]{3,160})\)|[—–:-]\s*(?P<how2>.{3,200}))\s*$")

def parse_contacts(text):
    """Member-typed lines like 'Dana Smith (my accountant)', 'Lee Park - former colleague at Acme', 'Sam Diaz: runs my gym'. Returns
    [{name, how_known, company}]. Nothing is looked up anywhere."""
    out = []
    for ln in (text or "").splitlines():
        m = LINE.match(ln.strip())
        if not m: continue
        how = (m.group("how1") or m.group("how2") or "").strip(" .")
        comp = ""
        cm = re.search(r"\b(?:at|runs|owns|from)\s+([A-Z][\w&'. -]{1,40})$", how)
        if cm: comp = cm.group(1).strip()
        out.append({"name": m.group("name").strip(), "how_known": how, "company": comp})
    return out

def map_from_text(user, text):
    """Add every parseable first-degree line. Five names is a valid start; the note says so instead of asking for 50."""
    added, skipped = [], []
    have = {c["name"].lower() for c in contacts(user)}
    for c in parse_contacts(text):
        if c["name"].lower() in have: skipped.append(c["name"]); continue
        try: added.append(add_contact(user, c["name"], c["how_known"], c["company"])); have.add(c["name"].lower())
        except ReferralError as e: skipped.append(f"{c['name']} ({e})")
    return {"added": added, "skipped": skipped, "note": start_note(len(have))}

def start_note(n):
    if n == 0: return "No names yet. Start with the people who already know you: family, friends, former colleagues, current clients, your accountant, your gym owner. Even five is a valid start."
    if n < 25: return f"{n} name{'s' if n != 1 else ''} mapped. That's a valid start (the method says even five is); add more as they come to mind, there's no quota to hit before asking."
    return f"{n} names mapped. Good base; prioritise by fit and by who's most likely to make an intro."

# ------------------------------------------------------------------ disclosed referral terms
def set_terms(user, pct=DEFAULT_PCT, earned_on=EARNED_ON, pay_timing=PAY_TIMING):
    _init(); pct = float(pct)
    if not (0 <= pct <= 50): raise ReferralError("A referral percentage between 0 and 50 please.")
    now = time.time()
    db.x("INSERT INTO ref_terms(owner,pct,earned_on,pay_timing,created,updated) VALUES(?,?,?,?,?,?) ON CONFLICT(owner) DO UPDATE SET pct=excluded.pct, earned_on=excluded.earned_on, pay_timing=excluded.pay_timing, updated=excluded.updated",
         (_owner(user), pct, _s(earned_on, 200), _s(pay_timing, 120), now, now))
    return terms(user)

def terms(user):
    _init(); r = db.q("SELECT * FROM ref_terms WHERE owner=?", (_owner(user),), one=True)
    return dict(r) if r else None

def terms_text(t, member_name="I"):
    """The disclosed terms, plain words, meant to be written down (email is fine) BEFORE any intro is asked for."""
    if not t: return "No referral terms set yet. Say 'referral fee 5%' and I'll write the disclosed terms."
    who = "I" if member_name in ("", "I") else member_name
    return (f"Referral terms ({who}): {t['pct']:g}% of the first deal with anyone you introduce who becomes a client. "
            f"Earned on {t['earned_on']}; paid {t['pay_timing']}. Nothing is owed on intros that don't become paying clients. "
            "These are the full terms; if anything changes you'll have it in writing first.")

def agree_terms(user, referrer_id, written_record, agreed_at=None):
    """Record that THIS referrer agreed the terms in writing. `written_record` says where (e.g. 'email 2026-11-01 subject Referral terms').
    No record, no agreement: SOP 8 'disclosed, and written'."""
    c = get(referrer_id); t = terms(user)
    if not c or c["owner"] != _owner(user): raise ReferralError("No such contact.")
    if not t: raise ReferralError("Set the referral terms first (e.g. 'referral fee 5%'), then record who agreed them.")
    rec = _s(written_record, 200)
    if len(rec) < 6 or not re.search(r"email|message|dm|text|letter|signed|whatsapp|doc|contract|agreement|reply|thread", rec, re.I):
        raise ReferralError("Where were the terms agreed in writing? e.g. 'email 1 Nov, subject: referral terms, Dana replied yes'. A verbal yes isn't enough for a fee.")
    agreed = {"pct": t["pct"], "earned_on": t["earned_on"], "pay_timing": t["pay_timing"], "written_record": rec, "agreed_at": agreed_at or time.time()}
    db.x("UPDATE ref_contacts SET terms_agreed=?, updated=? WHERE id=?", (json.dumps(agreed), time.time(), c["id"]))
    db.audit(_owner(user), "referral_terms_agreed", f"ref:{c['id']}", f"{t['pct']:g}% written: {rec[:60]}")
    return get(c["id"])

# ------------------------------------------------------------------ introduction drafts (queue; member's voice; never the mutual's)
def _prof(user):
    try:
        from . import workers
        return workers.get_profile(_owner(user))["data"] or {}
    except Exception: return {}

def draft_intro(user, cid, prof=None, member_name=None):
    """For a second-degree candidate: an ASK to the named first-degree contact to make the introduction (they decide; we never write
    to the candidate as if the mutual sent it). For a first-degree contact: a warm note from the member referencing how they know
    each other. Both are queued as drafts. Returns the queue row."""
    _init(); c = get(cid); prof = prof if prof is not None else _prof(user)
    if not c or c["owner"] != _owner(user): raise ReferralError("No such contact.")
    me = _s(member_name or prof.get("owner_name") or prof.get("name") or _owner(user), 60)
    offer = _s(prof.get("offer"), 100) or "what I do"; who = _s(prof.get("avatar"), 80) or "people like them"
    t = terms(user)
    if c["degree"] == 2:
        via = get(c["via_id"])
        if not via: raise ReferralError("The bridge contact for this candidate is missing. Map them again.")
        recipient, kind = via["name"], "warm intro ask"
        body = (f"Hi {via['name'].split()[0]},\n\n"
                f"Quick one. You mentioned {c['name']}{(' (' + c['link_evidence'] + ')') if c.get('link_evidence') else ''}. "
                f"I help {who} with {offer}, and I think there might be a fit. Would you be open to introducing us? "
                f"Happy to send you two lines you can forward so it's no work for you, and if it's not right for them, no problem at all.\n\n"
                + (f"So it's all above board: {terms_text(t, me)}\n\n" if t else "")
                + f"Thanks either way.\n{me}")
        subject = f"Intro to {c['name']}?"; meta = {"referral": c["id"], "via": via["id"], "intro_draft": True, "prospect_facing": False}
    else:
        recipient, kind = c["name"], "warm reconnect"
        body = (f"Hi {c['name'].split()[0]},\n\n"
                f"It's {me}. {_how_line(c['how_known'])} I've been working with {who} on {offer}. "
                f"Not pitching you, but I'd value 15 minutes to catch up, and if you know anyone who's wrestling with this, I'd appreciate an intro. "
                f"If not, no worries at all.\n\n{me}")
        subject = f"Catching up, {c['name'].split()[0]}"; meta = {"referral": c["id"], "intro_draft": True, "prospect_facing": True}
    chan = c.get("channel") or "message"
    qid = db.enqueue(None, "referrals", kind, chan, recipient, subject, body, meta, demo=bool(db.is_demo_db()))
    db.x("UPDATE ref_contacts SET intro_qid=?, updated=? WHERE id=?", (qid, time.time(), c["id"]))
    return db.q("SELECT * FROM queue WHERE id=?", (qid,), one=True)

def _how_line(how):
    how = (how or "").strip().rstrip(".")
    if not how: return ""
    how = re.sub(r"^(?:my|our)\s+", "", how, flags=re.I)
    return f"We know each other from {how}." if re.search(r"\b(?:at|school|uni|gym|work|class|church|club|team)\b", how, re.I) else f"You're {how}, so you know how I work."

# ------------------------------------------------------------------ stage tracking
def advance(user, cid, to, evidence, by=None, amount=None):
    """Move one stage forward (or to 'lost') with the member's own evidence. Nothing is inferred from a draft being written:
    'asked' needs the member to say they asked; 'cleared_funds' needs an amount and where it cleared."""
    c = get(cid)
    if not c or c["owner"] != _owner(user): raise ReferralError("No such contact.")
    ev = _s(evidence, 200)
    if to not in STAGES + TERMINAL: raise ReferralError(f"Unknown stage {to!r}. Stages: {' -> '.join(STAGES)} (or lost).")
    if not ev or len(ev) < 3: raise ReferralError(f"What happened? One line of evidence is needed to mark {c['name']} as {to} (e.g. 'asked Dana by text 3 Nov', 'call booked Tue 10am').")
    if c["stage"] in TERMINAL: raise ReferralError(f"{c['name']} is marked lost; map them again if things change.")
    if to not in TERMINAL:
        cur = STAGES.index(c["stage"]); nxt = STAGES.index(to)
        if nxt != cur + 1: raise ReferralError(f"{c['name']} is at '{c['stage']}'; the next stage is '{STAGES[cur + 1] if cur + 1 < len(STAGES) else 'done'}'. One step at a time, with what actually happened.")
        if to == "introduced" and c["degree"] == 2 and not c.get("intro_qid") and not re.search(r"intro|introduc|connected|forward", ev, re.I):
            raise ReferralError(f"Who introduced you to {c['name']}, and how? Say it in the evidence (e.g. 'Dana forwarded my note 4 Nov').")
        if to == "cleared_funds":
            try: amt = float(amount)
            except (TypeError, ValueError): amt = 0.0
            if amt <= 0: raise ReferralError("Cleared funds need the amount that actually cleared (not the invoice total).")
            if not re.search(r"paid|cleared|received|settled|bank|stripe|invoice|transfer", ev, re.I): raise ReferralError("Say where the money cleared (e.g. 'Stripe payout 6 Nov' or 'bank transfer received 6 Nov').")
    log = c["stage_log"] + [{"stage": to, "at": time.time(), "evidence": ev, "by": by or _owner(user)}]
    db.x("UPDATE ref_contacts SET stage=?, stage_log=?, updated=?" + (", cleared_amount=?, cleared_evidence=?" if to == "cleared_funds" else "") + " WHERE id=?",
         ((to, json.dumps(log), time.time()) + ((float(amount), ev) if to == "cleared_funds" else ()) + (c["id"],)))
    db.audit(by or _owner(user), "referral_stage", f"ref:{c['id']}", f"{c['stage']} -> {to}: {ev[:80]}")
    return get(c["id"])

# ------------------------------------------------------------------ fee eligibility: written terms AND cleared funds
def fee_for(user, cid):
    """Who is owed what, and why or why not. Eligible only when (a) the deal is at cleared_funds with a recorded amount, (b) the deal
    came through a named referrer, and (c) that referrer agreed the terms in writing. Never an estimate."""
    c = get(cid)
    if not c or c["owner"] != _owner(user): raise ReferralError("No such contact.")
    reasons = []; via = get(c["via_id"]) if c.get("via_id") else None
    if not via: reasons.append("no referrer: this is a direct (first-degree) relationship, so no referral fee applies")
    elif not via.get("terms_agreed"): reasons.append(f"{via['name']} has not agreed the referral terms in writing yet (record where they agreed: email, message)")
    if c["stage"] != "cleared_funds": reasons.append(f"funds have not cleared (stage: {c['stage']}); a fee is earned on cleared funds, not on a booking or a signed proposal")
    elif not c.get("cleared_amount"): reasons.append("no cleared amount recorded")
    if reasons: return {"eligible": False, "amount": None, "currency": None, "to": via["name"] if via else None, "reasons": reasons, "teaching_basis": TEACHING_BASIS}
    pct = float(via["terms_agreed"]["pct"]); amt = round(float(c["cleared_amount"]) * pct / 100.0, 2)
    return {"eligible": True, "amount": amt, "pct": pct, "base": float(c["cleared_amount"]), "to": via["name"], "written_record": via["terms_agreed"]["written_record"],
            "pay_by": via["terms_agreed"]["pay_timing"], "reasons": [], "note": "Owner-reviewed figure; nothing is paid or invoiced from here.", "teaching_basis": TEACHING_BASIS}

# ------------------------------------------------------------------ honest summary (no invented counts)
def summary(user):
    cs = contacts(user); by = {s: 0 for s in STAGES + TERMINAL}
    for c in cs: by[c["stage"]] = by.get(c["stage"], 0) + 1
    qs = db.q("SELECT status FROM queue WHERE agent='referrals'") if cs else []
    return {"contacts": len(cs), "first_degree": sum(1 for c in cs if c["degree"] == 1), "second_degree": sum(1 for c in cs if c["degree"] == 2),
            "by_stage": by, "intro_drafts": {"pending": sum(1 for q in qs if q["status"] in db.OPEN), "approved": sum(1 for q in qs if q["status"] == "approved"),
                                             "rejected": sum(1 for q in qs if q["status"] == "rejected")},
            "fees": [f for f in (fee_for(user, c["id"]) for c in cs if c["degree"] == 2) if f["eligible"]],
            "note": start_note(len(cs)) + " Counts here are only what you've recorded; nothing is sent from this app."}

def is_cuban_link_ask(text):
    return bool(CUBAN.search(text or ""))

def plan_text(user, prof=None, member_name=None):
    """The method in the member's words, with their real numbers (no aspirational done counts)."""
    s = summary(user); t = terms(user); me = member_name or "I"
    return ("**The warm-intro chain (how it works):** one trusted relationship links you to the next. "
            "Warm first, use the mutual openly, make it a win-win, truthful proof only, and every call ends with an ask for one more intro.\n\n"
            "**Stages I track:** " + " -> ".join(STAGES) + " (or lost). Each step moves only when you tell me what actually happened.\n\n"
            f"**Your map right now:** {s['first_degree']} first-degree, {s['second_degree']} second-degree. {s['note']}\n\n"
            f"**Referral terms (disclosed, in writing before any ask):** {terms_text(t, me)}\n\n"
            "**What I don't do:** read anyone's followers or DMs, write to a candidate as if their friend sent it, or count an intro as 'sent' or a deal as 'won' because a draft exists.")
